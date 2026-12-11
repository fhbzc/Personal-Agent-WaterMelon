"""A COMMAND RUN IN THE BACKGROUND WHILE THE AGENT HAS THE SCREEN (agent/screen_commands.py; the user, 2026-12-05:
"屏幕操作整个session允许后台，但是后台操作的时候 不用打开cmd, 但是在屏幕操作那个步骤说明（红色的那个）显示当前后台用的指令";
"只读命令除非是读不能读的地方，比如隐私文件，其它不需要判断。写的命令模型判断，不确定可以让用户选择"). Nothing real is moved: the
hands and the picture are stand-ins; the commands run are harmless ones in a temporary folder."""
from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent import screen_commands as cmds
from personalized_agent.agent import screen_control as sc
from test_screen_ask import _answer_soon, _Hands
from test_screen_control import Picture


class ReadOnlyTests(unittest.TestCase):
    def test_only_reading_runs_without_a_judge(self) -> None:
        for command in ("git status", "git log --oneline -5 2>&1", "dir", "ls -la", "type notes.txt",
                        "Get-ChildItem C:/x | Select-Object Name", "git diff HEAD~1 -- a.py", "git branch -a",
                        "git remote -v", "git config --get user.name", "pip list", "python --version",
                        "findstr /s needle *.txt", "cd sub && git status", "grep -rn word . 2>/dev/null",
                        "ipconfig /all", "where git"):
            self.assertTrue(cmds.read_only(command), command)

    def test_anything_else_is_judged(self) -> None:
        for command in ("del notes.txt", "echo hi > notes.txt", "git commit -m x", "git branch new-one",
                        "git checkout main", "Get-ChildItem | Where-Object { Remove-Item $_ }",
                        "find . -name '*.tmp' -delete", "python script.py", "pip install requests",
                        "ipconfig /release", "dir & del x", "cat $(rm x)", "Remove-Item a.txt",
                        "[IO.File]::Delete('a')", "sort -o out.txt in.txt", "git log --output=x", "", "npm install",
                        "git -C other status", "Get-Content a | Set-Content b"):
            self.assertFalse(cmds.read_only(command), command)


