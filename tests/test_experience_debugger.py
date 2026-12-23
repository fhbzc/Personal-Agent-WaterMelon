"""The Experience debugger: one piece of work done by one model on its own, in its own subfolder of the folder the
user chose, sealed from the folders the other ways of a project made before have, unlimited unless told otherwise,
and never reaching the user's learned experience. (Ways B and C - a builder and a reviewer, with no experience and
with the whole system - went with the thorough way, 2026-12-16: "thorough 可以都删掉".)"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from support import TemporaryAgent
from test_work_runs import _TwoAgents


class _Request:
    def __init__(self, body):
        self.body = body

    def get(self, key, default=None):
        return self.body.get(key, default)

    def require(self, key):
        from personalized_agent.api.errors import ApiError
        if self.body.get(key) in (None, ""):
            raise ApiError(f"missing parameter: {key}")
        return self.body[key]

    def int_param(self, key, default):
        return int(self.body.get(key, default))


def _until(condition, seconds=60.0):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


class _Models(_TwoAgents):
    """The two agents of a builder-reviewer run - and the single model: it
    writes alone.md with a tool, then says it is done, with its report. With
    `gate`, every run's first call waits until the test lets it go."""

    def __init__(self, gate=False, alone_turns=1, **kwargs):
        super().__init__(**kwargs)
        self.gate = threading.Event()
        if not gate:
            self.gate.set()
        self.waiting = 0
        self.alone_turns = alone_turns
        self.alone_answers = 0
        self.lock = threading.Lock()

    def invoke(self, request, role=""):
        with self.lock:
            self.waiting += 1
        self.gate.wait(60)
        with self.lock:
            self.waiting -= 1
        if "on your own" in (request.system or ""):
            from personalized_agent.models.base import ToolCall
            last = request.messages[-1]["content"]
            # The README of what was made, at the end: answered apart, not
            # one of the turns counted.
            if isinstance(last, str) and "WRITE THE README" in last:
                return self._reply(json.dumps({"readme": "# alone.md\nOpen it."}))
            with self.lock:
                self.asked.append(request)
            if isinstance(last, str) and not last.startswith("GO ON"):
                if self.alone_answers == 0:
                    return self._reply("", [ToolCall(id="a1", name="write_file", arguments={
                        "path": "alone.md", "content": "made alone"})])
            self.alone_answers += 1
            done = self.alone_answers >= self.alone_turns
            return self._reply(json.dumps({"done": done, "report": f"wrote alone.md ({self.alone_answers})",
                                           "next": "" if done else "look again"}))
        return super().invoke(request, role)


