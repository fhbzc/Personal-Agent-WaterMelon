"""The tabs: the user's first, then the Debugger and every debugger after it
- none of them in an installed build. And the installer: it asks which
language first, and the program starts in it - unless the user chose one."""

from __future__ import annotations

import re
import shutil
import tempfile
import unittest
from pathlib import Path

from test_connections_panel import _render
from test_panels import _javascript_engine

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "personalized_agent" / "api" / "web"


def _tabs() -> list:
    page = (WEB / "index.html").read_text(encoding="utf-8")
    nav = page[page.index('<nav id="tabs"'):page.index("</nav>")]
    return re.findall(r'<button data-tab="([^"]+)">([^<]+)</button>', nav)


class TheTabsTests(unittest.TestCase):

    def test_every_debugger_after_the_debugger(self) -> None:
        names = [key for key, _label in _tabs()]
        first = names.index("debugger")
        for key, label in _tabs():
            if "debugger" in label.lower() and key != "debugger":
                self.assertGreater(names.index(key), first, label)
        self.assertTrue(all("debugger" in label.lower() for _k, label in _tabs()[first:]))
        # (The State heartbeat debugger went with the state heartbeat - the user, 2026-11-28.)
        self.assertNotIn("statebeat", [key for key, _label in _tabs()])

    def test_an_installed_build_has_none_of_them(self) -> None:
        kind, engine = _javascript_engine()
        if kind != "chrome":
            self.skipTest("no browser available to render the page")
        result = _render(engine, {"/api/status": {"debugger_built_in": False}},
                         "await applyDebuggerAvailability();await wait();"
                         "out.tabs=[...document.querySelectorAll('#tabs button')].filter(b=>b.offsetParent)"
                         ".map(b=>b.textContent.trim());"
                         "out.hidden=[...document.querySelectorAll('#tabs button')].filter(b=>!b.offsetParent)"
                         ".map(b=>b.dataset.tab);")
        self.assertEqual(result["err"], "")
        # THE TABS OF THE NEW DESIGN (the user, 2026-11-22, the redesign's section 9): Overview, Calendar, Society (with
        # Connections in it: "放到society里"), Chat (kept for now), Settings (no Learning in it since 2026-11-23) - and the Record log,
        # the user's own in every build. The Newspaper taken out; the Report (the daily HTML report instead) not on the
        # bar - kept for what still opens it; the Collections page deleted (the side panel's, 2026-11-23); the Monitor deleted
        # (the user, 2026-11-23: "monitor删掉").
        # No Overview since v4-light (the user, 2026-11-25: "overview 现在不需要了") - a new one from 2026-12-03 ("你做一个新的
        # overview panel ... 里面是avatar的形象，然后有使用时长，和avatar的互动次数"), the Main panel's.
        # And the Achievements after the Report (the user, 2026-12-03: "再加一个panel，是成就系统").
        # No Chat (the user, 2026-12-15: "main panel里的chat panel删去，就靠那个按钮就行了").
        self.assertEqual(result["out"]["tabs"], ["Overview", "Report", "Achievements", "Society",
                                                 "Settings"])  # no Calendar, no Record log (2026-12-03)
        self.assertEqual(result["out"]["hidden"], ["report"])

    def test_the_moved_tabs_open_where_they_are_now(self) -> None:
        """An address - or the desktop - naming Connections opens the Society page on its Connections; naming
        Learning, Settings - with no Learning view any more (the user, 2026-11-23: "现在不需要有个explicit的学习面板了");
        nothing of either left as a tab of its own."""
        page = (WEB / "index.html").read_text(encoding="utf-8")
        for gone in ('data-tab="connections"', 'data-tab="learning"', '<section id="connections"',
                     '<section id="learning"', 'data-tab="newspaper"', 'data-settings-view="learning"',
                     'data-settings-pane="learning"', 'id="xp-learn"'):
            self.assertNotIn(gone, page)
        society = page[page.index('<section id="society"'):]
        society = society[:society.index('<section id="settings"')]
        self.assertIn('data-society-view="connections"', society)
        self.assertIn('<div id="connections" class="society-connections">', society)
        kind, engine = _javascript_engine()
        if kind != "chrome":
            self.skipTest("no browser available to render the page")
        result = _render(engine, {"/api/connections": {"people": [], "relationships": [], "closeness": {}}},
                         "openMovedTab('connections');await wait(300);"
                         "out.society=document.querySelector('#society').classList.contains('active');"
                         "out.cx=!document.querySelector('#society-view-connections').hidden;"
                         "out.inbox=!document.querySelector('#society-view-chats').hidden;"
                         "out.hash=location.hash;"
                         "openMovedTab('learning');await wait(300);"
                         "out.settings=document.querySelector('#settings').classList.contains('active');"
                         "out.panes=[...document.querySelectorAll('[data-settings-pane]')].filter(p=>!p.hidden)"
                         ".map(p=>p.dataset.settingsPane);"
                         "out.asked=window.__gets.filter(g=>g==='/api/connections').length;"
                         "out.learningAsked=window.__gets.filter(g=>g.startsWith('/api/learning')).length;"
                         "out.other=openMovedTab('chat');")
        self.assertEqual(result["err"], "", result["err"])
        out = result["out"]
        self.assertTrue(out["society"] and out["cx"], out)
        self.assertFalse(out["inbox"])
        self.assertEqual(out["hash"], "#society")
        self.assertTrue(out["settings"], out)
        self.assertEqual(len(out["panes"]), 1, out)
        self.assertNotEqual(out["panes"][0], "learning", "no Learning view: Settings as it is")
        self.assertGreaterEqual(out["asked"], 1, "read as it opened")
        self.assertEqual(out["learningAsked"], 0, "nothing of the learning asked for")
        self.assertFalse(out["other"], "a tab that did not move is not one of them")

    def test_nor_the_debuggers_record_of_computer_usage(self) -> None:
        """Section 8, as amended 2026-10-16: what the computer was used for -
        the total, the hours, each application - is the Debugger's, and with
        no Debugger it is shown nowhere, not moved onto the Overview."""
        kind, engine = _javascript_engine()
        if kind != "chrome":
            self.skipTest("no browser available to render the page")
        result = _render(engine, {"/api/status": {"debugger_built_in": False}},
                         "await applyDebuggerAvailability();await wait();"
                         "out.left=['#dbg-usage','#ov-total','#ov-hourly','#ov-apps']"
                         ".filter(s=>document.querySelector(s));"
                         "out.overview=!!document.querySelector('#overview');")
        self.assertEqual(result["err"], "")
        # (The Overview of 2026-12-03 is the time with the agent, not what the computer was used for - none of these.)
        self.assertTrue(result["out"]["overview"])
        self.assertEqual(result["out"]["left"], [])


