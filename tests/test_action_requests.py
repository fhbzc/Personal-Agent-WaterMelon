"""Every sign-in and the like waits for the user's click in the side panel (the user, 2026-11-22: "每次有网站登录请求，
购买请求等，全部都需要我按钮点击（在sidebar里，agent是不能操作sidebar的按钮的)"; "sidebar上专门有个小panel (在collection旁边), 里面是
pending的按钮请求 (给出context和原因)。 work里可以request"; a sign-in: "先每次都点"); no card, no finance account, and paying
blocked by the code whatever is approved ("算了，你把所有信用卡功能都撤销，不允许金融相关的app连接"). Everything here is made up:
the sites are .example."""

from __future__ import annotations

import ast
import json
import socket
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import support  # noqa: F401
from support import ROOT, TemporaryAgent

from personalized_agent.agent.work import tools as tools_module
from personalized_agent.common import account_web as web
from personalized_agent.common.accounts import KINDS, AccountError, Accounts, finance_refusal
from personalized_agent.common.action_requests import (APPROVED, DECLINED, EXPIRED, KINDS as ASKED_KINDS, PENDING,
                                                       USED, ActionRequestError, ActionRequests, login_fingerprint)

WEB = ROOT / "personalized_agent" / "api" / "web"


class _Vault:
    """The keychain, in memory."""

    def __init__(self):
        self.kept = {}

    def set_json(self, key, value):
        self.kept[key] = dict(value)

    def get_json(self, key):
        return self.kept.get(key)

    def delete(self, key):
        self.kept.pop(key, None)


