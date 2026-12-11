"""CTRL+F IN THE MAIN PANEL (api/web/find.js; the user, 2026-12-06: "你的main panel要支持搜索(ctrl + F弹出搜索框)").
A page of its own in headless Chrome - made-up words."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import support  # noqa: F401
from support import ROOT
from test_side_two_views import _chrome

WEB = ROOT / "personalized_agent" / "api" / "web"


@unittest.skipUnless(_chrome(), "no Chrome or Edge here")
class FindTests(unittest.TestCase):
    def run_page(self, body: str, script: str) -> dict:
        css = (WEB / "styles.css").as_uri()
        find = (WEB / "find.js").as_uri()
        page = (f'<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="{css}"></head><body>{body}'
                f'<script src="{find}"></script><script>{script}</script></body></html>')
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "main.html"
            path.write_text(page, encoding="utf-8")
            done = subprocess.run([_chrome(), "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
                                   "--allow-file-access-from-files", f"--user-data-dir={work}/profile",
                                   "--virtual-time-budget=4000", "--window-size=900,700", "--dump-dom", path.as_uri()],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        found = re.search(r"<title>(\{.*?)</title>", done.stdout, re.S)
        self.assertIsNotNone(found, done.stdout[-600:])
        return json.loads(found.group(1).replace("&quot;", '"').replace("&amp;", "&"))

    def test_ctrl_f_finds_what_is_shown_steps_and_shuts(self) -> None:
        body = ('<p>The Harbour survey starts at the harbour gate.</p>'
                '<div hidden>harbour hidden away</div><textarea>harbour typed</textarea>'
                '<div style="height:1500px"></div><p id="far">Last HARBOUR note</p>')
        script = (
            "setTimeout(()=>{const R={};"
            "document.dispatchEvent(new KeyboardEvent('keydown',{key:'f',ctrlKey:true,bubbles:true,cancelable:true}));"
            "const bar=document.getElementById('find-bar');const box=bar.querySelector('.find-box');"
            "R.open=!bar.hidden;R.focused=document.activeElement===box;"
            "box.value='harbour';box.dispatchEvent(new Event('input'));"
            "setTimeout(()=>{R.count=bar.querySelector('.find-count').textContent;"
            "R.marked=CSS.highlights.get('pa-find').size;"
            "const step=()=>box.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));"
            "step();step();R.third=bar.querySelector('.find-count').textContent;"
            "R.scrolled=document.scrollingElement.scrollTop>500;"
            "step();R.round=bar.querySelector('.find-count').textContent;"
            "box.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',shiftKey:true,bubbles:true,cancelable:true}));"
            "R.back=bar.querySelector('.find-count').textContent;"
            "box.value='nothing like it';box.dispatchEvent(new Event('input'));"
            "setTimeout(()=>{R.none=bar.querySelector('.find-count').textContent;"
            "box.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));"
            "R.shut=bar.hidden;R.cleared=!CSS.highlights.has('pa-find');"
            "const ctrlF=()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'f',ctrlKey:true,bubbles:true,cancelable:true}));"
            "ctrlF();R.again=!bar.hidden;ctrlF();R.toggled=bar.hidden;"
            "document.title=JSON.stringify(R);},400);},400);},500);")
        out = self.run_page(body, script)
        self.assertTrue(out["open"] and out["focused"], "Ctrl+F: the box out, the keys in it")
        self.assertEqual(out["count"], "1/3", "shown words only - not the hidden, not a box's")
        self.assertEqual(out["marked"], 3)
        self.assertEqual(out["third"], "3/3")
        self.assertTrue(out["scrolled"], "the one it is on brought into view")
        self.assertEqual((out["round"], out["back"]), ("1/3", "3/3"), "round again, and back")
        self.assertEqual(out["none"], "Not found")
        self.assertTrue(out["shut"] and out["cleared"], "Esc: shut, the marks gone")
        self.assertTrue(out["again"] and out["toggled"], "Ctrl+F opens it, pressed again shuts it (2026-12-08)")

    def test_in_the_main_panel_page(self) -> None:
        page = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('<script src="/find.js"></script>', page)


if __name__ == "__main__":
    unittest.main()
