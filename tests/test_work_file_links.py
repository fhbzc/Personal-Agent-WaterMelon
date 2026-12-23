"""A WORK'S FILE, LINKED IN THE CHAT (the user, 2026-11-29: "他这个instruction, 这种文本什么的，都要用超链接显示" - a release
notes file and a zip were named as `deliverables\\...` in backticks, nothing to press): the chat links it as
agent://file/<run>/<path>, the side panel draws it as a link, and a press opens it - only a file of that run's folders."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

import support
from support import TemporaryAgent

from personalized_agent.agent.core.agent_core import SYSTEM_PROMPT

NOTES = (support.ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")


def _function(name: str) -> str:
    start = NOTES.index(f"function {name}(")
    depth, at = 0, NOTES.index("{", NOTES.index(")", start))
    for i in range(at, len(NOTES)):
        depth += {"{": 1, "}": -1}.get(NOTES[i], 0)
        if depth == 0:
            return NOTES[start:i + 1]
    raise ValueError(name)


class TheChatIsToldTests(unittest.TestCase):
    def test_its_rule(self) -> None:
        said = SYSTEM_PROMPT.format(agent_name="A", chat_folder="C", workspace="W")
        self.assertIn("[its name](agent://file/<run>/<path>)", said)
        self.assertIn("never a bare path or a name in backticks", said)
        self.assertIn("( as %28 and ) as %29", said)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TheSidePanelDrawsItTests(unittest.TestCase):
    def test_a_link_to_a_runs_file_is_a_button_with_its_path(self) -> None:
        script = f"""
