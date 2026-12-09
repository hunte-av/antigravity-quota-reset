"""State and history persistence with 0o600 permissions and log sanitization."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import get_app_home
from .security import (
    append_secure_line,
    atomic_write_text,
    ensure_secure_dir,
    read_secure_text,
    sanitize_log_text,
)


@dataclass
class RunState:
    """Persisted state of the last trigger or test run."""

    last_attempt_at: str | None = None
    last_success_at: str | None = None
    last_status: str | None = None
    last_reason: str | None = None
    last_models: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dict representation."""
        return asdict(self)


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_iso_timestamp(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp string into an aware UTC datetime."""
    if not value or not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def get_state_path(app_home: Path | None = None) -> Path:
    """Return path to state.json."""
    base = app_home if app_home is not None else get_app_home()
    return base / "state.json"


def get_history_path(app_home: Path | None = None) -> Path:
    """Return path to history.jsonl."""
    base = app_home if app_home is not None else get_app_home()
    return base / "history.jsonl"


def load_state(app_home: Path | None = None) -> RunState:
    """Load state.json safely, returning empty RunState if absent."""
    base = app_home if app_home is not None else get_app_home()
    path = get_state_path(base)
    if not path.exists() and not path.is_symlink():
        return RunState()
    raw = read_secure_text(path)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return RunState()
    if not isinstance(data, dict):
        return RunState()
    return RunState(
        last_attempt_at=data.get("last_attempt_at"),
        last_success_at=data.get("last_success_at"),
        last_status=data.get("last_status"),
        last_reason=data.get("last_reason"),
        last_models=data.get("last_models"),
    )


def save_state(state: RunState, app_home: Path | None = None) -> Path:
    """Atomically save state.json with 0o600 permissions."""
    base = app_home if app_home is not None else get_app_home()
    ensure_secure_dir(base)
    path = get_state_path(base)
    payload = json.dumps(state.to_dict(), indent=2, sort_keys=True) + "\n"
    atomic_write_text(path, payload, mode=0o600)
    return path


def append_history(entry: dict[str, Any], app_home: Path | None = None) -> Path:
    """Sanitize and append a JSON record to history.jsonl with 0o600 permissions."""
    base = app_home if app_home is not None else get_app_home()
    path = get_history_path(base)
    clean_entry: dict[str, Any] = {}
    for key, val in entry.items():
        clean_key = sanitize_log_text(str(key), max_len=64)
        if isinstance(val, str):
            clean_entry[clean_key] = sanitize_log_text(val, max_len=500)
        elif isinstance(val, list):
            clean_entry[clean_key] = [
                sanitize_log_text(str(item), max_len=200) if isinstance(item, str) else item
                for item in val
            ]
        else:
            clean_entry[clean_key] = val
    line = json.dumps(clean_entry, ensure_ascii=True, sort_keys=True)
    append_secure_line(path, line, mode=0o600)
    return path


def read_history(limit: int = 20, app_home: Path | None = None) -> list[dict[str, Any]]:
    """Read up to the last `limit` records from history.jsonl."""
    base = app_home if app_home is not None else get_app_home()
    path = get_history_path(base)
    if not path.exists() and not path.is_symlink():
        return []
    text = read_secure_text(path)
    records: list[dict[str, Any]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                records.append(obj)
        except json.JSONDecodeError:
            continue
    if limit > 0:
        return records[-limit:]
    return records
