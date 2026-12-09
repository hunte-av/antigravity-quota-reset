"""Wakeup runner using official agy -p with cooldown, smart-skip, and flock."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import pwd
except ImportError:
    pwd = None  # type: ignore[assignment]

from .config import AppConfig, get_app_home, get_brain_dir
from .cron_manager import get_cron_path_env
from .lock import FileLock, LockBusyError
from .security import sanitize_log_text
from .state import (
    RunState,
    append_history,
    load_state,
    parse_iso_timestamp,
    save_state,
    utc_now_iso,
)


def find_recent_transcript_activity(
    brain_dir: Path,
    window_minutes: int,
    now_ts: float | None = None,
) -> tuple[bool, float | None]:
    """Check if any Antigravity transcript.jsonl was modified within window_minutes."""
    if window_minutes <= 0:
        return False, None
    if brain_dir.is_symlink() or not brain_dir.is_dir():
        return False, None

    current_ts = time.time() if now_ts is None else now_ts
    window_seconds = window_minutes * 60.0
    min_age: float | None = None

    try:
        entries = list(brain_dir.iterdir())
    except OSError:
        return False, None

    for entry in entries:
        if entry.is_symlink() or not entry.is_dir():
            continue
        logs_dir = entry / ".system_generated" / "logs"
        if logs_dir.is_symlink() or not logs_dir.is_dir():
            continue
        transcript = logs_dir / "transcript.jsonl"
        if transcript.is_symlink() or not transcript.is_file():
            continue
        try:
            mtime = transcript.lstat().st_mtime
        except OSError:
            continue
        age = max(0.0, current_ts - mtime)
        if min_age is None or age < min_age:
            min_age = age

    if min_age is not None and min_age <= window_seconds:
        return True, min_age
    return False, min_age


def check_cooldown(
    state: RunState,
    cooldown_minutes: int,
    now_dt: datetime | None = None,
) -> tuple[bool, float | None]:
    """Return (in_cooldown, age_seconds) based on last_success_at."""
    if cooldown_minutes <= 0:
        return False, None
    last_dt = parse_iso_timestamp(state.last_success_at)
    if last_dt is None:
        return False, None
    current_dt = datetime.now(timezone.utc) if now_dt is None else now_dt
    age_seconds = (current_dt - last_dt).total_seconds()
    if 0 <= age_seconds < cooldown_minutes * 60.0:
        return True, age_seconds
    return False, age_seconds


WINDOWS_ENV_ALLOWLIST = (
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "APPDATA",
    "LOCALAPPDATA",
    "HOMEDRIVE",
    "HOMEPATH",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "USERNAME",
)


def build_agy_env(agy_path: Path) -> dict[str, str]:
    """Build a clean environment for invoking agy from cron or CLI."""
    is_win = os.name == "nt" or sys.platform == "win32"
    if is_win or pwd is None:
        home_dir = os.environ.get("USERPROFILE") or str(Path.home())
        user_name = os.environ.get("USERNAME") or "user"
        env: dict[str, str] = {}
        for var in WINDOWS_ENV_ALLOWLIST:
            val = os.environ.get(var)
            if val is not None:
                env[var] = val
        env["USERPROFILE"] = home_dir
        env["USERNAME"] = user_name
    else:
        pw = pwd.getpwuid(os.getuid())
        home_dir = os.environ.get("HOME") or pw.pw_dir
        user_name = os.environ.get("USER") or pw.pw_name
        log_name = os.environ.get("LOGNAME") or user_name
        env = {
            "HOME": home_dir,
            "USER": user_name,
            "LOGNAME": log_name,
            "LANG": os.environ.get("LANG", "C.UTF-8"),
        }

    path_parts = [str(agy_path.parent)] + get_cron_path_env().split(os.pathsep)
    if is_win and os.environ.get("PATH"):
        path_parts.extend(os.environ["PATH"].split(os.pathsep))
    dedup_parts: list[str] = []
    for part in path_parts:
        if part and part not in dedup_parts:
            dedup_parts.append(part)

    env["PATH"] = os.pathsep.join(dedup_parts)
    return env


def ping_model(cfg: AppConfig, model_id: str) -> dict[str, Any]:
    """Run a single minimal non-interactive agy -p ping for one model."""
    agy_bin = Path(cfg.agy_path)
    is_win = os.name == "nt" or sys.platform == "win32"
    if not agy_bin.is_file() or (not is_win and not os.access(agy_bin, os.X_OK)):
        return {
            "model": model_id,
            "ok": False,
            "returncode": 127,
            "duration_seconds": 0.0,
            "response": "",
            "error": f"agy binary not executable: {cfg.agy_path}",
        }

    cmd = [
        cfg.agy_path,
        "-p",
        cfg.prompt,
        "--model",
        model_id,
        "--effort",
        "low",
        "--disable-slash-commands",
        "--print-timeout",
        f"{cfg.timeout_seconds}s",
        "--output-format",
        "json",
    ]
    start = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            shell=False,
            capture_output=True,
            text=True,
            timeout=cfg.timeout_seconds + 15,
            env=build_agy_env(agy_bin),
            check=False,
        )
    except subprocess.TimeoutExpired:
        elapsed = round(time.monotonic() - start, 2)
        return {
            "model": model_id,
            "ok": False,
            "returncode": 124,
            "duration_seconds": elapsed,
            "response": "",
            "error": "agy command timed out",
        }
    except OSError as exc:
        elapsed = round(time.monotonic() - start, 2)
        return {
            "model": model_id,
            "ok": False,
            "returncode": 126,
            "duration_seconds": elapsed,
            "response": "",
            "error": sanitize_log_text(str(exc)),
        }

    elapsed = round(time.monotonic() - start, 2)
    stdout_raw = (proc.stdout or "").strip()
    stderr_raw = (proc.stderr or "").strip()

    response_text = ""
    if stdout_raw:
        try:
            parsed = json.loads(stdout_raw)
            if isinstance(parsed, dict):
                response_text = sanitize_log_text(str(parsed.get("response", "")), max_len=200)
                if isinstance(parsed.get("duration_seconds"), (int, float)):
                    elapsed = round(float(parsed["duration_seconds"]), 2)
            else:
                response_text = sanitize_log_text(stdout_raw, max_len=200)
        except json.JSONDecodeError:
            response_text = sanitize_log_text(stdout_raw, max_len=200)

    error_text = ""
    if proc.returncode != 0:
        error_text = sanitize_log_text(stderr_raw or stdout_raw or f"exit {proc.returncode}", max_len=300)

    return {
        "model": model_id,
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "duration_seconds": elapsed,
        "response": response_text,
        "error": error_text,
    }


def run_wakeup(
    cfg: AppConfig,
    force: bool = False,
    scheduled: bool = False,
    app_home: Path | None = None,
    brain_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute a quota reset wakeup run with flock, cooldown, and smart-skip checks."""
    base = app_home if app_home is not None else get_app_home()
    brain = brain_dir if brain_dir is not None else get_brain_dir()
    lock_path = base / "trigger.lock"
    now_iso = utc_now_iso()
    mode = "scheduled" if scheduled else "manual"

    try:
        with FileLock(lock_path):
            state = load_state(base)

            if not force:
                in_cooldown, cooldown_age = check_cooldown(state, cfg.cooldown_minutes)
                if in_cooldown:
                    age_min = round((cooldown_age or 0.0) / 60.0, 1)
                    reason = f"cooldown active ({age_min}m < {cfg.cooldown_minutes}m)"
                    state.last_attempt_at = now_iso
                    state.last_status = "skipped_cooldown"
                    state.last_reason = reason
                    save_state(state, base)
                    record = {
                        "timestamp": now_iso,
                        "mode": mode,
                        "status": "skipped_cooldown",
                        "reason": reason,
                        "models": cfg.models,
                        "results": [],
                    }
                    append_history(record, base)
                    return record

                if cfg.smart_skip_active:
                    active, activity_age = find_recent_transcript_activity(
                        brain, cfg.cooldown_minutes
                    )
                    if active:
                        age_min = round((activity_age or 0.0) / 60.0, 1)
                        reason = f"recent Antigravity session ({age_min}m <= {cfg.cooldown_minutes}m)"
                        state.last_attempt_at = now_iso
                        state.last_status = "skipped_active_session"
                        state.last_reason = reason
                        save_state(state, base)
                        record = {
                            "timestamp": now_iso,
                            "mode": mode,
                            "status": "skipped_active_session",
                            "reason": reason,
                            "models": cfg.models,
                            "results": [],
                        }
                        append_history(record, base)
                        return record

            results = [ping_model(cfg, model_id) for model_id in cfg.models]
            all_ok = all(r["ok"] for r in results)
            any_ok = any(r["ok"] for r in results)
            status = "success" if all_ok else ("partial_error" if any_ok else "error")

            state.last_attempt_at = now_iso
            if any_ok:
                state.last_success_at = now_iso
            state.last_status = status
            state.last_reason = "forced" if force else "triggered"
            state.last_models = list(cfg.models)
            save_state(state, base)

            record = {
                "timestamp": now_iso,
                "mode": mode,
                "status": status,
                "reason": "forced" if force else "triggered",
                "models": cfg.models,
                "results": results,
            }
            append_history(record, base)
            return record

    except LockBusyError as exc:
        record = {
            "timestamp": now_iso,
            "mode": mode,
            "status": "skipped_locked",
            "reason": sanitize_log_text(str(exc)),
            "models": cfg.models,
            "results": [],
        }
        return record
