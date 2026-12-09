"""Configuration loading, saving, and strict validation."""

from __future__ import annotations

import json
import ntpath
import os
import re
import shutil
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .security import atomic_write_text, ensure_secure_dir, read_secure_text

MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
CRON_FIELD_RE = re.compile(r"^[0-9*,/-]+$")
TZ_NAME_RE = re.compile(r"^[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*$")
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

DEFAULT_MODELS = ["gemini-4-neon-low"]
DEFAULT_INTERVAL_HOURS = 5
DEFAULT_CRON_EXPRESSION = "0 */5 * * *"
DEFAULT_TIMEZONE = "Europe/Sarajevo"
DEFAULT_COOLDOWN_MINUTES = 30
DEFAULT_SMART_SKIP_ACTIVE = True
DEFAULT_TIMEOUT_SECONDS = 60
DEFAULT_PROMPT = "Reply with only the word OK"


class ConfigValidationError(ValueError):
    """Raised when configuration values fail strict validation."""


def detect_default_agy_path() -> str:
    """Detect the default official agy binary path across Linux, macOS, and Windows."""
    which_agy = shutil.which("agy")
    if which_agy:
        return str(Path(which_agy).expanduser())

    if os.name == "nt" or sys.platform == "win32":
        candidates = [
            Path.home() / ".local" / "bin" / "agy.exe",
            Path.home() / ".local" / "bin" / "agy.cmd",
        ]
        appdata = os.environ.get("APPDATA", "").strip()
        if appdata:
            candidates.append(Path(appdata) / "npm" / "agy.cmd")
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            candidates.append(Path(local_app_data) / "Programs" / "Antigravity" / "agy.exe")
            candidates.append(Path(local_app_data) / "Programs" / "Antigravity" / "bin" / "agy.cmd")
        for candidate in candidates:
            if candidate.exists():
                return str(candidate)
        return str(candidates[0])

    unix_candidate = Path.home() / ".local" / "bin" / "agy"
    return str(unix_candidate)


