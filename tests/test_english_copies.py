"""An English copy beside what the user reads - only when they do not read
English: what is compared and measured is read in English (the embedding
model reads English only). (The stories of the Newspaper, measured by their
English too, went with it, 2026-11-22.)"""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone

from support import TemporaryAgent

from personalized_agent.common.languages import needs_english_copy
from personalized_agent.models.base import ModelResponse


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _task(db, ident, title, states, days_ago=1, concrete=True):
    """A task of the state heartbeat, with its states - `days_ago` the latest."""
    at = datetime.now(timezone.utc) - timedelta(days=days_ago)
    ids = []
    for n, (state_title, detail) in enumerate(states):
        sid = f"{ident}_s{n}"
        ids.append(sid)
        db.execute("INSERT INTO states (id, title, detail, source, starts_at, ends_at, status, "
                   "created_at, updated_at) VALUES (?, ?, ?, 'test', ?, ?, 'done', ?, ?)",
                   (sid, state_title, detail, (at - timedelta(minutes=n)).isoformat(),
                    (at - timedelta(minutes=n)).isoformat(), at.isoformat(), at.isoformat()))
    described = {"title": title, "summary": f"About {title}.", "concrete": concrete,
                 "importance": 3, "urgency": 2}
    db.execute("INSERT INTO state_tasks (id, number, members, scope, described, created_at, "
               "updated_at) VALUES (?, 1, ?, 'live', ?, ?, ?)",
               (ident, json.dumps(ids), json.dumps(described), at.isoformat(), at.isoformat()))


class OnlyWhenNotEnglishTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_needed_only_when_the_user_reads_another_language(self) -> None:
        self.assertFalse(needs_english_copy(_Config(display_language="en")))
        self.assertTrue(needs_english_copy(_Config(display_language="zh")))

class NaturesSearchedInEnglishTests(unittest.TestCase):

    def test_a_stage_by_its_english_keywords(self) -> None:
        from personalized_agent.heartbeat.experience.stage_natures import _stage_text
        self.assertEqual(_stage_text({"summary": "整理了脚本", "work": {
            "keywords": ["replication script", "fetch retry"]}}),
            "replication script fetch retry")
        self.assertIn("整理了脚本", _stage_text({"summary": "整理了脚本", "work": {}}),
                      "a stage from before keywords: as it was")

    def test_a_task_unit_by_its_english_copy(self) -> None:
        from types import SimpleNamespace
        from personalized_agent.heartbeat.experience.stages import StageWriter
        task = SimpleNamespace(id="t1", title="整理论文", described={
            "title": "整理论文", "goal": "投稿",
            "in_english": {"title": "Revise the paper", "goal": "Submit it"}})
        unit = StageWriter.units(SimpleNamespace(), [task], [])[0]
        self.assertEqual(unit["english"], "Revise the paper Submit it")


class FilledWhereMissingTests(unittest.TestCase):
    """A copy missing, or of words since rewritten, translated - and only
    those; nothing when the user reads English."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        _task(self.app.db, "t1", "整理论文", [("Revising the scripts", "Two failures.")])
        self.asked = []
        outer = self

        class _Models:
            def invoke(self, request, role=""):
                said = json.loads(request.messages[0]["content"])
                outer.asked.append(said)
                return ModelResponse(text=json.dumps({"items": [
                    {"id": one["id"], "fields": {k: f"EN {k}" for k in one["fields"]}}
                    for one in said["items"]]}))

        self.models = _Models()

    def tearDown(self) -> None:
        self.agent.cleanup()

    def _described(self):
        row = self.app.db.query_one("SELECT described FROM state_tasks WHERE id = 't1'")
        return json.loads(row["described"])

    def test_missing_then_stale_then_nothing(self) -> None:
        from personalized_agent.heartbeat.states import english_copies
        self.app.config.set("display_language", "zh")
        done = english_copies.fill(self.app.db, self.models, self.app.config)
        self.assertEqual(done["filled"], 2)
        english = self._described()["in_english"]
        self.assertEqual((english["title"], english["summary"]), ("EN title", "EN summary"))
        # Nothing new: nothing asked.
        english_copies.fill(self.app.db, self.models, self.app.config)
        self.assertEqual(len(self.asked), 1)
        # The summary rewritten without its copy: that one, again.
        said = self._described()
        said["summary"] = "新的摘要"
        self.app.db.execute("UPDATE state_tasks SET described = ? WHERE id = 't1'",
                            (json.dumps(said, ensure_ascii=False),))
        english_copies.fill(self.app.db, self.models, self.app.config)
        self.assertEqual(list(self.asked[-1]["items"][0]["fields"]), ["summary"])

    def test_nothing_when_the_user_reads_english(self) -> None:
        from personalized_agent.heartbeat.states import english_copies
        self.app.config.set("display_language", "en")
        english_copies.fill(self.app.db, self.models, self.app.config)
        self.assertEqual(self.asked, [])

    def test_a_copy_written_with_the_summary_is_not_asked_again(self) -> None:
        from personalized_agent.heartbeat.states import english_copies
        self.app.config.set("display_language", "zh")
        said = self._described()
        said["in_english"] = english_copies.stamped(
            {"title": "Revise the paper", "summary": "Revise it."}, said, ["title", "summary"])
        self.app.db.execute("UPDATE state_tasks SET described = ? WHERE id = 't1'",
                            (json.dumps(said, ensure_ascii=False),))
        english_copies.fill(self.app.db, self.models, self.app.config)
        self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()