WORK_STAGE = {"on": True, "round": {}, "sessions": [], "queue": [],
              "waits": [{"id": "wt_1", "project": "proj_h", "project_title": "Harbour", "todo": "td-w",
                         "text": "Get the tide readings", "for": "the keeper's readings", "from": "the keeper",
                         "how": "file", "until": "2026-11-25", "state": "waiting"},
                        {"id": "wt_2", "project": "proj_o", "project_title": "Orchard", "todo": "td-x",
                         "text": "Hear from the fair", "for": "a date", "from": "", "how": "other",
                         "until": "", "state": "asked"}],
              "deliverables": [{"id": "ho_1", "at": "2026-11-23T08:00:00+00:00", "project": "proj_h",
                                "project_title": "Harbour", "source": "session", "status": "done", "done": True,
                                "deliverable": [{"title": "Tide chart", "kind": "file",
                                                 "where": "C:/w/harbour/deliverables/chart.png"}],
                                "where": "C:/w/harbour", "left": ["check the legend"],
                                "summary": "Redrew the three charts.",
                                "items": [{"todo": "td-1", "text": "Redraw the charts"}]},
                               {"id": "ho_2", "at": "2026-11-23T09:00:00+00:00", "project": "proj_o",
                                "project_title": "Orchard", "source": "small", "status": "draft ready",
                                "deliverable": [], "where": "C:/w/orchard/d/o.md", "left": [], "summary": "",
                                "items": [{"todo": "td-o", "text": "Reply to the fair"}]}],
              "not_done": [{"id": "ho_3", "at": "2026-11-23T10:00:00+00:00", "project": "proj_h",
                            "project_title": "Harbour", "status": "not done, for the user",
                            "items": [{"todo": "td-2", "text": "Send the tide table"}],
                            "instruction": "C:/w/harbour/instructions/send.md", "left": ["the keeper's answer"],
                            "stopped": {"checkpoint": "an outside step", "fails": 3,
                                        "reasons": ["[preference] Not before Friday."]}}]}


