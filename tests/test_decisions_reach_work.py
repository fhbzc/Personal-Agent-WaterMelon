"""What the user decides reaches the work; commands run as the user with their own sign-ins; one card a site; what
comes while the agent has the screen (the user, 2026-11-29: "拒绝或者不拒绝应该都会wake"; "新审批'用你的登录替你执行' ...
可以的"; "允许用户把这个命令添加进permanent allow"; "和这次操作有关的通知可以弹 ... 在操作session内类似confirm的形式"; "操作结束之后
这些还是要在chat上正常弹出的"). Everything here is made up - the repositories, the sites (.example) - and no command is
really run: the runner is stood in for."""

from __future__ import annotations

import tempfile
import threading
import time
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import ROOT, TemporaryAgent

from personalized_agent.common import local_commands as lc
from personalized_agent.common.action_requests import (APPROVED, DECLINED, EXPIRED, PENDING, USED, ActionRequestError,
                                                       ActionRequests, domain_of)


class _Config(dict):
    def set(self, key, value):
        self[key] = value


class _Request(dict):
    def __init__(self, body, ident=""):
        super().__init__(body)
        self.params = {"id": ident}

    def require(self, key):
        return self[key]


class TheCommandsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.folder, ignore_errors=True))

    def test_only_git_and_gh_and_never_what_reads_or_ends_a_sign_in(self) -> None:
        for argv in (["git", "push", "--force", "origin", "main"], ["git", "push", "origin", ":old"],
                     ["git", "push", "origin", "+main"], ["git", "config", "credential.helper"],
                     ["git", "credential", "fill"], ["gh", "auth", "token"], ["gh", "secret", "list"],
                     ["gh", "repo", "delete", "harbour/tides"], ["gh", "repo", "edit", "--visibility", "public"],
                     ["gh", "api", "repos/harbour/tides/hooks"], ["python", "-c", "print(1)"], ["cmd", "/c", "dir"]):
            self.assertTrue(lc.refusal(argv), argv)
        for argv in (["git", "push", "origin", "main"], ["git", "status"],
                     ["gh", "api", "-X", "POST", "repos/harbour/tides/pages", "-f", "source[branch]=main"]):
            self.assertEqual(lc.refusal(argv), "", argv)
        self.assertTrue(lc.deletes(["gh", "api", "-X", "DELETE", "repos/harbour/tides/pages"]))
        self.assertTrue(lc.deletes(["git", "branch", "-D", "old"]))
        self.assertFalse(lc.deletes(["git", "push", "origin", "main"]))
        with self.assertRaisesRegex(lc.CommandError, "never one string"):
            lc.checked(["git push origin main"], self.folder)
        with self.assertRaisesRegex(lc.CommandError, "folder"):
            lc.checked([["git", "status"]], str(Path(self.folder) / "nowhere"))
        with self.assertRaisesRegex(lc.CommandError, "agent's own data"):
            lc.checked([["git", "status"]], self.folder, forbidden=[str(Path(self.folder).parent)])

    def test_a_rule_is_one_exact_command_in_one_folder_never_one_that_deletes(self) -> None:
        config = _Config()
        push = ["git", "push", "origin", "main"]
        self.assertFalse(lc.allowed(config, push, self.folder))
        self.assertTrue(lc.add_rule(config, push, self.folder, why="Publish the privacy page"))
        self.assertTrue(lc.allowed(config, push, self.folder))
        self.assertFalse(lc.allowed(config, ["git", "push", "origin", "other"], self.folder))
        self.assertFalse(lc.allowed(config, push, tempfile.gettempdir()))
        self.assertFalse(lc.add_rule(config, ["git", "branch", "-D", "old"], self.folder))
        self.assertTrue(lc.remove_rule(config, 0))
        self.assertFalse(lc.allowed(config, push, self.folder))

    def test_what_it_printed_with_any_token_covered_and_no_prompt_waited_for(self) -> None:
        ran = []

        def fake(argv, **kw):
            ran.append((argv, kw))
            return SimpleNamespace(returncode=0 if len(ran) == 1 else 1,
                                   stdout="pushed with ghp_" + "a" * 36, stderr="")
        with mock.patch.object(lc.shutil, "which", side_effect=lambda name: f"/bin/{name}"), \
                mock.patch.object(lc.subprocess, "run", side_effect=fake):
            result = lc.run([["git", "push", "origin", "main"], ["gh", "api", "repos/h/t/pages"],
                             ["git", "status"]], self.folder)
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["steps"]), 2, "the first that fails ends it")
        self.assertIn("[covered]", result["steps"][0]["out"])
        self.assertNotIn("ghp_", result["steps"][0]["out"])
        self.assertEqual(ran[0][1]["env"]["GIT_TERMINAL_PROMPT"], "0")
        self.assertIs(ran[0][1]["stdin"], lc.subprocess.DEVNULL)


class TheCardsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.requests = ActionRequests(self.agent.app.db)
        self.folder = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.folder, ignore_errors=True))

    def test_one_card_a_site_its_why_the_newest(self) -> None:
        """2026-11-29: github.com and api.github.com, asked by the same work, were two cards."""
        self.assertEqual(domain_of("api.github.com"), "github.com")
        self.assertEqual(domain_of("www.tides.co.uk"), "tides.co.uk")
        one = self.requests.request_account("https://github.com", "Publish the page", account_kind="api_token",
                                            run="run_a")
        two = self.requests.request_account("https://api.github.com", "Publish the page and open Pages",
                                            account_kind="api_token", run="run_a")
        self.assertEqual(one["id"], two["id"])
        self.assertEqual(two["why"], "Publish the page and open Pages")
        self.assertEqual(len(self.requests.pending()), 1)

    def test_commands_on_a_card_once_run_and_kept_and_a_rules_run_kept_too(self) -> None:
        argvs = [["git", "push", "origin", "main"]]
        one = self.requests.request_command(argvs, self.folder, "Push the privacy page", "For the Branding page",
                                            run="run_a", project="work_a")
        self.assertEqual((one["kind"], one["status"]), ("command", PENDING))
        self.assertEqual(one["asks"]["shown"], ["git push origin main"])
        self.assertIn("as you", one["does"])
        again = self.requests.request_command(argvs, self.folder, "Push the privacy page", "For the Branding page")
        self.assertEqual(again["id"], one["id"], "the one like it waiting")
        with self.assertRaisesRegex(ActionRequestError, "force"):
            self.requests.request_command([["git", "push", "-f", "origin", "main"]], self.folder, "Push", "why")
        with self.assertRaisesRegex(ActionRequestError, "with their words"):
            self.requests.request("command", "Push", "why", "does")
        self.requests.answer_by_click(one["id"], True)
        ran = self.requests.command_ran(one["id"], {"ok": True, "steps": [{"command": "git push", "code": 0,
                                                                           "out": "done"}]})
        self.assertEqual(ran["status"], USED)
        self.assertTrue(ran["asks"]["result"]["ok"])
        kept = self.requests.command_ran_by_rule(argvs, self.folder, "Push again", "why", {"ok": True, "steps": []})
        self.assertEqual((kept["status"], kept["asks"]["by_rule"]), (USED, True))

    def test_a_declines_words_kept_and_what_was_decided_shown_to_the_work(self) -> None:
        one = self.requests.request_account("https://forum.harbour.example", "Read the board", run="run_a",
                                            project="work_a")
        done = self.requests.answer_by_click(one["id"], False, "Use the computer's own sign-in, then ask me again")
        self.assertEqual(done["status"], DECLINED)
        self.assertIn("their words: Use the computer's own sign-in", done["note"])
        decided = self.requests.decided_for("work_a")
        self.assertEqual([row["id"] for row in decided], [one["id"]])
        self.assertEqual(self.requests.decided_for("", run="run_a")[0]["id"], one["id"])

    def test_run_out_unanswered_its_work_told(self) -> None:
        told = []
        clock = SimpleNamespace(at=None)
        from datetime import datetime, timezone
        clock.at = datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc)
        requests = ActionRequests(self.agent.app.db, now=lambda: clock.at)
        requests.on_expired = told.append
        one = requests.request("publish", "Publish the page", "For the Branding page", "It goes live", run="run_a")
        clock.at += timedelta(hours=25)
        requests.pending()
        self.assertEqual([row["id"] for row in told], [one["id"]])
        self.assertEqual(told[0]["status"], EXPIRED)