@dataclass
class AppConfig:
    """Validated configuration for antigravity-quota-reset."""

    agy_path: str = field(default_factory=detect_default_agy_path)
    models: list[str] = field(default_factory=lambda: list(DEFAULT_MODELS))
    interval_hours: int = DEFAULT_INTERVAL_HOURS
    cron_expression: str = DEFAULT_CRON_EXPRESSION
    timezone: str = DEFAULT_TIMEZONE
    cooldown_minutes: int = DEFAULT_COOLDOWN_MINUTES
    smart_skip_active: bool = DEFAULT_SMART_SKIP_ACTIVE
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
    prompt: str = DEFAULT_PROMPT

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dict representation."""
        return asdict(self)


def get_app_home() -> Path:
    """Return the secure base directory for config, state, lock, and logs."""
    override = os.environ.get("ANTIGRAVITY_QUOTA_RESET_HOME", "").strip()
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    if xdg:
        return Path(xdg).expanduser() / "antigravity-quota-reset"
    if os.name == "nt" or sys.platform == "win32":
        appdata = os.environ.get("APPDATA", "").strip()
        if appdata:
            return Path(appdata).expanduser() / "antigravity-quota-reset"
        return Path.home() / "AppData" / "Roaming" / "antigravity-quota-reset"
    return Path.home() / ".config" / "antigravity-quota-reset"


def get_brain_dir() -> Path:
    """Return the local Antigravity brain directory for transcript activity checks."""
    override = os.environ.get("ANTIGRAVITY_BRAIN_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".gemini" / "antigravity" / "brain"


def detect_timezone() -> str:
    """Detect the local IANA timezone, falling back to Europe/Sarajevo or UTC."""
    env_tz = os.environ.get("TZ", "").strip()
    if env_tz and is_valid_timezone(env_tz):
        return env_tz

    etc_tz = Path("/etc/timezone")
    if etc_tz.is_file() and not etc_tz.is_symlink():
        try:
            text = etc_tz.read_text(encoding="utf-8").strip()
            if text and is_valid_timezone(text):
                return text
        except OSError:
            pass

    localtime = Path("/etc/localtime")
    if localtime.is_symlink():
        try:
            target = str(localtime.resolve())
            marker = "/zoneinfo/"
            if marker in target:
                candidate = target.split(marker, 1)[1]
                if is_valid_timezone(candidate):
                    return candidate
        except OSError:
            pass

    if is_valid_timezone(DEFAULT_TIMEZONE):
        return DEFAULT_TIMEZONE
    return "UTC"


def is_valid_timezone(tz_name: str) -> bool:
    """Return True if tz_name is a safe, valid IANA timezone."""
    if not isinstance(tz_name, str) or not TZ_NAME_RE.match(tz_name):
        return False
    try:
        ZoneInfo(tz_name)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def interval_to_cron(interval_hours: int) -> str:
    """Convert an integer hour interval (1-24) into a 5-field cron expression."""
    if isinstance(interval_hours, bool) or not isinstance(interval_hours, int):
        raise ConfigValidationError("interval_hours must be an integer")
    if interval_hours < 1 or interval_hours > 24:
        raise ConfigValidationError("interval_hours must be between 1 and 24")
    if interval_hours == 24:
        return "0 0 * * *"
    return f"0 */{interval_hours} * * *"


def validate_cron_expression(expr: str) -> str:
    """Validate a 5-field standard cron expression against shell injection."""
    if not isinstance(expr, str):
        raise ConfigValidationError("cron_expression must be a string")
    if CONTROL_RE.search(expr):
        raise ConfigValidationError("cron_expression contains invalid control characters")
    parts = expr.strip().split()
    if len(parts) != 5:
        raise ConfigValidationError("cron_expression must have exactly 5 fields")
    for part in parts:
        if not CRON_FIELD_RE.match(part) or len(part) > 32:
            raise ConfigValidationError(f"Invalid cron field: {part!r}")
    return " ".join(parts)


def validate_models(models: list[str]) -> list[str]:
    """Validate a non-empty list of model IDs."""
    if not isinstance(models, list) or not models:
        raise ConfigValidationError("models must be a non-empty list of model IDs")
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in models:
        if not isinstance(item, str):
            raise ConfigValidationError("Each model ID must be a string")
        model_id = item.strip()
        if not MODEL_ID_RE.match(model_id):
            raise ConfigValidationError(f"Invalid model ID: {item!r}")
        if model_id not in seen:
            seen.add(model_id)
            cleaned.append(model_id)
    return cleaned


def _is_absolute_path(path_str: str) -> bool:
    """Check whether path_str is absolute on POSIX or Windows drive-letter format, rejecting UNC."""
    if path_str.startswith("\\\\") or path_str.startswith("//"):
        return False
    if os.path.isabs(path_str):
        return True
    if os.name == "nt" or (len(path_str) >= 3 and path_str[0].isalpha() and path_str[1] == ":"):
        return ntpath.isabs(path_str)
    return False


def validate_config(raw: dict[str, Any]) -> AppConfig:
    """Validate a raw config dict and return a normalized AppConfig."""
    if not isinstance(raw, dict):
        raise ConfigValidationError("Config must be a JSON object")

    agy_path = raw.get("agy_path", detect_default_agy_path())
    if not isinstance(agy_path, str) or not agy_path.strip():
        raise ConfigValidationError("agy_path must be a non-empty string")
    if CONTROL_RE.search(agy_path):
        raise ConfigValidationError("agy_path contains control characters")
    agy_path = agy_path.strip()
    if not _is_absolute_path(agy_path):
        raise ConfigValidationError("agy_path must be an absolute path")

    models = validate_models(raw.get("models", list(DEFAULT_MODELS)))

    interval_hours = raw.get("interval_hours", DEFAULT_INTERVAL_HOURS)
    if isinstance(interval_hours, bool) or not isinstance(interval_hours, int):
        raise ConfigValidationError("interval_hours must be an integer")
    if interval_hours < 1 or interval_hours > 24:
        raise ConfigValidationError("interval_hours must be between 1 and 24")

    cron_expression = validate_cron_expression(
        raw.get("cron_expression", interval_to_cron(interval_hours))
    )

    timezone = raw.get("timezone", DEFAULT_TIMEZONE)
    if not isinstance(timezone, str) or not is_valid_timezone(timezone.strip()):
        raise ConfigValidationError(f"Invalid IANA timezone: {timezone!r}")
    timezone = timezone.strip()

    cooldown_minutes = raw.get("cooldown_minutes", DEFAULT_COOLDOWN_MINUTES)
    if isinstance(cooldown_minutes, bool) or not isinstance(cooldown_minutes, int):
        raise ConfigValidationError("cooldown_minutes must be an integer")
    if cooldown_minutes < 0 or cooldown_minutes > 1440:
        raise ConfigValidationError("cooldown_minutes must be between 0 and 1440")

    smart_skip_active = raw.get("smart_skip_active", DEFAULT_SMART_SKIP_ACTIVE)
    if not isinstance(smart_skip_active, bool):
        raise ConfigValidationError("smart_skip_active must be a boolean")

    timeout_seconds = raw.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int):
        raise ConfigValidationError("timeout_seconds must be an integer")
    if timeout_seconds < 5 or timeout_seconds > 300:
        raise ConfigValidationError("timeout_seconds must be between 5 and 300")

    prompt = raw.get("prompt", DEFAULT_PROMPT)
    if not isinstance(prompt, str) or not prompt.strip():
        raise ConfigValidationError("prompt must be a non-empty string")
    if CONTROL_RE.search(prompt):
        raise ConfigValidationError("prompt contains control characters")
    try:
        prompt.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ConfigValidationError("prompt must contain only ASCII characters") from exc
    prompt = prompt.strip()
    if len(prompt) > 500:
        raise ConfigValidationError("prompt must be at most 500 characters")

    return AppConfig(
        agy_path=agy_path,
        models=models,
        interval_hours=interval_hours,
        cron_expression=cron_expression,
        timezone=timezone,
        cooldown_minutes=cooldown_minutes,
        smart_skip_active=smart_skip_active,
        timeout_seconds=timeout_seconds,
        prompt=prompt,
    )


def get_config_path(app_home: Path | None = None) -> Path:
    """Return path to config.json inside app_home."""
    base = app_home if app_home is not None else get_app_home()
    return base / "config.json"


def load_config(app_home: Path | None = None) -> AppConfig:
    """Load and validate config.json, or return defaults if it does not exist yet."""
    base = app_home if app_home is not None else get_app_home()
    cfg_path = get_config_path(base)
    if not cfg_path.exists() and not cfg_path.is_symlink():
        return AppConfig(timezone=detect_timezone())
    raw_text = read_secure_text(cfg_path)
    try:
        raw_data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ConfigValidationError(f"Invalid JSON in {cfg_path}: {exc}") from exc
    return validate_config(raw_data)


def save_config(cfg: AppConfig, app_home: Path | None = None) -> Path:
    """Validate and atomically save config.json with 0o600 permissions."""
    base = app_home if app_home is not None else get_app_home()
    ensure_secure_dir(base)
    validated = validate_config(cfg.to_dict())
    cfg_path = get_config_path(base)
    payload = json.dumps(validated.to_dict(), indent=2, sort_keys=True) + "\n"
    atomic_write_text(cfg_path, payload, mode=0o600)
    return cfg_path
