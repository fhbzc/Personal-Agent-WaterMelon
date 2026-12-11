"""CARDS NO LONGER NEEDED, TAKEN AWAY (the user, 2026-12-01: a Firefox card left waiting after the same upload went by
another - its work wrote "not needed" and could not take it away; "给工作一个撤回自己待批卡的工具 ... 这个要的"; "这两个"):
the work withdraws its own card with why; an upload done by one card lets go the others waiting for the same file; a
work truly over - its thing done or closed, or let go as not needed - lets go its cards. A run that only paused keeps
them: an approval wakes it (the user, 2026-11-30)."""
from __future__ import annotations

import inspect
import unittest

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.common.action_requests import EXPIRED, PENDING, USED, ActionRequests


def _sent(sha: str):
    return [{"path": "C:/made/up/tide-1.0.zip", "size": 10, "sha256": sha}]


class TheCardsLetGoTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.requests = ActionRequests(self.agent.app.db)

    def _card(self, what, run="run_tide", sha="", print_of=""):
        return self.requests.request("publish", what, "Tide release", "Uploads it once", site="https://store.example",
                                     account="Store", run=run, project="work_tide", fingerprint_of=print_of or what,
                                     sent=_sent(sha) if sha else None)

    def test_the_work_withdraws_its_own_card_with_why(self) -> None:
        mine, other = self._card("Upload tide 1.0"), self._card("Upload pier 2.0", run="run_pier")
        other_project = self.requests.request("publish", "Upload moon 3.0", "Moon", "Once", run="run_moon",
                                              project="work_moon")
        self.assertIsNone(self.requests.withdraw(other_project["id"], "not mine", run="run_tide", project="work_tide"))
        said = self.requests.withdraw(mine["id"], "done by another card", run="run_tide")
        self.assertEqual(said["status"], EXPIRED)
        self.assertIn("withdrawn by its work: done by another card", said["note"])
        self.assertEqual(self.requests.get(other["id"])["status"], PENDING)
        self.assertIsNone(self.requests.withdraw(mine["id"], "again", run="run_tide"), "only one still waiting")

    def test_an_upload_done_lets_go_those_waiting_for_the_same_file(self) -> None:
        approved = self._card("Upload tide 1.0 by its slug", sha="aa11")
        same_file = self._card("Upload tide 1.0 by its id", sha="aa11")
        other_file = self._card("Upload tide 1.1", sha="bb22")
        self.requests.answer_by_click(approved["id"], True)
        used = self.requests.use(approved["id"], kind="publish", made_print=approved["fingerprint"])
        self.assertEqual(used["status"], USED)
        gone = self.requests.get(same_file["id"])
        self.assertEqual(gone["status"], EXPIRED)
        self.assertIn(f"done by another card ({approved['id']})", gone["note"])
        self.assertEqual(self.requests.get(other_file["id"])["status"], PENDING, "another file still asked")

    def test_a_work_over_lets_go_its_cards_a_paused_one_keeps_them(self) -> None:
        mine, other = self._card("Upload tide 1.0"), self._card("Upload pier 2.0", run="run_pier")
        self.assertEqual(self.requests.void_of_runs(["run_tide"], "its work is over"), [mine["id"]])
        self.assertEqual(self.requests.get(other["id"])["status"], PENDING)

    def test_wired_to_the_thing_ending_the_let_go_and_the_work_tools(self) -> None:
        from personalized_agent import app as app_module
        from personalized_agent.agent.work import runner, tools
        source = inspect.getsource(app_module)
        self.assertIn('if status in ("done", "closed"):', source)
        self.assertIn("self._void_cards_of_thing(thing_id", source)
        self.assertIn('store.void_of_runs([run_id], f"its work was let go', inspect.getsource(runner.WorkRuns.let_go))
        self.assertIn('ToolSpec("withdraw_action_request", WITHDRAW_ACTION', inspect.getsource(tools))
        self.assertIn("never leave it for the user to decline", tools.WITHDRAW_ACTION)

    def test_the_thing_done_lets_go_its_runs_cards(self) -> None:
        app = self.agent.app
        card = app.action_requests.request("publish", "Upload tide 1.0", "Tide", "Once", run="run_tide_thing",
                                           project="work_tide")
        from unittest import mock
        sessions = mock.Mock()
        sessions.get = lambda thing: {"run": "run_tide_thing", "runs": []} if thing == "th_tide" else None
        patcher = mock.patch.object(app.work_stage, "sessions", sessions)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.assertEqual(app._void_cards_of_thing("th_tide", "its work is over - the thing was done"), [card["id"]])
        self.assertIn("the thing was done", app.action_requests.get(card["id"])["note"])


if __name__ == "__main__":
    unittest.main()
