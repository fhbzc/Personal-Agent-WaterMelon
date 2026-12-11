"""The state heartbeat with no lessons searched and no newspaper - the user's own decisions on names and groups given
as they are - every 4 hours (the user, 2026-11-22: "stateheart 就作为一个没有学习，没有context retrieval的内容";
"改成4小时更新一次"). Everything here is made up."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import support
from support import TemporaryAgent

ROOT = support.ROOT / "personalized_agent"


# (The state round's own tests went with it - the user, 2026-11-28.)


class EveryFourHoursTests(unittest.TestCase):
    def test_the_default_and_a_value_left_at_the_old_default_moved_once(self) -> None:
        from personalized_agent.common.config import schema
        from personalized_agent.common.config.store import ConfigStore
        self.assertEqual(schema.SCHEMA_BY_KEY["state_heartbeat_every_hours"].default, 4.0)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(json.dumps({"state_heartbeat_every_hours": 12.0,
                                        "defaults_moved": ["state_heartbeat_every_hours"]}), encoding="utf-8")
            store = ConfigStore(Path(folder), path=path)
            self.assertEqual(store.get("state_heartbeat_every_hours"), 4.0, "12, the old default: now 4")
            store.set("state_heartbeat_every_hours", 12.0)
            again = ConfigStore(Path(folder), path=path)
            # THE CODE'S, NEVER THE USER'S (2026-11-23: "你设置，这个不作为user setting"): a file's value not read.
            self.assertEqual(again.get("state_heartbeat_every_hours"), 4.0, "the heartbeat's settings are the code's")
            path.write_text(json.dumps({"state_heartbeat_every_hours": 8.0}), encoding="utf-8")
            self.assertEqual(ConfigStore(Path(folder), path=path).get("state_heartbeat_every_hours"), 4.0,
                             "a value in the file, never the user's now: the code's")


if __name__ == "__main__":
    unittest.main()
