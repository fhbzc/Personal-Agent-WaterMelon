"""MAYBE THE SAME THING ON THE CALENDAR (the user, 2026-11-26: one get-together on the calendar twice - a Chinese and an
English reminder sharing no word, so no model was asked; "同一天，地点，人有一个重合就判断，再加上关键词判断"). Made up."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.scheduler.core import same_thing

DAY = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)


def _task(ident, title, at, description="", place="", message=""):
    return SimpleNamespace(id=ident, title=title, description=description, scheduled_at=at,
                           task_payload={"message": message}, metadata={"details": {"place": place}} if place else {},
                           execution_type="notification")


class SameThingTests(unittest.TestCase):
    def setUp(self) -> None:
        names = [["Mara Quill", "Mara"], ["Otto Brisk"]]
        patcher = mock.patch.object(same_thing, "people_names", lambda: names)
        patcher.start()
        self.addCleanup(patcher.stop)
        same_thing._people_kept.update(at=None, names=[])

    def test_a_chinese_and_an_english_reminder_of_one_evening_are_put_to_the_model(self) -> None:
        evening = _task("t_en", "Potluck at Mara's place at 6:00", DAY.replace(hour=23, minute=35),
                        place="Mara's home, 1 Harbour Road", message="The potluck at Mara Quill's home starts at 6 PM.")
        new_title, new_message = "港口实验室百家宴 今晚6点", "晚上 6 点的百家宴，在 1 Harbour Road"
        self.assertEqual(same_thing.words_alike(new_title + new_message, evening.title), 0.0, "no word alike")
        why = same_thing.reasons(new_title, new_message, DAY, evening, place="1 Harbour Road")
        self.assertIn("the same day", why)
        self.assertIn("the same place", why)
        found = same_thing.maybe_same(new_title, new_message, DAY, [evening], place="1 Harbour Road")
        self.assertEqual([one.id for one in found], ["t_en"])
        self.assertEqual(found[0].maybe_same_why, why)

    def test_each_alone_is_enough_and_none_is_nothing(self) -> None:
        # The same people, another day.
        other_day = _task("t_people", "Coffee and cake at the pier", DAY + timedelta(days=1, hours=1),
                          description="Bring the chart for Otto Brisk.")
        self.assertEqual(same_thing.reasons("Send Otto Brisk the tide notes", "", DAY, other_day),
                         ["the same people: Otto Brisk"])
        # The same place, another day.
        place = _task("t_place", "Dentist", DAY + timedelta(days=1, hours=2), place="Suite 302, 88 Pier St")
        self.assertEqual(same_thing.reasons("Pick up the forms", "", DAY, place, place="88 Pier St, Suite 302"),
                         ["the same place"])
        # Most of the words, another day.
        words = _task("t_words", "Submit the reef grant report", DAY + timedelta(days=1, hours=3))
        self.assertEqual(same_thing.reasons("Reef grant report submit", "", DAY, words), ["most of the words"])
        # Nothing shared, another day: not listed.
        nothing = _task("t_none", "Water the ferns", DAY + timedelta(days=1, hours=4))
        self.assertEqual(same_thing.reasons("Book the ferry", "", DAY, nothing), [])
        self.assertEqual(same_thing.maybe_same("Book the ferry", "", DAY, [nothing]), [])
        # A short name is not looked for ("Li").
        self.assertFalse(same_thing._named(["Li"], "a little lighthouse"))

    def test_the_chat_and_the_heartbeat_both_use_it_and_the_model_is_told_why(self) -> None:
        root = support.ROOT / "personalized_agent"
        tools = (root / "agent" / "core" / "tools.py").read_text(encoding="utf-8")
        self.assertIn("return same_thing.maybe_same(words, \"\", when,", tools)
        self.assertIn("alike = alike_on_calendar(scheduler, f\"{title}\\n{description}\", when, place)", tools)
        heartbeat = (root / "heartbeat" / "core" / "heartbeat.py").read_text(encoding="utf-8")
        # (The heartbeat's own adding of notifications went with the cleanup of 2026-12-16 - b9f8c51b; the chat's stays.)
        self.assertIn("(listed for: {', '.join(task.maybe_same_why)})", heartbeat)
        self.assertIn("two reminders of one get-together are one too many", heartbeat)
        self.assertIn("The same\nday, place or people alone does not make it the same thing.", heartbeat)


if __name__ == "__main__":
    unittest.main()
