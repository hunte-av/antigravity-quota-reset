"""Non-blocking fcntl.flock lockfile to prevent overlapping cron executions."""

from __future__ import annotations

import fcntl
import os
import stat
from pathlib import Path

from .security import SecurityError, ensure_secure_dir, reject_symlink


class LockBusyError(RuntimeError):
    """Raised when another process already holds the lock."""


class FileLock:
    """Exclusive non-blocking file lock using fcntl.flock."""

    def __init__(self, lock_path: Path) -> None:
        self.lock_path = lock_path
        self._fd: int | None = None

    def acquire(self) -> None:
        """Acquire the lock or raise LockBusyError if already locked."""
        ensure_secure_dir(self.lock_path.parent)
        reject_symlink(self.lock_path)
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(str(self.lock_path), flags, 0o600)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise SecurityError(f"Lock path is not a regular file: {self.lock_path}")
            os.fchmod(fd, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise LockBusyError(f"Another run holds lock: {self.lock_path}") from exc
            os.ftruncate(fd, 0)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            self._fd = fd
        except Exception:
            os.close(fd)
            raise

    def release(self) -> None:
        """Release the lock and close the file descriptor."""
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            finally:
                os.close(self._fd)
                self._fd = None

    def __enter__(self) -> FileLock:
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()
