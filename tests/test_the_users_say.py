"""The user's own say over their work: a task or project named or put away
(section 34.5), each kept as a lesson the next run is told of; the chat bubble's keys; what is in front of them, for the chat;
and the latest outcome one press away from a to-do."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from support import ROOT, TemporaryAgent

from personalized_agent.agent.front_screen import front_note, front_now


class FrontScreenTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.app.config.set("listener_enabled", True)
        self.n = 0

    def tearDown(self) -> None:
        self.agent.cleanup()

    def _event(self, kind: str, application: str = "", **data) -> None:
        self.n += 1
        self.app.db.execute(
            "INSERT INTO raw_events (id, event_type, source, timestamp, application, data, "
            "metadata, processed) VALUES (?, ?, 'test', ?, ?, ?, '{}', 0)",
            (f"e{self.n}", kind, f"2026-11-04T10:00:{self.n:02d}+00:00", application,
             json.dumps(data)))

    def test_the_last_window_not_ours_with_its_address_and_what_it_shows(self) -> None:
        self._event("browser.navigation", title="Tide tables", url="https://example.com/tides")
        self._event("application.focused", "chrome", pid=1, window_title="Tide tables - Chrome")
        self._event("screen.text", window_title="Tide tables - Chrome", text="High water at noon")
        self._event("application.focused", "python", pid=os.getpid(), window_title="WaterMelon")
        said = front_now(self.app.db, self.app.config)
        self.assertEqual(said["application"], "chrome")
        self.assertEqual(said["address"], "https://example.com/tides")
        self.assertEqual(said["text"], "High water at noon")

    def test_a_file_by_its_name_in_the_title(self) -> None:
        self._event("filesystem.opened", path=r"C:\work\tides.docx")
        self._event("filesystem.opened", path=r"C:\work\other.docx")
        self._event("application.focused", "word", pid=1, window_title="tides.docx - Word")
        said = front_now(self.app.db, self.app.config)
        self.assertEqual(said["file"], r"C:\work\tides.docx")
        self.assertNotIn("address", said)

    def test_a_page_of_another_window_is_not_this_ones(self) -> None:
        self._event("browser.navigation", title="Tide tables", url="https://example.com/tides")
        self._event("application.focused", "code", pid=1, window_title="notes.py - Code")
        self.assertNotIn("address", front_now(self.app.db, self.app.config))

    def test_what_the_screen_showed_of_a_password_is_left_out(self) -> None:
        self._event("application.focused", "chrome", pid=1, window_title="Sign in")
        self._event("screen.text", window_title="Sign in", text="words")
        with mock.patch("personalized_agent.agent.front_screen.shows_credentials",
                        return_value=True):
            self.assertNotIn("text", front_now(self.app.db, self.app.config))

    def test_the_model_is_told_the_message_may_have_nothing_to_do_with_it(self) -> None:
        self._event("application.focused", "chrome", pid=1, window_title="Tides")
        note = front_note(self.app.db, self.app.config)
        self.assertIn("may have nothing to do with it", note)
        self.assertIn("do not mention it", note)

    def test_the_picture_that_goes_is_told_to_the_side_panel(self) -> None:
        """What goes with a side panel's message (routes.py, `front_for_chat(told)`): the words read in the picture in
        the note, the picture among what is seen, and the panel told how it went - or, none taken, why."""
        from personalized_agent.ui.desktop import DesktopAgent
        self._event("application.focused", "chrome", pid=1, window_title="Tides")
        order = []

        def for_a_message(title="", words=None):
            # The chat's, never read (2026-11-25).
            order.append("waited" if words is False else "waited, read")
            return {"path": "C:/shots/no-such-tides.png", "words": "High tide 6pm", "title": title}
        pictures = SimpleNamespace(
            again_for_a_message=lambda: order.append("taken"), for_a_message=for_a_message,
            why="", blocks=lambda shot: [{"media_type": "image/jpeg", "data": "AAAA"}]
            if shot.get("path") else [])
        desk = SimpleNamespace(app=SimpleNamespace(db=self.app.db, config=self.app.config,
                                                   front_pictures=pictures))
        told = {}
        # Its window's elements read beside it (2026-11-29) - a stand-in here: nothing of the real system read.
        later = mock.patch.object(DesktopAgent, "_elements_later", staticmethod(lambda said: (lambda: "")))
        later.start()
        self.addCleanup(later.stop)
        with mock.patch.object(DesktopAgent, "_chat_model_sees", lambda _self: False):
            note, seen = DesktopAgent._front_for_chat(desk, told)
        self.assertTrue(callable(told.get("elements")), "its window's elements, waited for when looked at")
        self.assertEqual(order, ["taken", "waited"])
        self.assertIn("High tide 6pm", note)
        self.assertEqual(len(seen), 1)
        self.assertEqual((told.get("how"), told.get("why")), ("words", ""), "its words only")
        told = {}
        pictures.for_a_message = lambda title="", words=None: {}
        from personalized_agent.common.privacy_folders import NO_PICTURE_PRIVATE_MODE
        pictures.why = NO_PICTURE_PRIVATE_MODE
        self.assertEqual(DesktopAgent._front_for_chat(desk, told)[1], [])
        told.pop("elements", None)       # (given only beside a picture offered - none here)
        self.assertEqual(told, {"withheld": NO_PICTURE_PRIVATE_MODE})
        # Private mode itself: not even its window's elements read.
        told = {}
        with mock.patch("personalized_agent.common.privacy_folders.why_not_read", lambda config=None: "private"):
            DesktopAgent._front_for_chat(desk, told)
        self.assertNotIn("elements", told)

    def test_nothing_while_the_listener_is_off_or_nothing_is_known(self) -> None:
        self.assertEqual(front_note(self.app.db, self.app.config), "")
        self._event("application.focused", "chrome", pid=1, window_title="Tides")
        self.assertIn("Window title: Tides", front_note(self.app.db, self.app.config))
        self.assertEqual(front_note(self.app.db, {"listener_enabled": False}), "")

    def test_told_to_both_models_and_never_written_down(self) -> None:
        said = []
        two = self.app.two_speed

        def invoke(request, role=None):
            said.append(request.messages[-1]["content"])
            return SimpleNamespace(text='{"reply": "Hello", "full_agent": "stop"}')
        with mock.patch.object(two, "models", SimpleNamespace(invoke=invoke)):
            done = two.send("What is this?", front="\n\n[Window title: Tides]")
        self.assertIn("[Window title: Tides]", said[0])
        kept = self.app.conversations.messages(done["conversation_id"], limit=None)
        self.assertEqual(kept[0]["content"], "What is this?")


class FaceTurnedTests(unittest.TestCase):

    def test_out_of_the_top_it_hangs_upside_down_its_mouth_above_its_eyes(self) -> None:
        from PIL import ImageDraw

        from personalized_agent.agent.character import watermelon
        rig = watermelon.Watermelon()
        rig.leaves = rig.leaves.copy()
        rig.leaves.putalpha(0)
        rig.body = rig.body.copy()
        rig.body.putalpha(0)

        def eye_over_mouth(body, scale, *_rest):
            pen = ImageDraw.Draw(body)
            pen.rectangle((40 * scale, 50 * scale, 46 * scale, 56 * scale), fill=(255, 0, 0, 255))
            pen.rectangle((40 * scale, 70 * scale, 46 * scale, 76 * scale), fill=(0, 0, 255, 255))

        def height_of(frame, channel):
            return frame.getchannel(channel).point(lambda v: 255 if v > 200 else 0).getbbox()[1]
        with mock.patch.object(watermelon, "draw_face", eye_over_mouth), \
                mock.patch.object(watermelon, "_extras", lambda *_a: None):
            upright = rig.frame(size=256, edge="top")
            hanging = rig.frame(size=256, edge="top", turn=1.0)
        self.assertLess(height_of(upright, "R"), height_of(upright, "B"), "drawn: eyes above")
        self.assertGreater(height_of(hanging, "R"), height_of(hanging, "B"), "hanging: mouth above")

    def test_on_end_it_is_taller_than_it_is_wide(self) -> None:
        from personalized_agent.agent.character.watermelon import Watermelon
        rig = Watermelon()
        rig.leaves = rig.leaves.copy()
        rig.leaves.putalpha(0)
        left, top, right, bottom = rig.frame(size=256).getchannel("A").getbbox()
        self.assertGreater(right - left, bottom - top, "lying, as it is drawn")
        left, top, right, bottom = rig.frame(size=256, turn=1.0).getchannel("A").getbbox()
        self.assertGreater(bottom - top, right - left)

    def test_its_eyes_one_above_the_other(self) -> None:
        from PIL import ImageDraw

        from personalized_agent.agent.character import watermelon
        rig = watermelon.Watermelon()
        eye = (255, 0, 255, 255)

        def two_eyes(body, scale, *_rest):
            pen = ImageDraw.Draw(body)
            for x in (40, 80):
                pen.rectangle((x * scale, 60 * scale, (x + 6) * scale, (60 + 6) * scale), fill=eye)

        with mock.patch.object(watermelon, "draw_face", two_eyes), \
                mock.patch.object(watermelon, "_extras", lambda *_a: None):
            leaves, rig.leaves = rig.leaves, rig.leaves.copy()
            rig.leaves.putalpha(0)
            rig.body = rig.body.copy()
            rig.body.putalpha(0)
            upright = rig.frame(size=256, turn=0.0)
            turned = rig.frame(size=256, turn=1.0)
            rig.leaves = leaves
        left, top, right, bottom = upright.getbbox()
        self.assertGreater(right - left, bottom - top)
        left, top, right, bottom = turned.getbbox()
        self.assertGreater(bottom - top, right - left)


class TheFruitPictureTests(unittest.TestCase):

    def test_a_fruit_at_the_end_of_its_latest_work_and_juice_along_the_row(self) -> None:
        from test_panels import _javascript_engine
        kind, engine = _javascript_engine()
        if kind != "chrome":
            self.skipTest("no browser available to render the page")
        script = (ROOT / "personalized_agent" / "api" / "web" / "app.js").read_text(encoding="utf-8")
        part = script[script.index("function pjHours"):script.index("/* The open project's card")]
        part = part[:part.index("function pjLeastBar")] + part[part.index("function pjWhen"):]
        page = """<!doctype html><html><head><meta charset='utf-8'></head><body><div id="host"></div><script>
