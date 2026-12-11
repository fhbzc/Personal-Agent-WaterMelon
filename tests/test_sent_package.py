"""WHAT A STORE UPLOAD SENDS, READ BY THE CODE ON ITS CARD (the user, 2026-12-01: "chrome 没有release notes可以，但是你起码得
列出来你传的zip的位置什么的，这样我可以自己查看吧"; the general way - "我觉得可以"; "好的，改"): the file itself (its folder a press
away, its size and sha256 - bound into what is approved), what is in the package beside what was sent to the same place
last, and the item's page on the store. Made-up packages only."""
from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import support  # noqa: F401
from support import ROOT, TemporaryAgent

from personalized_agent.common import account_web as web
from personalized_agent.common import sent_package
from personalized_agent.common.accounts import Accounts
from personalized_agent.common.action_requests import ActionRequests


class _Vault:
    def __init__(self) -> None:
        self.kept = {}

    def set_json(self, key, value):
        self.kept[key] = dict(value)

    def get_json(self, key):
        return self.kept.get(key)

    def delete(self, key):
        self.kept.pop(key, None)


def _package(path: Path, version: str, permissions, files) -> Path:
    with zipfile.ZipFile(path, "w") as packed:
        packed.writestr("manifest.json", json.dumps({"manifest_version": 3, "name": "Tide", "version": version,
                                                     "permissions": permissions, "host_permissions": ["<all_urls>"]}))
        for name, text in files.items():
            packed.writestr(name, text)
    return path


def _store(method, url, headers=None, body=None, timeout=60):
    if "oauth2" in url:
        return {"status": 200, "data": {"access_token": "at"}}
    if url.endswith(":upload"):
        return {"status": 200, "data": {"uploadState": "SUCCEEDED"}}
    return {"status": 200, "data": {"state": "PENDING_REVIEW"}}


class WhatIsInThePackageTests(unittest.TestCase):

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp())

    def test_compared_with_what_was_sent_there_last(self) -> None:
        old = sent_package.describe_zip(_package(self.folder / "a.zip", "1.0", ["storage"],
                                                 {"tide.js": "a", "pier.js": "p"}))
        new = sent_package.describe_zip(_package(self.folder / "b.zip", "1.1", ["storage", "tabs"],
                                                 {"tide.js": "b", "moon.js": "m"}))
        lines = sent_package.package_items(new, old)
        titles = [one["title"] for one in lines]
        self.assertEqual(titles[0], "Version 1.0 -> 1.1")
        changed = [one for one in lines if one["changed"]]
        self.assertEqual([one["title"] for one in changed], ["Permissions CHANGED"])
        self.assertIn("added: tabs", changed[0]["detail"])
        self.assertIn("Sites it may reach unchanged: <all_urls>", titles)
        files = [one for one in lines if one["title"].startswith("Files:")][0]
        self.assertIn("changed: tide.js", files["detail"])
        self.assertIn("added: moon.js", files["detail"])
        self.assertIn("taken away: pier.js", files["detail"])

    def test_nothing_sent_there_before_what_is_in_it(self) -> None:
        lines = sent_package.package_items(sent_package.describe_zip(
            _package(self.folder / "a.zip", "1.0", ["storage"], {"tide.js": "a"})))
        self.assertEqual(lines[0]["title"], "Version 1.0")
        self.assertIn("nothing to compare with", lines[0]["detail"])
        self.assertIn("tide.js", [one for one in lines if one["title"].startswith("Files:")][0]["detail"])

    def test_a_file_said_by_its_path_size_and_sha256(self) -> None:
        path = self.folder / "x.zip"
        path.write_bytes(b"made up")
        said = sent_package.sent_file(path)
        self.assertEqual((said["path"], said["size"]), (str(path), 7))
        self.assertEqual(len(said["sha256"]), 64)
        self.assertEqual(sent_package.sent_file(self.folder / "missing.zip"), {})


class TheStoreCardTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.accounts = Accounts(self.agent.app.db, _Vault())
        self.accounts.add(kind="chrome_web_store", name="Store", site="https://chromewebstore.googleapis.com",
                          secrets={"client_id": "cid", "client_secret": "cs", "refresh_token": "rt"},
                          actions=["submit"], extra={"item_id": "abcitem", "publisher_id": "pub-1234"}, by="user")
        self.requests = ActionRequests(self.agent.app.db)
        self.folder = Path(tempfile.mkdtemp())

    def _submit(self, path):
        return web.cws_submit(self.accounts, "Store", path, requests=self.requests,
                              asked_for={"needs_overview": True, "overview": "Uploads Tide."})

    def test_the_card_says_the_zip_what_is_in_it_and_the_store_page(self) -> None:
        first = _package(self.folder / "tide-1.0.zip", "1.0", ["storage"], {"tide.js": "a"})
        with mock.patch.object(web, "_request", side_effect=_store), mock.patch.object(web.time, "sleep"):
            asked = self._submit(first)
            card = self.requests.get(asked["request"])["asks"]
            self.assertEqual(card["sent"][0]["path"], str(first))
            self.assertEqual(card["sent"][0]["sha256"], sent_package.sent_file(first)["sha256"])
            self.assertEqual(card["package"][0]["title"], "Version 1.0")
            self.assertEqual(card["page"], "https://chrome.google.com/webstore/devconsole/pub-1234/abcitem/edit")
            self.requests.answer_by_click(asked["request"], True)
            self.assertNotIn("error", self._submit(first))
            # The next one, beside what was sent there
            second = _package(self.folder / "tide-1.1.zip", "1.1", ["storage"], {"tide.js": "b"})
            card = self.requests.get(self._submit(second)["request"])["asks"]
        self.assertEqual(card["package"][0]["title"], "Version 1.0 -> 1.1")
        self.assertIn("changed: tide.js", [one for one in card["package"] if one["title"].startswith("Files:")][0]["detail"])

    def test_a_package_built_again_is_asked_again(self) -> None:
        """Its sha256 is part of what is approved: the same name and version, other contents - another click."""
        path = _package(self.folder / "tide-1.0.zip", "1.0", ["storage"], {"tide.js": "a"})
        with mock.patch.object(web, "_request", side_effect=_store), mock.patch.object(web.time, "sleep"):
            asked = self._submit(path)
            self.requests.answer_by_click(asked["request"], True)
            _package(path, "1.0", ["storage", "tabs"], {"tide.js": "changed"})
            again = self._submit(path)
        self.assertIn("request", again, "not sent - asked again")
        self.assertNotEqual(again["request"], asked["request"])

    def test_the_card_says_where_it_goes_and_when_it_is_the_kept_id(self) -> None:
        """The user, 2026-12-04: a card went to the old item kept with the account - the agent named none."""
        path = _package(self.folder / "tide-1.0.zip", "1.0", ["storage"], {"tide.js": "a"})
        with mock.patch.object(web, "_request", side_effect=_store), mock.patch.object(web.time, "sleep"):
            kept = self.requests.get(self._submit(path)["request"])["asks"]
            named = self.requests.get(web.cws_submit(
                self.accounts, "Store", path, item="newitem", requests=self.requests,
                asked_for={"needs_overview": True, "overview": "Uploads Tide."})["request"])["asks"]
        self.assertEqual(kept["target"], "Chrome Web Store item abcitem")
        self.assertEqual(kept["target_kept"], "1", "the account's own id: said so on the card")
        self.assertEqual(named["target"], "Chrome Web Store item newitem")
        self.assertNotIn("target_kept", named)
        routes = (ROOT / "personalized_agent" / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('"changes", "target", "target_kept",', routes, "handed to the card")
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("${sideTargetHtml(asks)}", notes)
        app = (ROOT / "personalized_agent" / "api" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('field("item_id", "Extension item id", String(extra.item_id || ""), optional)', app)
        self.assertIn('field("addon_id", "Add-on id (its guid or slug)"', app)
        self.assertIn('const optional = "Optional - used only when the agent names none";', app)

    def test_drawn_on_the_card(self) -> None:
        notes = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("${sideSentHtml(one)}", notes)
        self.assertIn('data-file-path="${escapeHtml(file.path)}"', notes)
        routes = (ROOT / "personalized_agent" / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('"sent", "package",', routes)


if __name__ == "__main__":
    unittest.main()
