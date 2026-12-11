"""THE INSTRUCTION PANEL AND ITS MANUAL (the user, 2026-12-03: "chat/notification之外再加一个panel, 叫instruction"; "这个要实时
兼容update的功能，所以你需要maintain一个dynamically更新的手册" - "开发时写手册+测试"; "这个功能要做一个专门的token consuption的
记录").

The manual is held to its page here: every section's head whole, every place it names still in the page's markup, every
setting it names a setting, every "?" naming a section, every summary and title in the Chinese words - so a change the
user can see that leaves the manual behind fails here. And the chat: its tools, its notes (its own md only), its
places, its pictures, its look after an update, its own class of tokens."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401
from test_side_two_views import _chrome

from personalized_agent.agent.instruction.chat import InstructionChat
from personalized_agent.agent.instruction.manual import Manual, parse, place_parts

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"
WEB = ROOT / "api" / "web"
SIDE_FILES = ("notes.html", "notes.js", "instruction.js", "side-visual.js", "side-board.js", "play.js", "play-act.js",
              "play-regions.js", "play-sky.js", "play-sound.js")
MAIN_FILES = ("index.html", "app.js", "instruction.js", "debugger.js")


def _source(files) -> str:
    return "\n".join((WEB / name).read_text(encoding="utf-8") for name in files if (WEB / name).exists())


def _tokens(selector: str):
    """What a selector needs to find in the markup: each #id, .class and [attr="value"] / [attr]."""
    out = []
    for kind, name, value in re.findall(r'(#|\.|\[)([A-Za-z0-9_-]+)(?:="([^"]*)")?\]?', selector):
        out.append((kind, name, value))
    return out


class TheManualTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manual = Manual()
        self.sections = self.manual.sections()

    def test_every_file_has_its_head_and_a_unique_id(self) -> None:
        files = [path for path in self.manual.root.iterdir() if path.suffix == ".md" and path.name != "README.md"]
        self.assertGreater(len(files), 30, "the manual is there")
        ids = []
        for path in files:
            one = parse(path.read_text(encoding="utf-8"), path.name)
            self.assertIsNotNone(one, f"{path.name}: its head between --- lines, with an id")
            self.assertRegex(path.name, r"^\d{2}-[a-z0-9-]+\.md$")
            self.assertRegex(one["id"], r"^[a-z0-9-]+$", path.name)
            self.assertTrue(one.get("title") and one.get("summary"), f"{path.name}: title and summary")
            self.assertGreater(len(one["body"].split()), 80, f"{path.name}: a body worth reading")
            ids.append(one["id"])
        self.assertEqual(len(ids), len(set(ids)), "each id once")

    def test_every_place_is_still_on_the_page(self) -> None:
        side, main = _source(SIDE_FILES), _source(MAIN_FILES)
        tabs = set(re.findall(r'data-tab="([a-z]+)"', (WEB / "index.html").read_text(encoding="utf-8")))
        missing = []
        for ident, places in self.manual.places().items():
            for place in places:
                parts = place_parts(place)
                self.assertIn(parts["window"], ("side", "main"), f"{ident}: {place}")
                if parts["window"] == "main":
                    self.assertIn(parts["tab"], tabs, f"{ident}: {place} - a tab of the main window")
                text = side if parts["window"] == "side" else main
                tokens = _tokens(parts["selector"])
                self.assertTrue(tokens, f"{ident}: {place} - a selector")
                for kind, name, value in tokens:
                    found = {"#": f'id="{name}"' in text or f"#{name}" in text or f'"{name}"' in text,
                             ".": re.search(rf'class="[^"]*\b{re.escape(name)}\b', text) is not None
                             or f'"{name}"' in text or f" {name}" in text,
                             "[": (f'{name}="{value}"' in text) if value else (name in text)}[kind]
                    if not found:
                        missing.append(f"{ident}: {place} ({kind}{name}{'=' + value if value else ''})")
        self.assertEqual(missing, [], "the manual names places no longer on the page - change the manual with the page")

    def test_every_setting_named_is_a_setting(self) -> None:
        from personalized_agent.common.config.schema import SCHEMA_BY_KEY
        wrong = {ident: [key for key in one.get("settings") or [] if key not in SCHEMA_BY_KEY]
                 for ident, one in self.sections.items()}
        self.assertEqual({ident: keys for ident, keys in wrong.items() if keys}, {})

    def test_every_question_mark_names_a_section(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        named = set(re.findall(r'instrHelpHtml\("([a-z0-9-]+)"\)', notes))
        drawers = re.search(r"const SIDE_DRAWER_HELP = \{([^}]*)\}", notes)
        self.assertIsNotNone(drawers)
        named |= set(re.findall(r'"([a-z0-9-]+)"', drawers.group(1)))
        self.assertTrue(named)
        self.assertEqual(sorted(named - set(self.sections)), [], "a \"?\" naming no section of the manual")

    def test_every_title_and_summary_has_its_chinese(self) -> None:
        zh = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        missing = [text for one in self.sections.values() for text in (one["title"], one["summary"]) if text not in zh]
        self.assertEqual(missing, [], "put them in api/web/lang/zh.json")

    def test_the_manual_is_packaged(self) -> None:
        project = (ROOT.parent / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('"resources/manual/*"', project)


class _Notes:
    def __init__(self) -> None:
        self.text, self.written = "", []

    def md(self) -> str:
        return self.text

    def write_md(self, text, why):
        self.written.append((text, why))
        self.text = text
        return {"changed": True}


class _Call(SimpleNamespace):
    pass


class _Models:
    """Answers each call from a script of responses: (text, [(tool, arguments), ...])."""

    def __init__(self, script) -> None:
        self.script, self.requests = list(script), []

    def invoke(self, request, role="primary"):
        self.requests.append(request)
        text, calls = self.script.pop(0)
        return SimpleNamespace(text=text, raw_content=text, tool_calls=[
            _Call(id=f"t{n}", name=name, arguments=args) for n, (name, args) in enumerate(calls)])


def _manual(folder: Path) -> Manual:
    (folder / "10-work-cards.md").write_text(
        "---\nid: work-cards\ntitle: Work cards\nsummary: Each piece of work, its buttons.\nplaces:\n"
        "  - side|#side-drawer-ongoing\n  - main:settings|#usage-classes\nsettings: [display_language]\n---\n"
        "Body of the work cards. Press Not needed to let a work go.\n", encoding="utf-8")
    return Manual(folder)


class TheChatTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        root = Path(self.dir.name)
        (root / "manual").mkdir()
        self.manual = _manual(root / "manual")
        self.notes = _Notes()
        self.private = False
        self.config = {"display_language": "zh", "api_key": "secret"}

    def chat(self, script) -> InstructionChat:
        self.models = _Models(script)
        return InstructionChat(self.models, self.config, self.notes, Path(self.dir.name) / "instruction",
                               manual=self.manual, private=lambda: self.private,
                               screen=getattr(self, "screen", None), told=lambda: self.told.append(1))

    told: list = []

    def test_its_steps_on_the_screen_only_when_asked_and_by_the_card(self) -> None:
        """2026-12-03: "甚至使用说明也可以操作屏幕" - "可以的": as the main chat, only when the user asked, the card first,
        in the background; what came of it added to the conversation."""
        import time
        self.told, asked = [], []
        self.screen = lambda args: asked.append(args) or {"report": "Opened Settings > General and showed Add model."}
        step = ("", [("use_screen", {"why": "Show where Add model is", "brief": "1. Open Settings. 2. Press Add model."})])
        chat = self.chat([step, ("Shall I show it on your screen?", [])])
        line = chat.ask("How do I add a model?")["reply"]
        self.assertEqual((line["actions"], asked), ([], []), "not asked for: not taken")
        self.assertIn("did not ask", json.dumps(self.models.requests[1].messages[-1]["content"]))
        chat = self.chat([step, ("Approve the card; move the mouse to stop it.", [])])
        line = chat.ask("演示一下")["reply"]
        self.assertEqual(line["actions"], [{"do": "screen", "words": "Show where Add model is"}])
        for _ in range(100):
            if self.told:
                break
            time.sleep(0.02)
        self.assertEqual(asked, [{"why": "Show where Add model is", "brief": "1. Open Settings. 2. Press Add model.",
                                  "task": "instruction_screen"}], "its calls the Instruction tab's (“这个算使用说明”)")
        self.assertEqual(chat.history()[-1]["text"], "Opened Settings > General and showed Add model.")
        self.assertEqual(self.told, [1], "the page told")
        chat = self.chat([("Shall I show it on your screen?", []), step, ("ok", [])])
        chat.ask("Where is Add model?")
        line = chat.ask("yes")["reply"]
        self.assertEqual(len(line["actions"]), 1, "a yes to its own offer before")
        for _ in range(100):                     # its outcome kept before the folder goes
            if len(self.told) >= 2:
                break
            time.sleep(0.02)

    def test_an_answer_reads_the_manual_and_points_at_the_screen(self) -> None:
        chat = self.chat([
            ("", [("read_manual", {"ids": ["work-cards", "nope"]}), ("read_settings", {"keys": ["display_language",
                                                                                                "api_key"]})]),
            ("", [("show_place", {"place": "side|#side-drawer-ongoing", "words": "here"}),
                  ("show_place", {"place": "side|#made-up"})]),
            ("Press **Not needed** on the card in [the Work drawer](side|#side-drawer-ongoing), "
             "or see [Usage](main:settings|#usage-classes) and [nowhere](side|#made-up).", []),
        ])
        said = chat.ask("How do I let a work go?", about={"id": "work-cards", "title": "Work cards"})
        line = said["reply"]
        self.assertEqual(line["text"], "Press **Not needed** on the card in [the Work drawer](side|#side-drawer-ongoing), "
                                       "or see [Usage](main:settings|#usage-classes) and nowhere.",
                         "a link to a place the manual does not name is left its words")
        self.assertEqual([(one["do"], one["place"]) for one in line["actions"]],
                         [("show", "side|#side-drawer-ongoing")],
                         "a place the manual does not name is refused")
        first = self.models.requests[0]
        self.assertEqual(first.task, "instruction_chat")
        self.assertIn("work-cards - Work cards: Each piece of work, its buttons.", first.system, "its index")
        self.assertNotIn("Body of the work cards", first.system, "a section read only when asked")
        self.assertIn("manual section id work-cards", first.messages[-1]["content"], "what it is asked about")
        results = json.loads(self.models.requests[1].messages[-1]["content"][1]["content"])
        self.assertEqual(results, {"settings": {"display_language": "zh"}, "not_readable": ["api_key"]},
                         "only the settings the manual names")
        sections = json.loads(self.models.requests[1].messages[-1]["content"][0]["content"])
        self.assertEqual((sections["sections"][0]["id"], sections["unknown"]), ("work-cards", ["nope"]))
        self.assertEqual([one["who"] for one in chat.history()], ["user", "agent"])
        tools = {spec.name for spec in first.tools}
        self.assertEqual(tools, {"read_manual", "read_notes", "write_notes", "read_settings", "show_place",
                                 "take_picture", "use_screen"},
                         "nothing else that acts - the screen only by its card; a place opened by a link")
        self.assertIn("[the words](place)", first.system, "links in its words, not buttons")

    def test_its_notes_are_its_own_md(self) -> None:
        chat = self.chat([("", [("write_notes", {"text": "Asked about Work cards twice.", "why": "kept"})]),
                          ("Done.", [])])
        chat.ask("And the buttons?")
        self.assertEqual(self.notes.written, [("Asked about Work cards twice.", "kept")])
        chat2 = self.chat([("Yes.", [])])
        chat2.ask("again")
        self.assertIn("Asked about Work cards twice.", self.models.requests[0].system, "its notes given")
        self.assertEqual(self.models.requests[0].messages[0]["content"], "And the buttons?", "the conversation before")

    def test_a_picture_only_of_the_side_panel_and_never_in_private_mode(self) -> None:
        chat = self.chat([("", [("take_picture", {"place": "main:settings|#usage-classes"}),
                                ("take_picture", {"place": "side|#side-drawer-ongoing"})]), ("ok", [])])
        line = chat.ask("show me")["reply"]
        self.assertEqual([one["do"] for one in line["actions"]], ["picture"])
        self.private = True
        chat = self.chat([("", [("take_picture", {"place": "side|#side-drawer-ongoing"})]), ("ok", [])])
        self.assertEqual(chat.ask("show me")["reply"]["actions"], [])
        self.assertEqual(chat.picture([0, 0, 50, 50]), {"error": "private mode is on"})

    def test_after_an_update_its_new_sections_and_its_notes_looked_at_once(self) -> None:
        chat = self.chat([])
        self.assertTrue(chat.after_update()["changed"], "the first time: what the manual is, kept")
        self.assertEqual(chat.opening()["new"], [], "nothing new the first time")
        self.assertFalse(chat.after_update()["changed"])
        (Path(self.dir.name) / "manual" / "11-instruction-panel.md").write_text(
            "---\nid: instruction-panel\ntitle: The Instruction tab\nsummary: Ask how.\nplaces: []\nsettings: []\n---\n"
            "Body.\n", encoding="utf-8")
        self.notes.text = "They asked about Work cards."
        chat = self.chat([('{"md": "They asked about Work cards. The Instruction tab is new.", "why": "new tab"}', [])])
        said = chat.after_update()
        self.assertEqual((said["new"], said["notes"]), (["instruction-panel"], "changed"))
        self.assertEqual(self.models.requests[0].task, "instruction_update")
        self.assertEqual([one["id"] for one in chat.opening()["new"]], ["instruction-panel"])
        self.assertFalse(chat.after_update()["changed"], "once")

    def test_its_tokens_are_counted_apart(self) -> None:
        from personalized_agent.common import modules
        from personalized_agent.models.usage_budget import tier_of
        self.assertEqual(modules.module_of("instruction_chat"), "instruction")
        self.assertEqual(modules.module_of("instruction_update"), "instruction")
        self.assertEqual(modules.module_of("instruction_screen"), "instruction", "its steps on the screen too")
        self.assertEqual(tier_of("instruction_screen"), "foreground")
        self.assertEqual(modules.module_name("instruction"), "Instruction")
        self.assertEqual(tier_of("instruction_chat"), "foreground")
        self.assertEqual(tier_of("instruction_update"), "background")
        self.assertEqual(modules.feature_name("judgment_recommendation"), "Recommendations")
        self.assertEqual(modules.feature_name("some_new_step"), "Some new step", "one not named: its task's words")


class EachFeatureItsLineTests(unittest.TestCase):
    """2026-12-03: "包括之前新加的一些功能，也要加token使用记录" - under each class, a line a feature."""

    def test_a_class_of_several_features_shows_each(self) -> None:
        from personalized_agent.common import modules

        class _Db:
            def query(self, sql, args):
                return [
                    {"task": "judgment_look", "by_user": 0, "module": "", "run": "", "project": "", "calls": 3,
                     "tokens": 300, "input": 250, "cached": 0, "output": 50, "cost": 0.3},
                    {"task": "judgment_recommendation", "by_user": 0, "module": "", "run": "", "project": "",
                     "calls": 1, "tokens": 100, "input": 80, "cached": 0, "output": 20, "cost": 0.5},
                    {"task": "instruction_chat", "by_user": 0, "module": "", "run": "", "project": "", "calls": 2,
                     "tokens": 90, "input": 70, "cached": 10, "output": 20, "cost": 0.04}]
        said = {one["key"]: one for one in modules.by_class(_Db(), 24)["classes"]}
        judgment = said["judgment"]
        self.assertEqual(judgment["parts_by"], "feature")
        self.assertEqual([part["name"] for part in judgment["parts"]], ["Recommendations", "Looks at your screen"])
        self.assertEqual(said["instruction"]["calls"], 2, "the Instruction chat its own class")
        self.assertEqual(said["instruction"]["parts_by"], "", "one feature: no lines under it")


class ItsRoutesTests(unittest.TestCase):
    """The panel as the page reaches it, on the app as it is put together."""

    def setUp(self) -> None:
        from unittest import mock
        from support import TemporaryAgent
        from personalized_agent.api.routes import build_routes
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.routes = build_routes(self.app)
        self.told = []
        patcher = mock.patch.object(self.app.side_events, "tell", side_effect=lambda kind, **data: self.told.append(
            (kind, data)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, method, path, body=None):
        class _Request(dict):
            headers: dict = {}

            def require(self, key):
                return self[key]
        return self.routes[(method, path)](_Request(body or {}))

    def test_a_question_mark_its_words_and_its_chat_about_this(self) -> None:
        opening = self.call("GET", "/api/instruction")
        self.assertEqual(opening["history"], [])
        self.assertTrue(opening["starters"])
        help_ = self.call("GET", "/api/instruction/help", {"id": "work-cards"})
        self.assertEqual(help_["id"], "work-cards")
        self.assertTrue(help_["summary"])
        self.assertEqual(self.call("POST", "/api/instruction/about", {"id": "work-cards"}), {"told": True})
        self.assertEqual(self.told[0][0], "instruction_about")
        self.assertEqual(self.told[0][1]["id"], "work-cards")
        places = {one["id"]: one["places"] for one in self.call("GET", "/api/instruction/places")["places"]}
        # NO INSTRUCTION TAB (the user, 2026-12-06: "去掉面板，保留 ? 按钮和链接"): its section gone, the "?" kept.
        self.assertNotIn("instruction-panel", places)
        self.assertIn("side|#side-notes-handle", places["side-views"])


@unittest.skipUnless(_chrome(), "no Chrome or Edge here")
class AQuestionMarksWordsPlaceTests(unittest.TestCase):
    """At the "?"'s lower right (the user, 2026-12-09: "那个弹出的东西应该出现在问号的右下角" - "包括main panel里的框也要这样"):
    the one instruction.js in both panels; the side panel's page zoomed, the main panel's not. Headless Chrome, a page of its
    own, the server's answer made up."""

    def run_page(self, zoom: str, button_at: str) -> dict:
        css = (WEB / "styles.css").as_uri()
        script_uri = (WEB / "instruction.js").as_uri()
        stub = ("window.escapeHtml=(s)=>String(s);"
                "window.api={get:async()=>({title:'A made-up feature',summary:'What it does, in a few words for the test.'}),"
                "post:async()=>({})};")
        probe = (
            "setTimeout(()=>{const q=document.querySelector('[data-instr-help]');q.click();"
            "setTimeout(()=>{const pop=document.querySelector('.instr-help-pop');const a=q.getBoundingClientRect();"
            "const b=pop.getBoundingClientRect();document.title=JSON.stringify({q:[a.left,a.top,a.right,a.bottom],"
            "pop:[b.left,b.top,b.right,b.bottom],w:innerWidth,h:innerHeight});},300);},300);")
        page = (f'<!doctype html><html style="zoom:{zoom}"><head><meta charset="utf-8"><link rel="stylesheet" href="{css}">'
                f'</head><body><div style="position:absolute;{button_at}"><button type="button" class="instr-help" '
                f'data-instr-help="work-cards">?</button></div><script>{stub}</script><script src="{script_uri}"></script>'
                f'<script>{probe}</script></body></html>')
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "main.html"
            path.write_text(page, encoding="utf-8")
            done = subprocess.run([_chrome(), "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
                                   "--allow-file-access-from-files", f"--user-data-dir={work}/profile",
                                   "--virtual-time-budget=3000", "--window-size=900,700", "--dump-dom", path.as_uri()],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        found = re.search(r"<title>(\{.*?)</title>", done.stdout, re.S)
        self.assertIsNotNone(found, done.stdout[-600:])
        return json.loads(found.group(1).replace("&quot;", '"').replace("&amp;", "&"))

    def test_at_its_lower_right_zoomed_or_not(self) -> None:
        for zoom in ("1", "1.25", "0.8"):
            with self.subTest(zoom=zoom):
                out = self.run_page(zoom, "left:40px;top:30px")
                q_right, q_bottom = out["q"][2], out["q"][3]
                left, top = out["pop"][0], out["pop"][1]
                self.assertAlmostEqual(left, q_right, delta=2, msg=out)
                self.assertGreaterEqual(top, q_bottom, out)
                self.assertLessEqual(top, q_bottom + 8, out)

    def test_by_the_window_edge_moved_left_or_above_never_on_it(self) -> None:
        out = self.run_page("1.25", "right:4px;bottom:4px")
        q_top = out["q"][1]
        top, right, bottom = out["pop"][1], out["pop"][2], out["pop"][3]
        self.assertLessEqual(right, out["w"], out)
        self.assertLessEqual(bottom, q_top, out)
        self.assertGreaterEqual(top, 0, out)


if __name__ == "__main__":
    unittest.main()
