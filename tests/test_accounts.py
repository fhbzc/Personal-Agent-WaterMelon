"""Accounts the agent may sign in with (the user, 2026-11-21: "我觉得要做个account系统，允许agent能够保存某些账号密码登录，登录的是
给定的网址"; "每次让agent加某个账号的密码，用作哪个网站都需要用户explicitly给指示 ... agent添加之后要有明确反馈，然后只允许agent登录
这个账号"; "比如submit extension, agent能全自动做好就行"). Everything here is made up; no real keychain is touched."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.common import account_web as web
from personalized_agent.common.accounts import AccountError, Accounts, site_of
from personalized_agent.common.action_requests import PENDING, USED, ActionRequests, use_fingerprint


def _with_a_click(requests, use):
    """A use of a kept key, as the user's click lets it go (the user, 2026-11-22: "可以等，我就点一下就行"): asked first -
    nothing done - then approved in the side panel, then made again. (What was asked, what it then said.)"""
    asked = use()
    requests.answer_by_click(asked["request"], True)
    return asked, use()


def _manifest_zip(path, version):
    import zipfile
    with zipfile.ZipFile(path, "w") as packed:
        packed.writestr("manifest.json", json.dumps({"manifest_version": 3, "name": "Tide", "version": version}))
    return path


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


class AccountsKeptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.vault, self.reported = _Vault(), []
        self.accounts = Accounts(self.agent.app.db, self.vault, report=lambda *a: self.reported.append(a))

    def _add(self, **more):
        args = dict(kind="password", name="Harbour forum", site="https://forum.harbour.example/login",
                    username="tide@example.com", secrets={"password": "s3cret-tide"}, actions=["login"], by="user")
        args.update(more)
        return self.accounts.add(**args)

    def test_only_the_user_adds_one_and_it_is_said_back_plainly(self) -> None:
        with self.assertRaises(AccountError):
            self._add(by="agent")
        one = self._add()
        self.assertEqual(one["site"], "https://forum.harbour.example")
        self.assertIn("only for https://forum.harbour.example", one["said"])
        self.assertIn("sign in and look", one["said"])
        # 2026-11-22: "算了，你把所有信用卡功能都撤销" - paying never; 2026-11-29: signing in needs no click, each change one.
        self.assertIn("Paying is never done by the agent", one["said"])
        self.assertIn("Signing in needs no click; each send, post, delete, invite or share there waits for yours",
                      one["said"])
        self.assertEqual(self.reported[0][0], "account_added")

    def test_its_secrets_in_the_keychain_never_in_the_database_or_the_list(self) -> None:
        one = self._add()
        self.assertEqual(self.vault.kept[f"account:{one['id']}"]["password"], "s3cret-tide")
        rows = json.dumps([dict(r) for r in self.agent.app.db.query("SELECT * FROM accounts")])
        self.assertNotIn("s3cret-tide", rows)
        self.assertNotIn("s3cret-tide", json.dumps(self.accounts.list()))

    def test_only_on_its_own_site_only_for_what_was_allowed_never_paying(self) -> None:
        self._add()
        self.assertEqual(self.accounts.check("Harbour forum", "login", "https://forum.harbour.example/inbox")["name"],
                         "Harbour forum")
        with self.assertRaisesRegex(AccountError, "only for https://forum.harbour.example"):
            self.accounts.check("Harbour forum", "login", "https://forum.harbour.example.evil.test/login")
        with self.assertRaisesRegex(AccountError, "may not submit"):
            self.accounts.check("Harbour forum", "submit", "https://forum.harbour.example/post")
        with self.assertRaisesRegex(AccountError, "never"):
            self.accounts.check("Harbour forum", "pay", "https://forum.harbour.example/pay")
        with self.assertRaisesRegex(AccountError, "ask_user_for_account"):
            self.accounts.check("Lighthouse shop", "login", "https://shop.example")

    def test_what_it_may_do_changed_and_taken_off_by_the_user_only(self) -> None:
        one = self._add()
        with self.assertRaises(AccountError):
            self.accounts.set_actions(one["id"], ["login", "submit"], by="agent")
        self.assertEqual(self.accounts.set_actions(one["id"], ["login", "submit", "pay"], by="user")["actions"],
                         ["login", "submit"], "paying is never one")
        with self.assertRaises(AccountError):
            self.accounts.delete(one["id"], by="agent")
        self.assertTrue(self.accounts.delete(one["id"], by="user"))
        self.assertEqual(self.vault.kept, {}, "its secrets gone from the keychain too")

    def test_a_site_by_its_address(self) -> None:
        self.assertEqual(site_of("forum.harbour.example/login?x=1"), "https://forum.harbour.example")
        self.assertEqual(site_of("http://127.0.0.1:8080/a"), "http://127.0.0.1:8080")
        self.assertEqual(site_of("javascript:alert(1)"), "")


class TheStoreTests(unittest.TestCase):
    """The Chrome Web Store, through its API v2: a token, the zip uploaded and waited for, then published."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.accounts = Accounts(self.agent.app.db, _Vault())
        self.accounts.add(kind="chrome_web_store", name="Store", site="https://chromewebstore.googleapis.com",
                          secrets={"client_id": "cid", "client_secret": "cs", "refresh_token": "rt"},
                          actions=["submit"], extra={"item_id": "abcitem", "publisher_id": "pub-1234"}, by="user")
        self.folder = tempfile.mkdtemp()
        self.zip = Path(self.folder) / "extension-0.0.4.zip"
        self.zip.write_bytes(b"PK\x03\x04 made up")
        self.requests = ActionRequests(self.agent.app.db)

    def _submit(self, **more):
        return web.cws_submit(self.accounts, "Store", self.zip, requests=self.requests, **more)

    def test_uploaded_waited_for_and_published(self) -> None:
        asked = []

        def answer(method, url, headers=None, body=None, timeout=60):
            asked.append((method, url))
            if "oauth2" in url:
                return {"status": 200, "data": {"access_token": "at"}}
            if url.endswith(":upload"):
                return {"status": 200, "data": {"uploadState": "UPLOAD_IN_PROGRESS"}}
            if url.endswith(":fetchStatus"):
                return {"status": 200, "data": {"lastAsyncUploadState": "SUCCEEDED"}}
            return {"status": 200, "data": {"state": "PENDING_REVIEW"}}
        with mock.patch.object(web, "_request", side_effect=answer), mock.patch.object(web.time, "sleep"):
            _asked, said = _with_a_click(self.requests, self._submit)
        self.assertNotIn("error", said)
        self.assertEqual([m for m, _u in asked], ["POST", "POST", "GET", "POST"])
        self.assertTrue(asked[1][1].endswith("/upload/v2/publishers/pub-1234/items/abcitem:upload"))
        self.assertTrue(asked[3][1].endswith("/v2/publishers/pub-1234/items/abcitem:publish"))
        self.assertEqual(self.accounts.get("Store")["uses"], 1)

    def test_a_plain_call_goes_with_its_google_token(self) -> None:
        """The user, 2026-11-29: "路 B 补通行证" - the Chrome Web Store's own pass, not an empty one."""
        sent = []

        def answer(method, url, headers=None, body=None, timeout=60):
            if "oauth2" in url:
                return {"status": 200, "data": {"access_token": "at-made-up"}}
            sent.append((method, url, headers))
            return {"status": 200, "data": {"state": "PUBLISHED"}}
        self.accounts.set_actions("Store", ["login", "submit"], by="user")
        with mock.patch.object(web, "_request", side_effect=answer):
            said = web.api_request(self.accounts, "Store", "GET",
                                   "https://chromewebstore.googleapis.com/v2/publishers/pub-1234/items/abcitem:fetchStatus")
        self.assertEqual(said["status"], 200, "a plain read: no click")
        self.assertEqual(sent[0][2], {"Authorization": "Bearer at-made-up"})

    def test_never_publishers_me_and_the_user_changes_it(self) -> None:
        """The user, 2026-11-29: refused 403 with "publishers/me" - "不再默认填 me"; "已存的账号允许修改发布者 ID"."""
        for kept in ("me", ""):
            self.accounts.set_extra("Store", "publisher_id", kept, by="user")
            with mock.patch.object(web, "_request") as sent:
                with self.assertRaisesRegex(AccountError, "has no publisher ID.*Developer Dashboard"):
                    self._submit()
                sent.assert_not_called()
            self.assertEqual(self.requests.pending(), [], "nothing asked of the user for a call bound to fail")
        changed = self.accounts.set_extra("Store", "publisher_id", " pub-9 ", by="user")
        self.assertEqual(changed["extra"], {"item_id": "abcitem", "publisher_id": "pub-9"})
        with self.assertRaisesRegex(AccountError, "by the user only"):
            self.accounts.set_extra("Store", "publisher_id", "pub-x")
        with self.assertRaisesRegex(AccountError, "only publisher_id"):
            self.accounts.set_extra("Store", "client_secret", "x", by="user")

    def test_a_failed_upload_said_and_nothing_published(self) -> None:
        def answer(method, url, headers=None, body=None, timeout=60):
            if "oauth2" in url:
                return {"status": 200, "data": {"access_token": "at"}}
            return {"status": 400, "data": {"error": {"message": "version must be higher"}}}
        with mock.patch.object(web, "_request", side_effect=answer):
            _asked, said = _with_a_click(self.requests, self._submit)
        self.assertIn("error", said)
        self.assertNotIn("published", said)

    def test_each_upload_waits_for_the_users_click_and_goes_once(self) -> None:
        # 2026-11-22: "可以等，我就点一下就行" - a kept key used only with the user's click for exactly that use.
        _manifest_zip(self.zip, "0.0.4")
        sent = []

        def answer(method, url, headers=None, body=None, timeout=60):
            sent.append(url)
            if "oauth2" in url:
                return {"status": 200, "data": {"access_token": "at"}}
            return {"status": 200, "data": {"uploadState": "SUCCEEDED", "state": "PENDING_REVIEW"}}
        with mock.patch.object(web, "_request", side_effect=answer), mock.patch.object(web.time, "sleep"):
            waiting = self._submit(why="Release the tide extension 0.0.4",
                                   asked_for={"run": "run_tide", "project": "unit_tide", "title": "Tide release"})
            self.assertIn("waits for the user's click", waiting["waiting_for_the_user"])
            self.assertEqual(sent, [], "nothing sent before the click - not even for a token")
            [asked] = self.requests.pending()
            self.assertEqual((asked["kind"], asked["site"], asked["account"], asked["run"], asked["project_title"]),
                             ("publish", "https://chromewebstore.googleapis.com", "Store", "run_tide", "Tide release"))
            self.assertIn("extension-0.0.4.zip (version 0.0.4)", asked["what"])
            self.assertIn("item abcitem", asked["what"])
            self.assertEqual(asked["why"], "Release the tide extension 0.0.4")
            self.assertEqual(self._submit()["request"], asked["id"], "asked once, not again")
            self.requests.answer_by_click(asked["id"], True)
            # Another use - uploaded only, not published - is not the one approved.
            self.assertIn("waiting_for_the_user", self._submit(publish=False))
            self.assertEqual(sent, [])
            said = self._submit()
            self.assertNotIn("error", said)
            self.assertTrue(sent, "sent, once approved")
            self.assertEqual(self.requests.get(asked["id"])["status"], USED)
            sent.clear()
            again = self._submit()
            self.assertIn("waiting_for_the_user", again, "the next one is asked again")
            self.assertEqual(again["request"], asked["id"], "the same card asked again, never a new one")
            self.assertEqual(sent, [])

    def test_never_without_somewhere_to_ask(self) -> None:
        with mock.patch.object(web, "_request") as sent:
            with self.assertRaisesRegex(AccountError, "waits for the user's click in the side panel"):
                web.cws_submit(self.accounts, "Store", self.zip)
        sent.assert_not_called()

    def test_an_approval_naming_the_account_alone_lets_no_upload_go(self) -> None:
        """The user, 2026-12-01: "改吧" - only the step's own card, bound to its file, lets it go."""
        account = self.accounts.get("Store")
        asked = self.requests.request("publish", "Publish the tide extension", "Tide release", "It is published once",
                                      site=account["site"], account="Store",
                                      fingerprint_of=use_fingerprint("publish", account))
        self.requests.answer_by_click(asked["id"], True)

        def answer(method, url, headers=None, body=None, timeout=60):
            if "oauth2" in url:
                return {"status": 200, "data": {"access_token": "at"}}
            return {"status": 200, "data": {"uploadState": "SUCCEEDED"}}
        with mock.patch.object(web, "_request", side_effect=answer) as sent:
            self.assertIn("waiting_for_the_user", self._submit())
            sent.assert_not_called()
        self.assertNotEqual(self.requests.get(asked["id"])["status"], USED, "left unused")

    def test_only_with_submit_allowed_and_a_zip(self) -> None:
        self.accounts.set_actions("Store", ["login"], by="user")
        with self.assertRaisesRegex(AccountError, "may not submit"):
            web.cws_submit(self.accounts, "Store", self.zip)
        self.accounts.set_actions("Store", ["submit"], by="user")
        with self.assertRaisesRegex(AccountError, "no zip"):
            web.cws_submit(self.accounts, "Store", Path(self.folder) / "missing.zip")

    def test_an_authenticators_code(self) -> None:
        # RFC 6238's own: the secret "12345678901234567890", at 59 seconds.
        self.assertEqual(web.totp("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", at=59), "287082")


