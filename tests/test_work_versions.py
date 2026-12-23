"""Versions of a work run: saved at each key point - the files and where the
run stood - kept once per content, and continued from any of them: an older
one rolls the files and the state back and starts a branch, the later line
kept. A file the user changed in a granted folder is theirs, and left. (The
thorough way's versions - the contract approved, each full review - its
deck and its slides went with it, 2026-12-16: "thorough 可以都删掉"; the
quick way keeps one a turn, and how it ended.)"""

from __future__ import annotations

import json
import shutil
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
        return self.body[key]

    def int_param(self, key, default):
        return int(self.body.get(key, default))


class _Fails:
    """A model that is never reached: a continued run fails at once, leaving
    the folder and the state as the rollback made them."""

    def __init__(self, gate=None):
        self.gate = gate

    def invoke(self, request, role=""):
        if self.gate is not None:
            self.gate.wait(30)
        raise RuntimeError("no model in this test")


def _new_turn(request):
    """The first call of one of the quick agent's turns - not a tool's answer, its questions or its README."""
    last = request.messages[-1]["content"]
    return ("on your own" in (request.system or "") and isinstance(last, str)
            and "WRITE THE README" not in last and "BEFORE YOU START THIS WORK" not in last)


class _WritesGranted(_TwoAgents):
    """Each turn from `from_turn` on also writes two files in a granted
    folder: out.txt and b.txt, saying which turn wrote them."""

    def __init__(self, granted, from_turn=1, **kwargs):
        super().__init__(**kwargs)
        self.granted = Path(granted)
        self.from_turn = from_turn

    def invoke(self, request, role=""):
        from personalized_agent.models.base import ToolCall
        if not _new_turn(request):
            return super().invoke(request, role)
        self.asked.append(request)
        self.turns += 1
        said = f"turn {self.turns}"
        calls = [ToolCall(id="c1", name="write_file", arguments={"path": "notes.md",
                                                                 "content": "hello"})]
        if self.turns >= self.from_turn:
            calls += [ToolCall(id="c2", name="write_file", arguments={
                          "path": str(self.granted / "out.txt"), "content": said}),
                      ToolCall(id="c3", name="write_file", arguments={
                          "path": str(self.granted / "b.txt"), "content": said})]
        return self._reply("", calls)