@mock.patch.object(sc, "SAY_PAUSE", 0)
@mock.patch.object(sc, "AFTER_PAUSE", 0)
@mock.patch.object(sc, "AFTER_CHANGE", 0)
@mock.patch.object(sc, "CLICK_SETTLE", 0)
@mock.patch.object(sc, "COUNT_PAUSE", 0)
@mock.patch.object(sc, "ASK_LOOK_SECONDS", 0.02)
@mock.patch("personalized_agent.common.privacy_folders.why_no_picture", lambda config=None: "")
@mock.patch("personalized_agent.common.privacy_folders.roots", lambda config=None: [])
@mock.patch("personalized_agent.platform_layer.input_control.supported", lambda: True)
@mock.patch("personalized_agent.common.sound.play_task_sound", lambda *a, **k: False)
class InTheBackgroundTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.folder = Path(self.dir.name)
        (self.folder / "notes.txt").write_text("first line\nsecond line\n", encoding="utf-8")
        self.told, self.opened, self.judged = [], [], []
        self.hands = _Hands()
        self.control = sc.ScreenControl(SimpleNamespace(get=lambda key, default=None: default),
                                        said=lambda words: self.told.append(words), panel=lambda on: None,
                                        hands=self.hands, picture=lambda: Picture(), asked=lambda question: None)
        self.control.said_output = lambda words, output: self.opened.append((words, output))
        self.control.command_folder = self.folder / ".scripts"
        self.control.kept_places = lambda: [self.folder / "kept"]
        self.shell = "cmd" if sys.platform == "win32" else "bash"

    def tearDown(self) -> None:
        if self.control.on:
            self.control.stop("done")
        self.dir.cleanup()

    def judge(self, verdict, why="a reason"):
        def judged(command, cwd):
            self.judged.append(command)
            return {"verdict": verdict, "why": why}
        self.control.judge_command = judged

    def run_it(self, command, **more):
        return self.control.command({"command": command, "shell": self.shell, "cwd": str(self.folder), **more})

    def test_not_without_the_screen(self) -> None:
        self.assertIn("error", self.run_it("dir"))

    def test_reading_runs_as_a_step_with_its_output_to_open(self) -> None:
        self.control.start("tidy the notes")
        self.judge("ask")
        out = self.run_it("type notes.txt" if sys.platform == "win32" else "cat notes.txt")
        self.assertEqual(out["returncode"], 0)
        self.assertIn("second line", out["output"])
        self.assertEqual(out["how"], "it only reads")
        self.assertEqual(self.judged, [], "reading is never judged")
        self.assertTrue(any(line.startswith("Running in the background: ") and str(self.folder) in line
                            for line in self.told))
        self.assertEqual(len(self.opened), 1)
        self.assertIn("exit code 0, 2 lines of output", self.opened[0][0])
        self.assertIn("first line", self.opened[0][1])
        self.assertFalse(list((self.folder / ".scripts").glob("*")), "its script let go of")

    def test_never_what_is_kept_nor_out_with_the_users_accounts(self) -> None:
        self.control.start("tidy the notes")
        self.judge("allow")
        for command in (f"type {self.folder / 'kept' / 'a.txt'}", "git push origin main"):
            out = self.run_it(command)
            self.assertTrue(out.get("refused"), command)
        self.assertEqual(self.judged, [], "refused before any judging")
        self.assertFalse(any(line.startswith("Running") for line in self.told))

    def test_a_privacy_folder_is_never_reached(self) -> None:
        self.control.start("tidy the notes")
        private = self.folder / "Diary"
        private.mkdir()
        with mock.patch("personalized_agent.common.privacy_folders.roots", lambda config=None: [private]):
            out = self.run_it(f"dir {private}")
        self.assertTrue(out.get("refused"))
        self.assertIn("privacy folder", out["error"])

    def test_a_search_going_down_into_a_privacy_folder_has_its_lines_left_out(self) -> None:
        """A side agent's heads-up, 2026-12-05; the user: "搜索返回结果也可以剔除隐私文件吧。这个可以用代码做吧"."""
        self.control.start("tidy the notes")
        private = self.folder / "Diary"
        private.mkdir()
        (private / "secret plan.txt").write_text("the word\n", encoding="utf-8")
        (self.folder / "open.txt").write_text("the word\n", encoding="utf-8")
        with mock.patch("personalized_agent.common.privacy_folders.roots", lambda config=None: [private]):
            out = self.run_it("findstr /s /c:\"the word\" *.txt" if sys.platform == "win32" else "grep -r 'the word' .")
            self.assertNotIn("Diary", out["output"])
            self.assertIn("open.txt", out["output"])
            self.assertIn("privacy folder", out["left_out"])
            self.assertTrue(any("were left out" in words for words, _output in self.opened))
            refused = self.run_it("grep -rh 'the word' .")
            self.assertTrue(refused.get("refused"), "its lines would not say which file")
            elsewhere = self.folder / "elsewhere"
            elsewhere.mkdir()
            self.assertEqual(cmds.never("grep -rh 'the word' .", elsewhere, []), "", "no privacy folder below it")

    def test_a_search_going_down_into_the_agents_data_or_sign_ins_has_its_lines_left_out(self) -> None:
        """A side agent's heads-up, 2026-12-05; the user: "可以的，这两个也剔除"."""
        self.control.start("tidy the notes")
        kept = self.folder / "kept"                                 # the agent's own data (kept_places)
        kept.mkdir()
        (kept / "chat.txt").write_text("the word\n", encoding="utf-8")
        sign_ins = self.folder / ".ssh"
        sign_ins.mkdir()
        (sign_ins / "notes.txt").write_text("the word\n", encoding="utf-8")
        (self.folder / "open.txt").write_text("the word\n", encoding="utf-8")
        self.control.kept_places = lambda: [kept, sign_ins]
        out = self.run_it("findstr /s /c:\"the word\" *.txt" if sys.platform == "win32" else "grep -r 'the word' .")
        self.assertIn("open.txt", out["output"])
        self.assertNotIn("chat.txt", out["output"])
        self.assertNotIn(".ssh", out["output"])
        self.assertIn("2 line(s)", out["left_out"])
        self.assertTrue(self.run_it("grep -rh 'the word' .").get("refused"), "its lines would not say which file")
        # the filter itself: a whole path, either slash; a path from the folder it ran in; nothing else
        lines = "\n".join([str(kept / "x.db"), (kept / "y").as_posix(), "./.ssh/id_rsa:key", ".ssh\\config",
                           "keptsake.txt: fine", "a/.sshx/file: fine"])
        left, out_n = cmds.kept_out(lines, None, [kept, sign_ins], self.folder)
        self.assertEqual(out_n, 4)
        self.assertEqual(left.split("\n"), ["keptsake.txt: fine", "a/.sshx/file: fine"])

    def test_however_the_path_is_written_it_is_never_reached(self) -> None:
        """A side agent's heads-up, 2026-12-05: relative, after a cd, a wildcard - and a search going down handing what it
        found to what prints the files' insides, their lines naming none. The user: "可以的"."""
        self.control.start("tidy the notes")
        self.judge("allow")
        private, kept = self.folder / "Diary", self.folder / "kept"
        private.mkdir()
        kept.mkdir()
        (self.folder / "open.txt").write_text("the word\n", encoding="utf-8")
        with mock.patch("personalized_agent.common.privacy_folders.roots", lambda config=None: [private]):
            for command in ("type Diary\\plan.txt", "cd Diary && dir", "type Dia*\\plan.txt", "type kept\\chat.txt",
                            "cd sub && type ..\\kept\\chat.txt", "Get-ChildItem -Recurse -File | Get-Content",
                            "gci -r | gc"):
                with self.subTest(command=command):
                    self.assertTrue(self.run_it(command).get("refused"), command)
            self.assertEqual(cmds.never("Get-ChildItem -Recurse | Select-String 'the word'", self.folder,
                                        [kept]), "", "its lines say which file - what is kept is left out of them")
            self.assertEqual(cmds.never("type open.txt", self.folder, [kept]), "")
        self.assertEqual(self.judged, [], "refused before any judging")

    def test_not_in_the_home_when_it_says_no_folder(self) -> None:
        self.control.start("tidy the notes")
        out = self.control.command({"command": "cd" if sys.platform == "win32" else "pwd", "shell": self.shell})
        self.assertEqual(Path(out["cwd"]), cmds.default_folder())
        self.assertNotEqual(Path(out["cwd"]), Path.home())

    def test_judged_never_it_is_refused_not_asked(self) -> None:
        self.control.start("tidy the notes")
        self.judge("refuse", "it reads the agent's own chats")
        out = self.run_it("python -c \"print(open('x').read())\"")
        self.assertTrue(out.get("refused"))
        self.assertFalse(any("Run this command" in str(one) for one in self.told), "never put to the user")

    def test_a_write_judged_fine_runs(self) -> None:
        self.control.start("tidy the notes")
        self.judge("allow", "makes the folder the task needs")
        out = self.run_it("mkdir made")
        self.assertEqual(self.judged, ["mkdir made"])
        self.assertTrue((self.folder / "made").is_dir())
        self.assertEqual(out["how"], "judged: makes the folder the task needs")

    def test_unsure_the_users_press_alone_runs_it(self) -> None:
        self.control.start("tidy the notes")
        self.judge("ask", "deletes a file you made")
        _answer_soon(self.control, choice=1)                        # "Don't run it"
        out = self.run_it("del notes.txt" if sys.platform == "win32" else "rm notes.txt")
        self.assertEqual(out.get("not_run"), "the user chose not to run it")
        self.assertTrue((self.folder / "notes.txt").exists())
        self.assertTrue(any("deletes a file you made" in str(one) or "Run this command" in one for one in self.told))
        _answer_soon(self.control, choice=0)                        # "Run it"
        out = self.run_it("del notes.txt" if sys.platform == "win32" else "rm notes.txt")
        self.assertEqual(out["how"], "the user said to run it")
        self.assertFalse((self.folder / "notes.txt").exists())
        self.assertNotIn("_pictures", out, "a command's question pictures nothing")

    def test_not_judged_at_all_is_asked_too(self) -> None:
        self.control.start("tidy the notes")
        self.control.judge_command = None
        _answer_soon(self.control, choice=1)
        self.assertEqual(self.run_it("mkdir other").get("not_run"), "the user chose not to run it")
        self.assertFalse((self.folder / "other").exists())

    def test_ended_when_the_user_takes_the_screen_back(self) -> None:
        self.control.start("tidy the notes")
        self.judge("allow")
        long = "ping -n 30 127.0.0.1 >nul" if sys.platform == "win32" else "sleep 30"

        def take_back():
            time.sleep(1.0)
            self.hands.on_taken()
        threading.Thread(target=take_back, daemon=True).start()
        began = time.monotonic()
        out = self.run_it(long)
        self.assertLess(time.monotonic() - began, 15)
        self.assertTrue(out.get("stopped"))
        self.assertIn("the user took the screen back", out.get("ended", ""))

    def test_what_shows_a_key_is_not_read(self) -> None:
        self.control.start("tidy the notes")
        (self.folder / "env.txt").write_text("harbour gate code: MARKED-AS-A-KEY\n", encoding="utf-8")
        with mock.patch("personalized_agent.runtime.documents.shows_credentials",
                        lambda text: "MARKED-AS-A-KEY" in text):
            out = self.run_it("type env.txt" if sys.platform == "win32" else "cat env.txt")
        self.assertEqual(out["output"], "")
        self.assertIn("password or a key", out["note"])
        self.assertEqual(self.opened, [], "not kept in the side panel either")
        self.assertTrue(any("not read" in line for line in self.told))


