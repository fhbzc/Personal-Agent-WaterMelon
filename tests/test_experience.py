"""The user's experience: stage graphs per piece of work, patterns and
principles over the nature records, and the search that joins them.

(The tests of the stage writer's extending a unit from its new states - its stages and edges, the natures written
with them, opening a card before it answered, an answer cut off and asked again, what was left open, its prompt and
language, the activity a stage records - and of the projects the user made of their folders went with that code,
2026-12-15: "你检查一下能不能删", after "我现在没有work 页面了，删掉".)"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from datetime import timedelta

from support import TemporaryAgent

from personalized_agent.common.events.models import utcnow
from personalized_agent.heartbeat.experience.store import ExperienceStore


class _Models:
    """A model whose answer depends on what it is asked."""

    def __init__(self, answer):
        self.answer = answer
        self.asked = []

    def invoke(self, request, role=""):
        self.asked.append(request)
        text = self.answer(request) if callable(self.answer) else self.answer

        class Reply:
            pass

        reply = Reply()
        reply.text = json.dumps(text) if not isinstance(text, str) else text
        reply.model, reply.provider, reply.usage = "test-model", "test", None
        reply.tool_calls = []
        return reply


def _link(store, stage_id, record_id):
    """A stage linked to a nature, as a link already made is kept - the store's own writer of one went with the
    writing of natures from stages, 2026-12-15: "删掉吧，work 运行也别读这个了"."""
    store.db.execute("INSERT OR IGNORE INTO stage_natures (stage_id, record_id, created_at) "
                     "VALUES (?, ?, ?)", (stage_id, record_id, utcnow().isoformat()))


# (The state heartbeat's tasks and projects went with the old task grouping - the user, 2026-12-15: "删掉可以的".
# A task here is a stand-in with what the stage writer reads; a unit is made as StageWriter.units made it.)
def _unit_of(tasks, project=None):
    if project is not None:
        return {"id": project.id, "kind": "project", "name": project.name, "why": project.why, "status": "",
                "english": f"{project.name} {project.why}", "tasks": list(tasks)}
    said = tasks[0].described or {}
    return {"id": tasks[0].id, "kind": "task", "name": said.get("title", ""), "why": said.get("goal", ""),
            "status": "", "english": f"{said.get('title', '')} {said.get('goal', '')}", "names_before": [],
            "tasks": [tasks[0]]}


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.experience = self.app.experience
        self.store = ExperienceStore(self.app.db)

    def tearDown(self) -> None:
        self.agent.cleanup()

    def _states(self, titles, minutes_apart=10):
        from personalized_agent.agent.states.store import State

        began = utcnow() - timedelta(hours=5)
        made = []
        for index, title in enumerate(titles):
            at = began + timedelta(minutes=minutes_apart * index)
            state = self.app.states.add(State(title=title, detail=title,
                                              starts_at=at,
                                              ends_at=at + timedelta(minutes=5)))
            made.append(state.id)
        return made

    def _task(self, task_id, members, title):
        return SimpleNamespace(id=task_id, members=list(members),
                               described={"title": title, "goal": "the goal"})


# (The work as a tree of cards - the cards a run of Work added, the tree shown it small, a card opened - went
# with the thorough way, the tree's only writer, 2026-12-16: "thorough 可以都删掉".)


class StagesAreWrittenInTheDisplayLanguageTests(_Base):
    """What learning writes is the agent's own - stages, cards and natures in
    English, whatever the user reads in (2026-10-18); the agents' own work
    for the user is in the display language."""

    def test_and_so_are_the_agents_working_on_a_project(self) -> None:
        from personalized_agent.agent.work.runner import ALONE_SYSTEM, WORK_LANGUAGE
        # Not inside the prompt: given with each call, and put at the top. (The builder's and the reviewer's went
        # with the thorough way, 2026-12-16: "thorough 可以都删掉".)
        self.assertNotIn("{language}", ALONE_SYSTEM)
        # The user's decision (2026-10-18): what is delivered in the display
        # language unless the instruction names another; the run's own notes
        # - its cards and stages - in English.
        rules = {one["rule"]: one["what"] for one in WORK_LANGUAGE.rules()}
        self.assertIn("DELIVER", rules["display"])
        self.assertIn("unless the user's instruction asks for another language", rules["display"])
        self.assertIn("the cards, stages", rules["internal"])
        self.app.config.set("display_language", "zh")
        said = WORK_LANGUAGE.instruction(self.app.config)
        self.assertTrue(said.startswith("WRITE IT IN THIS LANGUAGE: Chinese"))
        self.assertIn("EXCEPTION, for your own notes on the work", said)
        self.app.config.set("display_language", "en")
        self.assertEqual(self.experience.language(), "English")


class PatternsAndPrinciplesTests(_Base):

    def _records(self):
        from personalized_agent.data_manage.library import USER_NATURE, Record

        made = []
        for theme, lines in (
                ("tries", ["The user tries the dashboard on live data before "
                           "accepting a fix.",
                           "The user tries every UI fix by hand on live data.",
                           "The user accepts a fix only after trying it on "
                           "live data.",
                           "The user checks a fix on the live page before "
                           "accepting it."]),
                ("plans", ["The user asks for a proposal before any code "
                           "changes.",
                           "The user wants a plan first and no code changes.",
                           "The user asks for a proposal and picks options "
                           "before code changes.",
                           "Before code changes the user asks for a "
                           "proposal."])):
            for line in lines:
                made.append(self.app.library.write(Record(
                    folder=USER_NATURE, title=line, summary=line,
                    source="heartbeat",
            metadata={"nature_kind": "work"})).id)
        return made

    def _model(self):
        def answer(request):
            if "PRINCIPLES BEHIND THEM" in request.system:
                ids = re.findall(r"\[(pattern[^\]]*)\]",
                                 request.messages[0]["content"])
                return {"principles": [{"statement": "The user judges by "
                                        "the real thing.", "detail": "d",
                                        "patterns": ids}]}
            return {"statement": "A way of working.", "detail": "d"}
        return _Models(answer)

    @unittest.skip("v4-light (the user, 2026-11-25: embeddings off): the pattern rounds group by embedding")
    def test_records_become_patterns_and_patterns_principles(self) -> None:
        self._records()
        builder = self.experience.patterns_builder()
        builder.models = self._model()
        said = builder.build()
        self.assertGreaterEqual(said["patterns"], 1)
        principles = self.store.patterns("principle")
        self.assertEqual(len(principles), 1)
        patterns = self.store.patterns("pattern")
        self.assertTrue(all(p["parent"] == principles[0]["id"] for p in patterns))
        self.assertEqual(principles[0]["written_by"]["model"], "test-model")
        # Built again with nothing new, the same groups keep their ids and
        # words, and nothing is asked.
        before = {p["id"] for p in patterns}
        builder.models = self._model()
        builder.build()
        self.assertEqual({p["id"] for p in self.store.patterns("pattern")}, before)
        self.assertEqual(builder.models.asked, [])


    @unittest.skip("v4-light (the user, 2026-11-25: embeddings off): the pattern rounds group by embedding")
    def test_a_build_stopped_part_way_carries_on_where_it_stopped(self) -> None:
        self._records()
        builder = self.experience.patterns_builder()
        builder.models = self._model()
        first = builder.build(budget=1)
        self.assertEqual(first["calls"], 1)
        self.assertTrue(first.get("unfinished"))
        named = {p["id"]: p["statement"] for p in self.store.patterns("pattern")
                 if p["statement"]}
        self.assertEqual(len(named), 1, "the one name written was not kept")
        builder.models = self._model()
        second = builder.build()
        self.assertFalse(second.get("unfinished"), second)
        # The name already written was not asked for again.
        asked = len(builder.models.asked)
        self.assertEqual(asked, len(self.store.patterns("pattern")) - 1 + 1)
        for key, statement in named.items():
            self.assertEqual(next(p for p in self.store.patterns("pattern")
                                  if p["id"] == key)["statement"], statement)
        self.assertEqual(len(self.store.patterns("principle")), 1)
        builder.models = self._model()
        builder.build()
        self.assertEqual(builder.models.asked, [], "a finished build asked again")

    @unittest.skip("v4-light (the user, 2026-11-25: embeddings off): the pattern rounds group by embedding")
    def test_new_records_are_appended_not_regrouped(self) -> None:
        from personalized_agent.data_manage.library import USER_NATURE, Record

        self._records()

        def answer(request):
            content = request.messages[0]["content"]
            if "PRINCIPLES BEHIND THEM" in request.system:
                ids = re.findall(r"\[(pattern[^\]]*)\]", content)
                return {"principles": [{"statement": "Judges by the real thing.",
                                        "detail": "d", "patterns": ids}]}
            if "PUT THESE NEW WAYS" in request.system:
                principle = re.findall(r"\[(principle[^\]]*)\]", content)[0]
                new = re.findall(r"\[(pattern[^\]]*)\]", content)
                return {"placed": {one: principle for one in new},
                        "new_principles": []}
            return {"statement": "A way of working.", "detail": "d"}

        builder = self.experience.patterns_builder()
        builder.models = _Models(answer)
        builder.build()
        before = {p["id"]: (p["statement"], len(p["members"]))
                  for p in self.store.patterns("pattern")}
        principles = self.store.patterns("principle")
        # One more like an existing pattern: appended, words kept, nothing asked.
        self.app.library.write(Record(
            folder=USER_NATURE, source="heartbeat",
            metadata={"nature_kind": "work"},
            title="The user tries the dashboard fix on live data first.",
            summary="The user tries the dashboard fix on live data first."))
        builder.models = _Models(answer)
        said = builder.build()
        self.assertEqual(said["appended"], 1, said)
        self.assertEqual(said["new_patterns"], 0, said)
        self.assertEqual(builder.models.asked, [])
        after = {p["id"]: (p["statement"], len(p["members"]))
                 for p in self.store.patterns("pattern")}
        self.assertEqual(set(after), set(before), "the patterns were regrouped")
        self.assertEqual(sum(n for _s, n in after.values()),
                         sum(n for _s, n in before.values()) + 1)
        # Something new, three times over: a new pattern, named and placed
        # under the principle there is.
        for line in ("The user cooks dinner every evening at seven.",
                     "Every evening at seven the user cooks dinner.",
                     "The user cooks dinner at seven each evening."):
            self.app.library.write(Record(folder=USER_NATURE, source="heartbeat",
            metadata={"nature_kind": "work"},
                                          title=line, summary=line))
        builder.models = _Models(answer)
        said = builder.build()
        self.assertEqual(said["new_patterns"], 1, said)
        kinds = [r.system[:30] for r in builder.models.asked]
        # Named and placed. The principle, now three patterns where it was
        # worded at two, changed by one pattern - fewer than the two a
        # principle must change by to be worded again: its words stand.
        self.assertEqual(len(builder.models.asked), 2, kinds)
        self.assertNotIn("SAY THE PRINCIPLE", " ".join(kinds))
        self.assertEqual([p["id"] for p in self.store.patterns("principle")],
                         [p["id"] for p in principles])
        self.assertTrue(all(p["parent"] for p in self.store.patterns("pattern")))

# (FindingExperienceTests, TheRetrievalRanksByWhatAStageIsTests, AStageFindsItsNaturesDirectlyTests,
# FoundByWordsAloneTests and the other tests of the experience retriever, of backfill_links, compact_experience,
# experience_text and stage_key_info went with them, 2026-12-16: "都删掉".)


class TheIndexIsBuiltByCodeTests(_Base):
    """What a stage is found by is worked out when it is written - and for
    a stage written before there was an index, the first time it is looked
    for - by code, never a model."""

    def test_a_stage_is_indexed_as_it_is_written(self) -> None:
        from personalized_agent.heartbeat.experience.index import StageIndex
        stage = self.store.add_stage({
            "task_id": "t", "kind": "evaluation", "medium": "document",
            "summary": "the robustness table was checked",
            "states": [], "began": "1", "ended": "1",
            "work": {"references": [{"id": "r1", "location": "D:/papers/trade/main.tex",
                                     "what": "the identification section"}]}})
        terms = StageIndex(self.app.db, "live").terms([stage["id"]])[stage["id"]]
        for term in ("robustness", "identification", "env:ext:.tex",
                     "env:dir:trade", "env:file:main.tex"):
            self.assertIn(term, terms)

    def test_what_a_stage_is_found_by_reads_as_words(self) -> None:
        from personalized_agent.heartbeat.experience.index import StageIndex, found_by
        stage = self.store.add_stage({
            "task_id": "t", "kind": "evaluation", "medium": "document",
            "summary": "the robustness table was rerun at 2026-10-06T18:27:02 [r6] "
                       "after commit c4e7a19, 还是没显示",
            "states": [], "began": "1", "ended": "1",
            "work": {"references": [
                {"id": "r1", "location": "D:/papers/trade/main.tex", "what": ""},
                {"id": "r2", "location": "conversation session 7d1e5b20, "
                                         "2026-10-06T18:27:02 (user)", "what": ""}]}})
        said = found_by(StageIndex(self.app.db, "live"), [stage["id"]])[stage["id"]]
        self.assertIn("robustness", said["words"])
        # Not times, reference ids, hashes, or pairs of characters cut out
        # of a sentence - those are found by, not read.
        for noise in ("2026-10-06t18", "r6", "c4e7a19", "还是"):
            self.assertNotIn(noise, said["words"])
        self.assertEqual(said["places"], [".tex", "papers", "trade"])

class TwoKindsOfNatureTests(_Base):

    def _write(self, title, kind=None):
        from personalized_agent.data_manage.library import USER_NATURE, Record

        return self.app.library.write(Record(
            folder=USER_NATURE, title=title, summary=title, source="heartbeat",
            metadata={"nature_kind": kind} if kind else {}))

    def test_old_records_are_sorted_and_old_patterns_carried_over(self) -> None:
        from personalized_agent.heartbeat.experience.patterns import nature_records

        work = [self._write(f"The user wants slides with one idea each {i}.")
                for i in range(3)]
        rest = self._write("The user watches video between runs.")
        both = self._write("The user talks a design through before any code.")
        old = self.store.save_pattern({"layer": "pattern", "statement": "Old words",
                                       "members": [r.id for r in work + [rest, both]],
                                       "support": 5})
        self.store.save_pattern({"layer": "principle", "statement": "Old rule",
                                 "members": [old["id"]], "support": 5})

        def answer(request):
            ids = re.findall(r"\[(rec[^\]]*)\]", request.messages[0]["content"])
            said = {one: "work" for one in ids}
            said[rest.id], said[both.id] = "personal", "both"
            return {"kinds": said}

        sorter = self.experience.sorter()
        builder = self.experience.patterns_builder()
        builder.models = _Models(answer)
        sorter = self.experience.sorter(builder)
        said = sorter.sort(nature_records(self.app.library), budget=5)
        self.assertEqual(said["left"], 0, said)
        self.assertEqual(self.store.nature_kinds()[both.id], "both")
        sorter.carry_over()
        [pattern] = self.store.patterns("pattern", kind="work")
        # Its words kept; the personal record left it; the one that is both
        # stays, and is grouped in the personal kind as well.
        self.assertEqual(pattern["statement"], "Old words")
        self.assertNotIn(rest.id, pattern["members"])
        self.assertIn(both.id, pattern["members"])
        self.assertEqual(len(self.store.patterns("principle", kind="work")), 1)
        self.assertEqual(self.store.patterns(kind=""), [])

# (AStageCarriesItsNaturesTests and ThePictureCarriesTheStagesAloneTests - a stage's natures on its card - went with
# stage_detail and _with_natures, 2026-12-16: "删".)


class WhatTheTestLearnedBecomesTheUsersTests(unittest.TestCase):
    """Once, at start: the Build now test's stages and natures become the
    user's experience, the old lessons go, everything is backed up first."""

    def setUp(self) -> None:
        import tempfile
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.internal = Path(tempfile.mkdtemp(prefix="pa-internal-"))
        self.store = ExperienceStore(self.app.db)

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self.internal, ignore_errors=True)
        self.agent.cleanup()

    def _record(self, folder, record_id, source):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{record_id}.md").write_text(
            f"---\nid: {record_id}\ntitle: t\nsource: {source}\n---\n\nbody",
            encoding="utf-8")

    def test_it_is_done_once_and_keeps_who_the_user_is(self) -> None:
        from personalized_agent.heartbeat.experience.promote import promote_the_test
        from personalized_agent.heartbeat.experience.service import scoped_key
        natures = Path(self.app.library.root) / "user_nature"
        old = self.store.add_stage({"task_id": "task-a", "kind": "plan",
                                    "summary": "an old lesson", "states": [],
                                    "began": "1", "ended": "1"})
        self._record(natures, "rec_old", "experience")
        _link(self.store, old["id"], "rec_old")
        self._record(natures, "rec_who", "heartbeat")
        self._record(natures, "rec_dh", "data_heartbeat")
        test = ExperienceStore(self.app.db, "build")
        test.add_stage({"task_id": "task-a", "kind": "execution",
                        "summary": "the test's lesson", "states": [],
                        "began": "2", "ended": "2"})
        self._record(self.internal / "experience_build" / "user_nature", "rec_new",
                     "experience")
        self.app.config.set(scoped_key("build", "experience_run"),
                            {"until": "2026-10-06T00:00:00+00:00", "done": True},
                            internal=True)
        said = promote_the_test(self.app.db, self.app.config,
                                Path(self.app.library.root), self.internal)
        self.assertEqual([s["summary"] for s in self.store.stages()],
                         ["the test's lesson"])
        self.assertEqual(ExperienceStore(self.app.db, "build").stages(), [])
        names = {one.name for one in natures.glob("*.md")}
        self.assertEqual(names, {"rec_who.md", "rec_new.md"})
        # Backed up, whole; the retired records put away, not deleted.
        backup = Path(said["backup"])
        self.assertTrue((backup / "user_nature" / "rec_old.md").exists())
        self.assertTrue((backup / "retired" / "user_nature" / "rec_dh.md").exists())
        self.assertFalse((self.internal / "experience_build").exists())
        # Learned, up to the test's cutoff - read from its row (the store's reader of it went with the old Work
        # page's learning column, 2026-12-15: "你检查一下能不能删").
        learned = self.app.db.query("SELECT learned_at FROM experience_learning WHERE unit_id = ?", ("task-a",))
        self.assertEqual(learned[0]["learned_at"], "2026-10-06T00:00:00+00:00")
        # Once.
        self.assertEqual(promote_the_test(self.app.db, self.app.config,
                                          Path(self.app.library.root), self.internal), {})


