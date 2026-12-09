"""Cross-platform scheduler management: Linux crontab, macOS launchd, Windows schtasks."""

from __future__ import annotations

import ntpath
import os
import plistlib
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from .config import AppConfig, is_valid_timezone, validate_cron_expression
from .security import SecurityError, atomic_write_text, ensure_secure_dir, reject_symlink

BEGIN_MARKER = "# BEGIN antigravity-quota-reset"
END_MARKER = "# END antigravity-quota-reset"
JOB_MARKER = "# antigravity-quota-reset"
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

LAUNCHD_LABEL = "com.antigravity.quota-reset"
WINDOWS_TASK_NAME = "AntigravityQuotaReset"


def get_cron_path_env(home_dir: Path | None = None) -> str:
    """Build dynamic PATH for scheduled runs without hardcoded usernames."""
    home = home_dir if home_dir is not None else Path.home()
    if os.name == "nt":
        parts = [
            str(home / ".local" / "bin"),
            str(home / ".gemini" / "antigravity" / "node" / "bin"),
        ]
        sys_root = os.environ.get("SystemRoot", r"C:\Windows")
        parts.extend([rf"{sys_root}\System32", sys_root])
        return ";".join(parts)

    parts = [
        str(home / ".local" / "bin"),
        str(home / ".gemini" / "antigravity" / "node" / "bin"),
        "/opt/homebrew/bin",
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
    ]
    return ":".join(parts)


CRON_PATH_ENV = get_cron_path_env()


def _is_abs_any(path: Path) -> bool:
    raw = str(path)
    if raw.startswith("\\\\") or raw.startswith("//"):
        return False
    return os.path.isabs(raw) or (
        len(raw) >= 3 and raw[0].isalpha() and raw[1] == ":" and ntpath.isabs(raw)
    )


def _validate_abs_path_for_scheduler(path: Path, label: str) -> str:
    """Validate that a path is absolute, non-UNC, and free of quotes or control characters."""
    raw = str(path)
    if raw.startswith("\\\\") or raw.startswith("//"):
        raise SecurityError(f"{label} must not be a UNC/network path: {raw}")
    if not _is_abs_any(path):
        raise SecurityError(f"{label} must be an absolute path: {raw}")
    if CONTROL_RE.search(raw):
        raise SecurityError(f"{label} contains invalid control characters")
    if '"' in raw:
        raise SecurityError(f"{label} must not contain double quotes")
    return raw


