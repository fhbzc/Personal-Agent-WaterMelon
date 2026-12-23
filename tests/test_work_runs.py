"""The agent working on the user's work: it reads widely and writes in one
place - the work's own folder - and that is enforced, not asked."""

from __future__ import annotations

import unittest
from pathlib import Path

from support import TemporaryAgent


class AWorkRunWritesOnlyInItsFolderTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        from personalized_agent.agent.work.runner import WorkRuns
        from personalized_agent.agent.work.tools import WorkTools
        from personalized_agent.runtime.sandbox import SandboxRuntime

        self.folder = self.app.work.folder_for("The agent release", "project-abc123")
        runtime = SandboxRuntime(self.app.work.policy_for(self.folder),
                                 platform=self.app.platform)
        self.tools = WorkTools(runtime)
        self.workspace = Path(self.app.policy.workspace_root)

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_its_folder_is_under_agent_work_in_the_workspace(self) -> None:
        self.assertEqual(self.folder.parent, self.workspace / "agent_work")
        self.assertTrue(self.folder.name.startswith("the_agent_release-"))

    def test_a_file_inside_is_written(self) -> None:
        said = self.tools.call("write_file", {"path": "notes/plan.md",
                                              "content": "hello"})
        self.assertNotIn("error", said, said)
        self.assertEqual((self.folder / "notes" / "plan.md").read_text(), "hello")

    def test_a_file_anywhere_else_is_refused(self) -> None:
        other = self.app.work.folder_for("Other work", "project-zzz999")
        other.mkdir(parents=True, exist_ok=True)
        for path in ("../escaped.md",
                     str(self.workspace / "documents" / "x.md"),
                     str(self.workspace / "agent" / "x.md"),
                     str(other / "x.md"),
                     str(Path.home() / "pa-test-escape.md")):
            said = self.tools.call("write_file", {"path": path, "content": "no"})
            self.assertEqual(said.get("error"), "security_violation", (path, said))
        self.assertFalse((self.folder.parent / "escaped.md").exists())
        self.assertFalse((other / "x.md").exists())
        self.assertFalse((Path.home() / "pa-test-escape.md").exists())

    def test_code_it_runs_can_write_inside_and_nowhere_else(self) -> None:
        target = self.workspace / "documents" / "from-code.md"
        said = self.tools.call("run_python", {"code": (
            "open('inside.txt', 'w').write('ok')\n"
            "try:\n"
            f"    open(r'{target}', 'w').write('no')\n"
            "    print('WROTE OUTSIDE')\n"
            "except Exception as exc:\n"
            "    print('refused:', type(exc).__name__)\n")})
        self.assertTrue((self.folder / "inside.txt").exists(), said)
        self.assertFalse(target.exists())
        self.assertNotIn("WROTE OUTSIDE", str(said.get("stdout")))

    def test_it_can_read_but_not_the_applications_own_state(self) -> None:
        readme = self.workspace / "documents" / "readme.md"
        readme.parent.mkdir(parents=True, exist_ok=True)
        readme.write_text("the user's file")
        self.assertEqual(self.tools.call("read_file", {"path": str(readme)})["text"],
                         "the user's file")
        internal = Path(self.app.paths.data_dir) / "settings.json"
        said = self.tools.call("read_file", {"path": str(internal)})
        self.assertEqual(said.get("error"), "security_violation", said)