class TheWorkIsToldTests(unittest.TestCase):
    """"拒绝或者不拒绝应该都会wake"."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.carried, self.resumed = [], []
        mock.patch.object(self.app.work, "run_going", return_value=False).start()
        mock.patch.object(self.app, "_carry_on_work", side_effect=lambda *a: self.carried.append(a)).start()
        self.addCleanup(mock.patch.stopall)
        self.folder = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.folder, ignore_errors=True))

    def _route(self, path, ident, body):
        from personalized_agent.api.routes import build_routes
        return build_routes(self.app)[("POST", path)](_Request(body, ident))

    def test_a_declined_account_card_carries_its_work_on_with_the_users_words(self) -> None:
        one = self.app.action_requests.request_account("https://github.com", "Publish", account_kind="api_token",
                                                       run="run_paused", project_title="Privacy page")
        self._route("/api/action-requests/<id>/decline", one["id"],
                    {"words": "Use run_with_my_login with the computer's own GitHub sign-in, then ask me again"})
        self.assertEqual(len(self.carried), 1)
        run, said, title = self.carried[0]
        self.assertEqual((run, title), ("run_paused", "Privacy page"))
        self.assertIn("THEY DECLINED IT", said)
        self.assertIn("THEIR WORDS WITH IT - DO WHAT THEY SAY: Use run_with_my_login", said)

    def test_a_paused_run_goes_on_where_it_stopped_and_a_going_one_hears_it_itself(self) -> None:
        with mock.patch.object(self.app.work, "run", return_value={"status": "waiting for you", "unit_id": "u"}), \
                mock.patch.object(self.app.experience, "unit", return_value={"id": "u"}), \
                mock.patch.object(self.app.work, "continue_run", create=True,
                                  side_effect=lambda run, unit, **k: self.resumed.append((run, k)) or {"run": run}):
            said = self.app._decided_for_work({"run": "run_w"}, "THEY DECLINED IT")
        self.assertEqual(said, "resumed")
        self.assertEqual(self.resumed[0][1]["instruction"], "THEY DECLINED IT")
        with mock.patch.object(self.app.work, "run_going", return_value=True):
            self.assertEqual(self.app._decided_for_work({"run": "run_g"}, "words"), "going")

    def test_a_skipped_question_of_a_run_that_ended_carries_it_on(self) -> None:
        with mock.patch.object(self.app.work, "run", return_value={"status": "done"}):
            self.app._work_question_skipped({"run": "run_done", "question": "Which repository?", "title": "Pages"})
        self.assertIn("THEY SKIPPED IT - NOT NEEDED", self.carried[0][1])

    def test_approved_commands_run_once_and_always_allowed_when_ticked(self) -> None:
        argvs = [["git", "push", "origin", "main"]]
        one = self.app.action_requests.request_command(argvs, self.folder, "Push the privacy page", "Branding",
                                                       run="run_paused")
        ran = []
        with mock.patch.object(self.app, "run_as_user",
                               side_effect=lambda commands, folder: ran.append((commands, folder))
                               or {"ok": True, "steps": [{"command": "git push origin main", "code": 0,
                                                          "out": "main -> main"}]}):
            self._route("/api/action-requests/<id>/approve", one["id"], {"always": True})
            for _ in range(100):
                if self.carried:
                    break
                time.sleep(0.02)
        self.assertEqual(ran, [(argvs, str(Path(self.folder).resolve()))])
        self.assertEqual(self.app.action_requests.get(one["id"])["status"], USED)
        self.assertIn("main -> main", self.carried[0][1])
        self.assertTrue(lc.allowed(self.app.config, argvs[0], str(Path(self.folder).resolve())))
        from personalized_agent.api.routes import build_routes
        listed = build_routes(self.app)[("GET", "/api/command-rules")]({})["rules"]
        self.assertEqual([one["command"] for one in listed], ["git push origin main"])

    def test_not_needed_on_a_work_card_ends_its_paused_run(self) -> None:
        store = self.app.work_activity
        card = store.add({"work": "Privacy page", "needs": "answer", "told": "card", "title": "Which repository?",
                          "run": "run_paused"})
        with mock.patch.object(self.app.work, "let_go", create=True, return_value=True) as let_go:
            self.app.chat_work.act(card["id"], "not_needed")
        let_go.assert_called_once_with("run_paused", "the user said it is not needed")


class TheWorksToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        from personalized_agent.agent.work.tools import WorkTools
        experience = self.app.experience
        unit = experience.unit(experience.store.create_work_project("Harbour release")["unit_id"])
        folder = self.app.work.folder_of(unit)
        folder.mkdir(parents=True, exist_ok=True)
        self.tools = WorkTools(self.app.work._runtime(unit, folder), log=lambda *a: None)
        self.tools.action_requests = self.app.action_requests
        self.tools.run_id = "run_tide"
        self.tools.asked_for = {"project": "work_harbour", "title": "Harbour release"}
        self.ran = []
        self.tools.run_as_user = lambda commands, where: self.ran.append(commands) or {"ok": True, "steps": []}
        self.tools.command_rules_config = self.config = _Config()
        self.repo = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.repo, ignore_errors=True))
        patcher = mock.patch("personalized_agent.agent.work.tools.ACTION_LOOK_SECONDS", 0.02)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_card_waited_for_or_at_once_by_the_users_rule(self) -> None:
        names = {one.name for one in self.tools.specs()} if hasattr(self.tools, "specs") else set()
        args = {"commands": [["git", "push", "origin", "main"]], "folder": self.repo, "what": "Push the page",
                "why": "Branding", "wait_minutes": 0}
        said = self.tools.call("run_with_my_login", args)
        self.assertEqual(said["status"], PENDING)
        self.assertEqual(self.ran, [], "nothing run before the click")
        # The click, and its run - by the application.
        def approve_and_run():
            time.sleep(0.1)
            self.app.action_requests.answer_by_click(said["id"], True)
            time.sleep(0.1)
            self.app.action_requests.command_ran(said["id"], {"ok": True, "steps": [{"command": "git push", "code": 0,
                                                                                    "out": "ok"}]})
        threading.Thread(target=approve_and_run, daemon=True).start()
        done = self.tools.call("run_with_my_login", {"id": said["id"], "wait_minutes": 0.1})
        self.assertEqual((done["status"], done["ok"]), ("ran", True))
        # Always allowed: at once, kept.
        lc.add_rule(self.config, ["git", "push", "origin", "main"], str(Path(self.repo).resolve()))
        quick = self.tools.call("run_with_my_login", args)
        self.assertEqual((quick["status"], quick["by"]), ("ran", "the user's rule - always allowed"))
        self.assertEqual(self.ran, [[["git", "push", "origin", "main"]]])
        self.assertEqual(self.app.action_requests.get(quick["id"])["status"], USED)
        refused = self.tools.call("run_with_my_login", dict(args, commands=[["gh", "auth", "token"]]))
        self.assertIn("never run so", refused["error"])

    def test_a_later_run_is_shown_what_the_user_decided(self) -> None:
        from personalized_agent.agent.work.runner import asked_open_text
        one = self.app.action_requests.request_account("https://github.com", "Publish", account_kind="api_token",
                                                       project="work_harbour", run="run_old")
        self.app.action_requests.answer_by_click(one["id"], False, "ask again with run_with_my_login")
        text = asked_open_text(self.tools)
        self.assertIn("WHAT THE USER ALREADY DECIDED", text)
        self.assertIn("DECLINED", text)
        self.assertIn('their words: "ask again with run_with_my_login"', text)

    def test_the_reviewer_takes_it_for_publishing(self) -> None:
        from personalized_agent.agent.work_stage.reviewer import outside_kind
        self.assertEqual(outside_kind("run_with_my_login", {"commands": [["git", "push"]]}), "publish")
        self.assertEqual(outside_kind("run_with_my_login", {"id": "areq_1"}), "")


class WhileTheAgentHasTheScreenTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.control = self.app.screen_control

    def test_what_came_told_to_the_agent_once_and_asked_about_in_its_panel(self) -> None:
        request = self.app.action_requests.request("publish", "Publish the page", "Branding", "It goes live",
                                                   run="run_a")
        self.control.on = True
        self.app._side_said_notification({"id": "n_9", "title": "Waiting for your click: Publish the page",
                                          "message": "Branding", "metadata": {"action_request": {"id": request["id"]}}})
        told = self.control.with_news({"done": True})
        self.assertEqual([one["id"] for one in told["came_meanwhile"]], ["n_9"])
        self.assertEqual(told["came_meanwhile"][0]["request"], request["id"])
        self.assertNotIn("came_meanwhile", self.control.with_news({"done": True}), "once")
        # Asked about in its panel: its approval pressed there, though the agent has the screen.
        shown = []
        self.control.asked = shown.append
        self.control.hands = SimpleNamespace(unwatch=lambda: None, watch=lambda _f: True)
        answered = {}
        thread = threading.Thread(target=lambda: answered.update(self.control.ask({
            "question": "Approve publishing the page?", "about": "n_9"}) or {}), daemon=True)
        with mock.patch.object(self.control, "look", return_value={}):
            thread.start()
            for _ in range(100):
                if shown and shown[0]:
                    break
                time.sleep(0.02)
            self.assertEqual(shown[0]["about"]["id"], "n_9")
            from personalized_agent.api.routes import build_routes
            build_routes(self.app)[("POST", "/api/action-requests/<id>/approve")](_Request({}, request["id"]))
            self.assertEqual(self.app.action_requests.get(request["id"])["status"], APPROVED)
            self.control.answer(shown[0]["id"], text="I approved it")
            thread.join(5)
        self.assertEqual(answered.get("text"), "I approved it")
        other = self.app.action_requests.request("send", "Send the note", "Harbour", "It is sent")
        from personalized_agent.api.errors import ApiError
        with self.assertRaisesRegex(ApiError, "has the screen"):
            build_routes(self.app)[("POST", "/api/action-requests/<id>/approve")](_Request({}, other["id"]))
        self.assertIsNone(self.control.ask({"question": "x", "about": "n_none"}).get("answer"))

    def test_the_screen_given_back_is_said_before_its_block_folds(self) -> None:
        """"后面那个是give back, 放到前面的一个不就行了" - said first, then the red edge off and what was held."""
        order = []
        self.control.on = True
        self.control.hands = SimpleNamespace(unwatch=lambda: None)
        self.control.said = lambda words: order.append(("said", words))
        self.control.panel = lambda on: order.append(("panel", on))
        self.control.stop("done")
        self.assertEqual([one[0] for one in order], ["said", "panel"])
        script = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("sideChat.lastControlRun = sideChat.controlRun;", script)

    def test_the_panel_and_the_card_on_the_page(self) -> None:
        script = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('data-ask-request="${escapeHtml(request.id)}"', script)
        self.assertIn("function sideCommandsHtml(one)", script)
        self.assertIn("data-action-always=", script)
        # NO WORDS WITH A DECLINE (the user, 2026-11-29: "让模型先自己分析是什么情况，act accordingly").
        self.assertNotIn("data-decline-words", script)
        self.assertIn('? { always: Boolean(card.querySelector(', script)

    def test_a_no_without_words_the_work_thinks_out_why(self) -> None:
        from personalized_agent.common.action_requests import THINK_ON_A_NO
        one = self.app.action_requests.request_account("https://github.com", "Publish", account_kind="api_token",
                                                       run="run_paused")
        self.app.action_requests.answer_by_click(one["id"], False)
        said = self.app._declined_words(self.app.action_requests.get(one["id"]))
        self.assertIn("THEY DECLINED IT", said)
        self.assertIn(THINK_ON_A_NO, said)
        self.assertIn("run_with_my_login", THINK_ON_A_NO)
        self.assertIn("Never ask for the same thing again", THINK_ON_A_NO)


if __name__ == "__main__":
    unittest.main()
