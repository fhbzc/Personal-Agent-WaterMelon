"""THE EXAMPLE LIBRARY, SEARCHED BY THE MODEL ITSELF (the user, 2026-12-13):

- "允许一个字段有多个item, search的时候任意一个命中都算": a tag field holds one value or several; any one in a group asked counts.
- "categorical的search作为filter, 然后根据自由描述match高低打分": the fields asked keep only the entries in their groups; the
  free words rank what is kept by BM25 over the title and every tag; a tie broken by the tier, the user's own first.
- "filter空了就空了": nothing kept, nothing given. "就让模型指定返回几个吧（有默认比如10个之类)": `most`, 10 by default.
- "甩grouping更好（搜索的时候要告诉他现在已有的取值）": after the update's tagging one large-model call puts the values no
  group holds into groups - never renaming one there - and find_examples' description lists each field's groups.
- Claude Code's and Codex's own memory files are not the user's documents.

Everyone and everything here is made up; the model is a stand-in."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.learning import examples as ex
from personalized_agent.learning.examples import ExampleLibrary, tag_values, value_key
from personalized_agent.models.base import ModelResponse


def _entry(ident, title, tier="user", at="2026-10-01", **tags):
    return {"id": ident, "key": f"message:{ident}", "kind": "message", "store": "none", "ident": ident,
            "title": title, "tier": tier, "at": at, "tags": tags}


class _Grouper:
    """The grouping step's stand-in model: each new value put in the group `rule` gives it."""

    def __init__(self, rule):
        self.rule, self.asked = rule, []

    def invoke(self, request, role=""):
        self.asked.append((request, role))
        fields = json.loads(request.messages[0]["content"])["fields"]
        return ModelResponse(text=json.dumps({"groups": {
            field: {value: self.rule(field, value) for value in one["new_values"]} for field, one in fields.items()}}))


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="example-search-"))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def library(self, entries, groups=None, models=None, name="examples") -> ExampleLibrary:
        library = ExampleLibrary(None, None, models, self.dir / name)
        library.folder.mkdir(parents=True, exist_ok=True)
        index = {"entries": {one["id"]: one for one in entries}, "removed": {}, "pointed": {}}
        if groups is not None:
            index["groups"] = groups
        library.path.write_text(json.dumps(index), encoding="utf-8")
        return library


class TheValuesTests(unittest.TestCase):

    def test_a_field_holds_one_value_or_several(self) -> None:
        self.assertEqual(tag_values("Letter"), ["letter"])
        self.assertEqual(tag_values(["Letter", "letter ", "Reference  letter", ""]), ["letter", "reference letter"])
        self.assertEqual(len(tag_values([f"v{n}" for n in range(9)])), ex.MOST_VALUES)
        self.assertEqual(tag_values(None), [])

    def test_a_values_key_is_its_plain_form(self) -> None:
        self.assertEqual(value_key("The Letters"), "letter")
        self.assertEqual(value_key("an  Admissions committee"), "admission committee")


