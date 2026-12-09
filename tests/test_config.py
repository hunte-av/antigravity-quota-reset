"""Tests for config validation and persistence."""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antigravity_quota_reset.config import (
    AppConfig,
    ConfigValidationError,
    detect_default_agy_path,
    get_app_home,
    interval_to_cron,
    load_config,
    save_config,
    validate_config,
)


class TestConfig(unittest.TestCase):
    def test_interval_to_cron(self) -> None:
        self.assertEqual(interval_to_cron(5), "0 */5 * * *")
        self.assertEqual(interval_to_cron(6), "0 */6 * * *")
        self.assertEqual(interval_to_cron(24), "0 0 * * *")
        with self.assertRaises(ConfigValidationError):
            interval_to_cron(0)
        with self.assertRaises(ConfigValidationError):
            interval_to_cron(25)

    def test_rejects_cron_injection(self) -> None:
        bad_crons = [
            "0 */5 * * *; echo injected",
            "0 */5 * * *\n* * * * * id",
            "0 */5 * *",
            "0 */5 * * * extra",
            "0 */5 * * $(id)",
        ]
        for expr in bad_crons:
            with self.assertRaises(ConfigValidationError):
                validate_config({"cron_expression": expr})

    def test_rejects_invalid_fields(self) -> None:
        with self.assertRaises(ConfigValidationError):
            validate_config({"timezone": "Invalid/Nowhere_Zone"})
        with self.assertRaises(ConfigValidationError):
            validate_config({"models": []})
        with self.assertRaises(ConfigValidationError):
            validate_config({"models": ["bad model;id"]})
        with self.assertRaises(ConfigValidationError):
            validate_config({"agy_path": "relative/agy"})
        with self.assertRaises(ConfigValidationError):
            validate_config({"cooldown_minutes": -1})
        with self.assertRaises(ConfigValidationError):
            validate_config({"timeout_seconds": 2})

    def test_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app_home = Path(tmp) / "cfg"
            cfg = AppConfig(
                models=["gemini-4-neon-low", "claude-sonnet-5-5-low"],
                interval_hours=6,
                cron_expression="0 */6 * * *",
                timezone="Europe/Sarajevo",
                cooldown_minutes=20,
                smart_skip_active=False,
            )
            saved = save_config(cfg, app_home)
            self.assertEqual(stat.S_IMODE(saved.lstat().st_mode), 0o600)
            loaded = load_config(app_home)
            self.assertEqual(loaded, cfg)

    def test_windows_paths_and_appdata_home(self) -> None:
        cfg = validate_config({"agy_path": r"C:\Users\alice\.local\bin\agy.exe"})
        self.assertEqual(cfg.agy_path, r"C:\Users\alice\.local\bin\agy.exe")

        for unc in (r"\\attacker\share\agy.exe", "//attacker/share/agy"):
            with self.assertRaises(ConfigValidationError):
                validate_config({"agy_path": unc})

        with tempfile.TemporaryDirectory() as tmp:
            fake_appdata = Path(tmp) / "appdata"
            npm_dir = fake_appdata / "npm"
            npm_dir.mkdir(parents=True)
            cmd_path = npm_dir / "agy.cmd"
            cmd_path.write_text("@echo off\n", encoding="utf-8")

            with patch.dict(
                os.environ,
                {
                    "ANTIGRAVITY_QUOTA_RESET_HOME": "",
                    "XDG_CONFIG_HOME": "",
                    "APPDATA": str(fake_appdata),
                    "LOCALAPPDATA": str(Path(tmp) / "localappdata"),
                },
            ), patch("antigravity_quota_reset.config.sys.platform", "win32"):
                home = get_app_home()
                self.assertIn("antigravity-quota-reset", str(home))
                self.assertIn("appdata", str(home))

                with patch("antigravity_quota_reset.config.shutil.which", return_value=None):
                    agy = detect_default_agy_path()
                    self.assertEqual(agy, str(cmd_path))


if __name__ == "__main__":
    unittest.main()
