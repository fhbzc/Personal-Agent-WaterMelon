"""EVERY NOTIFICATION THROUGH THE ONE DELIVERY OUTLET (the user, 2026-11-13: "所有的通知必须在monitor里，收到monitor的统一
调配"; the Monitor deleted 2026-11-23 - "monitor删掉" - its relay with it: personalized_agent/delivery/ is the one way
out). Nothing else makes a notification. Everything here is made up."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import support  # noqa: F401

PACKAGE = Path(__file__).resolve().parents[1] / "personalized_agent"
#: The one delivery outlet (personalized_agent/delivery/; the user, 2026-11-22: "monitor.relay -> its own
#: 'notification delivery' module") and the endpoint itself.
ALLOWED = {PACKAGE / "delivery" / "outlet.py", PACKAGE / "common" / "notifications.py"}


class NothingAroundItTests(unittest.TestCase):

    def test_no_notification_made_but_by_the_delivery(self) -> None:
        found = []
        for path in PACKAGE.rglob("*.py"):
            if path in ALLOWED:
                continue
            code = path.read_text(encoding="utf-8")
            for match in re.finditer(r"notifications\.notify\s*\(|notify\s*=\s*self\.notifications\.notify\b", code):
                found.append(f"{path.relative_to(PACKAGE)}:{code[:match.start()].count(chr(10)) + 1}")
        self.assertEqual(found, [], "a notification made around the delivery outlet")

    def test_the_agent_has_no_tool_to_interrupt(self) -> None:
        code = (PACKAGE / "agent" / "core" / "tools.py").read_text(encoding="utf-8")
        self.assertNotIn('ToolSpec("notify_user"', code)


if __name__ == "__main__":
    unittest.main()