class FindTests(_Base):

    def setUp(self) -> None:
        super().setUp()
        self.lib = self.library([
            _entry("ex_letter", "a recommendation letter for a visiting student", content_type=["recommendation letter"],
                   audience=["admissions committee", "graduate school"]),
            _entry("ex_notes", "notes from the harbour meeting", content_type=["notes"], audience=["the team"]),
            _entry("ex_ref", "a reference letter for a lab assistant", tier="online",
                   content_type=["reference letter"], audience=["employer"]),
            _entry("ex_ref2", "a reference letter for a former intern", tier="user", at="2026-09-01",
                   content_type=["reference letter"], audience=["employer"])],
            groups={"content_type": {"recommendation letter": "letter of recommendation",
                                     "reference letter": "letter of recommendation", "note": "notes",
                                     "letter of recommendation": "letter of recommendation"}})

    def ids(self, **kwargs):
        return [one["id"] for one in self.lib.find(**kwargs)]

    def test_a_field_is_a_filter_any_value_in_a_group_asked_counts(self) -> None:
        self.assertEqual(set(self.ids(fields={"content_type": ["letter of recommendation"]})),
                         {"ex_letter", "ex_ref", "ex_ref2"})
        self.assertEqual(self.ids(fields={"audience": ["graduate school"]}), ["ex_letter"], "its second value counts")
        self.assertEqual(set(self.ids(fields={"content_type": ["notes", "letter of recommendation"]})),
                         {"ex_letter", "ex_notes", "ex_ref", "ex_ref2"}, "several groups in a field: any of them")
        self.assertEqual(self.ids(fields={"content_type": ["reference letter"], "audience": ["the team"]}), [],
                         "every field asked must hold")

    def test_a_raw_value_asked_finds_its_group(self) -> None:
        self.assertEqual(set(self.ids(fields={"content_type": ["Reference letters"]})),
                         {"ex_letter", "ex_ref", "ex_ref2"})

    def test_an_empty_filter_gives_nothing(self) -> None:
        self.assertEqual(self.ids(about="a recommendation letter", fields={"content_type": ["poster"]}), [],
                         "filter空了就空了 - nothing else in its place")

    def test_the_words_rank_what_is_kept_and_a_tie_goes_to_the_users_own(self) -> None:
        got = self.ids(about="reference letter for a lab assistant", fields={"content_type": ["letter of recommendation"]})
        self.assertEqual(got[0], "ex_ref", "the best words first, though online")
        tied = self.ids(about="employer", fields={"content_type": ["letter of recommendation"]})
        self.assertEqual(tied[:2], ["ex_ref2", "ex_ref"], "the same score: the user's own before an online find")
        self.assertEqual(tied[-1], "ex_letter")

    def test_words_alone_find_only_those_they_match(self) -> None:
        self.assertEqual(self.ids(about="harbour meeting"), ["ex_notes"])
        self.assertEqual(self.ids(about="zzz qqq"), [])
        self.assertEqual(self.ids(), [], "nothing asked, nothing given")

    def test_most_ten_by_default_and_each_with_its_groups(self) -> None:
        many = self.library([_entry(f"ex_{n:02d}", f"a weekly note {n}", content_type=["notes"]) for n in range(14)],
                            name="many")
        self.assertEqual(len(many.find(fields={"content_type": ["notes"]})), ex.FIND_DEFAULT)
        self.assertEqual(len(many.find(fields={"content_type": ["notes"]}, most=3)), 3)
        self.assertEqual(len(many.find(fields={"content_type": ["notes"]}, most=999)), 14)
        shown = self.lib.find(fields={"content_type": ["notes"]})[0]
        self.assertEqual(shown["groups"]["content_type"], ["notes"])

    def test_a_tag_kept_as_a_string_before_still_counts(self) -> None:
        old = self.library([_entry("ex_old", "an old letter", content_type="reference letter")], name="old")
        self.assertEqual([one["id"] for one in old.find(fields={"content_type": ["reference letter"]})], ["ex_old"])


class GroupingTests(_Base):

    def test_one_large_call_for_the_new_values_only_and_nothing_renamed(self) -> None:
        model = _Grouper(lambda field, value: "letter of recommendation" if "letter" in value else value)
        lib = self.library([
            _entry("ex_a", "a", content_type=["reference letter"], audience=["employer"]),
            _entry("ex_b", "b", content_type=["recommendation letter", "notes"])],
            groups={"content_type": {"reference letter": "references"}}, models=model)
        said = lib.regroup()
        self.assertTrue(said["called"])
        request, role = model.asked[0]
        self.assertEqual((request.task, role), (ex.GROUP_TASK, ex.GROUP_ROLE))
        self.assertEqual(request.system, ex.GROUP_SYSTEM)
        sent = json.loads(request.messages[0]["content"])["fields"]
        self.assertEqual(sorted(sent["content_type"]["new_values"]), ["note", "recommendation letter"])
        self.assertEqual(sent["content_type"]["groups"], {"references": ["reference letter"]}, "the groups so far")
        groups = lib.groups()
        self.assertEqual(groups["content_type"]["reference letter"], "references", "one there never changed")
        self.assertEqual(groups["content_type"]["recommendation letter"], "letter of recommendation")
        self.assertEqual(groups["audience"]["employer"], "employer")
        self.assertEqual(lib.ungrouped(), {})
        self.assertFalse(lib.regroup()["called"], "no new value: no call")

    def test_the_update_groups_right_after_its_tagging(self) -> None:
        lib = self.library([_entry("ex_a", "a", content_type=["notes"])], models=_Grouper(lambda f, v: v))
        with mock.patch.object(ExampleLibrary, "_candidates", return_value=[]), \
                mock.patch.object(ExampleLibrary, "recheck", return_value={}):
            said = lib.update()
        self.assertTrue(said["groups"]["called"])
        self.assertEqual(lib.groups()["content_type"]["note"], "note")

    def test_a_failed_call_keeps_nothing(self) -> None:
        class _Broken:
            def invoke(self, request, role=""):
                return ModelResponse(text="not json")
        lib = self.library([_entry("ex_a", "a", content_type=["notes"])], models=_Broken())
        said = lib.regroup()
        self.assertTrue(said["failed"])
        self.assertEqual(lib.groups()["content_type"], {})

    def test_the_vocabulary_counts_entries_by_group(self) -> None:
        lib = self.library([_entry("ex_a", "a", content_type=["reference letter"]),
                            _entry("ex_b", "b", content_type=["recommendation letter"]),
                            _entry("ex_c", "c", content_type=["notes"])],
                           groups={"content_type": {"reference letter": "letters", "recommendation letter": "letters"}})
        self.assertEqual(lib.vocabulary()["content_type"], [("letters", 2), ("note", 1)])