function escapeHtml(text) {{ return String(text).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;"); }}
{_function("linkify")}
const SIDE_BARE_ADDRESS = {NOTES[NOTES.index("const SIDE_BARE_ADDRESS = ") + len("const SIDE_BARE_ADDRESS = "):NOTES.index(";", NOTES.index("const SIDE_BARE_ADDRESS = ") + 40)]};
{_function("sideLinkBare")}
console.log(JSON.stringify(linkify(
  "Paste [the release notes](agent://file/run_b82cb5da083f/deliverables/firefox%20notes%280.0.11%29.txt) there; "
  + "see https://addons.mozilla.org/x")));
"""
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        html = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertIn('<button type="button" class="side-file-link" data-file-run="run_b82cb5da083f" '
                      'data-file-path="deliverables/firefox notes(0.0.11).txt"', html)
        self.assertIn(">the release notes</button>", html)
        self.assertIn('<a href="https://addons.mozilla.org/x"', html, "a plain address still a link")
        self.assertIn('api.post("/api/work/reveal", { run: at.dataset.fileRun, path: at.dataset.filePath, open: true })',
                      NOTES)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class AnAddressWithoutItsSchemeTests(unittest.TestCase):
    def test_linked_as_https_and_nothing_else_taken_for_one(self) -> None:
        """The user, 2026-11-29: "(chrome.google.com/webstore/devconsole)" - "这种能不能用超链接呀，为什么没有包裹起来"."""
        script = f"""
function escapeHtml(text) {{ return String(text).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;"); }}
{_function("linkify")}
const SIDE_BARE_ADDRESS = {NOTES[NOTES.index("const SIDE_BARE_ADDRESS = ") + len("const SIDE_BARE_ADDRESS = "):NOTES.index(";", NOTES.index("const SIDE_BARE_ADDRESS = ") + 40)]};
{_function("sideLinkBare")}
console.log(JSON.stringify([
  linkify("open the Dashboard (chrome.google.com/webstore/devconsole) where it is listed."),
  linkify("see www.mozilla.org. Then mail ada@harbour.example.com, edit app.py and Safari.app, version v0.0.11"),
  linkify("already https://addons.mozilla.org/x and [the hub](https://addons.mozilla.org/developers/)"),
]));
"""
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        first, second, third = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertIn('(<a href="https://chrome.google.com/webstore/devconsole" target="_blank" rel="noopener noreferrer">'
                      'chrome.google.com/webstore/devconsole</a>)', first)
        self.assertIn('<a href="https://www.mozilla.org"', second)
        self.assertIn("</a>. Then", second, "the sentence's full stop left out of it")
        self.assertEqual(second.count("<a "), 1, "no mail address, file or version taken for an address")
        self.assertEqual(third.count("<a "), 2, "a link already made is not linked again")
        self.assertNotIn("https://https://", third)


class OnlyItsRunsFilesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_a_path_in_its_folder_found_and_nothing_outside(self) -> None:
        folder = Path(self.agent.root) / "work-folder"
        (folder / "deliverables").mkdir(parents=True)
        notes = folder / "deliverables" / "firefox-release-notes.txt"
        notes.write_text("- Your agent knows the page in front of you.", encoding="utf-8")
        outside = Path(self.agent.root) / "elsewhere.txt"
        outside.write_text("not the run's", encoding="utf-8")
        self.app.db.execute("INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, log, "
                            "final, started_at, ended_at, updated_at) VALUES ('run_files1', 'u1', 'Release', ?, "
                            "'done', '', '{}', '[]', '{}', '', '', '')", (str(folder),))
        work = self.app.work
        self.assertEqual(work.readable_by("run_files1", "deliverables/firefox-release-notes.txt"), notes.resolve())
        self.assertEqual(work.readable_by("run_files1", "deliverables\\firefox-release-notes.txt"), notes.resolve())
        self.assertEqual(work.readable_by("run_files1", str(notes)), notes.resolve(), "its whole path too")
        self.assertIsNone(work.readable_by("run_files1", "../elsewhere.txt"), "nothing out of its folders")
        self.assertIsNone(work.readable_by("run_files1", str(outside)))
        self.assertIsNone(work.readable_by("run_other", "deliverables/firefox-release-notes.txt"))

    def test_a_folder_elsewhere_opened_a_file_elsewhere_only_shown(self) -> None:
        """The user, 2026-11-30: "点击之后弹出，not a file for this run, 但是这是个地址，应该打开directory吧"."""
        from types import SimpleNamespace
        from unittest import mock
        from personalized_agent.api.routes import ApiError, build_routes
        folder = Path(self.agent.root) / "work-folder"
        folder.mkdir(parents=True, exist_ok=True)
        repo = Path(self.agent.root) / "a-repo"
        repo.mkdir()
        script = repo / "deploy.bat"
        script.write_text("echo hi", encoding="utf-8")
        self.app.db.execute("INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, log, "
                            "final, started_at, ended_at, updated_at) VALUES ('run_files2', 'u2', 'Move', ?, "
                            "'done', '', '{}', '[]', '{}', '', '', '')", (str(folder),))
        reveal = build_routes(self.app)[("POST", "/api/work/reveal")]

        def ask(path: str):
            body = {"run": "run_files2", "path": path, "open": True}
            return reveal(SimpleNamespace(get=lambda key, default=None: body.get(key, default),
                                          require=lambda key: body[key]))
        with mock.patch("personalized_agent.platform_layer.front_folder.opened_in_front") as opened:
            self.assertEqual(ask(str(repo)), {"opened": str(repo)})
            opened.assert_called_with(repo)
            self.assertEqual(ask(str(script)), {"shown": str(script)}, "a file elsewhere: only shown, never opened")
            opened.assert_called_with(script, select=True)
            with self.assertRaises(ApiError):
                ask(str(Path(self.agent.root) / "no-such-folder"))
            with self.assertRaises(ApiError):
                ask("relative/elsewhere")


    def test_a_path_the_chat_wrote_without_its_run_opened_from_the_works_folder(self) -> None:
        """The user, 2026-12-02: the chat wrote `agent_work/<work>/<file>` (backslashed) and it could not be pressed - "这个要改"."""
        from types import SimpleNamespace
        from unittest import mock
        from personalized_agent.api.routes import ApiError, build_routes
        workspace = Path(self.app.work.app_policy.workspace_root)
        folder = workspace / "agent_work" / "Reply to Ada about the June talk (V2) V3"
        folder.mkdir(parents=True)
        draft = folder / "ada_followup.txt"
        draft.write_text("Dear Ada:", encoding="utf-8")
        outside = workspace / "notes.txt"
        outside.write_text("not a work's", encoding="utf-8")
        work = self.app.work
        written = r"agent_work\Reply to Ada about the June talk (V2) V3\ada_followup.txt"
        self.assertEqual(work.in_its_works(written), draft.resolve(), "from the workspace, as the chat writes it")
        self.assertEqual(work.in_its_works(str(draft)), draft.resolve(), "whole")
        self.assertIsNone(work.in_its_works("notes.txt"), "nothing out of the works' folder")
        self.assertIsNone(work.in_its_works("agent_work/../notes.txt"))
        self.assertIsNone(work.in_its_works("agent_work/no-such.txt"))
        reveal = build_routes(self.app)[("POST", "/api/work/reveal")]

        def ask(path: str):
            body = {"run": "", "path": path, "open": True}
            return reveal(SimpleNamespace(get=lambda key, default=None: body.get(key, default),
                                          require=lambda key: body[key]))
        with mock.patch("personalized_agent.platform_layer.front_folder.opened_in_front") as opened:
            self.assertEqual(ask(written), {"opened": str(draft.resolve())}, "opened in its program")
            opened.assert_called_with(draft.resolve())
            with self.assertRaises(ApiError):
                ask("agent_work/no-such.txt")

    def test_the_chat_presses_its_paths_open(self) -> None:
        js = NOTES
        self.assertIn("? `<div class=\"side-md side-handed-md\">${sideLinkPaths(sideMdHtml(told))}</div>`", js,
                      "the side chat's words - the agent's laid out as Markdown (2026-12-16)")
        self.assertIn(": sideLinkPaths(linkify(escapeHtml(told)));", js, "the user's as typed")
        start = js.index("function sideLinkPaths(")
        linked = js[start:js.index("function sideLinkBare(", start)]
        self.assertNotIn("if (!run) return html;", linked, "no run: still linked")
        self.assertIn(r"agent_work[\\/]", js, "a path from the works' folder")
        self.assertIn("if (quoted) return button(quoted.trim());", linked, "in backticks, spaces and all")


if __name__ == "__main__":
    unittest.main()