class FirefoxAddonsTests(unittest.TestCase):
    """2026-11-22: "Browser extension 0.0.6 release 这个属于agent应该自动完成的" - Firefox too, by AMO's API v5."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.accounts = Accounts(self.agent.app.db, _Vault())
        self.accounts.add(kind="firefox_addons", name="Firefox", site="https://addons.mozilla.org",
                          secrets={"jwt_issuer": "user:1:2", "jwt_secret": "made-up"}, actions=["submit"],
                          extra={"addon_id": "tide@harbour.example"}, by="user")
        self.folder = tempfile.mkdtemp()
        self.zip = Path(self.folder) / "extension-0.0.6.zip"
        self.zip.write_bytes(b"PK\x03\x04 made up")
        self.requests = ActionRequests(self.agent.app.db)

    def _submit(self, **more):
        return web.amo_submit(self.accounts, "Firefox", self.zip, requests=self.requests, **more)

    def test_uploaded_checked_and_a_version_made(self) -> None:
        asked = []

        def answer(method, url, headers=None, body=None, timeout=60):
            asked.append((method, url, headers))
            if url.endswith("/upload/"):
                return {"status": 201, "data": {"uuid": "up1", "processed": False}}
            if url.endswith("/upload/up1/"):
                return {"status": 200, "data": {"uuid": "up1", "processed": True, "valid": True}}
            return {"status": 201, "data": {"version": "0.0.6"}}
        with mock.patch.object(web, "_request", side_effect=answer), mock.patch.object(web.time, "sleep"):
            _asked, said = _with_a_click(self.requests, self._submit)
        self.assertTrue(said.get("sent"), said)
        self.assertEqual(said["version"], "0.0.6")
        self.assertTrue(asked[-1][1].endswith("/addons/addon/tide%40harbour.example/versions/"))
        self.assertTrue(all(h["Authorization"].startswith("JWT ") for _m, _u, h in asked))

    def test_its_release_notes_go_with_it_on_the_same_click(self) -> None:
        """The user, 2026-11-29: "路 A 加 release notes" - set after, they took a second call, which failed (401)."""
        notes = "- The tide table reads a new station.\n- A smaller icon."
        made = []

        def answer(method, url, headers=None, body=None, timeout=60):
            if url.endswith("/upload/"):
                return {"status": 201, "data": {"uuid": "up1", "processed": True, "valid": True}}
            made.append(json.loads(body))
            return {"status": 201, "data": {"version": "0.0.6"}}
        with mock.patch.object(web, "_request", side_effect=answer):
            asked, said = _with_a_click(self.requests, lambda: self._submit(release_notes=notes))
        self.assertEqual(made, [{"upload": "up1", "release_notes": {"en-US": notes}}], "with the version, one call")
        self.assertEqual(said["release_notes"], "sent with it")
        card = self.requests.get(asked["request"])
        self.assertIn("with its release notes", card["what"])
        self.assertEqual(json.loads(card["asks"]["shows"]), {"release_notes": {"en-US": notes}}, "shown whole")
        # Other notes: not what was approved.
        with mock.patch.object(web, "_request", side_effect=answer):
            self.assertIn("waiting_for_the_user", self._submit(release_notes={"en-US": "Other words."}))
        self.assertEqual(web._release_notes({"en-US": " a ", "de": ""}), {"en-US": "a"})

    def test_a_plain_call_signs_as_an_upload_does(self) -> None:
        """The user, 2026-11-29: "路 B 补通行证" - a PATCH went with an empty Bearer: 401 "credentials were not provided"."""
        sent = []
        with mock.patch.object(web, "_request", side_effect=lambda m, u, h=None, b=None, timeout=60:
                               sent.append(h) or {"status": 200, "data": {}}):
            asked = web.api_request(self.accounts, "Firefox", "PATCH",
                                    "https://addons.mozilla.org/api/v5/addons/addon/tide/versions/v0.0.6/",
                                    {"release_notes": {"en-US": "Fixed."}}, requests=self.requests)
            self.requests.answer_by_click(asked["request"], True)
            said = web.api_request(self.accounts, "Firefox", "PATCH",
                                   "https://addons.mozilla.org/api/v5/addons/addon/tide/versions/v0.0.6/",
                                   {"release_notes": {"en-US": "Fixed."}}, requests=self.requests)
        self.assertEqual(said["status"], 200)
        self.assertTrue(sent[0]["Authorization"].startswith("JWT "), sent[0])
        self.assertGreater(len(sent[0]["Authorization"]), 40, "a made JWT, not an empty pass")

    def test_each_version_waits_for_the_users_click_and_goes_once(self) -> None:
        # 2026-11-22: "可以等，我就点一下就行".
        _manifest_zip(self.zip, "0.0.6")
        with mock.patch.object(web, "_request", return_value={"status": 201, "data": {
                "uuid": "up1", "processed": True, "valid": True, "version": "0.0.6"}}) as sent:
            waiting = self._submit()
            self.assertIn("waits for the user's click", waiting["waiting_for_the_user"])
            sent.assert_not_called()
            [asked] = self.requests.pending()
            self.assertEqual((asked["kind"], asked["site"], asked["account"]),
                             ("publish", "https://addons.mozilla.org", "Firefox"))
            self.assertIn("extension-0.0.6.zip (version 0.0.6)", asked["what"])
            self.assertIn("tide@harbour.example", asked["what"])
            self.requests.answer_by_click(asked["id"], True)
            self.assertIn("waiting_for_the_user", self._submit(channel="unlisted"), "not the one approved")
            sent.assert_not_called()
            self.assertTrue(self._submit().get("sent"))
            self.assertEqual(self.requests.get(asked["id"])["status"], USED)
            calls = sent.call_count
            self.assertIn("waiting_for_the_user", self._submit(), "the next one is asked again")
            self.assertEqual(sent.call_count, calls)

    def test_its_token_signed_with_the_secret(self) -> None:
        import base64, hashlib, hmac
        token = web._amo_jwt({"jwt_issuer": "user:1:2", "jwt_secret": "made-up"}, now=1000)
        head, body, sign = token.split(".")
        want = base64.urlsafe_b64encode(hmac.new(b"made-up", f"{head}.{body}".encode(), hashlib.sha256).digest()).rstrip(b"=")
        self.assertEqual(sign.encode(), want)
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        self.assertEqual((claims["iss"], claims["iat"], claims["exp"]), ("user:1:2", 1000, 1060))

    def test_not_on_another_site_nor_without_submit(self) -> None:
        self.accounts.set_actions("Firefox", ["login"], by="user")
        with self.assertRaisesRegex(AccountError, "may not submit"):
            web.amo_submit(self.accounts, "Firefox", self.zip)


class AnApiTokenTests(unittest.TestCase):
    """Each call with a kept token that changes something, the user's click for exactly it (2026-11-22: "可以等，我就点一下
    就行"); a plain read goes by itself (2026-11-29: "登录（只是登进去看）不用点")."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.accounts = Accounts(self.agent.app.db, _Vault())
        self.accounts.add(kind="api_token", name="Tide API", site="https://api.tides.example",
                          secrets={"token": "tk-made-up"}, actions=["login", "submit"], by="user")
        self.requests = ActionRequests(self.agent.app.db)

    def _call(self, method="GET", url="https://api.tides.example/v1/tides", body=None):
        return web.api_request(self.accounts, "Tide API", method, url, body, requests=self.requests,
                               asked_for={"run": "run_tide", "title": "Harbour briefing"})

    def test_a_plain_read_goes_at_once_a_change_is_asked_and_nothing_sent(self) -> None:
        with mock.patch.object(web, "_request", return_value={"status": 200, "data": {"ok": True}}) as sent:
            self.assertEqual(self._call()["status"], 200, "a GET: looking, no click")
            self.assertEqual(sent.call_count, 1)
            self.assertEqual(self.requests.pending(), [])
            waiting = self._call("DELETE", "https://api.tides.example/v1/notes/7")
            self.assertEqual(sent.call_count, 1, "nothing more sent")
        self.assertIn("waits for the user's click", waiting["waiting_for_the_user"])
        [asked] = self.requests.pending()
        self.assertEqual((asked["kind"], asked["site"], asked["account"], asked["what"], asked["why"]),
                         ("other", "https://api.tides.example", "Tide API",
                          "DELETE https://api.tides.example/v1/notes/7 - with Tide API", "For the work Harbour briefing"))
        self.assertNotIn("tk-made-up", json.dumps(asked))

    def test_an_empty_body_is_said_to_send_nothing(self) -> None:
        """The user, 2026-12-01: a call sent "{}" was said "with a body" - "what it sends is below, whole" - and below
        was nothing."""
        with mock.patch.object(web, "_request", return_value={"status": 200, "data": {}}):
            self._call("POST", "https://api.tides.example/v1/notes/7:cancel", {})
            self._call("POST", "https://api.tides.example/v1/notes", {"text": "high tide at nine"})
        empty, full = sorted(self.requests.pending(), key=lambda one: "cancel" not in one["what"])
        self.assertNotIn("with a body", empty["what"])
        self.assertIn("It sends no content.", empty["does"])
        self.assertFalse((empty.get("asks") or {}).get("shows"))
        self.assertIn("with a body", full["what"])
        self.assertIn("high tide at nine", full["asks"]["shows"])

    def test_approved_it_goes_once_exactly_that_call(self) -> None:
        with mock.patch.object(web, "_request", return_value={"status": 201, "data": {"ok": True}}) as sent:
            first = self._call("POST", "https://api.tides.example/v1/notes", {"text": "high tide at nine"})
            self.requests.answer_by_click(first["request"], True)
            # Another body, another address: not the call approved.
            self.assertIn("waiting_for_the_user", self._call("POST", "https://api.tides.example/v1/notes",
                                                             {"text": "low tide at three"}))
            self.assertIn("waiting_for_the_user", self._call("POST", "https://api.tides.example/v1/other",
                                                             {"text": "high tide at nine"}))
            sent.assert_not_called()
            said = self._call("POST", "https://api.tides.example/v1/notes", {"text": "high tide at nine"})
            self.assertEqual(said["status"], 201)
            self.assertEqual(sent.call_count, 1)
            self.assertEqual(sent.call_args[0][2], {"Authorization": "Bearer tk-made-up",
                                                    "Content-Type": "application/json"})
            self.assertEqual(self.requests.get(first["request"])["status"], USED)
            self.assertIn("waiting_for_the_user", self._call("POST", "https://api.tides.example/v1/notes",
                                                             {"text": "high tide at nine"}), "asked again")
            self.assertEqual(sent.call_count, 1)
        self.assertEqual(len(self.requests.pending()), 3, "the two others and the next, each left to wait")
        self.assertTrue(all(one["status"] == PENDING for one in self.requests.pending()))

    def test_what_it_sends_is_kept_whole_for_its_card(self) -> None:
        """The user, 2026-11-29: "我不能看到他的release note" - the body was cut with the card's words at 400 characters."""
        notes = "\n".join(f"- change {n}: the tide table reads a new station" for n in range(40))
        with mock.patch.object(web, "_request") as sent:
            asked = self._call("PATCH", "https://api.tides.example/v1/versions/2", {"release_notes": {"en-US": notes}})
            sent.assert_not_called()
        row = self.requests.get(asked["request"])
        self.assertLessEqual(len(row["does"]), 400)
        self.assertNotIn("change 0", row["does"], "the card's words say what approving does, not the body")
        self.assertEqual(json.loads(row["asks"]["shows"]), {"release_notes": {"en-US": notes}}, "whole, its lines kept")
        web_js = (Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web" / "notes.js").read_text(
            encoding="utf-8")
        self.assertIn("${asks.shows && !sideRunsOne(one) ? sideShowsHtml(asks.shows) : \"\"}", web_js, "shown in its card")
        self.assertIn("sideActionHtml(sideActions.pending.find((row) => row.id === one.id))", web_js,
                      "a chat task's ask: its whole card in its panel (2026-11-30)")

    def test_not_on_another_site(self) -> None:
        with self.assertRaisesRegex(AccountError, "only for https://api.tides.example"):
            self._call(url="https://api.lighthouse.example/v1")
        self.assertEqual(self.requests.pending(), [])


