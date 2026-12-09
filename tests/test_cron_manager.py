"""Tests for Linux crontab management."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antigravity_quota_reset.config import AppConfig
from antigravity_quota_reset.cron_manager import (
    BEGIN_MARKER,
    END_MARKER,
    JOB_MARKER,
    build_cron_block,
    install_cron_job,
    uninstall_cron_job,
)


class TestCronManager(unittest.TestCase):
    def test_build_cron_block_contains_tz_path_and_abs_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(cron_expression="0 */5 * * *", timezone="Europe/Sarajevo")
            cli = Path(tmp) / "bin" / "antigravity-quota-reset"
            log = Path(tmp) / "app" / "cron.log"
            block = build_cron_block(cfg, cli, log)
            joined = "\n".join(block)
            self.assertIn(BEGIN_MARKER, joined)
            self.assertIn("CRON_TZ=Europe/Sarajevo", joined)
            self.assertIn("PATH=/home/hunte-av/.local/bin:", joined)
            self.assertIn(f"0 */5 * * * {cli} trigger --scheduled >> {log} 2>&1 {JOB_MARKER}", joined)
            self.assertIn(END_MARKER, joined)

    def test_install_and_uninstall_preserve_other_jobs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(cron_expression="0 */5 * * *", timezone="Europe/Sarajevo")
            cli = Path(tmp) / "antigravity-quota-reset"
            log = Path(tmp) / "app" / "cron.log"

            fake_crontab = {"text": "15 3 * * * /usr/local/bin/backup.sh\n"}

            def fake_run(cmd, **kwargs):
                self.assertFalse(kwargs.get("shell", True))
                if cmd == ["crontab", "-l"]:
                    return subprocess.CompletedProcess(cmd, 0, stdout=fake_crontab["text"], stderr="")
                if cmd == ["crontab", "-"]:
                    fake_crontab["text"] = kwargs["input"]
                    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
                raise AssertionError(f"Unexpected cmd: {cmd}")

            with patch("antigravity_quota_reset.cron_manager.subprocess.run", side_effect=fake_run):
                install_cron_job(cfg, cli, log)
                self.assertIn("backup.sh", fake_crontab["text"])
                self.assertIn(JOB_MARKER, fake_crontab["text"])

                removed = uninstall_cron_job()
                self.assertTrue(removed)
                self.assertIn("backup.sh", fake_crontab["text"])
                self.assertNotIn(JOB_MARKER, fake_crontab["text"])
                self.assertNotIn(BEGIN_MARKER, fake_crontab["text"])


if __name__ == "__main__":
    unittest.main()
