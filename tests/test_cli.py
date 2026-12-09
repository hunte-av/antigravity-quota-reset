"""End-to-end CLI tests using isolated temp directories and mocked crontab."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antigravity_quota_reset.cli import main


class TestCLI(unittest.TestCase):
    def test_e2e_config_test_history_status_install_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app_home = root / "app"
            brain_dir = root / "brain"
            brain_dir.mkdir()
            dummy_agy = root / "agy"
            dummy_agy.write_text(
                '#!/bin/sh\necho \'{"status":"ok","response":"OK","duration_seconds":0.1}\'\nexit 0\n',
                encoding="utf-8",
            )
            os.chmod(dummy_agy, 0o755)
            dummy_cli = root / "antigravity-quota-reset"
            dummy_cli.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            os.chmod(dummy_cli, 0o755)

            fake_crontab = {"text": ""}
            real_run = subprocess.run

            def fake_cron_run(cmd, **kwargs):
                if cmd == ["crontab", "-l"]:
                    return subprocess.CompletedProcess(cmd, 0, stdout=fake_crontab["text"], stderr="")
                if cmd == ["crontab", "-"]:
                    fake_crontab["text"] = kwargs["input"]
                    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
                return real_run(cmd, **kwargs)

            env_patch = {
                "ANTIGRAVITY_QUOTA_RESET_HOME": str(app_home),
                "ANTIGRAVITY_BRAIN_DIR": str(brain_dir),
            }
            with patch.dict(os.environ, env_patch), patch(
                "antigravity_quota_reset.cron_manager.subprocess.run", side_effect=fake_cron_run
            ):
                # 1. Configure
                rc = main([
                    "config",
                    "--agy-path", str(dummy_agy),
                    "--interval-hours", "5",
                    "--timezone", "Europe/Sarajevo",
                    "--models", "gemini-4-neon-low",
                    "--cooldown-minutes", "30",
                    "--smart-skip-active", "true",
                ])
                self.assertEqual(rc, 0)

                # 2. Install cron
                rc = main(["install", "--cli-path", str(dummy_cli)])
                self.assertEqual(rc, 0)
                self.assertIn("CRON_TZ=Europe/Sarajevo", fake_crontab["text"])
                self.assertIn("0 */5 * * *", fake_crontab["text"])

                # 3. Run live test --force
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["test", "--force", "--json"])
                self.assertEqual(rc, 0)
                test_out = json.loads(buf.getvalue())
                self.assertEqual(test_out["status"], "success")

                # 4. Status
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["status", "--json"])
                self.assertEqual(rc, 0)
                status_out = json.loads(buf.getvalue())
                self.assertTrue(status_out["cron_installed"])
                self.assertEqual(status_out["timezone"], "Europe/Sarajevo")

                # 5. History
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["history", "--json"])
                self.assertEqual(rc, 0)
                hist_out = json.loads(buf.getvalue())
                self.assertEqual(len(hist_out), 1)
                self.assertEqual(hist_out[0]["status"], "success")

                # 6. Uninstall --purge
                rc = main(["uninstall", "--purge"])
                self.assertEqual(rc, 0)
                self.assertEqual(fake_crontab["text"].strip(), "")
                self.assertFalse((app_home / "config.json").exists())


if __name__ == "__main__":
    unittest.main()
