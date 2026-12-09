"""Tests for security helpers and fcntl.flock locking."""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antigravity_quota_reset.lock import FileLock, LockBusyError
from antigravity_quota_reset.security import (
    SecurityError,
    append_secure_line,
    atomic_write_text,
    read_secure_text,
    sanitize_log_text,
)


class TestSecurity(unittest.TestCase):
    def test_sanitize_log_text_strips_controls_and_ansi(self) -> None:
        raw = "ok\x1b[31mRED\x1b[0m\nnext\r\x00line"
        cleaned = sanitize_log_text(raw)
        self.assertEqual(cleaned, "okRED next line")

    def test_atomic_write_and_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "secdir"
            target = base / "config.json"
            atomic_write_text(target, '{"ok": true}\n', mode=0o600)

            dir_mode = stat.S_IMODE(base.lstat().st_mode)
            file_mode = stat.S_IMODE(target.lstat().st_mode)
            self.assertEqual(dir_mode, 0o700)
            self.assertEqual(file_mode, 0o600)
            self.assertEqual(read_secure_text(target), '{"ok": true}\n')

    def test_symlink_rejected_on_read_write_append(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            real_file = Path(tmp) / "real.txt"
            real_file.write_text("secret", encoding="utf-8")
            link_file = Path(tmp) / "link.txt"
            link_file.symlink_to(real_file)

            with self.assertRaises(SecurityError):
                read_secure_text(link_file)
            with self.assertRaises(SecurityError):
                atomic_write_text(link_file, "overwrite")
            with self.assertRaises(SecurityError):
                append_secure_line(link_file, "append")

    def test_flock_prevents_overlap_and_rejects_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "trigger.lock"
            with FileLock(lock_path):
                self.assertEqual(stat.S_IMODE(lock_path.lstat().st_mode), 0o600)
                with self.assertRaises(LockBusyError):
                    FileLock(lock_path).acquire()

            # Re-acquiring after release should succeed.
            with FileLock(lock_path):
                pass

            real_file = Path(tmp) / "real.lock"
            real_file.write_text("", encoding="utf-8")
            sym_lock = Path(tmp) / "sym.lock"
            sym_lock.symlink_to(real_file)
            with self.assertRaises(SecurityError):
                FileLock(sym_lock).acquire()

    def test_windows_msvcrt_lock_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "win.lock"
            calls = []

            def fake_locking(fd, mode, nbytes):
                calls.append((mode, nbytes))
                if len(calls) == 2 and mode == 2:
                    raise OSError("locked")

            fake_msvcrt = types.SimpleNamespace(LK_NBLCK=2, LK_UNLCK=0, locking=fake_locking)
            with patch("antigravity_quota_reset.lock.os.name", "nt"), patch(
                "antigravity_quota_reset.lock.msvcrt", fake_msvcrt
            ):
                with FileLock(lock_path):
                    with self.assertRaises(LockBusyError):
                        FileLock(lock_path).acquire()

            self.assertEqual(calls, [(2, 1), (2, 1), (0, 1)])


if __name__ == "__main__":
    unittest.main()