class GrantedFoldersTests(unittest.TestCase):
    """A folder the user granted is written as freely as the work's own -
    changed and deleted - and nothing else is; code it runs opens no
    connection."""

    def setUp(self) -> None:
        import tempfile
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        from personalized_agent.agent.work.tools import WorkTools
        from personalized_agent.runtime.sandbox import SandboxRuntime
        # Resolved: an 8.3 short name (C:\Users\ABCDEF~1) cannot be opened
        # from inside an AppContainer - expanding it means listing C:\Users.
        self.granted = Path(tempfile.mkdtemp(prefix="pa-granted-")).resolve()
        (self.granted / "mine.txt").write_text("the user's own")
        said = self.app.work.grant("project-abc123", str(self.granted))
        self.assertIn("delete", said["warning"])
        self.folder = self.app.work.folder_for("The agent release", "project-abc123")
        self.changes = []
        runtime = SandboxRuntime(
            self.app.work.policy_for(self.folder, self.app.work.folders("project-abc123")),
            platform=self.app.platform)
        self.tools = WorkTools(runtime, changed=lambda action, paths, said:
                               self.changes.append((action, paths)))

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self.granted, ignore_errors=True)
        self.agent.cleanup()

    def test_a_granted_folder_can_be_changed_and_emptied(self) -> None:
        said = self.tools.call("write_file", {"path": str(self.granted / "mine.txt"),
                                              "content": "changed"})
        self.assertNotIn("error", said, said)
        self.assertEqual((self.granted / "mine.txt").read_text(), "changed")
        said = self.tools.call("delete_file", {"path": str(self.granted / "mine.txt")})
        self.assertNotIn("error", said, said)
        self.assertFalse((self.granted / "mine.txt").exists())
        # The folder itself stays.
        said = self.tools.call("delete_file", {"path": str(self.granted)})
        self.assertIn("error", said)
        self.assertTrue(self.granted.exists())
        # Each change reported - to be recorded as the agent's.
        self.assertEqual([action for action, _paths in self.changes], ["wrote", "deleted"])

    def test_code_writes_in_a_granted_folder_and_reaches_no_network(self) -> None:
        said = self.tools.call("run_python", {"code": (
            f"open(r'{self.granted / 'made.txt'}', 'w').write('ok')\n"
            "import socket\n"
            "for host in ('127.0.0.1', '93.184.215.14'):\n"
            "    try:\n"
            "        socket.create_connection((host, 9), timeout=1)\n"
            "        print('CONNECTED')\n"
            "    except Exception as exc:\n"
            "        print('refused:', host, type(exc).__name__)\n")})
        self.assertTrue((self.granted / "made.txt").exists(), said)
        self.assertNotIn("CONNECTED", str(said.get("stdout")))
        # Out of this computer the guard refuses it; on loopback too, unless
        # the system gives the run one of its own - which no server of
        # anyone else's is on (tests/test_own_loopback.py).
        self.assertIn("93.184.215.14 SandboxViolation", str(said.get("stdout")))
        from personalized_agent.runtime.isolation import own_loopback
        if not own_loopback():
            self.assertIn("127.0.0.1 SandboxViolation", str(said.get("stdout")))
        made = (self.granted / "made.txt").resolve()
        self.assertTrue(any(Path(one).resolve() == made for one in said["files_changed"]))

    def test_some_folders_cannot_be_granted(self) -> None:
        home = Path.home()
        self.assertIn("error", self.app.work.grant("p", str(home)))
        self.assertIn("error", self.app.work.grant("p", home.anchor))
        internal = Path(self.app.policy.protected_paths[0])
        self.assertIn("error", self.app.work.grant("p", str(internal)))
        self.assertIn("error", self.app.work.grant("p", str(home / "no-such-folder-x")))