class PatternsKnowWhenTheyWereLastActiveTests(_Base):
    """A pattern is last active when the latest of its natures was seen in
    the user's work - through the stages it was written from - and a
    principle when the latest of its patterns was. The reviewer is told."""

    def _nature(self, title, stage_ended=None):
        from personalized_agent.data_manage.library import USER_NATURE, Record
        record = self.app.library.write(Record(
            folder=USER_NATURE, title=title, summary="s", source="experience",
            metadata={"nature_kind": "work"}))
        if stage_ended:
            stage = self.store.add_stage({"task_id": "t", "kind": "evaluation",
                                          "summary": title, "states": [],
                                          "began": stage_ended, "ended": stage_ended})
            _link(self.store, stage["id"], record.id)
        return record

    def test_patterns_and_principles_take_their_latest(self) -> None:
        old = self._nature("checks it by hand", "2026-01-05T10:00:00+00:00")
        new = self._nature("checks it in dark mode", "2026-09-30T10:00:00+00:00")
        quiet = self._nature("writes long letters", "2025-06-01T10:00:00+00:00")
        a = self.store.save_pattern({"layer": "pattern", "statement": "Tries it",
                                     "members": [old.id, new.id], "support": 2,
                                     "nature_kind": "work"})
        b = self.store.save_pattern({"layer": "pattern", "statement": "Long letters",
                                     "members": [quiet.id], "support": 1,
                                     "nature_kind": "work"})
        self.store.save_pattern({"layer": "principle", "statement": "Judges by use",
                                 "members": [a["id"], b["id"]], "support": 3,
                                 "nature_kind": "work"})
        self.store.refresh_last_active(self.app.library)
        at = {p["statement"]: p["last_active"] for p in self.store.patterns()}
        self.assertEqual(at["Tries it"], "2026-09-30T10:00:00+00:00")
        self.assertEqual(at["Long letters"], "2025-06-01T10:00:00+00:00")
        self.assertEqual(at["Judges by use"], "2026-09-30T10:00:00+00:00")

    def test_a_principle_is_active_in_stretches_with_the_gaps_left(self) -> None:
        a = self._nature("one", "2026-09-01T10:00:00+00:00")
        b = self._nature("two", "2026-09-02T10:00:00+00:00")
        c = self._nature("three", "2026-09-20T10:00:00+00:00")
        pattern = self.store.save_pattern({"layer": "pattern", "statement": "p",
                                           "members": [a.id, b.id, c.id], "support": 3,
                                           "nature_kind": "work"})
        principle = self.store.save_pattern({"layer": "principle", "statement": "pr",
                                             "members": [pattern["id"]], "support": 3,
                                             "nature_kind": "work"})
        said = self.store.active_stretches(self.app.library)[principle["id"]]
        # The first two a day apart are one stretch; the third, weeks on, another.
        self.assertEqual([one[0][:10] for one in said], ["2026-09-01", "2026-09-20"])
        self.assertEqual(said[0][1][:10], "2026-09-02")

    def test_a_nature_opens_whole(self) -> None:
        nature = self._nature("checks it in dark mode", "2026-09-30T10:00:00+00:00")
        pattern = self.store.save_pattern({"layer": "pattern", "statement": "Tries it",
                                           "members": [nature.id], "support": 1,
                                           "nature_kind": "work"})
        self.store.save_pattern({"layer": "principle", "statement": "Judges by use",
                                 "members": [pattern["id"]], "support": 1,
                                 "nature_kind": "work"})
        self.store.refresh_last_active(self.app.library)
        said = self.experience.nature(nature.id)
        self.assertEqual(said["pattern"]["statement"], "Tries it")
        self.assertEqual(said["principle"]["statement"], "Judges by use")
        self.assertEqual(said["principle"]["last_active"], "2026-09-30T10:00:00+00:00")
        self.assertIsNone(self.experience.nature("rec_nowhere"))

    def test_each_rule_says_when_it_was_last_active(self) -> None:
        nature = self._nature("checks it in dark mode", "2026-09-30T10:00:00+00:00")
        self.store.save_pattern({"layer": "pattern", "statement": "Tries it",
                                 "members": [nature.id], "support": 1,
                                 "nature_kind": "work"})
        self.app.experience.store.nature_kinds  # noqa: B018
        self.store.set_nature_kind(nature.id, "work", {})
        self.store.refresh_last_active(self.app.library)
        rules = {r["statement"]: r for r in self.store.patterns()}
        self.assertEqual(rules["Tries it"]["last_active"], "2026-09-30T10:00:00+00:00")
        # (A Work run's reviewer, which weighed what was learned by when it was last seen, went with the thorough
        # way, 2026-12-16: "thorough 可以都删掉".)

