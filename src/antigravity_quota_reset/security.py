"""Security helpers for file permissions, atomic writes, symlinks, and log sanitization."""

from __future__ import annotations

import os
import re
import stat
import tempfile
from pathlib import Path

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


class SecurityError(RuntimeError):
    """Raised when a security or filesystem safety check fails."""


def _safe_chmod(path: Path, mode: int) -> None:
    """Apply POSIX permissions on non-Windows platforms."""
    if os.name != "nt":
        os.chmod(path, mode)


def _safe_fchmod(fd: int, mode: int) -> None:
    """Apply POSIX file descriptor permissions when supported."""
    if os.name != "nt" and hasattr(os, "fchmod"):
        os.fchmod(fd, mode)


def sanitize_log_text(text: str, max_len: int = 500) -> str:
    """Remove ANSI escapes and control characters from text before logging or printing."""
    if not isinstance(text, str):
        text = str(text)
    cleaned = ANSI_ESCAPE_RE.sub("", text)
    cleaned = CONTROL_CHAR_RE.sub(" ", cleaned)
    cleaned = cleaned.encode("ascii", errors="replace").decode("ascii")
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned


def reject_symlink(path: Path) -> None:
    """Raise SecurityError if the target path itself is a symbolic link."""
    if path.is_symlink():
        raise SecurityError(f"Refusing to operate on symbolic link: {path}")


def ensure_secure_dir(path: Path) -> None:
    """Create a directory if needed and enforce 0o700 permissions on POSIX."""
    reject_symlink(path)
    if not path.exists():
        path.mkdir(parents=True, mode=0o700, exist_ok=True)
    reject_symlink(path)
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode):
        raise SecurityError(f"Expected directory at {path}")
    _safe_chmod(path, 0o700)


def read_secure_text(path: Path) -> str:
    """Read a regular file safely without following a symlink at the target."""
    reject_symlink(path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(path), flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise SecurityError(f"Expected regular file at {path}")
        with os.fdopen(fd, "r", encoding="utf-8") as handle:
            fd = -1
            return handle.read()
    finally:
        if fd != -1:
            os.close(fd)


def atomic_write_text(path: Path, content: str, mode: int = 0o600) -> None:
    """Atomically write text to a file using a secure temp file and os.replace."""
    ensure_secure_dir(path.parent)
    reject_symlink(path)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            _safe_chmod(tmp_path, mode)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        _safe_chmod(path, mode)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def append_secure_line(path: Path, line: str, mode: int = 0o600) -> None:
    """Append a single line to a regular file with 0o600 permissions on POSIX."""
    ensure_secure_dir(path.parent)
    reject_symlink(path)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(path), flags, mode)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise SecurityError(f"Expected regular file at {path}")
        _safe_fchmod(fd, mode)
        with os.fdopen(fd, "a", encoding="utf-8") as handle:
            fd = -1
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        if fd != -1:
            os.close(fd)
