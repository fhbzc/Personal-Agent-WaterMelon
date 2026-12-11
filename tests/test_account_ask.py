"""AN ACCOUNT ASKED FOR IN THE SIDE PANEL, ADDED IN ITS CARD (the user, 2026-11-29: "模型应该直接有一个request (在approval里）
告诉我是什么账号，什么网站 让我approve login"; "聊天和work都能自己发"; "点两次吧"; "登录（只是登进去看）不用点；提交、发布、发送、删除
仍每次点"; a Chrome Web Store account by signing in to Google under the app's own client - "不是就登陆我的google 账号就好了吗").
Everything here is made up; no keychain, browser or Google is touched."""

from __future__ import annotations

import json
import threading
import time
import unittest
import urllib.parse
import urllib.request
from unittest import mock

import support  # noqa: F401
from support import ROOT, TemporaryAgent

from personalized_agent.common import account_web as web
from personalized_agent.common.accounts import kind_for
from personalized_agent.common.action_requests import (DECLINED, PENDING, USED, ActionRequestError, ActionRequests)

WEB = ROOT / "personalized_agent" / "api" / "web"


class _Request(dict):
    params: dict = {}

    def require(self, key):
        return self[key]


class TheCardAskedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.requests = ActionRequests(self.agent.app.db)

    def test_the_site_bound_by_the_code_a_stores_address_its_account(self) -> None:
        self.assertEqual(kind_for("https://chromewebstore.google.com/devconsole"),
                         ("chrome_web_store", "https://chromewebstore.googleapis.com"))
        self.assertEqual(kind_for("addons.mozilla.org/developers/"), ("firefox_addons", "https://addons.mozilla.org"))
        self.assertEqual(kind_for("https://forum.harbour.example/login?next=/inbox"),
                         ("password", "https://forum.harbour.example"))
        self.assertEqual(kind_for("https://api.tides.example/v1", "api_token"), ("api_token", "https://api.tides.example"))
        self.assertEqual(kind_for("javascript:alert(1)"), ("", ""))

    def test_asked_with_its_site_kind_what_it_may_do_and_why_once(self) -> None:
        one = self.requests.request_account("https://addons.mozilla.org/en-US/developers/", "Send version 0.0.11",
                                            hints={"addon_id": "tide@harbour.example", "password": "never kept"})
        self.assertEqual((one["kind"], one["status"], one["site"], one["account"]),
                         ("account", PENDING, "https://addons.mozilla.org", ""))
        self.assertEqual(one["asks"]["account_kind"], "firefox_addons")
        self.assertEqual(one["asks"]["actions"], ["submit"], "a store's account is for sending versions")
        self.assertEqual(one["asks"]["hints"], {"addon_id": "tide@harbour.example"}, "nothing else carried")
        self.assertIn("addons.mozilla.org", one["what"])
        self.assertIn("never sees its password or key", one["does"])
        self.assertIn("Signing in needs no click", one["does"])
        # Asked again - by a work this time: the same card, now that work's.
        again = self.requests.request_account("https://addons.mozilla.org", "Release", run="run_tide",
                                              project_title="Harbour release")
        self.assertEqual(again["id"], one["id"])
        self.assertEqual((again["run"], again["project_title"]), ("run_tide", "Harbour release"))
        self.assertEqual(len(self.requests.pending()), 1)

    def test_a_sign_in_page_kept_as_its_page_and_login_by_default(self) -> None:
        one = self.requests.request_account("https://forum.harbour.example/login", "Read the harbour board")
        self.assertEqual((one["site"], one["asks"]["actions"], one["asks"]["hints"]["login_url"]),
                         ("https://forum.harbour.example", ["login"], "https://forum.harbour.example/login"))

    def test_never_a_finance_site_never_without_why_and_approve_alone_adds_nothing(self) -> None:
        for site in ("https://www.paypal.com/signin", "https://www.chase.com", "https://tidepay.example"):
            with self.assertRaisesRegex(ActionRequestError, "no finance account"):
                self.requests.request_account(site, "Pay the harbour fee")
        with self.assertRaisesRegex(ActionRequestError, "why"):
            self.requests.request_account("https://forum.harbour.example", "")
        with self.assertRaisesRegex(ActionRequestError, "request_account"):
            self.requests.request("account", "Add an account", "x", "y", site="https://forum.harbour.example")
        one = self.requests.request_account("https://forum.harbour.example", "Read the harbour board")
        with self.assertRaisesRegex(ActionRequestError, "Approve alone adds nothing"):
            self.requests.answer_by_click(one["id"], True)
        self.assertEqual(self.requests.answer_by_click(one["id"], False)["status"], DECLINED, "declined as any")


class AddedInItsCardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        from personalized_agent.api.routes import build_routes, find_route
        self.routes, self.find = build_routes(self.app), find_route
        self.told = []
        patcher = mock.patch.object(self.app.delivery, "send", side_effect=lambda *a, **k: self.told.append((a, k)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _add(self, ident, **body):
        handler, places = self.find(self.routes, "POST", f"/api/action-requests/{ident}/account")
        self.assertIs(handler, self.routes[("POST", "/api/action-requests/<id>/account")])
        asked = _Request(body)
        asked.params = places
        return handler(asked)

    def test_more_for_a_kept_account_asked_on_a_card_and_let_by_the_click(self) -> None:
        """The user, 2026-11-29: "那agent怎么不提供request呢" (a Chrome Web Store account allowed to submit could not read)
        - "改"."""
        from personalized_agent.common.accounts import AccountError
        accounts = self.app.accounts
        accounts.add(kind="chrome_web_store", name="Store", site="https://chromewebstore.googleapis.com",
                     secrets={"client_id": "c", "client_secret": "s", "refresh_token": "r"}, actions=["submit"],
                     extra={"item_id": "abcitem", "publisher_id": "pub-1"}, by="user")
        self.assertEqual(accounts.check("Store", "login", "https://chromewebstore.googleapis.com/v2/x")["name"], "Store",
                         "a store's account allowed to submit reads too")
        accounts.add(kind="password", name="Harbour forum", site="https://forum.harbour.example",
                     secrets={"password": "made-up"}, actions=["login"], by="user")
        with self.assertRaisesRegex(AccountError, "use_account ask_user_for_more"):
            accounts.check("Harbour forum", "submit")
        told = []
        with mock.patch.object(self.app, "continue_work", side_effect=lambda run, said, title="": told.append(said)):
            asked = self.app.action_requests.request_more(accounts.get("Harbour forum"), ["submit"],
                                                          "Post the tide notice", run="run_tide",
                                                          project_title="Harbour briefing")
            self.assertEqual((asked["kind"], asked["account"], asked["asks"]["add"]), ("more", "Harbour forum", ["submit"]))
            self.assertIn("also send, upload and publish", asked["what"])
            handler, places = self.find(self.routes, "POST", f"/api/action-requests/{asked['id']}/approve")
            request = _Request({})
            request.params = places
            handler(request)
        self.assertEqual(accounts.get("Harbour forum")["actions"], ["login", "submit"], "let by the user's click")
        self.assertEqual(self.app.action_requests.get(asked["id"])["status"], "used")
        self.assertIn("THE USER LET THE ACCOUNT Harbour forum ALSO submit", told[0])
        with self.assertRaisesRegex(Exception, "already"):
            self.app.action_requests.request_more(accounts.get("Harbour forum"), ["submit"], "again")

    def test_a_websites_account_kept_for_the_cards_site_alone_and_said_back(self) -> None:
        from personalized_agent.api.errors import ApiError
        one = self.app.action_requests.request_account("https://forum.harbour.example/login", "Read the harbour board",
                                                       run="run_tide")
        listed = self.routes[("GET", "/api/action-requests")](_Request())
        self.assertEqual(listed["pending"][0]["asks"]["account_kind"], "password")
        with mock.patch.object(self.app.work, "run_going", return_value=True):
            said = self._add(one["id"], name="Harbour forum", username="tide@harbour.example",
                             secrets={"password": "s3cret-tide"}, site="https://evil.example")
        kept = self.app.accounts.get("Harbour forum")
        self.assertEqual((kept["site"], kept["actions"], kept["added_by"]), ("https://forum.harbour.example", ["login"],
                                                                            "user"), "the card's site, not one sent")
        self.assertEqual(kept["extra"]["login_url"], "https://forum.harbour.example/login")
        self.assertIn("only for https://forum.harbour.example", said["said"])
        done = self.app.action_requests.get(one["id"])
        self.assertEqual((done["status"], done["account"]), (USED, "Harbour forum"))
        for where in (json.dumps(said), json.dumps(done),
                      json.dumps([dict(r) for r in self.app.db.query("SELECT * FROM action_requests")])):
            self.assertNotIn("s3cret-tide", where)
        # SAID BACK PLAINLY (the user, 2026-11-21: "agent添加之后要有明确反馈").
        self.assertTrue(any("Harbour forum" in str(args) for args, _ in self.told))
        with self.assertRaisesRegex(ApiError, "no longer waiting"):
            self._add(one["id"], name="Again", secrets={"password": "x"})

    def test_refused_where_the_account_cannot_be_kept_and_still_waits(self) -> None:
        from personalized_agent.api.errors import ApiError
        one = self.app.action_requests.request_account("https://forum.harbour.example", "Read the harbour board")
        with self.assertRaisesRegex(ApiError, "missing: password"):
            self._add(one["id"], name="Harbour forum", secrets={})
        self.assertEqual(self.app.action_requests.get(one["id"])["status"], PENDING)
        with mock.patch.object(self.app, "screen_control", mock.Mock(on=True)):
            with self.assertRaisesRegex(ApiError, "has the screen"):
                self._add(one["id"], name="Harbour forum", secrets={"password": "x"})
        other = self.app.action_requests.request("send", "Send the notes", "Harbour", "Sends it once")
        with self.assertRaisesRegex(ApiError, "no such request for an account"):
            self._add(other["id"], name="x", secrets={"password": "x"})

    def test_a_chrome_web_store_account_by_signing_in_under_the_apps_own_client(self) -> None:
        from personalized_agent.api.errors import ApiError
        from personalized_agent.common import google_client
        one = self.app.action_requests.request_account("https://chromewebstore.google.com", "Publish 0.0.11",
                                                       hints={"item_id": "abcitem"})
        with mock.patch.object(google_client, "CLIENT_ID", ""), mock.patch.object(google_client, "CLIENT_SECRET", ""):
            self.assertFalse(self.routes[("GET", "/api/accounts")](_Request())["google_client"])
            with self.assertRaisesRegex(ApiError, "OAuth client"):
                self._add(one["id"], name="Chrome Web Store")
        with mock.patch.object(google_client, "CLIENT_ID", "app-client.apps.example"), \
                mock.patch.object(google_client, "CLIENT_SECRET", "app-secret"), \
                mock.patch.object(web, "cws_authorize", return_value="refresh-made-up") as allowed:
            self.assertTrue(self.routes[("GET", "/api/action-requests")](_Request())["pending"][0]["asks"]["google_client"])
            # ITS PUBLISHER'S OWN ID ASKED FIRST (the user, 2026-11-29: "不再默认填 me") - Google's page not opened without.
            with self.assertRaisesRegex(ApiError, "publisher ID.*Developer Dashboard"):
                self._add(one["id"], name="Chrome Web Store", extra={"publisher_id": "me"})
            allowed.assert_not_called()
            said = self._add(one["id"], name="Chrome Web Store", extra={"publisher_id": "pub-5678"})
        allowed.assert_called_once_with("app-client.apps.example", "app-secret")
        kept = self.app.accounts.get("Chrome Web Store")
        self.assertEqual((kept["kind"], kept["actions"], kept["extra"]["item_id"], kept["extra"]["publisher_id"]),
                         ("chrome_web_store", ["submit"], "abcitem", "pub-5678"))
        self.assertIn('sideAccountField("Publisher ID (Developer Dashboard > Account)", "publisher_id"',
                      (ROOT / "personalized_agent" / "api" / "web" / "notes.js")
                      .read_text(encoding="utf-8"), "asked on its card")
        self.assertEqual(self.app.accounts.secrets(kept)["refresh_token"], "refresh-made-up")
        self.assertNotIn("refresh-made-up", json.dumps(said))

    def test_the_work_that_asked_and_ended_is_carried_on_with_it(self) -> None:
        assigned = []
        one = self.app.action_requests.request_account("https://forum.harbour.example", "Read the harbour board",
                                                       run="run_ended", project_title="Harbour briefing")
        with mock.patch.object(self.app.work, "run_going", return_value=False), \
                mock.patch.object(self.app.work, "run", return_value={"unit_name": "Harbour briefing",
                                                                      "instruction": "Write the harbour briefing",
                                                                      "folder": "C:/w"}), \
                mock.patch.object(self.app, "_work_apart", side_effect=lambda *a: assigned.append(a) or {}):
            self._add(one["id"], name="Harbour forum", secrets={"password": "s3cret-tide"})
        self.assertIn("THEY ADDED IT", assigned[0][0])
        self.assertIn('use_account with that account', assigned[0][0])
        self.assertNotIn("s3cret-tide", assigned[0][0])


class TheWorkAsksTests(unittest.TestCase):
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
        self.tools.accounts, self.tools.action_requests = self.app.accounts, self.app.action_requests
        self.tools.run_id = "run_tide"
        self.tools.asked_for = {"project": "unit_harbour", "title": "Harbour release"}
        patcher = mock.patch("personalized_agent.agent.work.tools.ACTION_LOOK_SECONDS", 0.05)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_asked_waited_for_and_its_name_said_once_added(self) -> None:
        def add_soon():
            time.sleep(0.3)
            [one] = self.app.action_requests.pending()
            kept = self.app.accounts.add(kind="firefox_addons", name="Firefox Add-ons", site="https://addons.mozilla.org",
                                         secrets={"jwt_issuer": "user:1", "jwt_secret": "made-up"},
                                         actions=["submit"], by="user")
            self.app.action_requests.account_added(one["id"], kept)
        threading.Thread(target=add_soon, daemon=True).start()
        said = self.tools.call("use_account", {"action": "ask_user_for_account", "url": "https://addons.mozilla.org",
                                               "why": "Send version 0.0.11", "item": "tide@harbour.example",
                                               "wait_minutes": 0.2})
        self.assertEqual((said["status"], said["account"]), ("added", "Firefox Add-ons"))
        self.assertIn('use_account with account "Firefox Add-ons"', said["said"])
        asked = self.app.action_requests.get(said["id"])
        self.assertEqual((asked["run"], asked["project_title"], asked["asks"]["hints"]),
                         ("run_tide", "Harbour release", {"addon_id": "tide@harbour.example"}))

    def test_not_added_in_time_it_waits_and_declined_it_is_not_asked_again(self) -> None:
        said = self.tools.call("use_account", {"action": "ask_user_for_account", "url": "https://forum.harbour.example",
                                               "why": "Read the harbour board", "wait_minutes": 0.01})
        self.assertEqual(said["status"], PENDING)
        self.assertIn("add it in the card in their side panel", said["said"])
        self.app.action_requests.answer_by_click(said["id"], False)
        again = self.tools.call("use_account", {"action": "ask_user_for_account", "id": said["id"]})
        self.assertIn("declined to add it. Think out why first", again["said"])
        refused = self.tools.call("use_account", {"action": "ask_user_for_account", "url": "https://www.chase.com",
                                                  "why": "Pay the fee"})
        self.assertIn("no finance account", refused["error"])


class TheChatAsksTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_its_tool_its_line_and_the_work_it_hands_over_told(self) -> None:
        from personalized_agent.agent.core import account_ask
        self.assertTrue(self.app.agent.tools.has("ask_for_account"))
        self.assertIn("ask_for_account", self.app.EVENT_ACTING_TOOLS, "reviewed where outside text is in its hands")
        said = account_ask.ask(self.app.action_requests, {"url": "https://chromewebstore.google.com", "why": "Publish",
                                                          "item": "abcitem"})
        [one] = self.app.action_requests.pending()
        self.assertEqual((said["asked"], one["asks"]["account_kind"], one["asks"]["hints"]),
                         (one["id"], "chrome_web_store", {"item_id": "abcitem"}))
        self.assertEqual(one["run"], "", "the chat's own")
        self.assertIn("never ask for one in words", account_ask.DESCRIPTION)
        line = account_ask.context_line(self.app.accounts)
        self.assertIn("none yet", line)
        self.assertIn("do not offer to take over the screen", line)
        self.app.accounts.add(kind="password", name="Harbour forum", site="https://forum.harbour.example",
                              secrets={"password": "s3cret-tide"}, actions=["login"], by="user")
        line = account_ask.context_line(self.app.accounts)
        self.assertIn("Harbour forum (https://forum.harbour.example: sign in and look)", line)
        self.assertNotIn("s3cret-tide", line)
        self.assertIn("ACCOUNTS THE USER KEPT FOR YOU", self.app._more_context(None))
        spec = next(one for one in self.app.agent.tools.specs if one.name == "assign_work")
        self.assertIn("WITH AN ACCOUNT THE USER KEPT", spec.description)


class GoogleSignInTests(unittest.TestCase):
    def test_its_consent_page_asked_with_pkce_and_the_code_exchanged_with_the_verifier(self) -> None:
        sent = {}

        def open_page(url):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            sent["asked"] = query

            def answer():
                back = query["redirect_uri"][0] + "/?" + urllib.parse.urlencode(
                    {"code": "code-made-up", "state": query["state"][0]})
                urllib.request.urlopen(back, timeout=5).read()
            threading.Thread(target=answer, daemon=True).start()

        def exchanged(method, url, headers=None, body=None, timeout=60):
            sent["exchange"] = urllib.parse.parse_qs(body.decode())
            return {"status": 200, "data": {"refresh_token": "refresh-made-up"}}
        with mock.patch.object(web, "_request", side_effect=exchanged):
            token = web.cws_authorize("client.apps.example", "secret-made-up", open_page=open_page, wait_s=10)
        self.assertEqual(token, "refresh-made-up")
        asked = sent["asked"]
        self.assertEqual((asked["scope"][0], asked["code_challenge_method"][0]), (web.CWS_SCOPE, "S256"))
        import base64
        import hashlib
        verifier = sent["exchange"]["code_verifier"][0]
        self.assertEqual(base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode(),
                         asked["code_challenge"][0])
        self.assertEqual(web.CWS_SCOPE, "https://www.googleapis.com/auth/chromewebstore", "the store alone")


class ThePanelTests(unittest.TestCase):
    def test_the_card_its_form_its_route_and_its_words(self) -> None:
        script = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn("function sideAccountHtml(one)", script)
        self.assertIn("/api/action-requests/${encodeURIComponent(id)}/account", script)
        body = script[script.index('closest("#side-drawer-actions .side-account-form, #side-drawer-task .side-account-form")'):]
        self.assertIn("if (!event.isTrusted) return;", body[:400], "a person's press only")
        words = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        for said in ("Add it here", "Sign in with Google and add", "Add the account", "It may:", "Account added: {0}",
                     "Sign in and look - no click needed", "Send, upload and publish - each time with your click"):
            self.assertIn(said, words, said)


if __name__ == "__main__":
    unittest.main()