class OnlyTheLessonsNaturesAreKeptTests(WhatTheTestLearnedBecomesTheUsersTests):
    """Once, at start: every nature not from a lesson is taken out - backed
    up - with its kind, its links and its places in patterns."""

    def test_it_is_done_once_and_keeps_the_lessons(self) -> None:
        from personalized_agent.heartbeat.experience.promote import (
            keep_only_lesson_natures)
        natures = Path(self.app.library.root) / "user_nature"
        self._record(natures, "rec_lesson", "experience")
        self._record(natures, "rec_who", "heartbeat")
        self.store.set_nature_kind("rec_lesson", "work", {})
        self.store.set_nature_kind("rec_who", "personal", {})
        mixed = self.store.save_pattern({"layer": "pattern", "statement": "mixed",
                                         "members": ["rec_lesson", "rec_who"],
                                         "support": 2, "nature_kind": "work"})
        theirs = self.store.save_pattern({"layer": "pattern", "statement": "theirs",
                                          "members": ["rec_who"], "support": 1,
                                          "nature_kind": "personal"})
        self.store.save_pattern({"layer": "principle", "statement": "only theirs",
                                 "members": [theirs["id"]], "support": 1,
                                 "nature_kind": "personal"})
        said = keep_only_lesson_natures(self.app.db, self.app.config,
                                        Path(self.app.library.root), self.internal)
        self.assertEqual(said["natures_removed"], 1)
        self.assertEqual({one.name for one in natures.glob("*.md")}, {"rec_lesson.md"})
        self.assertTrue((Path(said["backup"]) / "user_nature" / "rec_who.md").exists())
        self.assertEqual(self.store.nature_kinds(), {"rec_lesson": "work"})
        left = {p["statement"]: p["members"] for p in self.store.patterns()}
        self.assertEqual(left, {"mixed": ["rec_lesson"]})
        self.assertEqual(keep_only_lesson_natures(
            self.app.db, self.app.config, Path(self.app.library.root), self.internal), {})


