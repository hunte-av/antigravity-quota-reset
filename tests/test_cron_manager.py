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
    LAUNCHD_LABEL,
    WINDOWS_TASK_NAME,
    build_cron_block,
    build_launchd_plist_dict,
    build_schtasks_create_cmd,
    get_cron_path_env,
    install_cron_job,
    is_cron_installed,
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
            self.assertIn(str(Path.home() / ".local" / "bin"), joined)
            self.assertIn(f"0 */5 * * * {cli} trigger --scheduled >> {log} 2>&1 {JOB_MARKER}", joined)
            self.assertIn(END_MARKER, joined)

    def test_dynamic_cron_path_env_uses_home(self) -> None:
        fake_home = Path("/tmp/custom-home")
        path_env = get_cron_path_env(fake_home)
        self.assertIn("/tmp/custom-home/.local/bin", path_env)
        self.assertNotIn("/home/hunte-av", path_env)

    def test_macos_launchd_plist_and_install_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig(interval_hours=6, timezone="Europe/Sarajevo")
            cli = Path(tmp) / "antigravity-quota-reset"
            log = Path(tmp) / "app" / "cron.log"
            plist_path = Path(tmp) / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"

            plist_dict = build_launchd_plist_dict(cfg, cli, log)
            self.assertEqual(plist_dict["Label"], LAUNCHD_LABEL)
            self.assertEqual(plist_dict["StartInterval"], 21600)
            self.assertEqual(plist_dict["ProgramArguments"], [str(cli), "trigger", "--scheduled"])
            self.assertEqual(plist_dict["EnvironmentVariables"]["TZ"], "Europe/Sarajevo")

            seen_cmds = []

            def fake_launchctl(cmd, **kwargs):
                self.assertFalse(kwargs.get("shell", True))
                seen_cmds.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            with patch("antigravity_quota_reset.cron_manager.sys.platform", "darwin"), patch(
                "antigravity_quota_reset.cron_manager.os.name", "posix"
            ), patch(
                "antigravity_quota_reset.cron_manager.get_launchd_plist_path",
                return_value=plist_path,
            ), patch(
                "antigravity_quota_reset.cron_manager.subprocess.run",
                side_effect=fake_launchctl,
            ):
                install_cron_job(cfg, cli, log)
                self.assertTrue(plist_path.is_file())
                ok, desc = is_cron_installed()
                self.assertTrue(ok)
                self.assertEqual(desc, str(plist_path))
                removed = uninstall_cron_job()
                self.assertTrue(removed)
                self.assertFalse(plist_path.exists())
                self.assertEqual(seen_cmds[0][:2], ["launchctl", "unload"])
                self.assertEqual(seen_cmds[1][:2], ["launchctl", "load"])

    def test_windows_schtasks_commands(self) -> None:
        cfg = AppConfig(interval_hours=5, timezone="Europe/Sarajevo")
        cli = Path("C:/Users/alice/.local/bin/antigravity-quota-reset.cmd")
        cmd = build_schtasks_create_cmd(cfg, cli)
        self.assertEqual(cmd[:5], ["schtasks", "/Create", "/F", "/TN", WINDOWS_TASK_NAME])
        self.assertIn("HOURLY", cmd)
        self.assertIn("5", cmd)

        seen_cmds = []

        def fake_schtasks(args, **kwargs):
            self.assertFalse(kwargs.get("shell", True))
            seen_cmds.append(args)
            return subprocess.CompletedProcess(args, 0, stdout="SUCCESS", stderr="")

        with tempfile.TemporaryDirectory() as tmp, patch(
            "antigravity_quota_reset.cron_manager.sys.platform", "win32"
        ), patch(
            "antigravity_quota_reset.cron_manager.subprocess.run",
            side_effect=fake_schtasks,
        ):
            install_cron_job(cfg, cli, Path(tmp) / "cron.log")
            ok, desc = is_cron_installed()
            self.assertTrue(ok)
            self.assertIn(WINDOWS_TASK_NAME, desc or "")
            removed = uninstall_cron_job()
            self.assertTrue(removed)
            self.assertEqual(seen_cmds[0][:2], ["schtasks", "/Create"])
            self.assertEqual(seen_cmds[1][:2], ["schtasks", "/Query"])
            self.assertEqual(seen_cmds[2][:2], ["schtasks", "/Delete"])

    def test_scheduler_rejects_unc_quotes_and_escapes_percent(self) -> None:
        from antigravity_quota_reset.security import SecurityError

        cfg = AppConfig(interval_hours=5, timezone="Europe/Sarajevo")
        for bad in (
            Path(r"\\attacker\share\cli.cmd"),
            Path("//attacker/share/cli"),
            Path('/tmp/bad"quote/cli'),
        ):
            with self.assertRaises(SecurityError):
                build_schtasks_create_cmd(cfg, bad)

        pct_cli = Path("C:/Users/100%safe/antigravity-quota-reset.cmd")
        cmd = build_schtasks_create_cmd(cfg, pct_cli)
        self.assertIn("100%%safe", cmd[-1])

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