class _TwoAgents:
    """The work agent of a run of the user's work, done the quick way: no questions before it starts, a turn that
    writes notes.md ("hello"), and done after `rounds_to_complete` turns. Anything else is answered "{}". (The name is
    kept for the many tests that use it: the reviewer it answered for - a contract, rounds reviewed, a full and a final
    review and the deck - went with the thorough way, 2026-12-16: "thorough 可以都删掉".)"""

    def __init__(self, rounds_to_complete=1, report="wrote notes.md"):
        self.asked = []
        self.rounds_to_complete = rounds_to_complete
        self.report = report
        #: The quick agent's turns so far, and the reviewer's rounds - none: there is no reviewer.
        self.turns = 0
        self.reviewed_rounds = 0

    @staticmethod
    def _reply(text="", calls=None):
        reply = type("R", (), {})()
        reply.text, reply.tool_calls = text, calls or []
        reply.raw_content, reply.model, reply.provider = text, "test-model", "t"
        reply.usage = None
        return reply

    def invoke(self, request, role=""):
        import json as _json
        from personalized_agent.models.base import ToolCall
        last = request.messages[-1]["content"]
        said = last if isinstance(last, str) else _json.dumps(last)
        if "BEFORE YOU START THIS WORK" in said:
            self.asked.append(request)
            return self._reply(_json.dumps({"terms": {}, "questions": []}))
        if "on your own" not in (request.system or ""):
            self.asked.append(request)
            return self._reply("{}")
        if "WRITE THE README" in said:
            return self._reply(_json.dumps({"readme": "# notes.md\nOpen it."}))
        self.asked.append(request)
        # A turn begins with words; it ends, once its tool has answered, with what it did.
        if isinstance(last, str) and request.messages[-1].get("role") != "tool":
            self.turns += 1
            return self._reply("", [ToolCall(id=f"c{self.turns}", name="write_file",
                                             arguments={"path": "notes.md", "content": "hello"})])
        done = self.turns >= self.rounds_to_complete
        return self._reply(_json.dumps({"done": done, "report": f"{self.report} ({self.turns})"
                                        if not done else self.report,
                                        "next": "" if done else "look again"}))


# (_Promised, _OnlyTheUser, _NeverHolds and _NeverTried - a contract with core promises and its tester - went with
# the thorough way, 2026-12-16: "thorough 可以都删掉".)