class _RunsBase(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        # A project of the agents', so the routes find it as well.
        experience = self.app.experience
        made = experience.store.create_work_project("Write notes")
        self.unit = experience.unit(made["unit_id"])
        from personalized_agent.api.routes import build_routes
        self.routes = build_routes(self.app)

    def tearDown(self) -> None:
        self.agent.cleanup()

    def _wait(self, run_id=None):
        for _ in range(600):
            runs = self.app.work.runs(self.unit["id"])
            if runs and not any(one["alive"] for one in runs) \
                    and runs[0]["status"] not in ("running", "waiting for you"):
                break
            time.sleep(0.1)
        return self.app.work.run(run_id) if run_id else \
            self.app.work.runs(self.unit["id"])[0]

    def _run(self, models, limits=None):
        self.app.work.models = models
        started = self.app.work.start(self.unit, "write the notes", limits=limits)
        self.assertNotIn("error", started, started)
        return self._wait(started["run"]), Path(started["folder"])

    def _continue(self, run_id, models, from_version="", limits=None):
        self.app.work.models = models
        said = self.app.work.continue_run(run_id, self.unit,
                                          limits or {"calls": 0, "minutes": 0, "tokens": 0},
                                          from_version=from_version)
        self.assertNotIn("error", said, said)
        return said, self._wait(run_id)

    def _versions(self, run_id):
        return self.app.work.versions(run_id)

    def _manifest(self, folder, run_id, version_id):
        from personalized_agent.agent.work.versions import VersionStore
        return VersionStore(folder / "runs" / run_id).manifest(version_id)


class VersionsAreSavedAtEachKeyPointTests(_RunsBase):

    def test_a_finished_run_has_one_at_each_key_point(self) -> None:
        run, folder = self._run(_TwoAgents(rounds_to_complete=2))
        self.assertEqual(run["status"], "done", run["log"][-6:])
        tree = self._versions(run["id"])
        kinds = [one["kind"] for one in tree["versions"]]
        # A turn that went on, and the run done.
        self.assertEqual(kinds, ["turn", "finished"])
        # One line, each after the one before it; the last is the head.
        self.assertEqual([one["parent"] for one in tree["versions"]], ["", "v1"])
        self.assertEqual({one["branch"] for one in tree["versions"]}, {"main"})
        self.assertEqual(tree["head"], "v2")
        self.assertEqual(tree["versions"][-1]["summary"]["rounds"], 2)
        # In the store inside the run's own folder, and nowhere else.
        store = folder / "runs" / run["id"] / ".versions"
        self.assertTrue((store / "index.json").is_file())
        self.assertTrue((store / "versions" / "v2.json").is_file())
        # What each holds: the finished one has everything.
        whole = self._manifest(folder, run["id"], "v2")["files"]
        for name in ("notes.md", f"runs/{run['id']}/report.md"):
            self.assertIn(name, whole)
        self.assertFalse(any("/.versions/" in path for path in whole))
        # The runs list carries them in brief.
        self.assertEqual(self.app.work.runs(self.unit["id"])[0]["versions"],
                         {"count": 2, "head": "v2", "branch": "main"})

    def test_how_a_session_ended_names_its_version(self) -> None:
        from personalized_agent.agent.work.runner import (BLOCKED, DONE, NOT_FINISHED,
                                                          SINGLE, Run)
        run = Run.__new__(Run)
        saved = []
        run._version = lambda kind, label, message=None: saved.append(
            (kind, label, message["title"]))
        # One model keeps each end: it has no review, no checkpoint. (A builder and a reviewer keeping only the end
        # that is a checkpoint went with the thorough way, 2026-12-16: "thorough 可以都删掉".)
        run.variant, run.alone = SINGLE, True
        for status, reason in ((DONE, ""), (NOT_FINISHED, "stopped"),
                               (NOT_FINISHED, "the call limit"),
                               (NOT_FINISHED, "the time limit"), (NOT_FINISHED, ""),
                               (BLOCKED, "")):
            run.status, run.stop_reason = status, reason
            run._end_version()
        self.assertEqual([kind for kind, _label, _title in saved],
                         ["finished", "stopped", "limit reached", "limit reached",
                          "paused", "ended"])
        # Named for how it ended, as a commit's title.
        self.assertEqual([title for _kind, _label, title in saved][:3],
                         ["Finish: done", "Stop: stopped", "Pause: the call limit"])


class AFileIsKeptOnceTests(unittest.TestCase):

    def test_the_same_content_is_one_object(self) -> None:
        from personalized_agent.agent.work.versions import VersionStore
        with tempfile.TemporaryDirectory() as work:
            store = VersionStore(Path(work) / "run")
            one = store.put(b"hello")
            self.assertEqual(store.put(b"hello"), one)
            objects = [p for p in (store.root / "objects").rglob("*") if p.is_file()]
            self.assertEqual(len(objects), 1)
            self.assertEqual(store.get(one), b"hello")
            # A damaged object is never handed back.
            objects[0].write_bytes(b"jello")
            from personalized_agent.agent.work.versions import VersionError
            with self.assertRaises(VersionError):
                store.get(one)

    def test_a_run_keeps_an_unchanged_file_once(self) -> None:
        agent = TemporaryAgent()
        try:
            app = agent.app
            app.work.models = _TwoAgents(rounds_to_complete=2)
            unit = {"id": "task-ver002", "name": "Dedupe", "kind": "task", "why": ""}
            started = app.work.start(unit, "write the notes")
            for _ in range(600):
                runs = app.work.runs(unit["id"])
                if runs and not runs[0]["alive"] and runs[0]["status"] != "running":
                    break
                time.sleep(0.1)
            from personalized_agent.agent.work.versions import VersionStore, sha_of_bytes
            store = VersionStore(Path(started["folder"]) / "runs" / started["run"])
            held = [store.manifest(f"v{n}")["files"].get("notes.md") for n in range(1, 3)]
            self.assertTrue(all(held))
            self.assertEqual({one["sha"] for one in held}, {sha_of_bytes(b"hello")})
            copies = [p for p in (store.root / "objects").rglob("*")
                      if p.is_file() and p.read_bytes() == b"hello"]
            self.assertEqual(len(copies), 1, "notes.md is kept once, in two versions")
        finally:
            agent.cleanup()


class ContinuingFromAnOlderVersionTests(_RunsBase):

    def test_rollback_restores_files_exactly_and_the_state(self) -> None:
        run, folder = self._run(_TwoAgents(rounds_to_complete=2))
        run_dir = folder / "runs" / run["id"]
        # After the run: a file added to the work's folder, the notes
        # changed - and what a version never touches: another run's records
        # and this run's packages.
        (folder / "later.txt").write_text("added after")
        (folder / "notes.md").write_text("changed")
        other = folder / "runs" / "run_other" / "x.txt"
        other.parent.mkdir(parents=True)
        other.write_text("another run's")
        package = run_dir / ".packages" / "pkg.py"
        package.parent.mkdir(parents=True)
        package.write_text("x = 1")
        said, after = self._continue(run["id"], _Fails(), from_version="v1")
        back = said["rolled_back"]
        self.assertEqual((back["version"], back["branch"]), ("v1", "branch 2"))
        # The files are the first turn's, exactly.
        self.assertEqual((folder / "notes.md").read_text(), "hello")
        self.assertFalse((folder / "later.txt").exists())
        self.assertFalse((run_dir / "report.md").exists())
        self.assertEqual(other.read_text(), "another run's")
        self.assertEqual(package.read_text(), "x = 1")
        # And the state: its first turn alone.
        self.assertEqual(len(after["plan"]["rounds"]), 1)
        # What it spent is not undone: both sessions are counted.
        self.assertEqual(len(after["plan"]["sessions"]), 2)
        self.assertTrue(any(one["what"] == "rolled back" for one in after["log"]))

    def test_a_limit_goes_on_from_where_it_stopped(self) -> None:
        # Continued from where it stopped, the run goes on from there, its files as they are.
        run, folder = self._run(_TwoAgents(rounds_to_complete=50),
                                limits={"calls": 6, "minutes": 0, "tokens": 0})
        self.assertNotEqual(run["status"], "done", run["log"][-6:])
        (folder / "kept.md").write_text("after it stopped")
        said, done = self._continue(run["id"], _TwoAgents())
        self.assertNotIn("rolled_back", said)
        self.assertEqual(done["status"], "done", done["log"][-6:])
        self.assertTrue((folder / "kept.md").exists(), "nothing given up")
        self.assertEqual(len(done["plan"]["sessions"]), 2)

    def test_a_branch_keeps_the_other_line(self) -> None:
        run, folder = self._run(_TwoAgents(rounds_to_complete=2))
        before = self._versions(run["id"])["versions"]
        # Continued from its first turn - a finished run too - it is worked
        # again, on a branch of its own.
        _said, again = self._continue(run["id"], _TwoAgents(), from_version="v1")
        self.assertEqual(again["status"], "done", again["log"][-6:])
        tree = self._versions(run["id"])
        self.assertEqual(tree["versions"][:2], before, "the first line is kept as it was")
        new = tree["versions"][2:]
        self.assertTrue(new)
        self.assertEqual(new[0]["parent"], "v1")
        self.assertEqual({one["branch"] for one in new}, {"branch 2"})
        self.assertEqual(tree["head"], new[-1]["id"])
        self.assertEqual(tree["branches"], ["main", "branch 2"])
        # And the old line can be gone back to: its tip carries it on.
        _said, back = self._continue(run["id"], _Fails(), from_version="v2")
        self.assertEqual(back["plan"]["rolled_back"]["branch"], "main")
        self.assertTrue((folder / "notes.md").exists())

    def test_a_finished_run_from_its_latest_is_not_continued(self) -> None:
        from personalized_agent.api.errors import ApiError
        run, _folder = self._run(_TwoAgents(rounds_to_complete=2))
        with self.assertRaises(ApiError):
            self.routes[("POST", "/api/work/continue")](_Request({"run": run["id"]}))
        with self.assertRaises(ApiError):
            self.routes[("POST", "/api/work/continue")](
                _Request({"run": run["id"], "from_version": "v2"}))
        with self.assertRaises(ApiError):
            self.routes[("POST", "/api/work/continue")](
                _Request({"run": run["id"], "from_version": "v99"}))

    def test_a_run_that_is_going_is_not_rolled_back(self) -> None:
        from personalized_agent.api.errors import ApiError
        run, folder = self._run(_TwoAgents(rounds_to_complete=2))
        gate = threading.Event()
        try:
            self.app.work.models = _Fails(gate)
            said = self.app.work.continue_run(run["id"], self.unit, {},
                                              from_version="v1")
            self.assertNotIn("error", said, said)
            with self.assertRaises(ApiError) as caught:
                self.routes[("POST", "/api/work/continue")](
                    _Request({"run": run["id"], "from_version": "v2"}))
            self.assertEqual(caught.exception.status, 409)
            # Nothing more was rolled back: the notes are still there.
            self.assertTrue((folder / "notes.md").exists())
        finally:
            gate.set()
            self._wait(run["id"])


class GrantedFoldersOnRollbackTests(_RunsBase):

    def setUp(self) -> None:
        super().setUp()
        self.granted = Path(tempfile.mkdtemp(prefix="pa-granted-ver-"))
        (self.granted / "mine.txt").write_text("the user's own")
        said = self.app.work.grant(self.unit["id"], str(self.granted))
        self.assertNotIn("error", said, said)

    def tearDown(self) -> None:
        shutil.rmtree(self.granted, ignore_errors=True)
        super().tearDown()

    def test_only_what_is_still_as_the_agent_left_it_is_put_back(self) -> None:
        run, _folder = self._run(_WritesGranted(self.granted, rounds_to_complete=2))
        self.assertEqual(run["status"], "done", run["log"][-6:])
        self.assertEqual((self.granted / "out.txt").read_text(), "turn 2")
        versions = self._versions(run["id"])["versions"]
        first_turn = versions[0]["id"]
        detail = self.app.work.version(run["id"], first_turn)
        self.assertEqual(sorted(Path(one["path"]).name for one in detail["granted"]),
                         ["b.txt", "out.txt"])
        # The user's own file is never in a version.
        self.assertFalse(any(Path(one["path"]).name == "mine.txt"
                             for one in detail["granted"]))
        # The user changes b.txt; then the run is rolled back to turn 1.
        (self.granted / "b.txt").write_text("the user's edit")
        said, _after = self._continue(run["id"], _Fails(), from_version=first_turn)
        self.assertEqual((self.granted / "out.txt").read_text(), "turn 1")
        self.assertEqual((self.granted / "b.txt").read_text(), "the user's edit")
        self.assertEqual(said["rolled_back"]["kept"],
                         [f"kept your version of {(self.granted / 'b.txt').resolve()}"])
        self.assertEqual((self.granted / "mine.txt").read_text(), "the user's own")

    def test_a_file_the_agent_wrote_after_the_version_is_not_deleted(self) -> None:
        run, _folder = self._run(_WritesGranted(self.granted, from_turn=2, rounds_to_complete=2))
        # The first turn's version holds no file of the granted folder: rolled
        # back to it, the agent's later files there stay - nothing in a
        # granted folder is deleted.
        said, _after = self._continue(run["id"], _Fails(), from_version="v1")
        self.assertTrue((self.granted / "out.txt").exists())
        self.assertEqual(sorted(Path(one).name for one in said["rolled_back"]["left"]),
                         ["b.txt", "out.txt"])


class TheVersionsApiTests(_RunsBase):

    def test_the_tree_one_version_and_its_files(self) -> None:
        from personalized_agent.api.errors import ApiError
        run, folder = self._run(_TwoAgents(rounds_to_complete=2))
        tree = self.routes[("GET", "/api/work/versions")](_Request({"run": run["id"]}))
        self.assertEqual(set(tree), {"run", "head", "branch", "branches", "versions",
                                     "progress", "alive", "status"})
        one = tree["versions"][0]
        # And what it did, as a commit says it; a turn's number and how it went, apart.
        self.assertEqual(set(one), {"id", "n", "parent", "branch", "label", "kind", "at",
                                    "files", "granted", "summary", "message", "round",
                                    "progress"})
        self.assertEqual(set(one["message"]), {"title", "body", "files"})
        # The run's tokens so far, in and out.
        self.assertEqual(set(one["summary"]), {"rounds", "todo", "phase", "status",
                                               "tokens_in", "tokens_out"})
        detail = self.routes[("GET", "/api/work/version")](
            _Request({"run": run["id"], "id": "v2"}))
        self.assertTrue(detail["head"])
        self.assertIn("notes.md", [f["path"] for f in detail["files"]])
        self.assertIn("todo", detail)
        with self.assertRaises(ApiError):
            self.routes[("GET", "/api/work/version")](_Request({"run": run["id"],
                                                                "id": "../index"}))
        from personalized_agent.agent.work.versions import VersionStore
        self.assertTrue(VersionStore(folder / "runs" / run["id"]).index()["versions"])

    def test_the_agent_cannot_write_or_delete_the_versions(self) -> None:
        from personalized_agent.agent.work.tools import WorkTools
        from personalized_agent.runtime.sandbox import SandboxRuntime
        folder = self.app.work.folder_for("Locked", "task-lock02")
        runtime = SandboxRuntime(self.app.work.policy_for(folder), platform=self.app.platform)
        tools = WorkTools(runtime)
        store = folder / "runs" / "run_1" / ".versions"
        (store / "versions").mkdir(parents=True)
        (store / "index.json").write_text("{}")
        tools.locked = [store]
        for path in ("runs/run_1/.versions/index.json",
                     "runs/run_1/.versions/versions/v1.json"):
            self.assertIn("locked", tools.call("write_file", {"path": path,
                                                              "content": "x"})["error"])
        self.assertIn("locked", tools.call("delete_file",
                                           {"path": "runs/run_1/.versions"})["error"])
        self.assertEqual((store / "index.json").read_text(), "{}")


class _Commits(_TwoAgents):
    """Three turns: the first writes notes.md and scratch.md, the second
    changes notes.md, deletes scratch.md and adds extra.md, the third says it
    is done - each turn's answer with a commit saying what it changed (unless
    `commit` is off)."""

    def __init__(self, commit=True, **kwargs):
        super().__init__(rounds_to_complete=3, **kwargs)
        self.commit = commit

    def invoke(self, request, role=""):
        from personalized_agent.models.base import ToolCall
        last = request.messages[-1]["content"]
        if "on your own" not in (request.system or "") or (
                isinstance(last, str) and ("WRITE THE README" in last or "BEFORE YOU START THIS WORK" in last)):
            return super().invoke(request, role)
        self.asked.append(request)
        if isinstance(last, str):
            self.turns += 1
            if self.turns == 1:
                return self._reply("", [
                    ToolCall(id="w1", name="write_file", arguments={"path": "notes.md", "content": "hello"}),
                    ToolCall(id="w2", name="write_file", arguments={"path": "scratch.md", "content": "scratch"})])
            if self.turns == 2:
                return self._reply("", [
                    ToolCall(id="w3", name="write_file", arguments={"path": "notes.md", "content": "hello again"}),
                    ToolCall(id="w4", name="delete_file", arguments={"path": "scratch.md"}),
                    ToolCall(id="w5", name="write_file", arguments={"path": "extra.md", "content": "more"})])
        done = self.turns >= self.rounds_to_complete
        said = {"done": done, "report": "Wrote notes.md", "next": "" if done else "look again"}
        if self.commit:
            said["commit"] = {"title": f"write the greeting, take {self.turns}.",
                              "body": [f"notes.md: hello {self.turns}", "  ", 7]}
        return self._reply(json.dumps(said))


class EachVersionSaysWhatItDidTests(_RunsBase):
    """A version is named as a commit is: a title saying what it changed - a
    turn's from the commit the agent wrote with it, or from the turn's own
    words - a few lines of the changes, and the files added, modified and
    deleted since its parent; the turn and how it went apart."""

    def test_turns_named_by_their_commits_with_the_files_they_changed(self) -> None:
        run, _folder = self._run(_Commits())
        self.assertEqual(run["status"], "done", run["log"][-6:])
        versions = self._versions(run["id"])["versions"]
        kinds = [one["kind"] for one in versions]
        self.assertEqual(kinds[:2], ["turn", "turn"])
        first, second = versions[:2]
        # The agent's commit, made a title: one line, upper case first, no
        # full stop; the label is the title.
        self.assertEqual(first["message"]["title"], "Write the greeting, take 1")
        self.assertEqual(first["label"], first["message"]["title"])
        self.assertEqual(first["message"]["body"], ["notes.md: hello 1", "7"])
        self.assertEqual(first["round"], 1)
        self.assertEqual(second["round"], 2)
        # The files, against the version before.
        self.assertIn("notes.md", first["message"]["files"]["added"])
        self.assertIn("scratch.md", first["message"]["files"]["added"])
        changed = second["message"]["files"]
        self.assertEqual(changed["deleted"], ["scratch.md"])
        self.assertIn("notes.md", changed["modified"])
        self.assertIn("extra.md", changed["added"])
        self.assertEqual(changed["counts"]["deleted"], 1)
        self.assertEqual(changed["counts"]["added"], len(changed["added"]))
        # And from the API, the list and one version.
        listed = self.routes[("GET", "/api/work/versions")](_Request({"run": run["id"]}))
        self.assertEqual(listed["versions"][0]["message"]["title"], "Write the greeting, take 1")
        one = self.routes[("GET", "/api/work/version")](
            _Request({"run": run["id"], "id": second["id"]}))
        self.assertEqual(one["message"]["files"]["deleted"], ["scratch.md"])
        self.assertEqual(one["round"], 2)

    def test_without_a_commit_the_turns_own_words(self) -> None:
        run, _folder = self._run(_Commits(commit=False))
        self.assertEqual(run["status"], "done", run["log"][-6:])
        first = self._versions(run["id"])["versions"][0]
        self.assertEqual(first["kind"], "turn")
        self.assertEqual(first["message"]["title"], "Wrote notes.md")

    def test_a_version_saved_before_messages_still_lists(self) -> None:
        run, folder = self._run(_TwoAgents(rounds_to_complete=2))
        from personalized_agent.agent.work.versions import VersionStore
        store = VersionStore(folder / "runs" / run["id"])
        index = store.index()
        for one in index["versions"]:
            one.pop("message", None)
        (store.root / "index.json").write_text(json.dumps(index), encoding="utf-8")
        manifest = store.manifest("v1")
        manifest.pop("message")
        manifest["label"] = "The contract approved"
        (store.root / "versions" / "v1.json").write_text(json.dumps(manifest), encoding="utf-8")
        listed = self._versions(run["id"])["versions"]
        self.assertTrue(all(one["message"]["title"] == one["label"] for one in listed))
        self.assertEqual(self.app.work.version(run["id"], "v1")["message"],
                         {"title": "The contract approved", "body": [], "files": None})


class ALooseFileInRunsTests(unittest.TestCase):
    """The work left a file loose in runs/ - a server's log, which a builder
    wrote there - and a rollback to a version holding it was refused whole:
    "another run's records are not restored". Another run's records are its
    folder under runs/; a loose file is the work's, and comes back with it."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        experience = self.app.experience
        made = experience.store.create_work_project("Loose")
        self.unit = experience.unit(made["unit_id"])
        self.folder = self.app.work.folder_of(self.unit)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.policy = self.app.work._runtime(self.unit, self.folder).policy

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_kept_and_given_back_and_another_runs_left_alone(self) -> None:
        from personalized_agent.agent.work.versions import (VersionStore, keep_files,
                                                            restore_files)
        run_dir = self.folder / "runs" / "run_mine"
        run_dir.mkdir(parents=True)
        store = VersionStore(run_dir, self.policy)
        (self.folder / "notes.md").write_text("v1")
        (self.folder / "runs" / "round7_server.log").write_text("served")
        other = self.folder / "runs" / "run_other"
        other.mkdir()
        (other / "record.json").write_text("theirs")
        files, _skipped = keep_files(store, self.folder, "run_mine")
        self.assertIn("runs/round7_server.log", files)
        self.assertNotIn("runs/run_other/record.json", files)
        manifest = {"files": files, "skipped": []}
        (self.folder / "notes.md").write_text("v2")
        (self.folder / "runs" / "round7_server.log").unlink()
        said = restore_files(store, manifest, self.folder, "run_mine", self.policy)
        self.assertEqual(said["refused"], [])
        self.assertEqual((self.folder / "notes.md").read_text(), "v1")
        self.assertEqual((self.folder / "runs" / "round7_server.log").read_text(), "served")
        self.assertEqual((other / "record.json").read_text(), "theirs")
        # A path no version may write - another run's - is left and said,
        # and the rest is still given back.
        manifest["files"] = dict(files, **{"runs/run_other/record.json": files["notes.md"]})
        (self.folder / "notes.md").write_text("v3")
        said = restore_files(store, manifest, self.folder, "run_mine", self.policy)
        self.assertEqual(len(said["refused"]), 1)
        self.assertIn("another run's records", said["refused"][0])
        self.assertEqual((self.folder / "notes.md").read_text(), "v1")
        self.assertEqual((other / "record.json").read_text(), "theirs")

if __name__ == "__main__":
    unittest.main()
