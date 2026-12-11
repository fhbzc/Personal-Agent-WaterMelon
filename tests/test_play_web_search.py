"""PLAY'S CALLS THAT ASK FOR THE WEB REALLY SEARCH (the user, 2026-11-24: "修好").

They were sent with builtin_web=True and no web tool named, so the provider took the search away (no tool asked
for one) and each went out lean, answering from memory. Now each goes through playfind.web_invoke: the web tools
named, a client's own search used in their place and asked of the call's guard, each call's searches and pages
bounded - and the cache of a room's design and its look one system prompt, byte for byte.
"""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest import mock

from personalized_agent.agent import playfind
from personalized_agent.agent import playmuse as muse
from personalized_agent.models.base import ModelRequest, ToolCall
from personalized_agent.models.providers import claude_code_provider as cc
from personalized_agent.runtime.web_guard import WebGuard


class Asked:
    """A model that records each request and answers from a list in turn (the last answer again after)."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def invoke(self, request, role=""):
        self.asked.append((request, role))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return answer


def said(text, calls=()):
    return SimpleNamespace(text=text, tool_calls=list(calls), raw_content=text)


def pre(tool, **given):
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": given}


class ThePicturesSearchSearchesTests(unittest.TestCase):
    def test_the_find_names_the_web_tools_and_its_guard(self) -> None:
        models = Asked(said('{"choices": [{"url": "https://commons.example.org/a.png", "what": "a field"}]}'))
        playfind.find(models, "a melon field", "the field at dawn", [], [], card={"title": "Melon Patch"})
        request, role = models.asked[0]
        self.assertEqual(role, "fast_reply")
        self.assertTrue(request.builtin_web)
        self.assertEqual(sorted(tool.name for tool in request.tools), ["fetch_page", "web_search"])
        self.assertIsInstance(request.web_guard, WebGuard)
        self.assertTrue(callable(request.tool_runner))

    def test_through_claude_code_its_own_search_is_offered_held_to_the_hooks(self) -> None:
        """The request as web_invoke makes it, handed to Claude Code: not lean - its WebSearch and WebFetch not denied,
        each asked of the call's server by a hook; the app's own web tools not offered beside them."""
        from personalized_agent.common import children
        provider = cc.ClaudeCodeProvider()
        provider._resolve = lambda: ("cli", "claude", None)
        seen = []

        def capture(command, **_kw):
            seen.append(list(command))
            raise children.Ended("stopped by the test")

        class Through:
            def invoke(self, request, role=""):
                with mock.patch.object(provider, "executable", return_value="claude"), \
                        mock.patch.object(children, "run", side_effect=capture):
                    try:
                        provider.invoke(request, "opus")
                    except Exception:
                        pass
                return said("{}")

        playfind.web_invoke(Through(), ModelRequest(messages=[{"role": "user", "content": "a field"}],
                                                    system="find it", task="play_world_find"),
                            WebGuard(), "fast_reply")
        command = seen[0]
        self.assertNotIn("--tools=", command, "not lean: its own web tools are wanted")
        denied = command[command.index("--disallowed-tools") + 1:command.index("--strict-mcp-config")]
        self.assertNotIn("WebSearch", denied)
        self.assertNotIn("WebFetch", denied)
        self.assertIn("--settings", command, "each search and page asked of the guard by a hook")

    def test_each_call_searches_and_reads_a_few_times_at_most(self) -> None:
        guard = playfind._bounded(WebGuard())
        for _ in range(playfind.SEARCHES_MOST):
            self.assertEqual(guard.hook(pre("WebSearch", query="melon field painting"))["hookSpecificOutput"]
                             ["permissionDecision"], "allow")
        past = guard.hook(pre("WebSearch", query="melon field painting"))["hookSpecificOutput"]
        self.assertEqual(past["permissionDecision"], "deny")
        self.assertIn("answer now", past["permissionDecisionReason"])
        guard.know("https://museum.example.org/patch", "web")
        for _ in range(playfind.READS_MOST):
            self.assertEqual(guard.hook(pre("WebFetch", url="https://museum.example.org/patch"))
                             ["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertEqual(guard.hook(pre("WebFetch", url="https://museum.example.org/patch"))
                         ["hookSpecificOutput"]["permissionDecision"], "deny")
        # its own checks still hold within the bounds: a mail address never searched
        fresh = playfind._bounded(WebGuard())
        self.assertEqual(fresh.hook(pre("WebSearch", query="mail someone@example.org"))["hookSpecificOutput"]
                         ["permissionDecision"], "deny")
        # and after the call an address its search saw is still known (the picture read after)
        self.assertIsNone(guard.check_address("https://museum.example.org/patch"))

    def test_a_client_without_a_search_of_its_own_is_given_the_apps_in_a_few_rounds(self) -> None:
        searched = []
        with mock.patch("personalized_agent.agent.work.tools.search",
                        side_effect=lambda q: searched.append(q) or {"results": [
                            {"title": "Melon Field", "url": "https://commons.example.org/melon"}]}):
            models = Asked(said("", [ToolCall("c1", "web_search", {"query": "melon field painting"})]),
                           said('{"choices": []}'))
            response = playfind.web_invoke(models, ModelRequest(messages=[{"role": "user", "content": "x"}],
                                                                task="play_world_find"), WebGuard(), "fast_reply")
        self.assertEqual(searched, ["melon field painting"])
        self.assertEqual(response.text, '{"choices": []}')
        last = models.asked[-1][0].messages
        self.assertEqual(last[-1]["content"][0]["type"], "tool_result")
        self.assertIn("commons.example.org", last[-1]["content"][0]["content"])
        # never more rounds than its bound, a model that keeps asking
        endless = Asked(said("", [ToolCall("c", "web_search", {"query": "q"})]))
        with mock.patch("personalized_agent.agent.work.tools.search", return_value={"results": []}):
            playfind.web_invoke(endless, ModelRequest(messages=[{"role": "user", "content": "x"}]), WebGuard(), "")
        self.assertEqual(len(endless.asked), playfind.TOOL_ROUNDS + 1)
        with mock.patch("personalized_agent.agent.work.tools.search", return_value={"results": []}):
            runner = playfind.web_runner(playfind._bounded(WebGuard()))
            for _ in range(playfind.SEARCHES_MOST):
                self.assertNotIn("error", runner("web_search", {"query": "a public thing"}))
            self.assertIn("answer now", runner("web_search", {"query": "a public thing"})["error"])


class ARoomsLookGivesItsChangesTests(unittest.TestCase):
    DESIGN = {"idea": "a quiet study", "floor_material": "oak", "legend": {"A": {"kind": "desk", "name": "Desk"},
                                                                           "B": {"kind": "lamp", "name": "Lamp"}},
              "floor": ["AA..", "...."], "wall": [{"kind": "clock", "x": 1}], "on": [], "hang": []}

    def test_its_changes_laid_over_the_design(self) -> None:
        looked = {"looked": "a rug, the lamp moved", "floor": ["AA.B", "CC.."], "legend": {"C": {"kind": "rug"}}}
        merged = muse.with_look(self.DESIGN, looked)
        self.assertEqual(merged["floor"], ["AA.B", "CC.."])
        self.assertEqual(sorted(merged["legend"]), ["A", "B", "C"])
        self.assertEqual(merged["wall"], self.DESIGN["wall"], "what it did not give kept")
        self.assertEqual(merged["looked"], "a rug, the lamp moved")

    def test_anything_may_be_changed_a_letter_taken_away_and_nothing_kept_as_it_is(self) -> None:
        merged = muse.with_look(self.DESIGN, {"legend": {"B": None}, "idea": "a brighter study", "wall": []})
        self.assertEqual(sorted(merged["legend"]), ["A"])
        self.assertEqual((merged["idea"], merged["wall"]), ("a brighter study", []))
        self.assertEqual(muse.with_look(self.DESIGN, {"ok": True, "looked": "it holds"}),
                         {**self.DESIGN, "looked": "it holds"})
        self.assertEqual(muse.with_look(self.DESIGN, {}), self.DESIGN, "a look that said nothing: the design")
        whole = {**self.DESIGN, "floor": ["A...", "...."], "looked": "given whole"}
        self.assertEqual(muse.with_look(self.DESIGN, whole)["floor"], ["A...", "...."], "given whole: read the same")
        self.assertIn("GIVING ONLY WHAT YOU CHANGE", muse.ROOM_LOOK_SYSTEM)
        self.assertIn('{"ok": true', muse.ROOM_LOOK_SYSTEM)


if __name__ == "__main__":
    unittest.main()
