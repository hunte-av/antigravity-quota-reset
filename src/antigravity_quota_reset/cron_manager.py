"""Linux crontab management with CRON_TZ, absolute paths, and injection protection."""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from pathlib import Path

from .config import AppConfig, validate_cron_expression, is_valid_timezone
from .security import SecurityError, ensure_secure_dir, reject_symlink

BEGIN_MARKER = "# BEGIN antigravity-quota-reset"
END_MARKER = "# END antigravity-quota-reset"
JOB_MARKER = "# antigravity-quota-reset"
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

CRON_PATH_ENV = (
    "/home/hunte-av/.local/bin:"
    "/home/hunte-av/.gemini/antigravity/node/bin:"
    "/usr/local/bin:/usr/bin:/bin"
)


def _validate_abs_path_for_cron(path: Path, label: str) -> str:
    """Validate that a path is absolute and free of control characters."""
    raw = str(path)
    if not os.path.isabs(raw):
        raise SecurityError(f"{label} must be an absolute path: {raw}")
    if CONTROL_RE.search(raw):
        raise SecurityError(f"{label} contains invalid control characters")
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

    cli_str = _validate_abs_path_for_cron(cli_path, "cli_path")
    log_str = _validate_abs_path_for_cron(log_path, "log_path")

    reject_symlink(log_path)
    ensure_secure_dir(log_path.parent)

    cmd = f"{shlex.quote(cli_str)} trigger --scheduled >> {shlex.quote(log_str)} 2>&1"
    return [
        BEGIN_MARKER,
        f"CRON_TZ={cfg.timezone}",
        f"PATH={CRON_PATH_ENV}",
        f"{cron_expr} {cmd} {JOB_MARKER}",
        END_MARKER,
    ]


def install_cron_job(cfg: AppConfig, cli_path: Path, log_path: Path) -> list[str]:
    """Install or update the antigravity-quota-reset cron job."""
    block = build_cron_block(cfg, cli_path, log_path)
    existing = read_crontab()
    kept = strip_managed_cron_lines(existing)
    new_lines = kept + ([""] if kept else []) + block
    write_crontab("\n".join(new_lines) + "\n")
    return block


def uninstall_cron_job() -> bool:
    """Remove the antigravity-quota-reset cron job if present. Returns True if removed."""
    existing = read_crontab()
    if BEGIN_MARKER not in existing and JOB_MARKER not in existing:
        return False
    kept = strip_managed_cron_lines(existing)
    content = ("\n".join(kept) + "\n") if kept else ""
    write_crontab(content)
    return True


def is_cron_installed() -> tuple[bool, str | None]:
    """Check whether the antigravity-quota-reset cron job is installed."""
    existing = read_crontab()
    for line in existing.splitlines():
        if JOB_MARKER in line and not line.strip().startswith("#"):
            return True, line.strip()
    return False, None
