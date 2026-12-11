"""EVERY HINT NAMING A PLACE OPENS IT (api/web/goto.js; the user, 2026-12-03: "你所有的提示，尽可能能给链接弹出来的就弹出来。
比如一开始那个add model的提示，最好有链接直接弹add model的那个panel").

Each place goto.js knows is still on the page - its tab, its Settings view, what it lights, what it presses open; the
script is loaded where hints are shown, before what calls it; the names it finds, in English and in Chinese, are made
links, never one of the computer's own System Settings, never inside a link already made."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"


def _places():
    text = (WEB / "goto.js").read_text(encoding="utf-8")
    body = text[text.index("const GOTO_PLACES = ["):text.index("const GOTO_BY_KEY")]
    return [dict(re.findall(r'(key|tab|view|selector|press): (?:"([^"]*)"|\'([^\']*)\')', one) and
                 {k: a or b for k, a, b in re.findall(r'(key|tab|view|selector|press): (?:"([^"]*)"|\'([^\']*)\')', one)})
            for one in body.split("{ key: ")[1:] for one in ["key: " + one]]


class ItsPlacesTests(unittest.TestCase):
    def test_each_place_is_on_the_page(self) -> None:
        index = (WEB / "index.html").read_text(encoding="utf-8")
        app = (WEB / "app.js").read_text(encoding="utf-8")
        places = _places()
        self.assertGreaterEqual(len(places), 8)
        tabs = set(re.findall(r'data-tab="([a-z]+)"', index))
        views = set(re.findall(r'data-settings-view="([a-z]+)"', index))
        for one in places:
            self.assertIn(one["tab"], tabs, one)
            self.assertIn(one["view"], views, one)
            for selector in (one["selector"], one.get("press") or ""):
                if not selector:
                    continue
                found = re.match(r'^#([\w-]+)$', selector)
                if found:
                    self.assertIn(f'id="{found.group(1)}"', index, selector)
                else:
                    attr = re.match(r'^\[([\w-]+)="([^"]+)"\]$', selector)
                    self.assertIsNotNone(attr, selector)
                    self.assertIn(f'{attr.group(1)}="${{', app + index, selector)
        models = next(one for one in places if one["key"] == "models")
        self.assertEqual(models["press"], "#model-add-open", "the user's own example: Add a model opened")

    def test_loaded_before_what_calls_it(self) -> None:
        for page, after in (("notes.html", "/notes.js"), ("index.html", "/app.js"), ("index.html", "/chat.js")):
            text = (WEB / page).read_text(encoding="utf-8")
            self.assertLess(text.index('src="/goto.js"'), text.index(f'src="{after}"'), page)
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn("gotoLinkify(html)", notes, "every text the side panel links")
        self.assertIn('data-goto="models"', notes, "the model's bar at the top: a press opens Add a model")
        self.assertIn("gotoLinkifyElement(element)", (WEB / "chat.js").read_text(encoding="utf-8"))

    def test_the_names_found(self) -> None:
        if not shutil.which("node"):
            self.skipTest("no node here")
        source = (WEB / "goto.js").read_text(encoding="utf-8")
        source = source[:source.index("document.addEventListener")]
        cases = ["add one in Settings &gt; General &gt; Models", "设置 &gt; 通用 &gt; 模型",
                 "Allow it in System Settings &gt; Privacy &amp; Security", "off in Settings &gt; Functions &gt; Play.",
                 "see Settings › Privacy", '<a href="x">Settings &gt; Privacy</a> or Settings &gt; Accounts']
        script = source + "\nconsole.log(JSON.stringify(" + json.dumps(cases) + ".map(gotoLinkify)));"
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        out = json.loads(ran.stdout)
        keys = [re.findall(r'data-goto="(\w+)"', one) for one in out]
        self.assertEqual(keys, [["models"], ["models"], [], ["play"], ["privacy"], ["accounts"]])
        self.assertIn('<a href="x">Settings &gt; Privacy</a>', out[5], "never inside a link already made")


if __name__ == "__main__":
    unittest.main()
