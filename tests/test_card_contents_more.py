"""THE REST OF A CARD READ BY THE CODE (the user, 2026-12-01: "网页表单内容、git 改动摘要、文字的'和上次比'" - "好的你做吧"):
what a push carries (its commits and changed files) and a branch moved after the click not pushed; what a form will
send, each field - a password or a card number hidden - and part of what is approved; the text sent last to the same
place, and what changed since. Made-up content only; a throwaway git repository in a temporary folder."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.common import local_commands
from personalized_agent.common.account_web import SiteBrowser
from personalized_agent.common.action_requests import ActionRequests


def _git(folder, *argv):
    subprocess.run(["git", *argv], cwd=folder, check=True, capture_output=True,
                   env={**__import__("os").environ, "GIT_AUTHOR_NAME": "Tide", "GIT_AUTHOR_EMAIL": "tide@example.test",
                        "GIT_COMMITTER_NAME": "Tide", "GIT_COMMITTER_EMAIL": "tide@example.test"})


@unittest.skipUnless(shutil.which("git"), "git is not on this computer")
class WhatAPushCarriesTests(unittest.TestCase):

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        remote, self.work = self.root / "remote.git", self.root / "work"
        _git(self.root, "init", "--bare", "-b", "main", str(remote))
        _git(self.root, "clone", str(remote), str(self.work))
        _git(self.work, "checkout", "-b", "main")
        (self.work / "tide.txt").write_text("high tide at nine\n", encoding="utf-8")
        _git(self.work, "add", "tide.txt")
        _git(self.work, "commit", "-m", "First tide")
        _git(self.work, "push", "-u", "origin", "main")

    def _commit(self, name, text, message):
        (self.work / name).write_text(text, encoding="utf-8")
        _git(self.work, "add", name)
        _git(self.work, "commit", "-m", message)

    def test_its_commits_and_files_and_a_moved_branch(self) -> None:
        self._commit("pier.txt", "pier opens at ten\n", "Pier hours")
        [push] = local_commands.push_summary([["git", "push", "origin", "main"]], str(self.work))
        self.assertEqual((push["base"], push["ref"], push["new_branch"]), ("origin/main", "main", False))
        self.assertEqual(len(push["commits"]), 1)
        self.assertIn("Pier hours", push["commits"][0])
        self.assertIn("pier.txt", " ".join(push["stat"]))
        self.assertEqual(local_commands.moved_since([push], str(self.work)), "")
        self._commit("moon.txt", "full moon\n", "Moon")
        self.assertIn("moved since you approved it", local_commands.moved_since([push], str(self.work)))

    def test_a_new_branch_said_so(self) -> None:
        _git(self.work, "checkout", "-b", "tides")
        self._commit("moon.txt", "full moon\n", "Moon")
        [push] = local_commands.push_summary([["git", "push", "-u", "origin", "tides"]], str(self.work))
        self.assertTrue(push["new_branch"])
        self.assertIn("Moon", push["commits"][0])

    def test_on_the_command_card(self) -> None:
        self._commit("pier.txt", "pier opens at ten\n", "Pier hours")
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        card = ActionRequests(agent.app.db).request_command([["git", "push", "origin", "main"]], str(self.work),
                                                            "Push the pier hours", "Harbour notes")
        self.assertIn("Pier hours", card["asks"]["pushes"][0]["commits"][0])


class _Field:
    def __init__(self, kind="text", value="", name="", ident="", label="", checked=False, visible=True,
                 autocomplete=""):
        self.attrs = {"type": kind, "name": name, "id": ident, "autocomplete": autocomplete}
        self.value, self.checked, self.visible, self.label = value, checked, visible, label

    def get_attribute(self, key):
        return self.attrs.get(key) or None

    def is_visible(self):
        return self.visible

    def input_value(self):
        return self.value

    def is_checked(self):
        return self.checked


class _Many:
    def __init__(self, items):
        self.items = items

    def count(self):
        return len(self.items)

    def nth(self, n):
        return self.items[n]

    @property
    def first(self):
        return self.items[0]


class _Label:
    def __init__(self, text):
        self.text = text

    def inner_text(self):
        return self.text


class _Page:
    def __init__(self, fields):
        self.fields = fields

    def locator(self, selector):
        if selector.startswith("label[for="):
            ident = selector.split('"')[1]
            return _Many([_Label(one.label) for one in self.fields if one.attrs["id"] == ident and one.label])
        return _Many(self.fields)


class WhatAFormSendsTests(unittest.TestCase):

    def test_each_field_said_secrets_hidden(self) -> None:
        page = _Page([_Field(value="Ada Kestrel", ident="who", label="Your name"),
                      _Field(kind="password", value="hunter2", name="pass"),
                      _Field(value="4111 1111", name="card_number"),
                      _Field(kind="hidden", value="csrf", name="csrf"),
                      _Field(kind="checkbox", name="news", checked=True),
                      _Field(kind="textarea", value="Line one\nLine two", name="note")])
        browser = SiteBrowser.__new__(SiteBrowser)
        said = browser._form_said(page)
        titles = [one["title"] for one in said]
        self.assertEqual(titles[0], "Your name: Ada Kestrel")
        self.assertIn("pass: (hidden)", titles)
        self.assertIn("card_number: (hidden)", titles)
        self.assertIn("news: ticked", titles)
        self.assertFalse(any("csrf" in one for one in titles), "hidden fields not said")
        self.assertEqual([one for one in said if one["title"].startswith("note")][0]["detail"], "Line one\nLine two")
        self.assertNotIn("hunter2", repr(said))
        self.assertNotIn("4111", repr(said))


class WhatChangedSinceLastTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.requests = ActionRequests(self.agent.app.db)

    def _send(self, text, what):
        card = self.requests.request("send", what, "Harbour notes", "Sends it once", to="tide office",
                                     fingerprint_of=what, shows=text)
        return card

    def test_the_lines_taken_away_and_added(self) -> None:
        first = self._send('{"text": "High tide at nine.\\nPier opens at ten."}', "Notes 1")
        self.assertNotIn("changes", first["asks"], "nothing sent there before")
        self.requests.answer_by_click(first["id"], True)
        self.requests.use(first["id"], kind="send", made_print=first["fingerprint"])
        second = self._send('{"text": "High tide at nine.\\nPier opens at eleven."}', "Notes 2")
        changes = second["asks"]["changes"]
        self.assertEqual(changes["removed"], ["Pier opens at ten."])
        self.assertEqual(changes["added"], ["Pier opens at eleven."])
        same = self._send('{"text": "High tide at nine.\\nPier opens at ten."}', "Notes 3")
        self.assertTrue(same["asks"]["changes"]["same"])
        elsewhere = self.requests.request("send", "Notes 4", "Harbour", "Once", to="moon office", fingerprint_of="n4",
                                          shows='{"text": "x"}')
        self.assertNotIn("changes", elsewhere["asks"])


if __name__ == "__main__":
    unittest.main()