def read_crontab() -> str:
    """Read the current user crontab, returning empty string if none exists."""
    proc = subprocess.run(
        ["crontab", "-l"],
        shell=False,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        return proc.stdout
    stderr_lower = (proc.stderr or "").lower()
    if "no crontab for" in stderr_lower:
        return ""
    raise RuntimeError(f"crontab -l failed (exit {proc.returncode}): {proc.stderr.strip()}")


def write_crontab(content: str) -> None:
    """Write the given content to the user crontab via stdin with shell=False."""
    proc = subprocess.run(
        ["crontab", "-"],
        input=content,
        shell=False,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"crontab - failed (exit {proc.returncode}): {proc.stderr.strip()}")


def strip_managed_cron_lines(crontab_text: str) -> list[str]:
    """Remove any existing antigravity-quota-reset managed block or marked lines."""
    lines = crontab_text.splitlines()
    kept: list[str] = []
    in_block = False
    for line in lines:
        stripped = line.strip()
        if stripped == BEGIN_MARKER:
            in_block = True
            continue
        if stripped == END_MARKER:
            in_block = False
            continue
        if in_block or JOB_MARKER in line:
            continue
        kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    return kept


def build_cron_block(cfg: AppConfig, cli_path: Path, log_path: Path) -> list[str]:
    """Build the validated crontab lines for antigravity-quota-reset."""
    cron_expr = validate_cron_expression(cfg.cron_expression)
    if not is_valid_timezone(cfg.timezone):
        raise SecurityError(f"Invalid timezone for CRON_TZ: {cfg.timezone!r}")

    cli_str = _validate_abs_path_for_scheduler(cli_path, "cli_path")
    log_str = _validate_abs_path_for_scheduler(log_path, "log_path")

    reject_symlink(log_path)
    ensure_secure_dir(log_path.parent)

    cmd = f"{shlex.quote(cli_str)} trigger --scheduled >> {shlex.quote(log_str)} 2>&1"
    return [
        BEGIN_MARKER,
        f"CRON_TZ={cfg.timezone}",
        f"PATH={get_cron_path_env()}",
        f"{cron_expr} {cmd} {JOB_MARKER}",
        END_MARKER,
    ]


def get_launchd_plist_path(home_dir: Path | None = None) -> Path:
    """Return the macOS LaunchAgent plist path."""
    home = home_dir if home_dir is not None else Path.home()
    return home / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"


def build_launchd_plist_dict(
    cfg: AppConfig, cli_path: Path, log_path: Path
) -> dict[str, Any]:
    """Build the macOS launchd LaunchAgent dictionary."""
    if not is_valid_timezone(cfg.timezone):
        raise SecurityError(f"Invalid timezone: {cfg.timezone!r}")
    cli_str = _validate_abs_path_for_scheduler(cli_path, "cli_path")
    log_str = _validate_abs_path_for_scheduler(log_path, "log_path")

    return {
        "Label": LAUNCHD_LABEL,
        "ProgramArguments": [cli_str, "trigger", "--scheduled"],
        "StartInterval": int(cfg.interval_hours) * 3600,
        "EnvironmentVariables": {
            "PATH": get_cron_path_env(),
            "TZ": cfg.timezone,
        },
        "StandardOutPath": log_str,
        "StandardErrorPath": log_str,
        "RunAtLoad": False,
    }


def _install_launchd(cfg: AppConfig, cli_path: Path, log_path: Path) -> list[str]:
    reject_symlink(log_path)
    ensure_secure_dir(log_path.parent)
    plist_path = get_launchd_plist_path()
    plist_dict = build_launchd_plist_dict(cfg, cli_path, log_path)
    plist_text = plistlib.dumps(plist_dict, fmt=plistlib.FMT_XML).decode("utf-8")
    atomic_write_text(plist_path, plist_text, mode=0o600)

    subprocess.run(
        ["launchctl", "unload", str(plist_path)],
        shell=False,
        capture_output=True,
        text=True,
        check=False,
    )
    proc = subprocess.run(
        ["launchctl", "load", str(plist_path)],
        shell=False,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"launchctl load failed (exit {proc.returncode}): {(proc.stderr or '').strip()}"
        )
    return [
        f"LaunchAgent: {plist_path}",
        f"Label: {LAUNCHD_LABEL}",
        f"StartInterval: {cfg.interval_hours * 3600}s (TZ={cfg.timezone})",
    ]


def _uninstall_launchd() -> bool:
    plist_path = get_launchd_plist_path()
    if not plist_path.exists() and not plist_path.is_symlink():
        return False
    subprocess.run(
        ["launchctl", "unload", str(plist_path)],
        shell=False,
        capture_output=True,
        text=True,
        check=False,
    )
    reject_symlink(plist_path)
    plist_path.unlink()
    return True


def _is_launchd_installed() -> tuple[bool, str | None]:
    plist_path = get_launchd_plist_path()
    if plist_path.is_file() and not plist_path.is_symlink():
        return True, str(plist_path)
    return False, None


def build_schtasks_create_cmd(cfg: AppConfig, cli_path: Path) -> list[str]:
    """Build the Windows schtasks /Create command array with shell=False safety."""
    cli_str = _validate_abs_path_for_scheduler(cli_path, "cli_path")
    escaped_cli = cli_str.replace("%", "%%")
    return [
        "schtasks",
        "/Create",
        "/F",
        "/TN",
        WINDOWS_TASK_NAME,
        "/SC",
        "HOURLY",
        "/MO",
        str(int(cfg.interval_hours)),
        "/TR",
        f'"{escaped_cli}" trigger --scheduled',
    ]


def _install_schtasks(cfg: AppConfig, cli_path: Path, log_path: Path) -> list[str]:
    reject_symlink(log_path)
    ensure_secure_dir(log_path.parent)
    cmd = build_schtasks_create_cmd(cfg, cli_path)
    proc = subprocess.run(cmd, shell=False, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"schtasks /Create failed (exit {proc.returncode}): {(proc.stderr or proc.stdout).strip()}"
        )
    return [
        f"Scheduled Task: {WINDOWS_TASK_NAME}",
        f"Interval: every {cfg.interval_hours}h",
        f"Command: {cmd[-1]}",
    ]


def _uninstall_schtasks() -> bool:
    proc = subprocess.run(
        ["schtasks", "/Delete", "/F", "/TN", WINDOWS_TASK_NAME],
        shell=False,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode == 0


def _is_schtasks_installed() -> tuple[bool, str | None]:
    proc = subprocess.run(
        ["schtasks", "/Query", "/TN", WINDOWS_TASK_NAME],
        shell=False,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        return True, f"Task Scheduler: {WINDOWS_TASK_NAME}"
    return False, None


def install_cron_job(cfg: AppConfig, cli_path: Path, log_path: Path) -> list[str]:
    """Install or update the scheduled job for the current operating system."""
    if os.name == "nt" or sys.platform == "win32":
        return _install_schtasks(cfg, cli_path, log_path)
    if sys.platform == "darwin":
        return _install_launchd(cfg, cli_path, log_path)

    block = build_cron_block(cfg, cli_path, log_path)
    existing = read_crontab()
    kept = strip_managed_cron_lines(existing)
    new_lines = kept + ([""] if kept else []) + block
    write_crontab("\n".join(new_lines) + "\n")
    return block


def uninstall_cron_job() -> bool:
    """Remove the scheduled job if present. Returns True if removed."""
    if os.name == "nt" or sys.platform == "win32":
        return _uninstall_schtasks()
    if sys.platform == "darwin":
        return _uninstall_launchd()

    existing = read_crontab()
    if BEGIN_MARKER not in existing and JOB_MARKER not in existing:
        return False
    kept = strip_managed_cron_lines(existing)
    content = ("\n".join(kept) + "\n") if kept else ""
    write_crontab(content)
    return True


def is_cron_installed() -> tuple[bool, str | None]:
    """Check whether the scheduled job is installed on the current OS."""
    if os.name == "nt" or sys.platform == "win32":
        return _is_schtasks_installed()
    if sys.platform == "darwin":
        return _is_launchd_installed()

    existing = read_crontab()
    for line in existing.splitlines():
        if JOB_MARKER in line and not line.strip().startswith("#"):
            return True, line.strip()
    return False, None