class GivenToTheWorkerAloneTests(unittest.TestCase):
    def test_the_worker_has_it_and_the_chat_does_not(self) -> None:
        from personalized_agent.agent import screen_worker
        self.assertIn("screen_command", screen_worker.SCREEN_TOOLS)
        self.assertIn("screen_command", sc.RULES)


class OverSshTests(unittest.TestCase):
    """The user, 2026-12-08: "ssh 主机 '...' 引号里面的是远程那台机器上的命令，不再按本机路径检查" - a robot's dock checked over ssh
    was refused three times as going down through this computer's C:\\. Only the checker is called; nothing is run."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp())
        self.kept = self.folder / "kept"
        self.kept.mkdir()

    def never(self, command: str) -> str:
        with mock.patch("personalized_agent.common.privacy_folders.roots", lambda config=None: [self.folder / "Diary"]):
            return cmds.never(command, self.folder, [self.kept])

    def test_what_ssh_runs_there_is_that_machines(self) -> None:
        for command in ("wsl -d Ubuntu --exec ssh -o BatchMode=yes robot@192.0.2.18 'find $S /home/robot -name "
                        "\\*.pcd | head; df -h /' 2>&1 | Out-File data\\check.txt",
                        "ssh -p 2222 robot@dock \"grep -rh lidar /etc; cat ~/.ssh/config\"",
                        "ssh dock ls -la / ; echo done"):
            with self.subTest(command=command):
                self.assertEqual(self.never(command), "")

    def test_what_is_given_to_ssh_here_is_still_checked(self) -> None:
        self.assertTrue(self.never(f"ssh -F \"{self.kept / 'config'}\" dock uptime"), "its option names a kept place")
        self.assertTrue(self.never(f"ssh dock 'cat > x' < \"{self.kept / 'chat.txt'}\""), "a redirection is here")
        self.assertTrue(self.never(f"ssh dock uptime; type \"{self.kept / 'chat.txt'}\""), "the next command is here")
        self.assertTrue(self.never("ssh dock uptime; gci -r | gc"), "a search here going down")

    def test_the_local_part(self) -> None:
        from personalized_agent.agent.work.unconfined import local_part
        self.assertEqual(local_part("ssh -i k -o A=b host 'rm -rf /' 2>&1 | more").split(), ["ssh", "-i", "k", "-o",
                                                                                            "A=b", "host", "2>&1",
                                                                                            "|", "more"])
        self.assertEqual(local_part("echo 'ssh host x'"), "echo 'ssh host x'")


if __name__ == "__main__":
    unittest.main()