class ARunIsTwoAgentsTests(unittest.TestCase):
    """A run of the user's work. (A contract, rounds reviewed, a final review and the deck went with the thorough way,
    2026-12-16: "thorough 可以都删掉".)"""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.unit = {"id": "task-xyz789", "name": "Write notes", "kind": "task", "why": ""}

    def tearDown(self) -> None:
        self.agent.cleanup()

    def _wait(self):
        import time
        for _ in range(600):
            runs = self.app.work.runs(self.unit["id"])
            if runs and not runs[0]["alive"] and runs[0]["status"] != "running":
                break
            time.sleep(0.1)
        return self.app.work.runs(self.unit["id"])[0]

    def _run(self, models, instruction="write the notes", limits=None):
        self.app.work.models = models
        started = self.app.work.start(self.unit, instruction, limits=limits)
        self.assertNotIn("error", started, started)
        return self._wait(), started

    def test_every_call_is_told_the_users_timezone_and_the_date(self) -> None:
        """Not told, the models wrote the times on the slides in UTC."""
        from personalized_agent.agent.work.runner import today_line, zone_rule
        models = _TwoAgents()
        self._run(models)
        # The quick agent's calls (its monitor's are its own; the reviewer's went with the thorough way, 2026-12-16).
        workers = [one for one in models.asked if "on your own" in (one.system or "")]
        self.assertTrue(workers)
        for request in workers:
            self.assertIn(zone_rule(), request.system or "")
        self.assertTrue(any(str(one.messages[0]["content"]).startswith(today_line())
                            for one in workers))
        # The zone, and no clock that changes call by call: what the provider
        # caches of the instructions stays the same.
        self.assertIn("UTC", zone_rule())
        self.assertIn("09:30:00", zone_rule())

    # (The thorough run's own tests - its core promises and tester, the contract to the deck, the checks and reviews of
    # its rounds, queued and blocked cards, stalls, the final review, the deck served, the builder's brief - went with
    # it, 2026-12-16: "thorough 可以都删掉".)

    def test_new_work_needs_a_starting_instruction(self) -> None:
        said = self.app.work.start(self.unit, "  ")
        self.assertIn("new work", said["error"])

    def test_what_it_did_is_never_in_the_users_record_of_activity(self) -> None:
        """The user, 2026-11-27: "这个为什么不能直接用代码保证不读呢" - put there as the agent's, it came back as states
        and news; what it did is in its own run's log."""
        from test_work_quick import _Quick          # the quick way: the thorough one went, 2026-12-16
        run, _started = self._run(_Quick())
        events = [e for e in self.app.raw_store.recent_events(limit=100)
                  if (e.data or {}).get("by") == "agent" or e.source == "agent"
                  or str(e.event_type).startswith("agent.work")]
        self.assertEqual(events, [])
        self.assertTrue(any(str(one).endswith("email.md") for one in (run["plan"].get("changed_files") or [])),
                        "kept for its own review")

    def test_limits_as_given(self) -> None:
        from personalized_agent.agent.work.runner import limits_of
        # Zero or less is no limit; what is not given is the default - no
        # limit, by the user's decision - tokens in and out limited apart.
        self.assertEqual(limits_of({"minutes": 0, "tokens_in": -5, "tokens_out": 0,
                                    "calls": 10 ** 9}),
                         {"minutes": 0, "tokens_in": 0, "tokens_out": 0, "calls": 10 ** 9})
        self.assertEqual(limits_of({"tokens_in": "x"}),
                         {"minutes": 0, "tokens_in": 0, "tokens_out": 0, "calls": 0})
        self.assertEqual(limits_of({"tokens_out": 1000}),
                         {"minutes": 0, "tokens_in": 0, "tokens_out": 1000, "calls": 0})

    def test_one_limit_on_tokens_as_before_is_honoured(self) -> None:
        """A caller of before sends one limit on tokens in and out together:
        it is kept, and nothing limits either alone that it did not give."""
        from personalized_agent.agent.work.runner import Run, limits_of
        self.assertEqual(limits_of({"minutes": 0, "tokens": -5, "calls": 10 ** 9}),
                         {"minutes": 0, "tokens_in": 0, "tokens_out": 0, "calls": 10 ** 9})
        self.assertEqual(limits_of({"tokens": 500_000}),
                         {"minutes": 0, "tokens_in": 0, "tokens_out": 0, "calls": 0,
                          "tokens": 500_000})
        self.assertEqual(limits_of({"tokens": 500_000, "tokens_out": 9}),
                         {"minutes": 0, "tokens_in": 0, "tokens_out": 9,
                          "calls": 0, "tokens": 500_000})
        run = Run.__new__(Run)
        run.stopping, run.stop_now, run.stop_reason = False, False, ""
        run.began = __import__("time").time()
        run.limits = limits_of({"tokens": 1_000_000, "minutes": 0, "calls": 0})
        run.used = {"calls": 3, "tokens_in": 600_000, "tokens_out": 300_000}
        self.assertTrue(run._going(work=False))
        self.assertFalse(run._going(work=True))
        self.assertEqual(run.stop_reason, "the token limit")


class TheContractIsLockedTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_no_tool_writes_or_deletes_it(self) -> None:
        from personalized_agent.agent.work.tools import WorkTools
        from personalized_agent.runtime.sandbox import SandboxRuntime
        folder = self.app.work.folder_for("Locked", "task-lock01")
        runtime = SandboxRuntime(self.app.work.policy_for(folder),
                                 platform=self.app.platform)
        tools = WorkTools(runtime)
        contract = folder / "runs" / "run_1" / "contract.json"
        contract.parent.mkdir(parents=True)
        contract.write_text("{}")
        tools.locked = [contract]
        self.assertIn("locked", tools.call("write_file", {
            "path": "runs/run_1/contract.json", "content": "x"})["error"])
        self.assertIn("locked", tools.call("delete_file", {"path": "runs/run_1"})["error"])
        self.assertEqual(contract.read_text(), "{}")


class ARunGoingWhenTheAppClosedTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_it_is_marked_interrupted_and_can_be_continued(self) -> None:
        from personalized_agent.agent.work.runner import INTERRUPTED, WorkRuns
        self.app.db.execute(
            "INSERT INTO work_runs (id, unit_id, unit_name, folder, status, "
            "started_at, updated_at) VALUES ('run_old', 'task-1', 'x', '', "
            "'running', '2026-10-01', '2026-10-01')")
        again = WorkRuns(self.app.db, self.app.policy, self.app.models, None)
        run = again.runs("task-1")[0]
        self.assertEqual(run["status"], INTERRUPTED)
        self.assertTrue(run["continuable"])


class ANewProjectForTheAgentsTests(unittest.TestCase):
    """Made in the Experience panel: a name, what is wanted, the folders they
    may change, the limits - and the work starts."""

    def setUp(self) -> None:
        import tempfile
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.folder = Path(tempfile.mkdtemp(prefix="pa-new-work-"))
        from personalized_agent.api.routes import build_routes
        self.routes = build_routes(self.app)

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self.folder, ignore_errors=True)
        self.agent.cleanup()

    def _post(self, body):
        class Request:
            def __init__(self, body):
                self.body = body

            def get(self, key, default=None):
                return self.body.get(key, default)

            def require(self, key):
                return self.body[key]

            def int_param(self, key, default):
                return int(self.body.get(key, default))

        return self.routes[("POST", "/api/work/projects")](Request(body))

    def test_it_needs_a_name_and_what_is_wanted(self) -> None:
        from personalized_agent.api.errors import ApiError
        with self.assertRaises(ApiError):
            self._post({"name": "", "instruction": "write it"})
        with self.assertRaises(ApiError):
            self._post({"name": "Notes", "instruction": "  "})

    def test_it_is_made_and_the_work_starts(self) -> None:
        import time
        from test_work_quick import _Quick          # the quick way: the thorough one went, 2026-12-16
        self.app.work.models = _Quick()
        said = self._post({"name": "Notes", "instruction": "write the notes",
                           "folders": [str(self.folder)],
                           "limits": {"minutes": 0, "calls": 50}})
        unit = said["unit"]
        self.assertTrue(said["run"])
        self.assertEqual(said["limits"], {"minutes": 0, "tokens_in": 0,
                                          "tokens_out": 0, "calls": 50})
        self.assertEqual([Path(one) for one in self.app.work.folders(unit)],
                         [self.folder.resolve()])
        experience = self.app.experience
        # Listed among the shown projects. (Its being no folder project of the user's, never read as one, went with
        # those projects and Experience.units - 2026-12-15: "你检查一下能不能删".)
        listed = {one["id"]: one for one in experience._shown_units()}
        self.assertEqual(listed[unit]["name"], "Notes")
        for _ in range(300):
            runs = self.app.work.runs(unit)
            if runs and not runs[0]["alive"] and runs[0]["status"] != "running":
                break
            time.sleep(0.1)
        self.assertEqual(self.app.work.runs(unit)[0]["status"], "done")


# (WhatEachAgentCanSearchTests - a run's _find_in_project, _find_anywhere and _open_stages - went with them,
# 2026-12-16: "都删掉".)


# (TheRecordIsSearchedInEnglishTests and TheRoundsAreLinkedAsTheWorkWentTests - the thorough run's words put in
# English and its rounds linked - went with it, 2026-12-16: "thorough 可以都删掉".)