class TheOverviewTests(unittest.TestCase):
    """THE OVERVIEW OF THE NEW DESIGN (item 13; the user, 2026-11-22, the redesign's section 9: "Overview (project
    pictures + deliverables + 'not done' queue)"): each work project's card, under its picture, has its deliverables
    and what its to-dos wait for; the work handed back to the user is a card of its own. Read only."""

    @unittest.skip("v4-light (the user, 2026-11-25): no grouping, no Overview, embeddings off - kept for the way back to v0.4.1")
    def test_deliverables_and_waits_in_the_card_and_the_not_done_queue(self) -> None:
        js = (WEB / "app.js").read_text(encoding="utf-8")
        card = js[js.index("function pjCard(one)"):js.index("function pjPicture(one)")]
        self.assertLess(card.index("${pjPicture(one)}"), card.index("${pjWorkParts(one)}"), "under its picture")
        page = (WEB / "index.html").read_text(encoding="utf-8")
        overview = page[page.index('<section id="overview"'):]
        overview = overview[:overview.index("</section>")]
        self.assertLess(overview.index('id="ov-tasks-card"'), overview.index('id="ov-notdone-card"'))
        self.assertLess(overview.index('id="ov-notdone-card"'), overview.index('id="ov-work-card"'))
        kind, engine = _javascript_engine()
        if kind != "chrome":
            self.skipTest("no browser available to render the page")
        result = _render(engine, {"/api/work_stage": WORK_STAGE}, (
            "const holder=document.createElement('div');"
            "holder.innerHTML=pjWorkParts({id:'proj_h',kind:'work'});document.body.appendChild(holder);"
            "await loadWorkStage(true);await wait();"
            "const part=holder.querySelector('[data-pj-work]');"
            "out.labels=[...part.querySelectorAll('p.event-label')].map(text);"
            "out.made=[...part.querySelectorAll('.work-made-one')].map(text);"
            "out.waits=[...part.querySelectorAll('.work-wait-one')].map(text);"
            "out.paths=[...part.querySelectorAll('code')].map(text);"
            "out.other=text(document.createRange().createContextualFragment(pjWorkParts({id:'proj_o',kind:'work'})));"
            "out.leisure=pjWorkParts({id:'proj_h',kind:'leisure'});"
            "out.notDone=text(document.querySelector('#ov-notdone'));"
            "out.notDonePath=text(document.querySelector('#ov-notdone code'));"
            "out.buttons=document.querySelectorAll('#ov-notdone button, [data-pj-work] button').length;"
            "STUB['/api/work_stage']=Object.assign({},STUB['/api/work_stage'],{not_done:[]});"
            "await loadWorkStage(true);await wait();"
            "out.none=text(document.querySelector('#ov-notdone'));"))
        self.assertEqual(result["err"], "", result["err"])
        out = result["out"]
        self.assertEqual(out["labels"], ["Deliverables", "Waiting"])
        self.assertEqual(len(out["made"]), 1, "this project's only")
        for words in ("Done", "Redraw the charts", "Redrew the three charts.", "Tide chart", "Left for you",
                      "check the legend"):
            self.assertIn(words, out["made"][0])
        self.assertEqual(len(out["waits"]), 1)
        for words in ("Get the tide readings", "Waits for", "the keeper's readings", "From", "the keeper", "Until",
                      "2026-11-25", "Waiting"):
            self.assertIn(words, out["waits"][0])
        self.assertIn("C:/w/harbour/deliverables/chart.png", out["paths"])
        for words in ("Draft ready", "Reply to the fair", "C:/w/orchard/d/o.md", "You were asked"):
            self.assertIn(words, out["other"])
        self.assertEqual(out["leisure"], "", "a leisure project has none")
        for words in ("Harbour", "Send the tide table", "Why it stopped", "Not before Friday.", "Work instruction",
                      "Left for you", "the keeper's answer"):
            self.assertIn(words, out["notDone"])
        self.assertEqual(out["notDonePath"], "C:/w/harbour/instructions/send.md")
        self.assertEqual(out["buttons"], 0, "read only")
        self.assertEqual(out["none"], "Nothing handed back to you.")


class TheInstallerTests(unittest.TestCase):

    def test_it_asks_which_of_the_five_languages(self) -> None:
        script = (ROOT / "build" / "windows" / "installer.iss").read_bytes()
        self.assertTrue(script.startswith(b"\xef\xbb\xbf"), "UTF-8, for its own words")
        text = script.decode("utf-8-sig")
        self.assertIn("ShowLanguageDialog=yes", text)
        from personalized_agent.common.languages import DISPLAY_CODES
        named = re.findall(r'^Name: "(\w+)"; MessagesFile', text, re.M)
        self.assertEqual(sorted(named), sorted(DISPLAY_CODES))
        self.assertIn('--display-language {language}', text)
        self.assertTrue((ROOT / "build" / "windows" / "ChineseSimplified.isl").exists())

    def test_the_program_starts_in_it_unless_the_user_chose(self) -> None:
        from personalized_agent.__main__ import main
        from personalized_agent.common.config.store import ConfigStore
        from personalized_agent.common.paths import AppPaths, resolve_root
        root = Path(tempfile.mkdtemp())
        try:
            def config():
                paths = AppPaths.create(resolve_root(root))
                return ConfigStore(paths.data_dir, path=paths.settings_file)

            self.assertEqual(main(["--root", str(root), "--display-language", "zh"]), 0)
            self.assertEqual(config().get("display_language"), "zh")
            self.assertNotIn("display_language", config().user_defaults(),
                             "the installer's, not the user's choice")
            config().set("display_language", "zh")         # chosen in Settings
            main(["--root", str(root), "--display-language", "en"])
            self.assertEqual(config().get("display_language"), "zh", "a reinstall keeps it")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
