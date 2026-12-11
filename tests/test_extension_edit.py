"""A PASSAGE CHANGED IN A BOX OF THE PAGE, BY THE EXTENSION - NOTHING SENT (the user, 2026-11-30: "我现在是有extension的，
为什么不能借用extension直接edit text换呢" - "改"; "是不是也得告诉agent在哪些browser下现在已经安装了extension(和对应安装的版本？)").
The editing script is held word by word to what it may do; on a real page (headless, no window) it changes only the
words named, keeping the draft's lines; the chat is told each browser's version and what it can do. Everything here is
made up."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401

from personalized_agent.platform_layer import browser_extension as extension

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "resources" / "browser_extension"
HAS_SOURCE = (WEB / "edit.js").is_file()
EDIT = (WEB / "edit.js").read_text("utf-8") if HAS_SOURCE else ""
SOURCES = "the extension's sources are in the private repository alone"

#: What the editing script may never hold: a press, a submit, a key or a pointer, a page left, a word sent.
FORBIDDEN = [r"\.click\s*\(", r"\.submit\s*\(", r"requestSubmit", r"\bKeyboardEvent\b", r"\bPointerEvent\b",
             r"\bTouchEvent\b", r"\bfetch\s*\(", r"XMLHttpRequest", r"sendBeacon", r"\blocation\s*=",
             r"location\.(assign|replace|reload)", r"history\.(pushState|replaceState|back|go)", r"window\.open\s*\(",
             r"\.form\b", r"\bnew\s+(Custom)?Event\s*\(\s*['\"](?!input['\"]|change['\"])"]


def _code(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


@unittest.skipUnless(HAS_SOURCE, SOURCES)
class WhatItMayDoTests(unittest.TestCase):

    def test_only_the_browsers_own_typing_of_words_nothing_pressed_or_sent(self) -> None:
        code = _code(EDIT)
        for pattern in FORBIDDEN:
            self.assertIsNone(re.search(pattern, code), f"edit.js holds {pattern!r}")
        self.assertEqual(re.findall(r"execCommand\(\s*\"([^\"]+)\"", code), ["insertText", "insertText"],
                         "its one command: the words typed over the selection")
        self.assertEqual(len(re.findall(r"\.focus\s*\(", code)), 1, "only the one box it changes")
        self.assertIn('return TEXT_INPUTS.test(box.type || "");', code, "never a password box")
        self.assertIn("if (sender && sender.tab) return false;", code, "from the extension, never from a page")

    def test_in_the_manifest_and_asked_by_the_background(self) -> None:
        self.assertIn("edit.js", extension.FILES)
        for flavor in ("chromium", "firefox"):
            self.assertIn("edit.js", extension.manifest(flavor)["content_scripts"][0]["js"])
        background = (WEB / "background.js").read_text("utf-8")
        self.assertIn('["form-read", "form-fill", "text-edit"].includes(said.push)', background)
        self.assertIn("version: (ext.runtime.getManifest && ext.runtime.getManifest().version)", background)
        self.assertGreaterEqual(tuple(int(one) for one in extension.EXTENSION_VERSION.split(".")), (0, 0, 12),
                                "changing a passage came with 0.0.12")


def _chrome():
    from test_panels import _javascript_engine
    kind, engine = _javascript_engine()
    return engine if kind == "chrome" else None


@unittest.skipUnless(HAS_SOURCE, SOURCES)
@unittest.skipUnless(_chrome(), "no browser here to change a page in")
class FullScreenOverThePagesBarsTests(unittest.TestCase):
    """The user, 2026-12-01: in the extension's full screen Bilibili's top bar stayed over its video - "起码这个不需要
    了": the player's containers let go of it, the page's own fixed bars hidden while it shows, all put back after."""

    def test_its_containers_let_go_its_bars_hidden_both_put_back(self) -> None:
        script = (WEB / "fullscreen.js").read_text("utf-8")
        enter = script[script.index("function enter("):script.index("function leave(")]
        leave = script[script.index("function leave("):script.index("const asked")]
        self.assertIn("for (let one = target.parentElement; one && one !== root; one = one.parentElement)", enter)
        self.assertIn("transform:none!important", enter)
        self.assertIn('if (position !== "fixed" && position !== "sticky") continue;', enter)
        self.assertIn("target.contains(one) || one.contains(target)", enter, "never the player, nor what holds it")
        self.assertIn('one.style.setProperty("visibility", "hidden", "important")', enter)
        self.assertIn("for (const [one, style] of lifted.reverse())", leave)
        self.assertIn('one.style.removeProperty("visibility")', leave)
        self.assertEqual(extension.EXTENSION_VERSION, "0.0.14", "the extension itself changed: its version raised")


