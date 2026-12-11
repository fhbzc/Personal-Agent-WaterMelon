"""Every heartbeat setting the code's, never the user's (the user, 2026-11-23: "你设置，这个不作为user setting, 你自己设置（包括
hearbeat也不能用user setting, 都是模型自己选好的)") - the state heartbeat every 4 hours. Made up."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import support  # noqa: F401

from personalized_agent.common.config import schema
from personalized_agent.common.config.store import ConfigStore


class ChosenByTheCodeTests(unittest.TestCase):
    def test_hidden_and_a_settings_file_not_read_for_them(self) -> None:
        self.assertIn("state_heartbeat_every_hours", schema.CHOSEN_BY_CODE)
        self.assertTrue(all(schema.SCHEMA_BY_KEY[key].hidden for key in schema.CHOSEN_BY_CODE), "none shown")
        with tempfile.TemporaryDirectory() as folder:
            here = Path(folder)
            (here / "settings.json").write_text(json.dumps({"state_heartbeat_every_hours": 12.0,
                                                            "heartbeat_enabled": False}), encoding="utf-8")
            (here / "user-defaults.json").write_text(json.dumps({"state_heartbeat_every_hours": 12.0}),
                                                     encoding="utf-8")
            config = ConfigStore(here)
            self.assertEqual(config.get("state_heartbeat_every_hours"), 4.0, "the old 12, kept as the user's, not read")
            self.assertTrue(config.get("heartbeat_enabled"), "not switched off by a file")
            config.set("state_heartbeat_every_hours", 0.5)       # the code may, for itself
            self.assertEqual(config.get("state_heartbeat_every_hours"), 0.5)
            self.assertNotIn("state_heartbeat_every_hours", config._user_defaults, "never remembered as the user's")


if __name__ == "__main__":
    unittest.main()