class _DebuggerBase(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.app.work.open_folder = lambda folder: None
        from personalized_agent.api.routes import build_routes
        self.routes = build_routes(self.app)
        # Inside the test's own readable folder: what a run's code could read
        # but for the seal.
        self.chosen = Path(self.agent.dir) / "bench"
        self.chosen.mkdir()

    def tearDown(self) -> None:
        for run in list(self.app.work._running.values()):
            run.stop_now = True
            run.release(True)
        models = self.app.work.models
        if hasattr(models, "gate"):
            models.gate.set()
        _until(lambda: not any(r.alive() for r in self.app.work._running.values()), 60)
        self.agent.cleanup()

    def _get(self, path, body=None):
        return self.routes[("GET", path)](_Request(body or {}))

    def _post(self, path, body):
        return self.routes[("POST", path)](_Request(body))

    def _project(self, **extra):
        said = self._post("/api/debugger/experience/projects", dict({
            "action": "create", "name": "Notes", "description": "a short note, plainly",
            "folder": str(self.chosen)}, **extra))
        return said["project"]

    def _start(self, project, variant, **extra):
        return self._post("/api/debugger/experience/start",
                          dict({"project": project["id"], "variant": variant,
                                "instruction": "write the notes"}, **extra))

    def _run_row(self, project, variant):
        runs = self._get("/api/debugger/experience/runs",
                         {"project": project["id"], "variant": variant})["runs"]
        return runs[0] if runs else None

    def _finished(self, project, variant, seconds=90):
        ok = _until(lambda: (self._run_row(project, variant) or {}).get("alive") is False
                    and self._run_row(project, variant)["status"] != "running", seconds)
        row = self._run_row(project, variant)
        self.assertTrue(ok, row and row["status"])
        return row

    def _old_ways(self):
        """A, and B and C as a project made before the thorough way went has them (debug_projects.GONE_WAYS)."""
        ways = [self.chosen / "try_1" / name for name in ("A", "B", "C")]
        for one in ways:
            one.mkdir(parents=True, exist_ok=True)
        return ways

    def _live_rows(self):
        out = {}
        for table in ("experience_stages", "experience_cards", "experience_edges",
                      "experience_threads", "experience_marks", "experience_workspaces",
                      "experience_prompts", "experience_patterns"):
            out[table] = [dict(row) for row in self.app.db.query(
                f"SELECT * FROM {table} WHERE scope = 'live' ORDER BY rowid")]
        return out


class AProjectAndItsFoldersTests(_DebuggerBase):

    def test_its_subfolder_is_made_and_it_is_not_in_experience(self) -> None:
        project = self._project()
        self.assertTrue(project["id"].startswith("dbg_"))
        # In the project's first try: tries sit side by side in its folder. (B and C went with the thorough way.)
        self.assertTrue((self.chosen / "try_1" / "A").is_dir())
        for name in ("B", "C"):
            self.assertFalse((self.chosen / "try_1" / name).exists(), name)
        self.assertEqual(project["tries"], [1])
        self.assertEqual([one["variant"] for one in project["variants"]], ["single"])
        listed = self._get("/api/debugger/experience/projects")["projects"]
        self.assertEqual([one["name"] for one in listed], ["Notes"])
        # Never one of the user's projects (read from the experience itself: GET /api/experience, the old Work
        # page's list, went with that page - 2026-12-15: "你检查一下能不能删").
        units = self.app.experience._shown_units()
        self.assertFalse(any(str(one["id"]).startswith("dbg_") for one in units), units)
        self.assertFalse(any(one["name"] == "Notes" for one in units))
        changed = self._post("/api/debugger/experience/projects", {
            "action": "update", "id": project["id"], "instruction": "write it shorter"})
        self.assertEqual(changed["project"]["instruction"], "write it shorter")
        # Removed: its records, not its files.
        (self.chosen / "try_1" / "A" / "kept.txt").write_text("mine")
        self._post("/api/debugger/experience/projects", {"action": "remove", "id": project["id"]})
        self.assertEqual(self._get("/api/debugger/experience/projects")["projects"], [])
        self.assertTrue((self.chosen / "try_1" / "A" / "kept.txt").is_file())

    def test_some_folders_are_refused(self) -> None:
        from personalized_agent.api.errors import ApiError
        for folder in (str(Path.home()), Path.home().anchor,
                       str(self.app.policy.protected_paths[0]),
                       str(self.chosen / "not-there")):
            with self.assertRaises(ApiError, msg=folder):
                self._project(folder=folder)
        self._project()
        with self.assertRaises(ApiError):         # another project's folder
            self._project(folder=str(self.chosen / "try_1" / "A"))


class TheInstructionIsGivenAtStartTests(_DebuggerBase):
    """A project is made without an instruction; each way is given one as it
    starts, and the next is offered the words the last began with."""

    def test_made_without_one_started_with_one(self) -> None:
        from personalized_agent.api.errors import ApiError
        project = self._project()
        self.assertEqual(project["instruction"], "")
        with self.assertRaises(ApiError):
            self._start(project, "single", instruction="   ")
        self.app.work.models = _Models()
        self._start(project, "single", instruction="write the short notes")
        shown = self._get("/api/debugger/experience/projects")["projects"][0]
        self.assertEqual(shown["instruction"], "write the short notes")
        self._finished(project, "single")
        # Started again, given nothing: the same words as the last.
        self._start(project, "single", instruction="")
        row = self._run_row(project, "single")
        self.assertEqual(row["instruction"], "write the short notes")


class EachWayWritesAndReadsOnlyItsOwnTests(_DebuggerBase):

    def _tools(self, project, variant):
        from personalized_agent.agent.work.debug_projects import DebugProjects
        from personalized_agent.agent.work.tools import WorkTools
        unit = DebugProjects(self.app.work).unit(project["id"], variant)
        runtime = self.app.work._runtime(unit, self.app.work.folder_of(unit))
        return unit, runtime, WorkTools(runtime)

    def test_its_policy_and_its_tools(self) -> None:
        project = self._project()
        self._old_ways()
        folders = {"single": self.chosen / "try_1" / "A",
                   "noctx": self.chosen / "try_1" / "B", "full": self.chosen / "try_1" / "C"}
        for name, folder in folders.items():
            (folder / "secret.txt").write_text(f"made by {name}")
        (self.chosen / "shared.txt").write_text("the user's")
        # The one way there is: B and C, of a project made before, sealed from it.
        for variant, own in [("single", folders["single"])]:
            unit, runtime, tools = self._tools(project, variant)
            others = [one for key, one in folders.items() if key != variant]
            policy = runtime.policy
            # Writable: its own subfolder, and nothing else at all.
            self.assertEqual(Path(policy.write_root).resolve(), own.resolve())
            self.assertEqual(list(policy.extra_writable), [])
            # The other two ways sealed - among what else a way may not read
            # (test_debugger_reads) - and never its own.
            sealed = {str(p) for p in policy.sealed_paths}
            self.assertTrue({str(p.resolve()) for p in others} <= sealed, sealed)
            self.assertNotIn(str(own.resolve()), sealed)
            said = tools.call("write_file", {"path": "mine.md", "content": "ok"})
            self.assertNotIn("error", said, said)
            self.assertTrue((own / "mine.md").is_file())
            for target in (self.chosen / "parent.md", *[one / "x.md" for one in others]):
                said = tools.call("write_file", {"path": str(target), "content": "no"})
                self.assertEqual(said.get("error"), "security_violation", (variant, target, said))
                self.assertFalse(target.exists())
            # Read: anything but the other two ways' folders.
            self.assertEqual(tools.call("read_file", {"path": str(self.chosen / "shared.txt")})
                             ["text"], "the user's")
            for other in others:
                said = tools.call("read_file", {"path": str(other / "secret.txt")})
                self.assertEqual(said.get("error"), "security_violation", said)
                self.assertIn("closed to this work", said["message"])
                said = tools.call("list_dir", {"path": str(other)})
                self.assertEqual(said.get("error"), "security_violation", said)
                said = tools.call("find_files", {"root": str(other), "pattern": "*"})
                self.assertEqual(said.get("error"), "security_violation", said)
            # The try's folder is listed - without the other ways in it.
            listed = [one["name"] for one in tools.call("list_dir", {"path": str(own.parent)})
                      ["entries"]]
            self.assertIn(own.name, listed)
            self.assertIn("shared.txt", [one["name"] for one in tools.call(
                "list_dir", {"path": str(self.chosen)})["entries"]])
            for other in others:
                self.assertNotIn(other.name, listed)
            found = tools.call("find_files", {"root": str(self.chosen), "pattern": "**/*.txt"})
            # Each found numbered for the run (common/used_results.py, 2026-12-14): by its path.
            paths = [one["path"] if isinstance(one, dict) else one for one in found["files"]]
            self.assertFalse(any("made by" in Path(one).read_text() and
                                 Path(one).parent != own for one in paths), found)
            # Code it runs cannot open them either.
            said = tools.call("run_python", {"code": (
                "import os\n"
                f"for path in [r'{others[0] / 'secret.txt'}', r'{others[1] / 'secret.txt'}']:\n"
                "    try:\n"
                "        print('READ', open(path).read())\n"
                "    except Exception as exc:\n"
                "        print('refused:', type(exc).__name__)\n"
                f"print('MINE', open(r'{own / 'secret.txt'}').read())\n")})
            out = str(said.get("stdout"))
            self.assertNotIn("READ", out, said)
            self.assertIn(f"MINE made by {variant}", out, said)

    def test_the_operating_system_keeps_them_apart_too(self) -> None:
        """Past the guard - `_io.FileIO` is not wrapped - the AppContainer
        alone: the other ways' folders are sealed from this child, while the
        parent folder, under the same readable root, is open to it."""
        from personalized_agent.runtime.isolation import isolation_status
        if isolation_status().get("backend") != "appcontainer":
            self.skipTest("no AppContainer isolation here")
        project = self._project()
        self._old_ways()
        (self.chosen / "try_1" / "B" / "secret.txt").write_text("theirs")
        (self.chosen / "shared.txt").write_text("the user's")
        _unit, _runtime, tools = self._tools(project, "single")
        said = tools.call("run_python", {"code": (
            "import _io\n"
            f"for path in [r'{self.chosen / 'shared.txt'}', "
            f"r'{self.chosen / 'try_1' / 'B' / 'secret.txt'}']:\n"
            "    try:\n"
            "        print('READ', _io.FileIO(path).read().decode())\n"
            "    except Exception as exc:\n"
            "        print('refused:', type(exc).__name__)\n")})
        out = str(said.get("stdout"))
        self.assertIn("READ the user's", out, said)
        self.assertNotIn("READ theirs", out, said)
        self.assertIn("refused: PermissionError", out, said)


class TheSingleModelTests(_DebuggerBase):

    def test_it_works_alone_until_it_says_it_is_done(self) -> None:
        models = _Models(alone_turns=2)
        self.app.work.models = models
        project = self._project()
        started = self._start(project, "single")
        # Unlimited unless told otherwise.
        self.assertEqual(started["limits"], {"minutes": 0, "tokens_in": 0, "tokens_out": 0,
                                             "calls": 0})
        run = self._finished(project, "single")
        self.assertEqual(run["status"], "done", run["log"][-6:])
        # Its model calls, for the chart: every one the single model's.
        self.assertEqual({one["who"] for one in run["calls"]}, {"single"})
        self.assertEqual(len(run["calls"]), run["plan"]["total"]["calls"])
        folder = self.chosen / "try_1" / "A"
        self.assertEqual((folder / "alone.md").read_text(), "made alone")
        # No reviewer, no contract, no cards, no stages.
        self.assertEqual(models.reviewed_rounds, 0)
        self.assertFalse(any("You review a work agent" in r.system for r in models.asked))
        self.assertFalse(run["plan"].get("contract"))
        scope = f"work:{project['id']}:single"
        for table in ("experience_stages", "experience_cards"):
            self.assertEqual(self.app.db.query(
                f"SELECT COUNT(*) AS n FROM {table} WHERE scope = ?", (scope,))[0]["n"], 0)
        # The same tools as the work agent, but no cards or stages to open.
        tools = [s.name for s in models.asked[0].tools or []]
        for name in ("read_file", "write_file", "run_python", "web_search", "fetch_url"):
            self.assertIn(name, tools)
        self.assertNotIn("open_card", tools)
        self.assertNotIn("search_stages", tools)
        # What the user gave: the instruction and the description.
        first = models.asked[0].messages[0]["content"]
        self.assertIn("write the notes", first)
        self.assertIn("a short note, plainly", first)
        self.assertNotIn("Single model", first)
        # Its report is the run's final word; a version after each turn.
        self.assertEqual(run["final"]["answer"], "wrote alone.md (2)")
        self.assertEqual([one["progress"] for one in run["plan"]["rounds"]],
                         ["went on", "done"])
        self.assertGreaterEqual(run["versions"]["count"], 2)
        self.assertTrue(run["extendable"])
        # Continued with words: they join the task, as said.
        models.alone_answers = 5
        said = self._post("/api/debugger/experience/continue", {
            "project": project["id"], "variant": "single", "run": run["id"],
            "words": "add a title"})
        self.assertNotIn("error", said)
        run = self._finished(project, "single")
        self.assertEqual(run["status"], "done")
        self.assertIn("add a title", json.dumps(models.asked[-1].messages))


# (BuilderAndReviewerTests - ways B and C, a builder and a reviewer with and without the user's experience -
# went with the thorough way, 2026-12-16: "thorough 可以都删掉".)


class SideBySideTests(_DebuggerBase):

    def test_a_way_beside_the_users_own_and_their_rule_unchanged(self) -> None:
        # (Two ways at once went with ways B and C, 2026-12-16: "thorough 可以都删掉".)
        models = _Models(gate=True)
        self.app.work.models = models
        project = self._project()
        one = self._start(project, "single")
        self.assertTrue(_until(lambda: models.waiting >= 1, 30))
        self.assertTrue(self._run_row(project, "single")["alive"])
        # One run at a time of each way.
        from personalized_agent.api.errors import ApiError
        with self.assertRaises(ApiError):
            self._start(project, "single")
        # The user's own work starts beside them - and its one-at-a-time rule
        # holds among its own runs.
        experience = self.app.experience
        unit = experience.unit(experience.store.create_work_project("Mine")["unit_id"])
        mine = self.app.work.start(unit, "write mine")
        self.assertNotIn("error", mine, mine)
        other = experience.unit(experience.store.create_work_project("Also mine")["unit_id"])
        self.assertIn("already going", self.app.work.start(other, "write it")["error"])
        # Each way followed, stopped, by its run alone.
        live = self._get("/api/work/live", {"run": one["run"]})
        self.assertEqual(live["run"], one["run"])
        self.assertEqual(self._post("/api/work/pause", {"run": one["run"]}), {"paused": True})
        self.assertEqual(self._post("/api/work/resume", {"run": one["run"]}), {"paused": False})
        models.gate.set()
        self.assertEqual(self._finished(project, "single")["status"], "done")


class TheLogFolderTests(_DebuggerBase):

    def test_open_logs_opens_a_ways_own_folder_and_nothing_else(self) -> None:
        from personalized_agent.api.errors import ApiError
        opened = []
        self.app.work.open_folder = opened.append
        project = self._project()
        unit_id = f"{project['id']}:full"
        for run_id, folder, unit in (("run_dbg", self.chosen / "try_1" / "C", unit_id),
                                     ("run_out", self.chosen, unit_id),
                                     ("run_odd", self.chosen / "try_1" / "B", "task-x")):
            self.app.db.execute(
                "INSERT INTO work_runs (id, unit_id, unit_name, folder, status, "
                "started_at, updated_at) VALUES (?, ?, 'x', ?, 'done', '2026-10-01', "
                "'2026-10-01')", (run_id, unit, str(folder)))
        said = self._post("/api/work/open_logs", {"run": "run_dbg"})
        self.assertEqual(Path(said["opened"]), self.chosen / "try_1" / "C" / "run_logs")
        self.assertEqual(opened, [self.chosen / "try_1" / "C" / "run_logs"])
        for run_id in ("run_out", "run_odd"):
            with self.assertRaises(ApiError):
                self._post("/api/work/open_logs", {"run": run_id})


def _link(link: Path, target: Path) -> str:
    """A link to a folder, made as this machine can: a symbolic link, or on
    Windows without the right to make one a junction. "" when neither."""
    import os
    import subprocess
    import sys
    try:
        os.symlink(target, link, target_is_directory=True)
        return "symlink"
    except (OSError, NotImplementedError):
        pass
    if sys.platform.startswith("win"):
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                              capture_output=True, text=True)
        if made.returncode == 0 and link.exists():
            return "junction"
    return ""


