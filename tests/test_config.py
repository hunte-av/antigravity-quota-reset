"""Tests for config validation and persistence."""

from __future__ import annotations

import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antigravity_quota_reset.config import (
    AppConfig,
    ConfigValidationError,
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
            "0 */5 * * *; rm -rf /",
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


if __name__ == "__main__":
    unittest.main()