class TheToolTests(_Base):

    def tools(self, library):
        from personalized_agent.agent.work.tools import WorkTools
        tools = WorkTools.__new__(WorkTools)
        tools.examples = library.finder("")
        return tools

    def test_the_description_lists_each_fields_groups(self) -> None:
        from personalized_agent.agent.work.tools import FIND_EXAMPLES_WORDS
        lib = self.library([_entry("ex_a", "a", content_type=["reference letter"], audience=["employer"])],
                           groups={"content_type": {"reference letter": "letters"}})
        told = self.tools(lib)._examples_told()
        self.assertIn("- content_type (what it is): letters (1)", told)
        self.assertIn("- audience (who it is for): employer (1)", told)
        self.assertIn("When you make a deliverable", FIND_EXAMPLES_WORDS)
        self.assertIn("one or two fields", FIND_EXAMPLES_WORDS)

    def test_the_tool_searches_by_its_fields_and_words(self) -> None:
        from personalized_agent.agent.work.tools import WorkTools
        lib = self.library([_entry("ex_a", "a reference letter", content_type=["reference letter"]),
                            _entry("ex_b", "harbour notes", content_type=["notes"])])
        tools = self.tools(lib)
        said = WorkTools.find_examples(tools, {"content_type": ["reference letter"], "about": "a letter"})
        self.assertEqual([one["id"] for one in said["examples"]], ["ex_a"])
        said = WorkTools.find_examples(tools, {"content_type": ["poster"], "about": "a letter"})
        self.assertEqual(said["examples"], [])
        self.assertIn("web_search", said["said"])
        self.assertIn("error", WorkTools.find_examples(tools, {}))


class TheAgentsOwnFilesTests(unittest.TestCase):

    def test_claude_codes_and_codexs_own_places_are_not_the_users(self) -> None:
        home = Path(tempfile.mkdtemp(prefix="agents-home-"))
        self.addCleanup(shutil.rmtree, home, True)
        with mock.patch("personalized_agent.learning.records.claude_home", return_value=home / ".claude"), \
                mock.patch("personalized_agent.learning.records.codex_home", return_value=home / ".codex"):
            self.assertTrue(ex.agents_own_place(home / ".claude" / "projects" / "p" / "memory" / "notes.md"))
            self.assertTrue(ex.agents_own_place(home / ".codex" / "memories" / "a.md"))
            self.assertFalse(ex.agents_own_place(home / "Documents" / "letter.md"))


class ChatHasTheToolTests(unittest.TestCase):
    """The user, 2026-12-14 ("可以的"): the chat looks for references too - the work's own find_examples, its groups
    told as they stand at each turn, and the chat told to look when it writes something to be delivered."""

    def test_the_groups_told_as_they_stand_at_each_turn(self) -> None:
        from personalized_agent.agent.core.tools import ToolRegistry
        from personalized_agent.agent.work.tools import (FIND_EXAMPLES_WORDS, examples_groups_told, find_examples_in,
                                                         find_examples_schema)
        from personalized_agent.models.base import ToolSpec
        groups = {"content_type": [("cover letter", 3)]}
        library = SimpleNamespace(vocabulary=lambda: groups,
                                  find=lambda about, most, fields: [{"id": "ex1", "about": about, "most": most}],
                                  open=lambda ident: {"id": ident, "text": "abc"})
        tools = ToolRegistry()
        tools.add(ToolSpec("find_examples", FIND_EXAMPLES_WORDS, find_examples_schema()),
                  lambda args: find_examples_in(library, args), answers_for_itself=True,
                  told=lambda: examples_groups_told(library))
        [spec] = tools.specs
        self.assertTrue(spec.description.startswith(FIND_EXAMPLES_WORDS))
        self.assertIn("- content_type (what it is): cover letter (3)", spec.description)
        groups["content_type"] = [("review report", 1)]
        self.assertIn("review report (1)", tools.specs[0].description, "read again at the next turn")
        said = tools.call("find_examples", {"about": "comments on a paper for a journal"})
        self.assertEqual(said["examples"][0]["about"], "comments on a paper for a journal")
        self.assertEqual(tools.call("find_examples", {"open": "ex1"})["text"], "abc")
        self.assertIn("error", tools.call("find_examples", {}))

    def test_the_chat_is_told_to_look(self) -> None:
        from personalized_agent.agent.core import agent_core
        prompt = " ".join(agent_core.SYSTEM_PROMPT.split())
        self.assertIn("REFERENCES, WHEN YOU WRITE SOMETHING TO BE DELIVERED", prompt)
        self.assertIn("`find_examples`", prompt)
        self.assertIn("None found: write it anyway.", prompt)


if __name__ == "__main__":
    unittest.main()
