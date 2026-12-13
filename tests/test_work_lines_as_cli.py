"""A WORK'S LINES AS A CLAUDE CLI SHOWS THEM (the user, 2026-12-12: "能不能用类似claude cli显示的工作步骤。类似当前具体是什么
command, 是哪个部分的代码等等" - "做第一步和第二部"): each tool by the CLI's own name and what it ran or touched, under it
its output's first lines and an edit's lines; the client's own tools (Claude Code's Bash, Read, Edit ...) a line too.
Everything here is made up."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401

from personalized_agent.agent.work import chat_work
from personalized_agent.agent.work import runner
from personalized_agent.agent.work.runner import Run, _cli_view

NOTES = Path(runner.__file__).resolve().parents[2] / "api" / "web" / "notes.js"


class TheAgentsOwnToolsTests(unittest.TestCase):
    def test_a_command_its_first_lines_and_how_many_more(self) -> None:
        view = _cli_view("run_outside", {"command": "wsl -d Ubuntu -- ls /opt/abcitem\nsecond line"},
                         {"returncode": 2, "stdout": "a\n\nb\nc\nd\ne\nf"})
        self.assertEqual(view["name"], "Bash")
        self.assertEqual(view["target"], "wsl -d Ubuntu -- ls /opt/abcitem …")
        self.assertEqual(view["out"], ["exit 2", "a", "b", "c", "d"])
        self.assertEqual(view["more"], 2)
        self.assertFalse(view["ok"])

    def test_a_command_that_printed_nothing(self) -> None:
        view = _cli_view("run_command", {"command": "true"}, {"returncode": 0, "stdout": ""})
        self.assertEqual((view["out"], view["ok"]), (["(no output)"], True))

    def test_an_edit_as_its_lines_out_and_in(self) -> None:
        view = _cli_view("edit_file", {"path": "src/newitem.cpp", "edits": [
            {"old_text": "int speed = 1;\nint turn = 0;", "new_text": "int speed = 2;"}]}, {"edits": 1})
        self.assertEqual((view["name"], view["target"]), ("Update", "src/newitem.cpp"))
        self.assertEqual(view["diff"], [["-", "int speed = 1;"], ["-", "int turn = 0;"], ["+", "int speed = 2;"]])
        self.assertEqual(view["out"], ["1 edit"])

    def test_a_long_edit_cut(self) -> None:
        many = "\n".join(f"line {n}" for n in range(60))
        view = _cli_view("edit_file", {"path": "a.txt", "edits": [{"old_text": many, "new_text": "x"}]}, {"edits": 1})
        self.assertEqual(len(view["diff"]), runner.CLI_DIFF_LINES + 1)
        self.assertEqual(view["diff"][-1][0], "…")

    def test_a_file_read_and_a_search(self) -> None:
        read = _cli_view("read_file", {"path": "evidence/mock_dog.cpp"}, {"text": "a\nb\nc"})
        self.assertEqual((read["name"], read["target"], read["out"]), ("Read", "evidence/mock_dog.cpp", ["Read 3 lines"]))
        found = _cli_view("find_in_files", {"pattern": "Joystick", "root": "logs"},
                          {"lines_found": 4, "files": ["a", "b"], "files_searched": 9})
        self.assertEqual(found["name"], "Search")
        self.assertEqual(found["target"], 'pattern: "Joystick" path: "logs"')
        self.assertEqual(found["out"], ["4 lines in 2 files of 9"])

    def test_refused_said_as_it_is(self) -> None:
        view = _cli_view("run_outside", {"command": "rm -rf /tmp/x"}, {"error": "refused", "message": "it deletes"})
        self.assertFalse(view["ok"])
        self.assertEqual(view["out"], ["refused: it deletes"])

    def test_any_other_tool_by_its_own_name(self) -> None:
        view = _cli_view("report_to_chat", {"text": "The patrol walked"}, {"title": "told"})
        self.assertEqual((view["name"], view["out"]), ("report_to_chat", ["told"]))


class OpenedTests(unittest.TestCase):
    """The user, 2026-12-12: "点击之后显示的内容也太难看了" - opened, the same look, whole."""

    def test_an_edit_whole_and_the_command_on_all_its_lines(self) -> None:
        many = "\n".join(f"line {n}" for n in range(60))
        view = runner._cli("edit_file", {"path": "a.txt", "edits": [{"old_text": many, "new_text": "x"}]}, {"edits": 1})
        self.assertEqual(view["diff"][-1][0], "…", "its line: cut")
        self.assertEqual(len(view["whole"]["diff"]), 61, "opened: every line")
        bash = runner._cli("run_outside", {"command": "cd /opt/abcitem\nmake"},
                           {"returncode": 0, "stdout": "\n".join(str(n) for n in range(30))})
        self.assertEqual(bash["whole"]["target"], "cd /opt/abcitem\nmake")
        self.assertEqual((len(bash["whole"]["out"]), bash["whole"]["more"]), (30, 0))

    def test_what_was_read_and_any_other_tool_by_what_it_was_given(self) -> None:
        read = runner._cli("read_file", {"path": "a.txt"}, {"text": "one\ntwo"})
        self.assertEqual(read["whole"]["out"], ["Read 2 lines", "one", "two"])
        other = runner._cli("report_to_chat", {"text": "The patrol walked\nall three points"}, {"title": "told"})
        self.assertEqual(other["whole"]["out"], ["text: The patrol walked", "  all three points", "→", "title: told"])
        self.assertNotIn("whole", other["whole"])

    def test_the_client_tools_line_carries_it(self) -> None:
        events = []
        me = SimpleNamespace(log=[], owner=SimpleNamespace(save=lambda run: None),
                             _event=lambda who, kind, text, **detail: events.append(detail))
        Run._client_call(me, {"name": "Edit", "input": {"file_path": "a.py", "old_string": "a = 1", "new_string": "a = 2"},
                              "result": "The file was updated."})
        self.assertEqual(events[0]["cli"]["whole"]["diff"], [["-", "a = 1"], ["+", "a = 2"]])

    @unittest.skipUnless(shutil.which("node"), "node is not here")
    def test_opened_it_is_drawn_whole(self) -> None:
        text = NOTES.read_text(encoding="utf-8")
        self.assertIn("row._cliWholeHtml = sideTaskCliHtml(line.cli.whole)", text)
        self.assertIn("if (row._cliWholeHtml) text.innerHTML = row._cliWholeHtml;", text)


class TheClientsOwnToolsTests(unittest.TestCase):
    def test_bash_with_its_output(self) -> None:
        view = _cli_view("Bash", {"command": "go2.cmd route log", "description": "the log"}, "x\ny\n", client=True)
        self.assertEqual((view["name"], view["target"], view["out"], view["ok"]),
                         ("Bash", "go2.cmd route log", ["x", "y"], True))

    def test_read_with_its_lines(self) -> None:
        view = _cli_view("Read", {"file_path": "C:/work/route.sh", "offset": 120, "limit": 20}, "1\n2\n3", client=True)
        self.assertEqual((view["target"], view["out"]), ("C:/work/route.sh lines 120-139", ["Read 3 lines"]))

    def test_edit_shown_as_update_with_its_lines(self) -> None:
        view = _cli_view("Edit", {"file_path": "C:/work/newitem.py", "old_string": "a = 1", "new_string": "a = 2"},
                         "The file was updated.", client=True)
        self.assertEqual(view["name"], "Update")
        self.assertEqual(view["diff"], [["-", "a = 1"], ["+", "a = 2"]])

    def test_search_and_todos(self) -> None:
        grep = _cli_view("Grep", {"pattern": "F1", "path": "C:/work"}, "a.sh\nb.sh", client=True)
        self.assertEqual((grep["name"], grep["out"]), ("Search", ["Found 2 lines", "a.sh", "b.sh"]))
        todos = _cli_view("TodoWrite", {"todos": [{"content": "map", "status": "completed"},
                                                  {"content": "patrol", "status": "pending"}]}, "", client=True)
        self.assertEqual((todos["name"], todos["out"]), ("Update Todos", ["☒ map", "☐ patrol"]))

    def test_refused_one(self) -> None:
        view = _cli_view("Bash", {"command": "rm x"}, "(refused) needs approval", client=True)
        self.assertFalse(view["ok"])

    def test_a_line_in_its_panel_as_it_comes_back(self) -> None:
        events = []
        me = SimpleNamespace(log=[], owner=SimpleNamespace(save=lambda run: None),
                             _event=lambda who, kind, text, **detail: events.append((who, kind, text, detail)))
        Run._client_call(me, {"name": "Bash", "input": {"command": "ls data"}, "result": "a b",
                              "output": "a\nb"})
        [(who, kind, text, detail)] = events
        self.assertEqual((who, kind), ("worker", "tool"))
        self.assertEqual(text, "Bash(ls data) → a")
        self.assertEqual(detail["cli"]["out"], ["a", "b"])
        self.assertTrue(detail["client"])
        self.assertIn("ls data", detail["full"])
        self.assertEqual(me.log[0]["what"], "client tool", "its record kept as before")

    def test_its_output_kept_with_its_lines(self) -> None:
        from personalized_agent.models.providers.claude_code_provider import _Stream
        told = []
        stream = _Stream(SimpleNamespace(unconfined=None, on_text=None, on_usage=None, on_client_call=told.append),
                         None, 60)
        stream.line(json.dumps({"type": "assistant", "message": {"id": "m1", "usage": {"input_tokens": 1}, "content": [
            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}]}}))
        stream.line(json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": "a\nb"}]}]}}))
        self.assertEqual(told[0]["output"], "a\nb")
        self.assertEqual(told[0]["result"], "a b")


class InThePanelTests(unittest.TestCase):
    def test_the_line_carries_it_to_the_page(self) -> None:
        source = open(chat_work.__file__, encoding="utf-8").read()
        self.assertIn('**({"cli": detail["cli"]} if isinstance(detail.get("cli"), dict) else {})', source)

    @unittest.skipUnless(shutil.which("node"), "node is not here")
    def test_drawn_as_the_cli_draws_it(self) -> None:
        text = NOTES.read_text(encoding="utf-8")
        body = re.search(r"function sideTaskCliHtml\(cli\) \{.*?\n\}", text, re.S).group(0)
        script = ("const escapeHtml = (s) => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');"
                  "const sideWords = (s) => s;" + body + "process.stdout.write(sideTaskCliHtml(JSON.parse(process.argv[1])));")
        cli = {"name": "Bash", "target": "ls <data>", "out": ["a", "b"], "more": 3, "ok": False,
               "diff": [["-", "old"], ["+", "new"]]}
        html = subprocess.run(["node", "-e", script, json.dumps(cli)], capture_output=True, text=True, encoding="utf-8",
                              timeout=60, check=True).stdout
        self.assertIn('<span class="side-cli-dot bad">⏺</span>', html)
        self.assertIn('<span class="side-cli-name">Bash</span>(<span class="side-cli-target">ls &lt;data&gt;</span>)', html)
        self.assertIn('<span class="side-cli-hook">⎿</span>a</span>', html)
        self.assertIn("… +3 lines", html)
        self.assertIn('side-cli-diff side-cli-del', html)
        self.assertIn('side-cli-diff side-cli-add', html)


if __name__ == "__main__":
    unittest.main()
