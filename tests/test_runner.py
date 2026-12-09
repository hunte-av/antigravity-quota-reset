"""Tests for runner smart-skip, cooldown, flock, and agy invocation."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antigravity_quota_reset.config import AppConfig
from antigravity_quota_reset.lock import FileLock
from antigravity_quota_reset.runner import find_recent_transcript_activity, run_wakeup
from antigravity_quota_reset.state import RunState, save_state, utc_now_iso


def _make_dummy_agy(directory: Path, exit_code: int = 0) -> Path:
    script = directory / "agy"
    if exit_code == 0:
        body = '#!/bin/sh\necho \'{"status":"ok","response":"OK","duration_seconds":0.2}\'\nexit 0\n'
    else:
        body = f'#!/bin/sh\necho "error occurred" >&2\nexit {exit_code}\n'
    script.write_text(body, encoding="utf-8")
    os.chmod(script, 0o755)
    return script


class TestRunner(unittest.TestCase):
    def test_recent_transcript_activity_and_symlink_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            logs_dir = brain / "conv-1" / ".system_generated" / "logs"
            logs_dir.mkdir(parents=True)
            transcript = logs_dir / "transcript.jsonl"
            transcript.write_text("{}\n", encoding="utf-8")

            active, age = find_recent_transcript_activity(brain, window_minutes=30)
            self.assertTrue(active)
            self.assertIsNotNone(age)

            old_time = time.time() - 7200
            os.utime(transcript, (old_time, old_time))
            active_old, _ = find_recent_transcript_activity(brain, window_minutes=30)
            self.assertFalse(active_old)

            # Symlinked transcript must be ignored.
            sym_logs = brain / "conv-2" / ".system_generated" / "logs"
            sym_logs.mkdir(parents=True)
            fresh_target = Path(tmp) / "fresh.jsonl"
            fresh_target.write_text("{}\n", encoding="utf-8")
            (sym_logs / "transcript.jsonl").symlink_to(fresh_target)
            active_sym, _ = find_recent_transcript_activity(brain, window_minutes=30)
            self.assertFalse(active_sym)

    def test_cooldown_and_force_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app_home = Path(tmp) / "app"
            brain = Path(tmp) / "brain"
            brain.mkdir()
            agy = _make_dummy_agy(Path(tmp), exit_code=0)

            cfg = AppConfig(agy_path=str(agy), cooldown_minutes=30, smart_skip_active=True)
            save_state(RunState(last_success_at=utc_now_iso(), last_status="success"), app_home)

            res_skip = run_wakeup(cfg, force=False, scheduled=True, app_home=app_home, brain_dir=brain)
            self.assertEqual(res_skip["status"], "skipped_cooldown")

            res_force = run_wakeup(cfg, force=True, scheduled=False, app_home=app_home, brain_dir=brain)
            self.assertEqual(res_force["status"], "success")
            self.assertEqual(len(res_force["results"]), 1)
            self.assertEqual(res_force["results"][0]["response"], "OK")

            state_mode = stat.S_IMODE((app_home / "state.json").lstat().st_mode)
            hist_mode = stat.S_IMODE((app_home / "history.jsonl").lstat().st_mode)
            self.assertEqual(state_mode, 0o600)
            self.assertEqual(hist_mode, 0o600)

    def test_smart_skip_active_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app_home = Path(tmp) / "app"
            brain = Path(tmp) / "brain"
            logs_dir = brain / "conv-abc" / ".system_generated" / "logs"
            logs_dir.mkdir(parents=True)
            (logs_dir / "transcript.jsonl").write_text("{}\n", encoding="utf-8")
            agy = _make_dummy_agy(Path(tmp), exit_code=0)

            cfg = AppConfig(agy_path=str(agy), cooldown_minutes=30, smart_skip_active=True)
            res = run_wakeup(cfg, force=False, scheduled=True, app_home=app_home, brain_dir=brain)
            self.assertEqual(res["status"], "skipped_active_session")

    def test_lock_busy_skips_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app_home = Path(tmp) / "app"
            brain = Path(tmp) / "brain"
            brain.mkdir()
            agy = _make_dummy_agy(Path(tmp), exit_code=0)
            cfg = AppConfig(agy_path=str(agy))

            with FileLock(app_home / "trigger.lock"):
                res = run_wakeup(cfg, force=True, scheduled=True, app_home=app_home, brain_dir=brain)
                self.assertEqual(res["status"], "skipped_locked")

    def test_agy_uses_shell_false_and_clean_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app_home = Path(tmp) / "app"
            brain = Path(tmp) / "brain"
            brain.mkdir()
            agy = _make_dummy_agy(Path(tmp), exit_code=0)
            cfg = AppConfig(agy_path=str(agy), models=["gemini-4-neon-low"])

            seen_calls = []

            def fake_subproc(cmd, **kwargs):
                seen_calls.append((cmd, kwargs))
                return subprocess.CompletedProcess(
                    cmd, 0, stdout=json.dumps({"status": "ok", "response": "OK", "duration_seconds": 0.5}), stderr=""
                )

            with patch("antigravity_quota_reset.runner.subprocess.run", side_effect=fake_subproc):
                res = run_wakeup(cfg, force=True, scheduled=False, app_home=app_home, brain_dir=brain)
                self.assertEqual(res["status"], "success")

            self.assertEqual(len(seen_calls), 1)
            cmd, kwargs = seen_calls[0]
            self.assertFalse(kwargs["shell"])
            self.assertEqual(cmd[0], str(agy))
            self.assertIn("--disable-slash-commands", cmd)
            self.assertIn("HOME", kwargs["env"])
            self.assertIn("PATH", kwargs["env"])

    def test_windows_env_allowlist_and_cmd_file(self) -> None:
        from antigravity_quota_reset.runner import build_agy_env, ping_model

        with tempfile.TemporaryDirectory() as tmp:
            agy_cmd = Path(tmp) / "agy.cmd"
            agy_cmd.write_text("@echo off\n", encoding="utf-8")
            os.chmod(agy_cmd, 0o644)

            with patch.dict(
                os.environ,
                {
                    "SYSTEMROOT": r"C:\Windows",
                    "APPDATA": r"C:\Users\alice\AppData\Roaming",
                    "USERPROFILE": r"C:\Users\alice",
                    "USERNAME": "alice",
                    "AWS_SECRET_ACCESS_KEY": "do-not-leak",
                },
                clear=True,
            ), patch("antigravity_quota_reset.runner.sys.platform", "win32"):
                env = build_agy_env(agy_cmd)
                self.assertIn("SYSTEMROOT", env)
                self.assertIn("APPDATA", env)
                self.assertNotIn("AWS_SECRET_ACCESS_KEY", env)

                cfg = AppConfig(agy_path=str(agy_cmd), models=["gemini-4-neon-low"])
                with patch("antigravity_quota_reset.runner.subprocess.run") as mock_run:
                    mock_run.return_value = subprocess.CompletedProcess(
                        [str(agy_cmd)], 0, stdout='{"response":"OK","duration_seconds":0.1}', stderr=""
                    )
                    res = ping_model(cfg, "gemini-4-neon-low")
                    self.assertTrue(res["ok"])
                    self.assertFalse(mock_run.call_args.kwargs["shell"])


if __name__ == "__main__":
    unittest.main()