const escapeHtml=(s)=>String(s);const pjBusy=()=>false;</script><script>%s</script><script>
window.addEventListener('load',()=>{const day=86400000,now=Date.now();
const task=(from,to)=>({title:'T',minutes:60,starts_at:new Date(now-from*day).toISOString(),
ends_at:new Date(now-to*day).toISOString()});
const one={id:'proj_a',title:'A',minutes:90,kind:'work',tasks:[task(6,5),task(3,2)]};
const none={id:'proj_b',title:'B',minutes:60,kind:'work',tasks:[]};
document.querySelector('#host').innerHTML=pjChart([one,none],now-7*day,'');
const row=document.querySelector('[data-pj-open="proj_a"]');
const fruit=row.querySelector('.pj-fruit');const strokes=[...row.querySelectorAll('.pj-dab')];
document.title=JSON.stringify({rows:document.querySelectorAll('[data-pj-open]').length,
fruits:document.querySelectorAll('.pj-fruit').length,left:parseFloat(fruit.style.left),
ends:strokes.map((r)=>parseFloat(r.getAttribute('x'))+parseFloat(r.getAttribute('width'))),
strokes:strokes.length,filter:row.querySelector('.pj-smear g').getAttribute('filter'),
defined:!!document.querySelector('filter#pj-juice'),same:pjFruit('proj_a')===pjFruit('proj_a'),
colour:pjColour('proj_a')===pjFruit('proj_a').juice,kinds:PJ_FRUITS.length,
name:row.querySelector('.pj-cname').textContent.includes('A'),
art:new Set(PJ_FRUITS.map((f)=>f.art)).size,
...(()=>{const many=(n)=>[...Array(n)].map((_,i)=>({id:'same'+(i%%3)+'p'+i,first_seen:'2026-01-01'}));
const shown=(n)=>{const all=many(n);pjShareFruits(all);return new Set(all.map((o)=>pjFruit(o.id))).size;};
const fits=shown(PJ_FRUITS.length),over=shown(PJ_FRUITS.length+5);
const ids=[{id:'x',first_seen:'1'},{id:'y',first_seen:'2'}];pjShareFruits(ids);const a=pjFruit('y');
pjShareFruits(ids.slice().reverse());
const fresh=(n)=>{pjFruitsShown.clear();const all=[...Array(n)].map((_,i)=>({id:'f'+i}));
pjShareFruits(all);return all.map((o)=>pjFruit(o.id));};
const steady=a===pjFruit('y');
const m0=new Map();const m1=pjFoldUnder(m0,'b','a');const m2=pjFoldUnder(m1,'c','b');
const m3=pjFoldUnder(m2,'a','d');const m4=pjFoldUnder(m1,'a','b');
const shownHeld=(()=>{window.stateBeat={folded:m1};const two=[{id:'a',title:'A',minutes:9,kind:'work',tasks:[]},
{id:'b',title:'B',minutes:90,kind:'work',tasks:[]},{id:'e',title:'E',minutes:5,kind:'work',tasks:[]}];
document.querySelector('#host').innerHTML=pjChart(two,now-7*day,'');
const rows=[...document.querySelectorAll('[data-pj-open]')];delete window.stateBeat;
return {order:rows.map((r)=>r.dataset.pjOpen),under:rows.filter((r)=>r.classList.contains('pj-under')).map((r)=>r.dataset.pjOpen)};})();
const folds={empty:m0.size,one:[...m1],chain:[...m2],moved:[...m3],self:[...m4],groups:pjMergeGroups(m2),shownHeld};
const colours=(n)=>fresh(n).map(pjColourOf);const runs=[...Array(50)].map(()=>colours(6));
return {fits,over,steady,folds,apart:new Set(fresh(20)).size,
kindsOfColour:new Set(PJ_FRUITS.map(pjColourOf)).size,
fewestColours:Math.min(...runs.map((one)=>new Set(one).size)),
sideBySide:runs.concat([...Array(20)].map(()=>colours(20))).some((one)=>one.some((c,i)=>i&&c===one[i-1])),
chance:new Set([...Array(600)].map(()=>fresh(1)[0])).size};})()});});</script></body></html>""" % part
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "fruit.html"
            path.write_text(page, encoding="utf-8")
            done = subprocess.run(
                [engine, "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
                 f"--user-data-dir={work}/profile", "--virtual-time-budget=3000",
                 "--dump-dom", path.as_uri()],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        said = json.loads(re.search(r"<title>(.*?)</title>", done.stdout, re.S).group(1)
                          .replace("&quot;", '"').replace("&amp;", "&")
                          .replace("&lt;", "<").replace("&gt;", ">"))
        self.assertEqual((said["rows"], said["fruits"]), (2, 1), "no work shown, no fruit")
        self.assertEqual(said["strokes"], 2, "a stroke for each task")
        self.assertAlmostEqual(said["left"], max(said["ends"]), delta=0.05)
        self.assertEqual(said["filter"], "url(#pj-juice)")
        self.assertTrue(said["defined"] and said["same"] and said["colour"] and said["name"])
        self.assertGreaterEqual(said["kinds"], 100)
        self.assertEqual(said["art"], said["kinds"], "each drawn apart")
        self.assertEqual(said["fits"], said["kinds"], "none twice while there are enough")
        self.assertEqual(said["over"], said["kinds"], "more projects than fruits: only then twice")
        self.assertTrue(said["steady"], "a project keeps its fruit from one drawing to the next")
        self.assertEqual(said["apart"], 20)
        folds = said["folds"]
        self.assertEqual(folds["empty"], 0, "a drop leaves what it was given as it was")
        self.assertEqual(folds["one"], [["b", "a"]])
        self.assertEqual(sorted(folds["chain"]), [["b", "a"], ["c", "a"]], "under the top one")
        self.assertEqual(sorted(folds["moved"]), [["a", "d"], ["b", "d"], ["c", "d"]],
                         "what was under it goes with it")
        self.assertEqual(folds["self"], [["b", "a"]], "not on what is under it")
        self.assertEqual(folds["groups"], [{"into": "a", "ids": ["b", "c"]}])
        self.assertEqual(folds["shownHeld"]["order"], ["a", "b", "e"], "right under the one it was put on")
        self.assertEqual(folds["shownHeld"]["under"], ["b"])
        self.assertGreaterEqual(said["kindsOfColour"], 6, "colours to choose from")
        self.assertGreaterEqual(said["fewestColours"], 6, "six projects, six colours")
        self.assertFalse(said["sideBySide"], "no row the colour of the row above")
        self.assertGreater(said["chance"], said["kinds"] // 2,
                           "the same project, drawn anew: any fruit, not one from its id")


if __name__ == "__main__":
    unittest.main()