class PayingStoppedByTheCodeTests(unittest.TestCase):
    """2026-11-21: "pay之类的用代码拦住" - not only told to the model."""

    def test_a_paying_button_page_or_field_is_refused(self) -> None:
        for words in ("Pay now", "Place your order", "Buy", "Subscribe", "Checkout", "Payments", "立即购买", "确认支付"):
            self.assertTrue(web.paying(words=words), words)
        for words in ("Submit for review", "Publish", "Upload new package", "Save draft", "Display", "Repay"):
            self.assertFalse(web.paying(words=words), words)
        self.assertTrue(web.paying(url="https://shop.harbour.example/checkout/step2"))
        self.assertFalse(web.paying(url="https://forum.harbour.example/new-post"))
        self.assertTrue(web.paying(field="cc-number cardnumber"))
        self.assertFalse(web.paying(field="email username"))

    def test_the_words_that_send_invite_delete_or_publish(self) -> None:
        # 2026-11-22: sending, inviting, deleting and publishing checked by the code - "可以的".
        for words, kind in (("Send", "send"), ("Submit", "send"), ("Resend code", "send"), ("Post", "publish"),
                            ("Publish", "publish"), ("Share", "publish"), ("Delete", "delete"), ("Remove", "delete"),
                            ("Invite", "invite"), ("Send invitation", "invite"), ("Delete post", "delete"),
                            ("发送", "send"), ("提交", "send"), ("确认发送", "send"), ("发布", "publish"),
                            ("分享", "publish"), ("删除", "delete"), ("移除", "delete"), ("邀请", "invite")):
            self.assertEqual(web.held_kind(words), kind, words)
        for words in ("Next", "Search", "Save draft", "Sender", "Posts", "Shared with me", "Submitted", "Display",
                      "下一步", "搜索", ""):
            self.assertEqual(web.held_kind(words), "", words)

    def test_the_browser_checks_before_it_clicks_or_fills(self) -> None:
        source = Path(web.__file__).read_text(encoding="utf-8")
        self.assertIn("why = paying(words=said, url=page.url)", source)
        self.assertIn('why = paying(field=f"{field} {target}")', source)
        self.assertEqual(Path(web.__file__).read_bytes().count(b"\x08"), 0)


class TheWorksToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)

    def test_the_work_sees_names_and_sites_never_secrets(self) -> None:
        from personalized_agent.agent.work.tools import WorkTools, USE_ACCOUNT
        accounts = Accounts(self.agent.app.db, _Vault())
        accounts.add(kind="password", name="Harbour forum", site="https://forum.harbour.example",
                     secrets={"password": "s3cret-tide"}, actions=["login"], by="user")
        tools = WorkTools.__new__(WorkTools)
        tools.accounts, tools.site_browser = accounts, None
        said = tools.use_account({"action": "list"})
        self.assertEqual(said["accounts"][0]["site"], "https://forum.harbour.example")
        self.assertNotIn("s3cret-tide", json.dumps(said))
        self.assertIn("error", tools.use_account({"action": "chrome_web_store_submit", "account": "Harbour forum",
                                                  "file": "x.zip"}))
        tools.accounts = None
        self.assertIn("error", tools.use_account({"action": "list"}), "not in a debugger's way")
        self.assertIn("never ask the user for one in words", USE_ACCOUNT)

    def test_the_app_keeps_accounts_and_its_page_adds_them(self) -> None:
        app = self.agent.app
        self.assertIsNotNone(app.accounts)
        self.assertIs(app.work.accounts, app.accounts)
        from personalized_agent.api.routes import build_routes
        routes = build_routes(app)

        class Request(dict):
            def require(self, key):
                return self[key]
        added = routes[("POST", "/api/accounts")](Request(kind="api_token", name="Tide API", site="https://api.tides.example",
                                                          secrets={"token": "tk-made-up"}, actions=["login"]))
        self.assertIn("only for https://api.tides.example", added["said"])
        self.assertIn("each upload, publish or change with it waits for yours in the side panel", added["said"])
        listed = routes[("GET", "/api/accounts")](Request())
        self.assertEqual([one["name"] for one in listed["accounts"]], ["Tide API"])
        self.assertNotIn("tk-made-up", json.dumps(listed))
        self.assertTrue(routes[("POST", "/api/accounts/delete")](Request(id=added["account"]["id"]))["deleted"])


if __name__ == "__main__":
    unittest.main()