@unittest.skipUnless(HAS_SOURCE, SOURCES)
@unittest.skipUnless(_chrome(), "no browser here to change a page in")
class OnARealPageTests(unittest.TestCase):

    def test_one_sentence_of_a_draft_changed_its_lines_kept_and_never_a_password(self) -> None:
        import subprocess
        page = """<!doctype html><html><head><meta charset="utf-8"></head><body>
<div id="draft" contenteditable="true" aria-label="Message Body" style="width:400px;min-height:80px">
  <div>Hi Ada,</div><div>The records are all at Harbour&nbsp;Registry, under <b>Advanced</b> DNS.</div>
  <div><br></div><div>Thanks,</div><div class="sig">-- Quill</div></div>
<textarea id="note" aria-label="Note">Ship on Tuesday. Ship on Tuesday.</textarea>
<input id="pw" type="password" value="tide-gate-77">
<script>globalThis.__watermelonTest = true;</script>
<script>%s</script>
<script>
  const edit = globalThis.__watermelonEdit.editText;
  const out = {};
  out.changed = edit({find: "The records are all at Harbour Registry, under Advanced DNS.",
                      replace: "The domain is registered at Harbour Registry, but its DNS is kept elsewhere."});
  out.draft = document.getElementById('draft').innerText;
  out.lines = document.querySelectorAll('#draft > div').length;
  out.sig = document.querySelector('#draft .sig').textContent;
  out.twice = edit({find: "Ship on Tuesday."});
  out.twice_note = document.getElementById('note').value;
  out.nowhere = edit({find: "words on no page", replace: "x"});
  out.pw = document.getElementById('pw').value;
  out.pw_try = edit({find: "tide-gate-77", replace: "y"});
  document.title = JSON.stringify(out);
</script></body></html>""" % EDIT
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "draft.html"
            path.write_text(page, encoding="utf-8")
            done = subprocess.run([_chrome(), "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
                                   f"--user-data-dir={work}/profile", "--virtual-time-budget=4000",
                                   "--dump-dom", path.as_uri()],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        said = json.loads(re.search(r"<title>(.*?)</title>", done.stdout, re.S).group(1)
                          .replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"))
        self.assertTrue(said["changed"].get("replaced"), said["changed"])
        self.assertIn("The domain is registered at Harbour Registry, but its DNS is kept elsewhere.", said["draft"])
        self.assertNotIn("Advanced DNS", said["draft"])
        self.assertIn("Hi Ada,", said["draft"])
        self.assertGreaterEqual(said["lines"], 4, "its lines kept")
        self.assertEqual(said["sig"], "-- Quill", "the signature as it was")
        self.assertIn("2 times", said["twice"]["error"], "more than once: nothing changed")
        self.assertEqual(said["twice_note"], "Ship on Tuesday. Ship on Tuesday.")
        self.assertIn("in no box", said["nowhere"]["error"])
        self.assertEqual(said["pw"], "tide-gate-77", "never a password box")
        self.assertIn("in no box", said["pw_try"]["error"])


class EachBrowsersVersionTests(unittest.TestCase):

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))

    def test_its_version_kept_and_said_with_what_it_can_do(self) -> None:
        with mock.patch.object(extension, "_on_disk", lambda key: None):
            extension.mark_seen(self.dir, "Google Chrome", store=True, version="0.0.12")
            extension.mark_seen(self.dir, "Firefox", store=True)              # one before 0.0.12 says none
            rows = {one["key"]: one for one in extension.browsers(self.dir)}
            self.assertEqual(rows["chrome"]["version"], "0.0.12")
            self.assertEqual(rows["firefox"]["version"], "")
            self.assertTrue(extension.can("0.0.12", "text-edit"))
            self.assertFalse(extension.can("", "text-edit"))
            self.assertFalse(extension.can("0.0.11", "text-edit"))
            from personalized_agent.agent.core import extension_offer
            line = extension_offer.context_line(mock.Mock(query_one=lambda *a: None), self.dir)
        self.assertIn("Chrome: installed, version 0.0.12 - reads pages, reads and fills boxes, changes a passage", line)
        self.assertIn("Firefox: installed, version before 0.0.12 (it says none)", line)
        self.assertIn("changing a passage needs 0.0.12", line)
        self.assertIn("ON A WEB PAGE IN A BROWSER THAT HAS IT, USE IT FIRST", line)

    def test_too_old_everywhere_told_at_once_never_waited_for(self) -> None:
        from personalized_agent.agent import web_tools
        with mock.patch.object(extension, "_on_disk", lambda key: None):
            extension.mark_seen(self.dir, "Google Chrome", store=True, version="0.0.11")
            said = web_tools._edit(self.dir, {"find": "Advanced DNS", "replace": "elsewhere"})
        self.assertIn("cannot change text yet", said["error"])
        self.assertIn("screen_control_start", said["error"])
        from personalized_agent.agent.core.agent_core import SYSTEM_PROMPT
        self.assertIn("WEB PAGE IN A BROWSER WITH THE EXTENSION, ITS TOOLS FIRST", SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