class ANatureShowsAllItsExamplesTests(_Base):
    """A nature, clicked, shows every case it was seen in - each lesson it
    was learned from or linked to - and what it said before it was
    rewritten."""

    def _stage(self, task_id, summary, began, card_title=""):
        card_id = ""
        if card_title:
            card_id = self.store.add_card({"unit_id": task_id, "task_id": task_id,
                                           "title": card_title, "statement": "s"})["id"]
        return self.store.add_stage({
            "task_id": task_id, "kind": "evaluation", "summary": summary,
            "states": [], "began": began, "ended": began, "card_id": card_id,
            "deliverable": {"excerpt": f"out of {summary}",
                            "references": [{"location": f"C:/w/{summary}.png",
                                            "what": "the picture"}]},
            "work": {"decision": {"about": f"about {summary}"},
                     "references": [{"id": "r1", "location": f"D:/paper/{summary}.tex",
                                     "what": "the section"}]}})

    def _nature(self, history=()):
        """A nature as one written from two lessons was kept - written here, as the writing of natures from
        stages went, 2026-12-15: "删掉吧，work 运行也别读这个了"."""
        from personalized_agent.data_manage.library import USER_NATURE, Record
        first = self._stage("task-a", "first", "2026-09-01T10:00:00+00:00")
        second = self._stage("task-b", "second", "2026-09-20T10:00:00+00:00")
        third = self._stage("task-a", "third", "2026-09-10T10:00:00+00:00",
                            card_title="The figures print")
        place = {"id": "r1", "location": "C:/w/print.pdf", "what": "the print"}
        example = {"stage": first["id"], "at": "2026-09-01T10:00:00+00:00", "task_id": "task-a",
                   "said": "", "what": "the first figure, printed", "references": [place]}
        metadata = {"nature_kind": "work", "aspect": "evaluation",
                    "example": json.dumps({"what": example["what"], "said": "", "references": [place]}),
                    "examples": json.dumps([example]), "worded_examples": 1,
                    "stages": [first["id"], second["id"]], "written_by": "m (p)"}
        if history:
            metadata["history"] = json.dumps(list(history))
        record = self.app.library.write(Record(
            folder=USER_NATURE, title="Judges a figure by printing it", summary="prints it",
            body="prints it", references=[f"stage: {first['id']}", f"stage: {second['id']}"],
            source="experience", metadata=metadata))
        self.store.set_nature_kind(record.id, "work", {"model": "m", "provider": "p"})
        for stage in (first, second):
            _link(self.store, stage["id"], record.id)
        # A third lesson linked to it later, with no word in its record.
        _link(self.store, third["id"], record.id)
        return record, first, second, third

    def test_every_linked_lesson_is_an_example_newest_first(self) -> None:
        record, first, second, third = self._nature()
        said = self.experience.nature(record.id)
        self.assertEqual(said["examples_total"], 3)
        self.assertEqual([e["id"] for e in said["examples"]],
                         [second["id"], third["id"], first["id"]])
        by_id = {e["id"]: e for e in said["examples"]}
        own = by_id[first["id"]]
        # The record's own example goes with the lesson it was written from,
        # its place first.
        self.assertTrue(own["own_example"])
        self.assertEqual(own["what"], "the first figure, printed")
        self.assertEqual(own["locations"][0]["location"], "C:/w/print.pdf")
        self.assertIn("D:/paper/first.tex", [one["location"] for one in own["locations"]])
        self.assertIn("C:/w/first.png", [one["location"] for one in own["locations"]])
        # Which task and project it was in went with the old task grouping (2026-12-15): none named.
        self.assertEqual((own["task"], own["project"]), ("", ""))
        self.assertEqual(by_id[third["id"]]["title"], "The figures print")
        self.assertEqual(own["deliverable"], "out of first")
        self.assertEqual(own["began"][:10], "2026-09-01")
        other = by_id[second["id"]]
        self.assertFalse(other["own_example"])
        self.assertEqual(other["task"], "")
        self.assertEqual(other["title"], "about second")
        self.assertEqual(said["history"], [])

    def test_what_a_nature_said_before_is_shown_newest_first(self) -> None:
        # (Rewriting a nature in place went, 2026-12-15: "删掉吧，work 运行也别读这个了" - what one kept of
        # its earlier versions is still shown.)
        from personalized_agent.data_manage.library import USER_NATURE, Record
        other = self.app.library.write(Record(
            folder=USER_NATURE, title="Prints every figure", summary="s", source="experience"))
        record, *_ = self._nature(history=[
            {"at": "2026-09-01T10:00:00+00:00", "replaced_at": "2026-10-01T10:00:00+00:00",
             "title": "Judges a figure on paper", "why": "seen again", "run": "run_1",
             "merged_from": [other.id]},
            {"at": "2026-10-01T10:00:00+00:00", "replaced_at": "2026-10-02T10:00:00+00:00",
             "title": "Judges every figure on paper", "why": "reworded", "run": "run_2",
             "merged_from": []}])
        said = self.experience.nature(record.id)
        self.assertEqual([one["run"] for one in said["history"]], ["run_2", "run_1"])
        self.assertEqual(said["history"][1]["merged_from"],
                         [{"id": other.id, "title": "Prints every figure"}])


class WhatIsFoundIsWhatIsAskedAboutTests(_Base):
    """A past stage is handed over for what it says - its words first, its
    likenesses on top of them - and only when it says enough of it; the
    words a Chinese sentence is held together by match nothing; the user's
    ways of judging are found by their own words too; and a stage handed
    over already in a run gives way to one not seen."""

    def test_words_that_hold_a_sentence_together_match_nothing(self) -> None:
        from personalized_agent.heartbeat.experience.index import terms_of
        self.assertEqual(terms_of("早上可以这个每个最终"), ["早上"])
        # Nor is a pair made across one.
        self.assertNotIn("上可", terms_of("早上可以"))
        self.assertEqual(terms_of("我们需要做一个预约页面")[:3], ["预约", "约页", "页面"])
