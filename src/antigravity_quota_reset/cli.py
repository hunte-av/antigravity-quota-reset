"""Command-line interface for antigravity-quota-reset."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .config import (
    AppConfig,
    ConfigValidationError,
    get_app_home,
    get_brain_dir,
    interval_to_cron,
    load_config,
    save_config,
)
from .cron_manager import install_cron_job, is_cron_installed, uninstall_cron_job
from .runner import check_cooldown, find_recent_transcript_activity, run_wakeup
from .security import SecurityError, sanitize_log_text
from .state import load_state, read_history

def _get_default_launcher_path() -> Path:
    name = "antigravity-quota-reset.cmd" if os.name == "nt" else "antigravity-quota-reset"
    return Path.home() / ".local" / "bin" / name


def _parse_bool(value: str) -> bool:
    lowered = value.strip().lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise argparse.ArgumentTypeError(f"Expected boolean (true/false), got: {value!r}")


def _parse_models_arg(value: str) -> list[str]:
    parts = [item.strip() for item in value.split(",") if item.strip()]
    if not parts:
        raise argparse.ArgumentTypeError("Models list cannot be empty")
    return parts


def _resolve_cli_path(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    default_launcher = _get_default_launcher_path()
    if default_launcher.exists():
        return default_launcher
    argv0 = Path(sys.argv[0]).expanduser()
    if argv0.exists() and os.access(argv0, os.X_OK):
        return argv0.resolve()
    return default_launcher


def _cmd_status(args: argparse.Namespace) -> int:
    app_home = get_app_home()
    brain_dir = get_brain_dir()
    cfg = load_config(app_home)
    state = load_state(app_home)
    cron_ok, cron_line = is_cron_installed()
    in_cooldown, cooldown_age = check_cooldown(state, cfg.cooldown_minutes)
    active_session, session_age = find_recent_transcript_activity(
        brain_dir, cfg.cooldown_minutes
    )
    agy_bin = Path(cfg.agy_path)
    agy_ok = agy_bin.is_file() and os.access(agy_bin, os.X_OK)

    payload = {
        "version": __version__,
        "app_home": str(app_home),
        "agy_path": cfg.agy_path,
        "agy_executable": agy_ok,
        "models": cfg.models,
        "interval_hours": cfg.interval_hours,
        "cron_expression": cfg.cron_expression,
        "timezone": cfg.timezone,
        "cooldown_minutes": cfg.cooldown_minutes,
        "smart_skip_active": cfg.smart_skip_active,
        "timeout_seconds": cfg.timeout_seconds,
        "cron_installed": cron_ok,
        "cron_line": cron_line,
        "in_cooldown": in_cooldown,
        "cooldown_age_seconds": round(cooldown_age, 1) if cooldown_age is not None else None,
        "recent_session_active": active_session,
        "recent_session_age_seconds": round(session_age, 1) if session_age is not None else None,
        "state": state.to_dict(),
    }

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"antigravity-quota-reset v{__version__}")
    print(f"App Home:         {app_home}")
    print(f"agy Binary:       {cfg.agy_path} ({'OK' if agy_ok else 'MISSING'})")
    print(f"Models:           {', '.join(cfg.models)}")
    print(f"Schedule:         {cfg.cron_expression} (every {cfg.interval_hours}h, TZ={cfg.timezone})")
    print(f"Cooldown:         {cfg.cooldown_minutes}m (active: {'yes' if in_cooldown else 'no'})")
    print(
        f"Smart Skip:       {'enabled' if cfg.smart_skip_active else 'disabled'} "
        f"(recent session: {'yes' if active_session else 'no'})"
    )
    print(f"Cron Installed:   {'yes' if cron_ok else 'no'}")
    if cron_line:
        print(f"Cron Entry:       {cron_line}")
    print(f"Last Attempt:     {state.last_attempt_at or 'never'}")
    print(f"Last Success:     {state.last_success_at or 'never'}")
    print(f"Last Status:      {state.last_status or 'none'} ({state.last_reason or '-'})")
    return 0


def _print_run_result(record: dict) -> None:
    print(f"Status: {record['status']} ({record['reason']})")
    for res in record.get("results", []):
        state_str = "OK" if res["ok"] else f"FAIL (rc={res['returncode']})"
        detail = res["response"] if res["ok"] else res["error"]
        print(
            f"  - {res['model']}: {state_str} in {res['duration_seconds']}s"
            + (f" -> {sanitize_log_text(detail, 120)}" if detail else "")
        )


def _cmd_run(args: argparse.Namespace, scheduled: bool) -> int:
    app_home = get_app_home()
    brain_dir = get_brain_dir()
    cfg = load_config(app_home)

    if getattr(args, "model", None):
        cfg = AppConfig(
            agy_path=cfg.agy_path,
            models=[args.model],
            interval_hours=cfg.interval_hours,
            cron_expression=cfg.cron_expression,
            timezone=cfg.timezone,
            cooldown_minutes=cfg.cooldown_minutes,
            smart_skip_active=cfg.smart_skip_active,
            timeout_seconds=cfg.timeout_seconds,
            prompt=cfg.prompt,
        )

    record = run_wakeup(
        cfg=cfg,
        force=bool(args.force),
        scheduled=scheduled,
        app_home=app_home,
        brain_dir=brain_dir,
    )
    if args.json:
        print(json.dumps(record, indent=2))
    else:
        _print_run_result(record)

    if record["status"] in {"error", "partial_error"}:
        return 1
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    app_home = get_app_home()
    cfg = load_config(app_home)
    changed = False

    if args.interval_hours is not None:
        cfg.interval_hours = args.interval_hours
        if args.cron is None:
            cfg.cron_expression = interval_to_cron(args.interval_hours)
        changed = True
    if args.cron is not None:
        cfg.cron_expression = args.cron
        changed = True
    if args.models is not None:
        cfg.models = args.models
        changed = True
    if args.cooldown_minutes is not None:
        cfg.cooldown_minutes = args.cooldown_minutes
        changed = True
    if args.smart_skip_active is not None:
        cfg.smart_skip_active = args.smart_skip_active
        changed = True
    if args.timezone is not None:
        cfg.timezone = args.timezone
        changed = True
    if args.agy_path is not None:
        cfg.agy_path = args.agy_path
        changed = True
    if args.timeout_seconds is not None:
        cfg.timeout_seconds = args.timeout_seconds
        changed = True
    if args.prompt is not None:
        cfg.prompt = args.prompt
        changed = True

    if changed:
        cfg_path = save_config(cfg, app_home)
        cfg = load_config(app_home)
        cron_ok, _ = is_cron_installed()
        if cron_ok:
            cli_path = _resolve_cli_path(None)
            install_cron_job(cfg, cli_path, app_home / "cron.log")
        if args.json:
            print(json.dumps(cfg.to_dict(), indent=2))
        else:
            print(f"Saved config to {cfg_path}")
            if cron_ok:
                print("Updated installed cron job to match new config.")
        return 0

    print(json.dumps(cfg.to_dict(), indent=2))
    return 0


def _cmd_install(args: argparse.Namespace) -> int:
    app_home = get_app_home()
    cfg = load_config(app_home)
    save_config(cfg, app_home)
    cli_path = _resolve_cli_path(args.cli_path)
    log_path = app_home / "cron.log"
    block = install_cron_job(cfg, cli_path, log_path)
    print("Installed cron job:")
    for line in block:
        print(f"  {line}")
    return 0


def _cmd_uninstall(args: argparse.Namespace) -> int:
    app_home = get_app_home()
    removed = uninstall_cron_job()
    if removed:
        print("Removed antigravity-quota-reset cron job.")
    else:
        print("No antigravity-quota-reset cron job was installed.")

    if args.purge and app_home.exists() and not app_home.is_symlink():
        for name in ("config.json", "state.json", "history.jsonl", "trigger.lock", "cron.log"):
            target = app_home / name
            if target.exists() and not target.is_symlink():
                target.unlink()
        try:
            app_home.rmdir()
        except OSError:
            pass
        print(f"Purged runtime files in {app_home}.")
    return 0


def _cmd_history(args: argparse.Namespace) -> int:
    app_home = get_app_home()
    records = read_history(limit=args.limit, app_home=app_home)
    if args.json:
        print(json.dumps(records, indent=2))
        return 0
    if not records:
        print("No history records found.")
        return 0
    for rec in records:
        ts = rec.get("timestamp", "-")
        mode = rec.get("mode", "-")
        status = rec.get("status", "-")
        reason = rec.get("reason", "-")
        models = ",".join(rec.get("models", []))
        print(f"{ts}  [{mode}]  {status}  ({reason})  models={models}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser for antigravity-quota-reset."""
    parser = argparse.ArgumentParser(
        prog="antigravity-quota-reset",
        description="Safe Antigravity quota reset scheduler powered by official agy -p.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="Show current configuration, cron, and state.")
    p_status.add_argument("--json", action="store_true", help="Output JSON.")

    p_test = sub.add_parser("test", help="Run a wakeup ping test.")
    p_test.add_argument("--force", action="store_true", help="Bypass cooldown and smart-skip.")
    p_test.add_argument("--model", type=str, default=None, help="Override model ID for this test.")
    p_test.add_argument("--json", action="store_true", help="Output JSON.")

    p_trigger = sub.add_parser("trigger", help="Run a wakeup trigger (used by cron).")
    p_trigger.add_argument("--scheduled", action="store_true", help="Mark run as scheduled.")
    p_trigger.add_argument("--force", action="store_true", help="Bypass cooldown and smart-skip.")
    p_trigger.add_argument("--json", action="store_true", help="Output JSON.")

    p_config = sub.add_parser("config", help="View or update configuration.")
    p_config.add_argument("--interval-hours", type=int, default=None, help="Hours between runs (1-24).")
    p_config.add_argument("--cron", type=str, default=None, help="Explicit 5-field cron expression.")
    p_config.add_argument("--models", type=_parse_models_arg, default=None, help="Comma-separated model IDs.")
    p_config.add_argument("--cooldown-minutes", type=int, default=None, help="Cooldown window in minutes.")
    p_config.add_argument("--smart-skip-active", type=_parse_bool, default=None, help="Skip when active session detected (true/false).")
    p_config.add_argument("--timezone", type=str, default=None, help="IANA timezone (e.g. Europe/Sarajevo).")
    p_config.add_argument("--agy-path", type=str, default=None, help="Absolute path to agy binary.")
    p_config.add_argument("--timeout-seconds", type=int, default=None, help="Timeout per agy ping (5-300).")
    p_config.add_argument("--prompt", type=str, default=None, help="Minimal ASCII prompt for agy -p.")
    p_config.add_argument("--show", action="store_true", help="Show current configuration.")
    p_config.add_argument("--json", action="store_true", help="Output JSON.")

    p_install = sub.add_parser("install", help="Install the Linux cron job.")
    p_install.add_argument("--cli-path", type=str, default=None, help="Absolute path to CLI executable.")

    p_uninstall = sub.add_parser("uninstall", help="Remove the Linux cron job.")
    p_uninstall.add_argument("--purge", action="store_true", help="Also delete saved config/state/logs.")

    p_history = sub.add_parser("history", help="Show recent trigger/test history.")
    p_history.add_argument("--limit", type=int, default=20, help="Maximum records to display.")
    p_history.add_argument("--json", action="store_true", help="Output JSON.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "status":
            return _cmd_status(args)
        if args.command == "test":
            return _cmd_run(args, scheduled=False)
        if args.command == "trigger":
            return _cmd_run(args, scheduled=bool(args.scheduled))
        if args.command == "config":
            return _cmd_config(args)
        if args.command == "install":
            return _cmd_install(args)
        if args.command == "uninstall":
            return _cmd_uninstall(args)
        if args.command == "history":
            return _cmd_history(args)
        parser.print_help()
        return 2
    except (ConfigValidationError, SecurityError, RuntimeError) as exc:
        print(f"Error: {sanitize_log_text(str(exc), max_len=300)}", file=sys.stderr)
        return 1