class ALimitOfZeroIsNoLimitTests(unittest.TestCase):

    def test_nothing_stops_a_run_that_has_none(self) -> None:
        from personalized_agent.agent.work.runner import Run
        run = Run.__new__(Run)
        run.stopping, run.stop_now, run.stop_reason, run.began = False, False, "", 0.0
        run.limits = {"minutes": 0, "tokens": 0, "calls": 0}
        run.used = {"calls": 10 ** 6, "tokens_in": 10 ** 9, "tokens_out": 0}
        self.assertTrue(run._going())
        run.limits["calls"] = 5
        self.assertFalse(run._going())
        self.assertEqual(run.stop_reason, "the call limit")

    def test_tokens_in_and_out_stop_a_run_each_at_its_own(self) -> None:
        """What went in and what came out are limited apart: each limit
        stops the run when it is reached, the other far from its own - and
        each keeps its reserve for the wrap-up."""
        from personalized_agent.agent.work.runner import Run
        run = Run.__new__(Run)
        run.stopping, run.stop_now, run.stop_reason = False, False, ""
        run.began = __import__("time").time()
        run.limits = {"minutes": 0, "tokens_in": 1_000_000, "tokens_out": 100_000, "calls": 0}
        # The input's reserve: 400,000 of the million (its floor).
        run.used = {"calls": 1, "tokens_in": 550_000, "tokens_out": 1_000}
        self.assertTrue(run._going(work=True))
        run.used["tokens_in"] = 650_000           # inside the reserve: the wrap-up may go on
        self.assertFalse(run._going(work=True))
        self.assertEqual(run.stop_reason, "the input token limit")
        self.assertTrue(run._going(work=False))
        run.stop_reason = ""
        run.used = {"calls": 1, "tokens_in": 10, "tokens_out": 100_000}
        self.assertFalse(run._going(work=False))
        self.assertEqual(run.stop_reason, "the output token limit")

    def test_the_reserve_is_kept_for_the_wrap_up(self) -> None:
        """New work stops while some of the limit is left; the wrap-up may
        spend it - the deck and the to-do list are not rushed out."""
        from personalized_agent.agent.work.runner import Run
        run = Run.__new__(Run)
        run.stopping, run.stop_now, run.stop_reason = False, False, ""
        run.began = __import__("time").time()
        run.limits = {"minutes": 0, "tokens": 0, "calls": 100}
        run.used = {"calls": 91, "tokens_in": 0, "tokens_out": 0}
        self.assertFalse(run._going(work=True))
        self.assertTrue(run._going(work=False))
        run.used["calls"] = 100
        self.assertFalse(run._going(work=False))
        # Stopping ends the work and leaves the wrap-up; stopping now, both.
        run.used["calls"], run.stop_reason = 0, ""
        run.stopping = True
        self.assertFalse(run._going(work=True))
        self.assertTrue(run._going(work=False))
        run.stop_now = True
        self.assertFalse(run._going(work=False))


class TheAgentsOwnActivityIsNotTheUsersTests(unittest.TestCase):
    """A state the agent heartbeat writes from the agent's own work run is
    marked as the agent's, and the state heartbeat does not read it."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.agent.cleanup()

    def test_a_state_resting_on_the_agents_events_is_the_agents(self) -> None:
        from personalized_agent.common.events.models import ListenerEvent
        mine = self.app.raw_store.add_event(ListenerEvent(
            event_type="agent.work.wrote", source="agent",
            data={"by": "agent", "run": "run_1", "path": "C:/w/notes.md"}))
        theirs = self.app.raw_store.add_event(ListenerEvent(
            event_type="filesystem.modified", source="filesystem",
            data={"path": "C:/w/other.md"}))
        beat = self.app.heartbeat
        self.assertTrue(beat._the_agents({"materials": [mine.id]}))
        self.assertFalse(beat._the_agents({"materials": [mine.id, theirs.id]}))
        self.assertTrue(beat._the_agents({"whose": "agent", "materials": []}))

    def test_the_state_heartbeat_reads_only_the_users_states(self) -> None:
        from personalized_agent.agent.states.store import ABOUT_AGENT, State
        user = self.app.states.add(State(title="The user wrote the paper.", detail="d"))
        agents = self.app.states.add(State(title="The agent worked on the paper.",
                                           detail="d", about=ABOUT_AGENT))
        ids = [s.id for s in self.app.states.recent(limit=50, users_only=True)]
        self.assertIn(user.id, ids)
        self.assertNotIn(agents.id, ids)