class ClearingAWayTests(_DebuggerBase):
    """CLEAR, a way at a time: everything that way wrote - in its own folder
    and nowhere else - gone, and its runs forgotten; its folder stays, empty,
    and the other ways' folders a project made before has, and the project, are as they were."""

    def _clear(self, project, variant):
        return self._post("/api/debugger/experience/projects",
                          {"action": "clear", "id": project["id"], "variant": variant})

    def test_clearing_one_way_leaves_the_other_two_and_the_users_own(self) -> None:
        import os
        import stat
        self.app.work.models = _Models()
        project = self._project()
        self._start(project, "single")
        self.assertEqual(self._finished(project, "single")["status"], "done")
        single, noctx, full = self._old_ways()
        self.assertTrue((single / "alone.md").is_file())
        (noctx / "notes.md").write_text("way B's")
        (full / "c_made.txt").write_text("the full way's")
        # The user's own files, beside the three: their input.
        (self.chosen / "input.csv").write_text("the user's own")
        (self.chosen / "theirs").mkdir()
        (self.chosen / "theirs" / "notes.txt").write_text("also theirs")
        # Whatever else way A wrote: deep folders, versions, a read-only file.
        deep = single / "a" / "b" / "c"
        deep.mkdir(parents=True)
        (deep / "made.py").write_text("print(1)")
        (single / ".versions").mkdir(exist_ok=True)
        (single / ".versions" / "blob").write_bytes(b"\x00" * 10)
        locked = single / "read_only.txt"
        locked.write_text("cannot be written")
        os.chmod(locked, stat.S_IREAD)
        said = self._clear(project, "single")
        self.assertEqual(said["cleared"], f"{project['id']}:single")
        self.assertEqual(said["runs"], 1)
        self.assertGreaterEqual(said["files"], 4)
        self.assertGreaterEqual(said["folders"], 4)
        self.assertEqual(said["not_removed"], [])
        # A: there, and empty; its runs gone.
        self.assertTrue(single.is_dir())
        self.assertEqual(list(single.iterdir()), [])
        self.assertEqual(self._get("/api/debugger/experience/runs",
                                   {"project": project["id"], "variant": "single"})["runs"], [])
        # B and C as they were.
        self.assertEqual((noctx / "notes.md").read_text(), "way B's")
        self.assertEqual((full / "c_made.txt").read_text(), "the full way's")
        # The user's own files, and the project.
        self.assertEqual((self.chosen / "input.csv").read_text(), "the user's own")
        self.assertEqual((self.chosen / "theirs" / "notes.txt").read_text(), "also theirs")
        listed = self._get("/api/debugger/experience/projects")["projects"]
        self.assertEqual([one["id"] for one in listed], [project["id"]])
        # And A starts again, from nothing.
        self._start(project, "single")
        self.assertEqual(self._finished(project, "single")["status"], "done")

    def test_refused_while_that_way_goes_and_not_for_another(self) -> None:
        from personalized_agent.api.errors import ApiError
        models = _Models(gate=True)
        self.app.work.models = models
        project = self._project()
        self._old_ways()
        (self.chosen / "try_1" / "A" / "a_kept.txt").write_text("still here")
        (self.chosen / "try_1" / "B" / "b_made.txt").write_text("B's")
        self._start(project, "single")
        self.assertTrue(_until(lambda: models.waiting >= 1, 30))
        # A goes: A is refused...
        with self.assertRaises(ApiError) as caught:
            self._clear(project, "single")
        self.assertIn("going", str(caught.exception))
        self.assertTrue((self.chosen / "try_1" / "A" / "a_kept.txt").is_file())
        self.assertIsNotNone(self._run_row(project, "single"))
        # ...and B, of a project made before, beside it, is cleared.
        said = self._clear(project, "noctx")
        self.assertEqual(said["files"], 1)
        self.assertEqual(list((self.chosen / "try_1" / "B").iterdir()), [])
        self.assertTrue((self.chosen / "try_1" / "A" / "a_kept.txt").is_file())
        self.assertTrue(self._run_row(project, "single")["alive"])
        models.gate.set()
        self._finished(project, "single")
        for body in ({"action": "clear", "id": "dbg_none", "variant": "single"},
                     {"action": "clear", "id": project["id"], "variant": "fourth"},
                     {"action": "clear", "id": project["id"]}):
            with self.assertRaises(ApiError):
                self._post("/api/debugger/experience/projects", body)

    def test_clear_all_empties_the_three_and_keeps_the_project_and_the_users_own(self) -> None:
        self.app.work.models = _Models()
        project = self._project()
        self._start(project, "single")
        self.assertEqual(self._finished(project, "single")["status"], "done")
        self._old_ways()
        (self.chosen / "try_1" / "B" / "b_made.txt").write_text("B's")
        (self.chosen / "try_1" / "C" / "deep").mkdir()
        (self.chosen / "try_1" / "C" / "deep" / "c_made.txt").write_text("C's")
        (self.chosen / "input.csv").write_text("the user's own")
        said = self._post("/api/debugger/experience/projects",
                          {"action": "clear_all", "id": project["id"]})
        self.assertEqual(said["cleared_all"], project["id"])
        self.assertEqual(said["runs"], 1)
        self.assertGreaterEqual(said["files"], 3)
        self.assertEqual(set(said["ways"]), {"single", "noctx", "full"})
        for folder in ("A", "B", "C"):
            self.assertTrue((self.chosen / "try_1" / folder).is_dir())
            self.assertEqual(list((self.chosen / "try_1" / folder).iterdir()), [], folder)
        self.assertIsNone(self._run_row(project, "single"))
        self.assertEqual((self.chosen / "input.csv").read_text(), "the user's own")
        listed = self._get("/api/debugger/experience/projects")["projects"]
        self.assertEqual([one["id"] for one in listed], [project["id"]])

    def test_clear_all_is_refused_while_any_way_goes_and_clears_nothing(self) -> None:
        from personalized_agent.api.errors import ApiError
        models = _Models(gate=True)
        self.app.work.models = models
        project = self._project()
        self._old_ways()
        (self.chosen / "try_1" / "B" / "b_kept.txt").write_text("B's")
        self._start(project, "single")
        self.assertTrue(_until(lambda: models.waiting >= 1, 30))
        with self.assertRaises(ApiError) as caught:
            self._post("/api/debugger/experience/projects",
                       {"action": "clear_all", "id": project["id"]})
        self.assertIn("going", str(caught.exception))
        self.assertTrue((self.chosen / "try_1" / "B" / "b_kept.txt").is_file())
        self.assertIsNotNone(self._run_row(project, "single"))
        models.gate.set()
        self._finished(project, "single")

    def test_clear_returns_at_once_and_the_old_files_go_behind_it(self) -> None:
        """A way with its packages installed is tens of thousands of files,
        and deleting them took a clear half a minute: where the folder's
        seal goes with it, it is set aside and deleted in the background,
        a fresh one in its place - and its code can write there again."""
        from personalized_agent.agent.work import debug_projects as dp
        from personalized_agent.runtime import isolation
        project = self._project()
        way = self.chosen / "try_1" / "B"
        for n in range(300):
            folder = way / ".packages" / f"pkg{n // 30}"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"m{n}.py").write_text("x = 1")
        backend = isolation.isolation_status().get("backend")
        if backend == "appcontainer":
            # Its code has written there - the folder granted - before.
            done = isolation.run_isolated(
                [sys.executable, "-I", "-c", "open('before.txt', 'w').write('x')"],
                cwd=way, writable=[way], network="none", timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
        said = self._post("/api/debugger/experience/projects",
                          {"action": "clear", "id": project["id"], "variant": "noctx"})
        self.assertGreaterEqual(said["files"], 300)
        self.assertEqual(list(way.iterdir()), [])
        dp.wait_deleted(60)
        self.assertEqual([one.name for one in self.chosen.iterdir()
                          if dp.ASIDE_MARK in one.name], [], "the old folder deleted")
        if backend == "appcontainer":
            done = isolation.run_isolated(
                [sys.executable, "-I", "-c", "open('after.txt', 'w').write('y')"],
                cwd=way, writable=[way], network="none", timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual((way / "after.txt").read_text(), "y")

    def test_two_clears_at_once_are_one_after_the_other(self) -> None:
        """A second click, or Clear all over a Clear: two clears of one way
        at the same moment. They had raced for the folder - one put the old
        folder back over the other's fresh one - and two deleters went at
        the same old files, each saying the other's work could not be done.
        Now the second waits for the first, and nothing is said."""
        import threading
        from personalized_agent.agent.work import debug_projects as dp
        project = self._project()
        way = self.chosen / "try_1" / "C"
        for n in range(200):
            folder = way / "work" / f"part{n // 20}"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"f{n}.txt").write_text("x")
        said = []
        with self.assertNoLogs("personalized_agent.agent.work.debug_projects", "WARNING"):
            threads = [threading.Thread(target=lambda: said.append(self._post(
                "/api/debugger/experience/projects",
                {"action": "clear", "id": project["id"], "variant": "full"})))
                for _ in range(2)]
            threads.append(threading.Thread(target=lambda: said.append(self._post(
                "/api/debugger/experience/projects",
                {"action": "clear_all", "id": project["id"]}))))
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(120)
            dp.wait_deleted(60)
        self.assertEqual([one.get("error") for one in said], [None, None, None], said)
        self.assertEqual(sum(int(one.get("files") or 0) for one in said), 200)
        self.assertTrue(way.is_dir())
        self.assertEqual(list(way.iterdir()), [])
        self.assertEqual([one.name for one in self.chosen.iterdir()
                          if dp.ASIDE_MARK in one.name], [], "every old folder deleted")

    def test_a_link_inside_is_removed_and_what_it_leads_to_is_left(self) -> None:
        import os
        project = self._project()
        target = Path(self.agent.dir) / "elsewhere"
        target.mkdir()
        (target / "precious.txt").write_text("not the project's")
        link = self.chosen / "try_1" / "A" / "into_elsewhere"
        kind = _link(link, target)
        if not kind:
            self.skipTest("this machine can make neither a symbolic link nor a junction")
        self.assertTrue((link / "precious.txt").is_file())
        said = self._clear(project, "single")
        self.assertEqual(said["links"], 1, said)
        self.assertFalse(os.path.lexists(link), kind)
        self.assertEqual((target / "precious.txt").read_text(), "not the project's")
        self.assertEqual(list((self.chosen / "try_1" / "A").iterdir()), [])

    def test_a_ways_folder_that_is_a_link_is_left_alone(self) -> None:
        import os
        import shutil as _shutil
        project = self._project()
        target = Path(self.agent.dir) / "somewhere"
        target.mkdir()
        (target / "precious.txt").write_text("not the project's")
        way = self.chosen / "try_1" / "B"
        _shutil.rmtree(way, ignore_errors=True)            # a project made before has it
        if not _link(way, target):
            self.skipTest("this machine can make neither a symbolic link nor a junction")
        said = self._clear(project, "noctx")
        self.assertEqual([Path(one["path"]) for one in said["left_alone"]], [way])
        self.assertTrue((target / "precious.txt").is_file())
        self.assertTrue(os.path.lexists(way))


if __name__ == "__main__":
    unittest.main()


class StartingAWayTests(_DebuggerBase):
    """Packages install without asking unless "ask" is chosen; and Start
    answers at once - the run logs are sealed on the run's own thread, not
    on the request (a second way's Start waited behind the first's seal)."""

    def test_packages_are_auto_unless_asked(self) -> None:
        self.app.work.models = _Models()
        project = self._project()
        self._start(project, "single")
        self.assertEqual(self._finished(project, "single")["plan"]["packages"]["mode"], "auto")
        self._start(project, "single", packages="ask")
        self.assertEqual(self._run_row(project, "single")["plan"]["packages"]["mode"], "ask")

    def test_the_logs_are_sealed_on_the_runs_thread(self) -> None:
        import threading
        from unittest import mock
        threads = []
        # Made first: making a project seals its three folders, once, there.
        project = self._project()
        with mock.patch("personalized_agent.runtime.isolation.seal_from_containers",
                        side_effect=lambda paths: threads.append(
                            threading.current_thread().name)):
            self.app.work.models = _Models(gate=True)
            self.app.work.sandbox_enabled = True
            said = self._start(project, "single")
            _until(lambda: said["run"] in threads, 30)
        self.assertNotIn(threading.current_thread().name, threads)
        self.assertIn(said["run"], threads)


class TheReadoutListsWhatIsGoingTests(_DebuggerBase):
    """A run goes on with its panel closed - the debugger's too - and the
    agent's state lists every one going."""

    def test_a_going_way_is_in_the_agent_state(self) -> None:
        models = _Models(gate=True)
        self.app.work.models = models
        project = self._project()
        said = self._start(project, "single")
        self.assertTrue(_until(lambda: models.waiting >= 1, 30))
        going = self.app.agent_state()["work"]
        self.assertEqual([one["id"] for one in going], [said["run"]])
        self.assertEqual(going[0]["name"], "Notes")
        self.assertEqual(going[0]["way"], "Single model")
        self.assertTrue(going[0]["debugger"])

    def test_nothing_going_says_nothing(self) -> None:
        self.assertEqual(self.app.agent_state()["work"], [])


class NeutralFolderNamesTests(unittest.TestCase):
    """The ways' folders are named for nothing - A, B, C - since every call
    tells a way where it writes; a project made under the old names keeps
    them."""

    def test_letters_and_the_old_names_kept(self) -> None:
        from personalized_agent.agent.work.debug_projects import (
            VARIANT_FOLDERS, variant_folder)
        self.assertEqual(sorted(VARIANT_FOLDERS.values()), ["A", "B", "C"])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertEqual(variant_folder(root, "full"), root / "C")
            (root / "3_full").mkdir()
            self.assertEqual(variant_folder(root, "full"), root / "3_full")
            (root / "C").mkdir()
            self.assertEqual(variant_folder(root, "full"), root / "C")