class _Clock:
    def __init__(self):
        self.at = datetime(2026, 11, 22, 9, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.at


class _Box:
    """One thing on a made-up page, as Playwright's locator is used."""

    def __init__(self, page, key, text=""):
        self.page, self.key, self.text = page, key, text

    @property
    def first(self):
        return self

    def count(self):
        return 1 if self.page.has(self.key) else 0

    def fill(self, value):
        self.page.filled[self.key] = value

    def press(self, key):
        if self.key == "input[type=password]" and key == "Enter":
            self.page.signed_in = True
        else:
            self.page.pressed.append((self.key, key))

    def click(self):
        self.page.clicked.append(self.key)

    def inner_text(self):
        return self.text

    def get_attribute(self, _name):
        return None

    def set_input_files(self, _file):
        pass


class _Page:
    """A made-up page of a made-up shop: its sign-in, its checkout."""

    def __init__(self, url, things=()):
        self.url, self.things = url, set(things)
        self.filled, self.clicked, self.pressed, self.signed_in = {}, [], [], False

    def has(self, key):
        if key == "input[type=password]":
            return not self.signed_in
        return key in self.things

    def goto(self, url, wait_until=None):
        self.url = url

    def locator(self, selector):
        return _Box(self, selector)

    def get_by_role(self, _role, name=""):
        return _Box(self, f"button:{name}", name)

    def get_by_text(self, text, exact=False):
        return _Box(self, f"button:{text}", text)

    def get_by_label(self, label):
        return _Box(self, f"label:{label}")

    def wait_for_load_state(self, *_args, **_kwargs):
        pass

    def title(self):
        return "Harbour shop"

    def content(self):
        return "<html><body>Harbour shop</body></html>"

    def inner_text(self, _selector):
        return "Harbour shop"

    def go_back(self):
        pass


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.clock = _Clock()
        self.reported = []
        self.requests = ActionRequests(self.app.db, now=self.clock, report=lambda *a: self.reported.append(a))
        self.accounts = Accounts(self.app.db, _Vault())

    def _send(self, **more):
        args = dict(what="Send the harbour briefing to the tide office", why="Harbour briefing",
                    does="Your agent sends it once", site="https://forum.harbour.example/new",
                    account="Harbour forum", project="unit_harbour", project_title="Harbour briefing", run="run_tide")
        args.update(more)
        return self.requests.request("send", args.pop("what"), args.pop("why"), args.pop("does"), **args)


class TheRequestsTests(_Base):
    """Asked, approved only once and only for 30 minutes, for exactly that action; unanswered, a weak no."""

    def test_asked_with_what_why_and_what_approving_does(self) -> None:
        with self.assertRaises(ActionRequestError):
            self.requests.request("pay_everything", "x", "y", "z")
        with self.assertRaisesRegex(ActionRequestError, "why"):
            self.requests.request("send", "Send the briefing", "", "It is sent")
        one = self._send()
        self.assertEqual((one["status"], one["site"], one["run"]), (PENDING, "https://forum.harbour.example", "run_tide"))
        self.assertEqual(self._send()["id"], one["id"], "the same one, asked again, is the one waiting")
        self.assertEqual(self.requests.pending_ids(), (one["id"],))

    def test_a_site_not_an_address_said_back(self) -> None:
        """The user, 2026-12-16: "https://agents society" - a second card for the same letters, another fingerprint."""
        for bad in ("https://harbour forum", "https://harbourforum", "harbour forum"):
            with self.assertRaisesRegex(ActionRequestError, "not a site's address"):
                self._send(site=bad)
        self.assertEqual(self.requests.pending_ids(), ())
        for good in ("forum.harbour.example", "http://localhost:8756", "https://127.0.0.1"):
            self.assertEqual(self._send(site=good)["status"], PENDING)

    def test_never_a_payment(self) -> None:
        self.assertNotIn("purchase", ASKED_KINDS)
        for kind in ("purchase", "pay", "payment"):
            with self.assertRaisesRegex(ActionRequestError, "paying is never done by the agent"):
                self.requests.request(kind, "Buy the tide tables", "Harbour briefing", "Your agent pays")

    def test_good_once_for_that_exact_action(self) -> None:
        one = self._send()
        with self.assertRaisesRegex(ActionRequestError, "click"):
            self.requests.use(one["id"], kind="send", made_print=one["fingerprint"])
        approved = self.requests.answer_by_click(one["id"], True)
        self.assertEqual(approved["status"], APPROVED)
        self.assertGreater(approved["expires_at"], (self.clock.at + timedelta(days=3650)).isoformat(timespec="seconds"),
                           "its card's, with no time (2026-11-30)")
        with self.assertRaisesRegex(ActionRequestError, "no longer waiting"):
            self.requests.answer_by_click(one["id"], False)
        # THE FINGERPRINT: another site, another account, other words - refused.
        for other in (self._send(site="https://lighthouse.example")["fingerprint"],
                      self._send(account="Lighthouse forum")["fingerprint"],
                      self._send(what="Send the harbour accounts to the tide office")["fingerprint"]):
            with self.assertRaisesRegex(ActionRequestError, "not the action the user approved"):
                self.requests.use(one["id"], kind="send", made_print=other)
        with self.assertRaisesRegex(ActionRequestError, "for a send"):
            self.requests.use(one["id"], kind="login", made_print=one["fingerprint"])
        self.assertEqual(self.requests.use(one["id"], kind="send", made_print=one["fingerprint"])["status"], USED)
        # SINGLE USE.
        with self.assertRaisesRegex(ActionRequestError, "used already"):
            self.requests.use(one["id"], kind="send", made_print=one["fingerprint"])

    def test_an_approval_is_its_cards_with_no_time_asked_again_as_that_card_and_taken_back(self) -> None:
        """The user, 2026-11-30: "批准给的是一个具体的卡"; "30min的限制有什么用" - "改"; "agent 可以再弹出之前的那张卡让用户点
        （注意不是新建）"."""
        one = self._send()
        self.requests.answer_by_click(one["id"], True)
        self.clock.at += timedelta(days=31)
        self.assertIsNotNone(self.requests.find_approved("send", one["fingerprint"]), "still good a month on")
        self.assertEqual(self.requests.use(one["id"], kind="send", made_print=one["fingerprint"])["status"], USED)
        again = self._send()
        self.assertEqual((again["id"], again["status"]), (one["id"], PENDING), "the same card, asked again")
        self.assertEqual(len(again["asks"]["asked_again"]), 1)
        self.assertEqual(self.requests.pending_ids(), (one["id"],), "no new card")
        self.requests.answer_by_click(one["id"], True)
        self.assertEqual([row["id"] for row in self.requests.approved_unused()], [one["id"]])
        taken = self.requests.take_back(one["id"])
        self.assertEqual((taken["status"], taken["note"]), (DECLINED, "approval taken back by the user"))
        with self.assertRaisesRegex(ActionRequestError, "declined"):
            self.requests.use(one["id"], kind="send", made_print=one["fingerprint"])
        self.assertIsNone(self.requests.take_back(one["id"]), "only an approval not yet used")
        self.assertEqual(self.reported, [], "never unanswered")

    def test_the_same_card_again_only_when_it_says_the_same(self) -> None:
        """A side note, 2026-11-30 - the user: "我觉得是的": a card asked again shows exactly what will be done."""
        one = self._send(shows="Dear tide office, the March table.", overview="Sends the March table.")
        waiting = self._send(shows="Dear tide office, the APRIL table.", overview="Sends the April table.")
        self.assertEqual(waiting["id"], one["id"], "still waiting: the same card ...")
        self.assertEqual((waiting["asks"]["shows"], waiting["asks"]["overview"]),
                         ("Dear tide office, the APRIL table.", "Sends the April table."), "... saying what is new")
        self.requests.answer_by_click(one["id"], False)
        same = self._send(shows="Dear tide office, the APRIL table.", overview="Sends the April table.")
        self.assertEqual((same["id"], same["status"]), (one["id"], PENDING), "the same words: its card again")
        self.requests.answer_by_click(one["id"], False)
        changed = self._send(shows="Dear tide office, the MAY table.", overview="Sends the May table.")
        self.assertNotEqual(changed["id"], one["id"], "other words: another card")
        self.assertEqual(self.requests.get(one["id"])["status"], DECLINED)

    def test_unanswered_in_a_day_it_is_a_weak_no(self) -> None:
        one = self._send()
        self.clock.at += timedelta(hours=23, minutes=59)
        self.assertEqual(self.requests.get(one["id"])["status"], PENDING)
        self.clock.at += timedelta(minutes=2)
        gone = self.requests.get(one["id"])
        self.assertEqual(gone["status"], EXPIRED)
        self.assertIn("weak no", gone["note"])
        self.assertEqual(self.reported[0][0], "unconfirmed")
        self.assertIn("Send the harbour briefing", self.reported[0][1])
        with self.assertRaisesRegex(ActionRequestError, "no longer waiting"):
            self.requests.answer_by_click(one["id"], True)

    def test_declined_it_is_never_used(self) -> None:
        one = self._send()
        self.assertEqual(self.requests.answer_by_click(one["id"], False)["status"], DECLINED)
        with self.assertRaisesRegex(ActionRequestError, "declined"):
            self.requests.use(one["id"], kind="send", made_print=one["fingerprint"])


class OnlyTheUsersClickTests(_Base):
    """Approved by the two routes alone - behind the key or the sign-in cookie - and by no tool of any agent."""

    class _Request(dict):
        params: dict = {}

        def require(self, key):
            return self[key]

    def test_the_routes_list_and_answer(self) -> None:
        from personalized_agent.api.errors import ApiError
        from personalized_agent.api.routes import build_routes, find_route
        one = self.app.action_requests.request("send", "Send the harbour briefing to the tide office",
                                               "Harbour briefing", "Your agent sends it once")
        routes = build_routes(self.app)
        listed = routes[("GET", "/api/action-requests")](self._Request())
        self.assertEqual([r["id"] for r in listed["pending"]], [one["id"]])
        handler, places = find_route(routes, "POST", f"/api/action-requests/{one['id']}/approve")
        self.assertIs(handler, routes[("POST", "/api/action-requests/<id>/approve")])
        # EVERY KIND'S CARD WHOLE (the user, 2026-12-01: "我又看不到release note了"): its overview, what it sends, its files
        made = self.app.action_requests.request("publish", "Send the tide add-on 1.2", "Harbour briefing",
                                                "Your agent uploads it once",
                                                overview="Uploads the tide add-on 1.2.",
                                                shows='{"release_notes": "- Tides at a glance"}',
                                                files=["notes.txt"])
        card = [r for r in routes[("GET", "/api/action-requests")](self._Request())["pending"] if r["id"] == made["id"]][0]
        self.assertEqual(card["asks"]["overview"], "Uploads the tide add-on 1.2.")
        self.assertIn("Tides at a glance", card["asks"]["shows"])
        self.assertEqual(card["asks"]["files"], ["notes.txt"])
        self.assertEqual(places, {"id": one["id"]})
        self.assertEqual(find_route(routes, "POST", "/api/action-requests/../approve"), (None, {}))
        asked = self._Request()
        asked.params = places
        with mock.patch.object(self.app, "screen_control", mock.Mock(on=True)):
            with self.assertRaisesRegex(ApiError, "has the screen"):
                handler(asked)
        self.assertEqual(self.app.action_requests.get(one["id"])["status"], PENDING, "not while the agent has the screen")
        said = handler(asked)
        self.assertEqual(said["request"]["status"], APPROVED)
        self.assertNotIn("fingerprint", said["request"])

    def test_refused_without_the_key_answered_with_it(self) -> None:
        import http.client
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.app.config.set("api_port", port)
        self.app.config.set("api_host", "127.0.0.1")
        from personalized_agent.api.server import ApiServer
        server = ApiServer(self.app)
        server.start()
        self.addCleanup(server.stop)
        one = self.app.action_requests.request("publish", "Publish the harbour notes", "Harbour notes",
                                               "Your agent publishes them once")

        def ask(method, path, key=None):
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            try:
                headers = {"Host": f"127.0.0.1:{port}"}
                if method == "POST":
                    headers.update({"Content-Type": "application/json", "Content-Length": "2"})
                if key:
                    headers["X-PA-Key"] = key
                connection.request(method, path, body=b"{}" if method == "POST" else None, headers=headers)
                answer = connection.getresponse()
                return answer.status, json.loads(answer.read() or b"{}")
            finally:
                connection.close()
        for method, path in (("GET", "/api/action-requests"), ("POST", f"/api/action-requests/{one['id']}/approve"),
                             ("POST", f"/api/action-requests/{one['id']}/decline")):
            self.assertEqual(ask(method, path)[0], 401, path)
        self.assertEqual(self.app.action_requests.get(one["id"])["status"], PENDING)
        status, said = ask("POST", f"/api/action-requests/{one['id']}/approve", self.app.api_access.key)
        self.assertEqual((status, said["request"]["status"]), (200, APPROVED))
        self.assertEqual(ask("POST", f"/api/action-requests/{one['id']}/decline", self.app.api_access.key)[0], 409)

    def test_no_tool_and_no_words_reach_the_click(self) -> None:
        # ONLY THE ROUTES CALL IT, anywhere in the application's code.
        callers = []
        for path in (ROOT / "personalized_agent").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr == "answer_by_click" and \
                        isinstance(getattr(node, "ctx", None), ast.Load):
                    callers.append(path.relative_to(ROOT).as_posix())
        self.assertEqual(sorted(set(callers)), ["personalized_agent/api/routes.py"])
        # NO TOOL NAMED FOR IT, in the chat's registry (the Society's, the to-dos', the Monitor's) nor the work's.
        from personalized_agent.agent.work.tools import WorkTools
        tools = WorkTools(mock.Mock())
        for name in [spec.name for spec in self.app.agent.tools._specs] + list(tools.handlers):
            self.assertFalse(("approve" in name or "decline" in name) and "action" in name, name)
        one = self.app.action_requests.request("invite", "Invite the tide office to the harbour review",
                                               "Harbour review", "Your agent sends the invitation once")
        # THE REPORT'S THREAD TOOL: the user's words there approve a report's thing, never one of these.
        for ref in (one["id"], "held|" + one["id"]):
            self.assertIn("error", self.app.agent.tools.call("report_item_answer", {"ref": ref, "how": "approve"}))
        # THE WORK'S OWN ASKING TOOL: asking, never answering.
        tools.action_requests = self.app.action_requests
        said = tools.call("request_action_approval", {"id": one["id"], "status": "approved", "approve": True,
                                                      "wait_minutes": 0})
        self.assertEqual(said["status"], PENDING)
        self.assertEqual(self.app.action_requests.get(one["id"])["status"], PENDING)
        self.assertFalse([item for item in self.app.approvals.items() if one["id"] in json.dumps(item, default=str)])

    def test_the_side_panel_rule_for_the_screen_is_in_the_code(self) -> None:
        source = (ROOT / "personalized_agent" / "agent" / "screen_control.py").read_text(encoding="utf-8")
        self.assertIn("NEVER THE SIDE PANEL: a point on it, or keys while it is in front, refused", source)
        self.assertIn("that is the user's side panel (greyed out) - never yours to touch", source)

    def test_a_new_one_makes_one_short_notice_without_an_approving_button(self) -> None:
        relayed = []
        with mock.patch.object(self.app.delivery, "send", side_effect=lambda *a, **k: relayed.append((a, k))):
            self.app.action_requests.request("delete", "Delete the old harbour draft", "Harbour briefing",
                                             "Your agent deletes it once")
        [(args, kwargs)] = relayed
        self.assertEqual(args[0], "agent_work")
        self.assertIn("Delete the old harbour draft", args[1])
        self.assertIn("Approvals", args[2])
        self.assertNotIn("actions", kwargs)
        self.assertEqual(set(kwargs["metadata"]), {"action_request", "reason"})


class SignInTests(_Base):
    """SIGNING IN NEEDS NO CLICK ANY MORE (the user, 2026-11-29: "登录（只是登进去看）不用点"; until then "先每次都点"): the
    password filled by the code, nothing asked; what is then sent there still waits for the click (HeldStepsTests)."""

    def setUp(self) -> None:
        super().setUp()
        self.accounts.add(kind="password", name="Harbour shop", site="https://shop.harbour.example/login",
                          username="tide@harbour.example", secrets={"password": "s3cret-tide"},
                          actions=["login", "submit"], by="user")
        self.browser = web.SiteBrowser(self.accounts, self.agent.dir, requests=self.requests)
        self.page = _Page("https://shop.harbour.example/login")
        self.browser._page = lambda account: self.page
        self.browser.available = lambda: ""            # a made-up page: no browser driven
        patcher = mock.patch.object(web.time, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _sign_in(self):
        return self.browser.login("Harbour shop", why="Harbour briefing", asked_for={"run": "run_tide"})

    def test_signed_in_without_a_click_and_nothing_asked(self) -> None:
        with self.assertRaisesRegex(AccountError, "sign in first"):
            self.browser.act("Harbour shop", "open", url="https://shop.harbour.example/orders")
        said = self._sign_in()
        self.assertTrue(said["signed_in"])
        self.assertEqual(self.page.filled["input[type=password]"], "s3cret-tide")
        self.assertEqual(self.requests.pending(), [], "nothing asked of the user for signing in")
        self.browser.act("Harbour shop", "open", url="https://shop.harbour.example/orders")
        # Its browser opened again: signed in again, by itself.
        self.browser.close(self.accounts.get("Harbour shop")["id"])
        self.browser._page = lambda account: _Page("https://shop.harbour.example/login")
        self.assertTrue(self.browser.login("Harbour shop")["signed_in"])
        self.assertEqual(self.requests.pending(), [])

    def test_paying_blocked_by_the_code_whatever_was_approved(self) -> None:
        self._sign_in()
        # Every request there is, approved - even one that says it is for paying.
        for kind, what in (("other", "Buy the tide tables for 2027 at the harbour shop"),
                           ("send", "Place the order for the tide tables"),
                           ("publish", "Check out the cart")):
            asked = self.requests.request(kind, what, "Harbour briefing", "Your agent does it once",
                                          site="https://shop.harbour.example", account="Harbour shop")
            self.requests.answer_by_click(asked["id"], True)
        self.page.url = "https://shop.harbour.example/checkout"
        self.page.things |= {"button:Place your order", "button:Continue", "label:Card number"}
        for target in ("Place your order", "Continue"):
            with self.assertRaisesRegex(AccountError, "paying is never done with a kept account"):
                self.browser.act("Harbour shop", "click", target=target)
        with self.assertRaisesRegex(AccountError, "paying is never done with a kept account"):
            self.browser.act("Harbour shop", "fill", target="Card number", value="4000")
        with self.assertRaisesRegex(AccountError, "no such step"):
            self.browser.act("Harbour shop", "pay", target="Place your order")
        self.assertEqual((self.page.clicked, self.page.filled.get("label:Card number")), ([], None))
        source = (ROOT / "personalized_agent" / "common" / "account_web.py").read_text(encoding="utf-8")
        self.assertNotIn("approval", source[source.index("def paying("):source.index("HUMAN_CHECKS")],
                         "no approval reaches paying()")


class HeldStepsTests(_Base):
    """SENDING, INVITING, DELETING, PUBLISHING CHECKED BY THE CODE AT THE MOMENT OF DOING (the user, 2026-11-22: "可以的"):
    on a kept account's site, a click whose words say one - or a form sent by Enter - goes only with an approval of its
    kind for that account, spent on that one step; paying stays refused whatever is approved."""

    FOR = {"run": "run_tide", "project": "unit_harbour", "title": "Harbour briefing"}

    def setUp(self) -> None:
        super().setUp()
        self.accounts.add(kind="password", name="Harbour shop", site="https://shop.harbour.example/login",
                          username="tide@harbour.example", secrets={"password": "s3cret-tide"},
                          actions=["login", "submit"], by="user")
        self.account = self.accounts.get("Harbour shop")
        self.browser = web.SiteBrowser(self.accounts, self.agent.dir, requests=self.requests)
        self.page = _Page("https://shop.harbour.example/login")
        self.browser._page = lambda account: self.page
        self.browser.available = lambda: ""
        patcher = mock.patch.object(web.time, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.assertTrue(self.browser.login("Harbour shop", why="Harbour briefing")["signed_in"])
        self.page.url = "https://shop.harbour.example/messages/new"

    def _click(self, target):
        self.page.things.add(f"button:{target}")
        return self.browser.act("Harbour shop", "click", target=target, reason="Send the harbour briefing",
                                asked_for=self.FOR)

    def test_a_click_that_sends_deletes_or_invites_is_refused_and_asked(self) -> None:
        for target, kind in (("Send", "send"), ("发送", "send"), ("Delete", "delete"), ("Invite", "invite"),
                             ("Share", "publish"), ("Post reply", "publish"), ("Submit", "send")):
            with self.subTest(target=target):
                said = self._click(target)
                self.assertIn("waits for the user's click", said["waiting_for_the_user"])
                self.assertEqual(self.page.clicked, [], "nothing clicked before the user's click")
                asked = self.requests.get(said["request"])
                self.assertEqual((asked["kind"], asked["status"], asked["account"], asked["site"], asked["run"],
                                  asked["project_title"]),
                                 (kind, PENDING, "Harbour shop", "https://shop.harbour.example", "run_tide",
                                  "Harbour briefing"))
                self.assertEqual(asked["what"], f'Click "{target}" on "Harbour shop"')
                self.assertEqual(asked["why"], "Send the harbour briefing")
                self.assertEqual(self._click(target)["request"], asked["id"], "asked once, not again")

    def test_approved_it_goes_once_and_the_next_is_asked_again(self) -> None:
        first = self._click("Send")
        self.requests.answer_by_click(first["request"], True)
        # Another button of the same kind is not the one approved.
        self.assertIn("waiting_for_the_user", self._click("Send all"))
        self.assertIn("waiting_for_the_user", self._click("Delete"))
        self.assertEqual(self.page.clicked, [])
        said = self._click("Send")
        self.assertNotIn("waiting_for_the_user", said)
        self.assertEqual(self.page.clicked, ["button:Send"])
        self.assertEqual(self.requests.get(first["request"])["status"], USED)
        again = self._click("Send")
        self.assertIn("waiting_for_the_user", again, "good once: the next is asked again")
        self.assertEqual(again["request"], first["request"], "THE SAME CARD asked again, never a new one")
        self.assertEqual(self.requests.get(first["request"])["status"], "pending")
        self.assertEqual(self.page.clicked, ["button:Send"])

    def test_a_form_sent_by_enter_counts_as_a_send(self) -> None:
        self.page.things.add("label:Message")
        said = self.browser.act("Harbour shop", "press_enter", target="Message", asked_for=self.FOR)
        self.assertIn("waits for the user's click", said["waiting_for_the_user"])
        self.assertEqual(self.page.pressed, [])
        asked = self.requests.get(said["request"])
        self.assertEqual((asked["kind"], asked["what"]), ("send", 'Send a form by Enter in "Message" on "Harbour shop"'))
        self.assertEqual(asked["why"], "For the work Harbour briefing")
        self.requests.answer_by_click(asked["id"], True)
        self.browser.act("Harbour shop", "press_enter", target="Message", asked_for=self.FOR)
        self.assertEqual(self.page.pressed, [("label:Message", "Enter")])
        self.assertIn("waiting_for_the_user", self.browser.act("Harbour shop", "press_enter", target="Message"))
        self.assertEqual(len(self.page.pressed), 1)
        # No step runs a script on the page, nor submits by any other way.
        for step in ("evaluate", "script", "submit"):
            with self.assertRaisesRegex(AccountError, "no such step"):
                self.browser.act("Harbour shop", step, target="form")

    def test_an_ordinary_button_is_not_held(self) -> None:
        for target in ("Next", "Search", "下一步", "Shared with me"):
            self.assertNotIn("waiting_for_the_user", self._click(target))
        self.assertEqual(self.page.clicked, ["button:Next", "button:Search", "button:下一步", "button:Shared with me"])
        self.assertEqual(self.requests.pending(), [])

    def test_a_pay_button_stays_refused_with_every_approval(self) -> None:
        from personalized_agent.common.action_requests import use_fingerprint
        approved = []
        for kind in ("send", "invite", "delete", "publish", "other"):
            for words in ("", "Pay now", "pay now"):
                one = self.requests.request(kind, f"{kind} {words or 'anything'} at the harbour shop",
                                            "Harbour briefing", "Your agent does it once",
                                            site="https://shop.harbour.example", account="Harbour shop",
                                            fingerprint_of=use_fingerprint(kind, self.account, words))
                approved.append(self.requests.answer_by_click(one["id"], True)["id"])
        for target in ("Pay now", "Send payment", "确认支付"):
            with self.assertRaisesRegex(AccountError, "paying is never done with a kept account"):
                self._click(target)
        self.page.url = "https://shop.harbour.example/checkout"
        self.page.things.add("label:Message")
        with self.assertRaisesRegex(AccountError, "paying is never done with a kept account"):
            self.browser.act("Harbour shop", "press_enter", target="Message")
        with self.assertRaisesRegex(AccountError, "paying is never done with a kept account"):
            self._click("Send")
        self.assertEqual((self.page.clicked, self.page.pressed), ([], []))
        self.assertEqual({self.requests.get(one)["status"] for one in approved}, {APPROVED}, "none spent on paying")


class NoFinanceAccountTests(_Base):
    """2026-11-22: "算了，你把所有信用卡功能都撤销，不允许金融相关的app连接"."""

    def test_no_card_kind_at_all(self) -> None:
        self.assertNotIn("credit_card", KINDS)
        with self.assertRaisesRegex(AccountError, "no such kind"):
            self.accounts.add(kind="credit_card", name="Tide card", site="", secrets={"number": "4242"},
                              actions=[], by="user")
        page = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("credit_card", page)
        self.assertNotIn("Card number", page)

    def test_banks_wallets_payments_crypto_and_bank_data_refused(self) -> None:
        for site in ("https://www.chase.com", "https://secure.bankofamerica.com/login", "https://www.icbc.com.cn",
                     "https://www.cmbchina.com", "https://www.schwab.com", "https://robinhood.com",
                     "https://www.coinbase.com", "https://www.binance.com", "https://dashboard.plaid.com",
                     "https://www.americanexpress.com", "https://link.com", "https://shop.app",
                     "https://www.paypal.com/signin", "https://pay.google.com", "https://dashboard.stripe.com",
                     "https://www.alipay.com", "https://pay.weixin.qq.com", "https://venmo.com", "https://cash.app",
                     "https://online.harbourbank.example", "https://harbour-securities.example",
                     "https://tidecrypto.example", "https://tidepay.example", "https://pay.harbour.example",
                     "https://harbour-wallet.example", "https://tidefinance.example"):
            with self.subTest(site=site):
                self.assertTrue(finance_refusal(site).startswith("not kept:"))
                with self.assertRaisesRegex(AccountError, "no finance account"):
                    self.accounts.add(kind="password", name=f"Kept {site}", site=site, secrets={"password": "x"},
                                      actions=["login"], by="user")
        self.assertEqual(self.accounts.list(), [])
        for n, site in enumerate(("https://forum.harbour.example", "https://cryptography.example",
                                  "https://display.harbour.example", "https://chromewebstore.googleapis.com")):
            with self.subTest(site=site):
                self.assertEqual(finance_refusal(site), "")
                self.accounts.add(kind="api_token", name=f"Kept {n}", site=site, secrets={"token": "x"},
                                  actions=["login"], by="user")


class TheWorkAsksAndWaitsTests(_Base):
    """The work asks; its step waits while the rest goes on; the click reaches it, and the sign-in goes through."""

    def setUp(self) -> None:
        super().setUp()
        from personalized_agent.agent.work.tools import WorkTools
        self.accounts.add(kind="password", name="Harbour shop", site="https://shop.harbour.example/login",
                          secrets={"password": "s3cret-tide"}, actions=["login", "submit"], by="user")
        self.requests.now = lambda: datetime.now(timezone.utc)
        self.browser = web.SiteBrowser(self.accounts, self.agent.dir, requests=self.requests)
        self.page = _Page("https://shop.harbour.example/login")
        self.browser._page = lambda account: self.page
        self.browser.available = lambda: ""
        self.logged = []
        experience = self.app.experience
        unit = experience.unit(experience.store.create_work_project("Harbour briefing")["unit_id"])
        folder = self.app.work.folder_of(unit)
        folder.mkdir(parents=True, exist_ok=True)
        self.tools = WorkTools(self.app.work._runtime(unit, folder),
                               log=lambda name, said: self.logged.append((name, said)))
        self.tools.accounts, self.tools.site_browser, self.tools.action_requests = \
            self.accounts, self.browser, self.requests
        self.tools.run_id = "run_tide"
        self.tools.asked_for = {"project": "unit_harbour", "title": "Harbour briefing"}
        for patcher in (mock.patch.object(web.time, "sleep"),
                        mock.patch("personalized_agent.agent.work.tools.ACTION_LOOK_SECONDS", 0.05)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _click_soon(self, approve=True, after=0.3):
        def click():
            time.sleep(after)
            for one in self.requests.pending():
                self.requests.answer_by_click(one["id"], approve)
        threading.Thread(target=click, daemon=True).start()

    def test_the_sign_in_goes_through_without_a_click(self) -> None:
        said = self.tools.call("use_account", {"action": "login", "account": "Harbour shop", "why": "the order"})
        self.assertTrue(said["signed_in"])
        self.assertEqual(self.requests.pending(), [])
        asked = self.tools.call("request_action_approval", {"overview": "The agent asks your click for this.", "kind": "login", "account": "Harbour shop",
                                                            "what": "Sign in", "why": "the order", "does": "signs in"})
        self.assertIn("needs no click", asked["said"])
        self.assertEqual(self.requests.pending(), [])
        self.assertNotIn("s3cret-tide", json.dumps(self.logged, default=str), "never in the run's record of its tools")

    def test_asked_by_the_work_waited_for_then_told_later(self) -> None:
        said = self.tools.call("request_action_approval", {
            "overview": "The agent asks your click for this.", "kind": "send", "what": "Send the harbour briefing to the tide office", "why": "Harbour briefing",
            "does": "Your agent sends it once", "wait_minutes": 0.01})
        self.assertEqual(said["status"], PENDING, "not answered in time: the rest goes on")
        [asked] = self.requests.pending()
        self.assertEqual((asked["run"], asked["project"], asked["project_title"]),
                         ("run_tide", "unit_harbour", "Harbour briefing"))
        self.requests.answer_by_click(asked["id"], False)
        later = self.tools.call("use_account", {"action": "list"})
        self.assertEqual(len(later["your_requests"]), 1)
        self.assertIn("declined", later["your_requests"][0])
        self.assertNotIn("your_requests", self.tools.call("use_account", {"action": "list"}), "told once")
        # THE SAME CARD ASKED AGAIN, THEN APPROVED: a new answer, told (the user, 2026-11-30: its approval was never told,
        # for the card had been told once)
        again = self.requests.ask_again(asked["id"])
        self.assertEqual((again["id"], again["status"]), (asked["id"], PENDING))
        self.requests.answer_by_click(asked["id"], True)
        heard = self.tools.call("use_account", {"action": "list"})
        self.assertEqual(len(heard["your_requests"]), 1, "each answer told, not each card")
        self.assertIn("approved", heard["your_requests"][0])
        self.assertNotIn("your_requests", self.tools.call("use_account", {"action": "list"}), "that answer told once")

    def test_approved_any_other_kind_is_spent_once_told_and_paying_is_never_asked(self) -> None:
        self._click_soon()
        said = self.tools.call("request_action_approval", {
            "overview": "The agent asks your click for this.", "kind": "publish", "what": "Publish the harbour notes", "why": "Harbour notes",
            "does": "Your agent publishes them once", "wait_minutes": 0.2})
        self.assertIn("do exactly this now, once", said["said"])
        self.assertEqual(self.requests.get(said["id"])["status"], USED)
        refused = self.tools.call("request_action_approval", {"overview": "The agent asks your click for this.", "kind": "purchase", "what": "Buy the tide tables",
                                                              "why": "Harbour briefing", "does": "Your agent pays"})
        self.assertIn("paying is never done by the agent", refused["error"])
        from personalized_agent.agent.work.tools import REQUEST_ACTION, REQUEST_ACTION_SCHEMA, USE_ACCOUNT, \
            USE_ACCOUNT_SCHEMA
        self.assertIn("NEVER PAYING", REQUEST_ACTION)
        self.assertNotIn("purchase", REQUEST_ACTION_SCHEMA["properties"]["kind"]["enum"])
        self.assertNotIn("pay", USE_ACCOUNT_SCHEMA["properties"]["action"]["enum"])
        self.assertIn("Paying is never done with one, approved or not", USE_ACCOUNT)

    def _signed_in(self):
        self.assertTrue(self.tools.call("use_account", {"action": "login", "account": "Harbour shop"})["signed_in"])
        self.page.url = "https://shop.harbour.example/messages/new"
        self.page.things |= {"button:Send", "button:Delete"}

    def _click(self, target):
        return self.tools.call("use_account", {"overview": "The agent asks your click for this.", "action": "click",
                                               "account": "Harbour shop", "target": target,
                                               "why": "the harbour briefing"})

    def test_a_sending_click_waits_and_goes_once_approved(self) -> None:
        # 2026-11-22: "可以的" - checked by the code at the moment of doing, spent there, not when told.
        self._signed_in()
        said = self._click("Send")
        self.assertIn("waits for the user's click", said["waiting_for_the_user"])
        self.assertEqual(self.page.clicked, [])
        asked = self.requests.get(said["request"])
        self.assertEqual((asked["why"], asked["run"], asked["project_title"]),
                         ("the harbour briefing", "run_tide", "Harbour briefing"))
        self._click_soon()
        heard = self.tools.call("request_action_approval", {"id": said["request"], "wait_minutes": 0.2})
        self.assertEqual(heard["status"], APPROVED)
        self.assertIn("do it now with use_account", heard["said"])
        self.assertEqual(self.requests.get(said["request"])["status"], APPROVED, "not spent by being told")
        self.assertNotIn("waiting_for_the_user", self._click("Send"))
        self.assertEqual(self.page.clicked, ["button:Send"])
        self.assertEqual(self.requests.get(said["request"])["status"], USED)
        self.assertIn("waiting_for_the_user", self._click("Send"), "the next is asked again")

    def test_never_asked_ahead_of_a_kept_accounts_step_which_asks_by_itself(self) -> None:
        """The user, 2026-11-29: a card the work asked itself for release notes showed none of them - "好的": a kept
        account's step is never asked ahead; the step itself asks, with exactly what it does."""
        self._signed_in()
        for named in ({"account": "Harbour shop"}, {"site": "https://shop.harbour.example/briefing"}):
            refused = self.tools.call("request_action_approval", {
                "overview": "The agent asks your click for this.", "kind": "send", "what": "Send the harbour briefing to the tide office", "why": "Harbour briefing",
                "does": "Your agent sends it once", "wait_minutes": 0, **named})
            self.assertIn("asks the user by itself, with exactly what it sends", refused["error"])
        self.assertEqual(self.requests.pending(), [], "nothing asked ahead")
        self.assertIn("waiting_for_the_user", self._click("Send"), "the step asks by itself")
        self.assertEqual(self.page.clicked, [])
        self.assertIn("NEVER AHEAD OF A KEPT ACCOUNT'S STEP", tools_module.REQUEST_ACTION)

    def test_more_for_a_kept_account_asked_by_the_work(self) -> None:
        """The user, 2026-11-29: "那agent怎么不提供request呢" - "改"."""
        account = self.accounts.get("Harbour shop")
        missing = "submit" if "submit" not in account["actions"] else "login"
        if missing == "login":
            self.accounts.set_actions("Harbour shop", ["submit"], by="user")
        said = self.tools.call("use_account", {"action": "ask_user_for_more", "account": "Harbour shop",
                                               "may": [missing], "why": "Harbour briefing", "wait_minutes": 0})
        asked = self.requests.get(said["id"])
        self.assertEqual((asked["kind"], asked["status"], asked["asks"]["add"]), ("more", "pending", [missing]))
        self.assertEqual(asked["run"], "run_tide")
        self.assertIn("ask_user_for_more (account, may", tools_module.USE_ACCOUNT)

    def test_a_card_shows_what_it_is_and_links_its_files(self) -> None:
        """The user, 2026-11-29: "这个工具也要有放deliverable的位置吧"."""
        draft = self.agent.dir / "deliverables" / "harbour-letter.md"
        draft.parent.mkdir(parents=True, exist_ok=True)
        draft.write_text("Dear tide office, ...", encoding="utf-8")
        with mock.patch.object(self.tools, "_readable", side_effect=lambda path: Path(path)):
            said = self.tools.call("request_action_approval", {
                "overview": "The agent asks your click for this.", "kind": "send", "what": "Send the letter to the tide office", "why": "Harbour briefing",
                "does": "Your agent sends it once", "shows": "Dear tide office,\nThe new table is attached.",
                "files": [str(draft), str(self.agent.dir / "not-there.md")], "wait_minutes": 0})
        asked = self.requests.get(said["id"])
        self.assertEqual(asked["asks"]["shows"], "Dear tide office,\nThe new table is attached.")
        self.assertEqual(asked["asks"]["files"], [str(draft)], "only a file that is there")

    def test_one_card_one_shape_overview_items_appendix(self) -> None:
        """The user, 2026-11-30: "你的卡同一结构，改成概述+条目+细节，其中有类似现在这样的draft要加附录"; "附录里面都是本地
        超链接类型的"."""
        refused = self.tools.call("request_action_approval", {
            "kind": "send", "what": "Send the letter", "why": "Harbour briefing", "does": "Sends it once"})
        self.assertIn("YOUR OVERVIEW", refused["error"], "no overview, nothing asked")
        self.assertEqual(self.requests.pending(), [])
        notes = "- Tide tables for March.\n- The new pier hours.\n\nNeeds the harbour app."
        same = self.agent.dir / "deliverables" / "notes.txt"
        same.parent.mkdir(parents=True, exist_ok=True)
        same.write_text(notes, encoding="utf-8")
        other = self.agent.dir / "deliverables" / "old-notes.txt"
        other.write_text("- Last year's tide tables.", encoding="utf-8")
        check = self.agent.dir / "evidence" / "package-check.txt"
        check.parent.mkdir(parents=True, exist_ok=True)
        check.write_text("harbour-1.2.zip sha256 0f3a; permissions unchanged; files changed: pier.js", encoding="utf-8")
        with mock.patch.object(self.tools, "_readable", side_effect=lambda path: Path(path)):
            said = self.tools.call("request_action_approval", {
                "kind": "publish", "what": "PUT the notes", "why": "Harbour notes", "does": "Publishes them once",
                "overview": "Publishes the March notes: two points and what they need.",
                "shows": json.dumps({"release_notes": {"en-US": notes}}), "appendix": [str(same), str(other), str(check)],
                "drafts": [str(same), str(other)],
                "items": [{"title": "Tide tables", "detail": "For March, from the office."}, "The pier hours"],
                "wait_minutes": 0})
        asks = self.requests.get(said["id"])["asks"]
        self.assertEqual(asks["overview"], "Publishes the March notes: two points and what they need.")
        self.assertEqual(asks["items"], [{"title": "Tide tables", "detail": "For March, from the office."},
                                         {"title": "The pier hours", "detail": ""}])
        self.assertEqual(asks["files"], [str(same), str(other), str(check)], "the appendix: its files' paths, links")
        self.assertEqual(asks["appendix_matches"], {str(same): True, str(other): False},
                         "each draft said the same as what is sent, or not; the package check: no mark")
        # NONE NAMED A DRAFT (the user, 2026-12-01: a package check said "NOT the same as what is sent"): a file most of
        # whose words go out is compared, a check is not
        from personalized_agent.common.action_requests import appendix_matches
        self.assertEqual(appendix_matches([str(same), str(check)], asks["shows"]), {str(same): True})
        web_js = (Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web" / "notes.js"
                  ).read_text(encoding="utf-8")
        for drawn in ('<div class="side-action-overview chat-message">${linkify(escapeHtml(overview || one.what))}</div>',
                      "function sideCardItems(one)", 'class="side-action-appendix"', 'data-file-path="${escapeHtml(path)}"',
                      '"the same as what is sent" : "NOT the same as what is sent"'):
            self.assertIn(drawn, web_js)

    def test_a_held_step_with_a_kept_account_needs_its_overview(self) -> None:
        self._signed_in()
        said = self.tools.call("use_account", {"action": "click", "account": "Harbour shop", "target": "Send",
                                               "why": "the harbour briefing"})
        self.assertIn("YOUR OVERVIEW", said["error"])
        self.assertEqual((self.page.clicked, self.requests.pending()), ([], []), "nothing asked, nothing done")
        said = self._click("Send")
        self.assertEqual(self.requests.get(said["request"])["asks"]["overview"], "The agent asks your click for this.")

    def test_a_store_submit_through_the_tool_waits_for_the_click(self) -> None:
        self.accounts.add(kind="chrome_web_store", name="Store", site="https://chromewebstore.googleapis.com",
                          secrets={"client_id": "cid", "client_secret": "cs", "refresh_token": "rt"},
                          actions=["submit"], extra={"item_id": "abcitem", "publisher_id": "pub-1"}, by="user")
        package = self.agent.dir / "extension-0.0.4.zip"
        package.write_bytes(b"PK\x03\x04 made up")
        with mock.patch.object(web, "_request") as sent, \
                mock.patch.object(self.tools, "_readable", side_effect=lambda path: package):
            said = self.tools.call("use_account", {"overview": "The agent asks your click for this.", "action": "chrome_web_store_submit", "account": "Store",
                                                   "file": str(package), "why": "Release 0.0.4"})
        sent.assert_not_called()
        self.assertIn("waits for the user's click", said["waiting_for_the_user"])
        asked = self.requests.get(said["request"])
        self.assertEqual((asked["kind"], asked["account"], asked["why"], asked["run"]),
                         ("publish", "Store", "Release 0.0.4", "run_tide"))

    def test_a_held_one_carried_on_says_to_make_the_step_again(self) -> None:
        assigned = []
        self.app.accounts.add(kind="api_token", name="Tide API", site="https://api.tides.example",
                              secrets={"token": "tk-made-up"}, actions=["login"], by="user")
        one = self.app.action_requests.request("other", "GET https://api.tides.example/v1/tides - with Tide API",
                                               "Harbour briefing", "Your agent makes this one call",
                                               site="https://api.tides.example", account="Tide API", run="run_ended",
                                               project_title="Harbour briefing")
        done = self.app.action_requests.answer_by_click(one["id"], True)
        with mock.patch.object(self.app.work, "run_going", return_value=False), \
                mock.patch.object(self.app.work, "run", return_value={"unit_name": "Harbour briefing",
                                                                      "instruction": "Write the harbour briefing",
                                                                      "folder": "C:/w"}), \
                mock.patch.object(self.app, "_work_apart", side_effect=lambda *a: assigned.append(a) or {}):
            self.app.action_request_answered(done)
        self.assertIn("make the same use_account step again with the account Tide API", assigned[0][0])

    def test_a_run_that_ended_is_carried_on_with_the_approval(self) -> None:
        assigned = []
        one = self.app.action_requests.request("login", "Sign in to https://shop.harbour.example", "Harbour briefing",
                                               "Your agent signs in once", site="https://shop.harbour.example",
                                               account="Harbour shop", run="run_ended", project_title="Harbour briefing")
        done = self.app.action_requests.answer_by_click(one["id"], True)
        with mock.patch.object(self.app.work, "run_going", return_value=False), \
                mock.patch.object(self.app.work, "run", return_value={"unit_name": "Harbour briefing",
                                                                      "instruction": "Write the harbour briefing",
                                                                      "folder": "C:/w"}), \
                mock.patch.object(self.app, "_work_apart", side_effect=lambda *a: assigned.append(a) or {}):
            self.app.action_request_answered(done)
        self.assertIn("THEY APPROVED IT BY THEIR CLICK", assigned[0][0])
        self.assertIn("use_account login", assigned[0][0])
        self.assertIn("Write the harbour briefing", assigned[0][0])


class ThePanelTests(unittest.TestCase):
    def test_its_tab_its_drawer_its_buttons_and_its_words(self) -> None:
        page = (WEB / "notes.html").read_text(encoding="utf-8")
        script = (WEB / "notes.js").read_text(encoding="utf-8")
        # A CATEGORY OF THE WORK DRAWER, NOT A DRAWER OF ITS OWN (the user, 2026-11-26: "approves和work放一起吧").
        self.assertNotIn('data-drawer="actions"', page)
        self.assertIn('<div id="side-drawer-actions" class="side-drawer-actions"></div>', script)
        # (Its tab among the drawers' - the whole line: tests/test_side_board.py test_one_button_on_the_edge.)
        self.assertIn('id="side-actions-count"', script)
        self.assertIn("/api/action-requests/${encodeURIComponent(id)}/${approve ? \"approve\" : \"decline\"}", script)
        self.assertIn("if (!at || !event.isTrusted) return;", script, "a person's press only")
        self.assertIn('line.addEventListener("actions", () => sideActionsLoad());', script)
        for words in ("data-action-approve", "data-action-decline", "If you approve:", "Expires"):
            self.assertIn(words, script)
        for gone in ("Amount:", "Merchant:", "Paid with:", "card ending"):
            self.assertNotIn(gone, script)
        table = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        for words in ("Approvals", "If you approve:", "Nothing waits for your click.", "Waiting for your click: {0}"):
            self.assertIn(words, table)


if __name__ == "__main__":
    unittest.main()
