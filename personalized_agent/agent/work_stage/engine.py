"""THE WORK SESSIONS' ENGINE: the existing work runner (agent/work/runner.py WorkRuns + its tools), not a second one
(the user, 2026-11-22: the work stage's sessions run on what "Work assigned" runs on).

Each project worked has a piece of work of its own in Experience (made once, kept with its session) and a FOLDER
of its own under the agent's work (`<workspace>/agent_work/work sessions/<project>/`): `deliverables/` for what it
makes, `evidence/` for what shows it, `runs/` the runner's own. The user's folders of the project - its picture's
folders and resources - are READ ONLY to it (granted to read, never to write: OWN FOLDER ONLY, as the plan's work
was); code to change is copied into its own folder first (the redesign's section 3 - "如果有必要可以copy代码进他自己的
work directory继续干"), said in its instruction.

A run is begun the QUICK way (one agent on its own judgement, with its tools - and, item 2b, the reviewer before
each outside step and at its end, set_waiting and the design loop: `stage` given to the runner, reviewer.py), its
calls under "work_session_urgent" or "work_session" (their tier in the subscription's room) and
counted in the Work sessions module, its turns in one live Claude Code process ("work:<project>"). Carried on, the
same run goes on with the new words (continue_run). A run that would wait for room in the runner's own queue is
taken out of it: the allocator asks again at its next look - never two of the same project.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger(__name__)

#: Where the sessions' folders are, under the agent's work (runner.WORK_DIR).
SESSIONS_DIR = "work sessions"
SUBFOLDERS = ("deliverables", "evidence")
#: The source a session's piece of work is marked with (common/modules.py STARTED_BY_SOURCE -> "work_sessions").
SOURCE = "work_session"
MODULE = "work_sessions"
TASK_URGENT, TASK_BACKGROUND = "work_session_urgent", "work_session"
MOST_READ_FOLDERS = 8


def folder_name(title: str, project: str) -> str:
    """A project's folder name: its title made a file name, with its id's end so two never share one."""
    safe = re.sub(r"[^\w .-]+", " ", str(title or "")).strip(" .")
    safe = " ".join(safe.split())[:60] or "project"
    tail = re.sub(r"[^A-Za-z0-9]", "", str(project or ""))[-8:] or "x"
    return f"{safe} ({tail})"


class RunEngine:
    """begin / carry_on / state / stop / pause / resume - on the application's WorkRuns."""

    def __init__(self, work: Any, experience: Any, workspace_root: Path, units_file: Optional[Path] = None) -> None:
        self.work, self.experience = work, experience
        self.root = Path(workspace_root)
        #: Each project's piece of work, by its id - kept apart from the sessions, so a begin that found no room
        #: never makes another (`units.json` in the work stage's folder).
        self.units_file = Path(units_file) if units_file else None
        #: WITHOUT THE SANDBOX, A THING THE USER HANDED OVER IN THE CHAT (the user, 2026-12-08: "我觉得可以" - go2 set up
        #: from the chat could start no WSL, reach no robot, read no folder of the user's, and borrowed the screen eight
        #: times only to run commands): set by the work stage (`_chat_owned`); a thing born of what was read - a mail,
        #: a page, a letter - stays in the sandbox.
        self.unconfined_for: Callable[[str], bool] = lambda project: False

    # -- the piece of work and its folder ----------------------------------------------------------------------
    def folder_for(self, project: str, title: str) -> Path:
        from ..work.runner import WORK_DIR
        where = self.root / WORK_DIR / SESSIONS_DIR / folder_name(title, project)
        for one in SUBFOLDERS:
            (where / one).mkdir(parents=True, exist_ok=True)
        return where

    def _units(self) -> Dict[str, str]:
        if self.units_file is None:
            return {}
        try:
            said = json.loads(self.units_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(key): str(value) for key, value in said.items()} if isinstance(said, dict) else {}

    def _unit(self, session: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """The session's piece of work in Experience - made the first time, kept by its id after."""
        store = self.experience.store
        project = str(session["project"])
        ident = str(session.get("unit") or self._units().get(project) or "")
        unit = self.experience.unit(ident) if ident else None
        if unit is not None:
            return unit
        folder = self.folder_for(project, str(session.get("title") or project))
        made = store.create_work_project(f"{session.get('title') or project} - work session")
        store.mark_delegated(made["unit_id"], SOURCE, output=str(folder))
        if self.units_file is not None:
            from ...heartbeat.pictures.store import write_atomically
            units = dict(self._units(), **{project: made["unit_id"]})
            write_atomically(self.units_file, json.dumps(units, ensure_ascii=False, indent=1))
        return self.experience.unit(made["unit_id"])

    def _read_only(self, unit: Dict[str, Any], folders: List[str]) -> None:
        """The user's folders of the project: read, never written."""
        wanted = [one for one in dict.fromkeys(str(one) for one in folders or []) if one and Path(one).exists()]
        if wanted and hasattr(self.work, "let_read"):
            try:
                self.work.let_read(unit["id"], wanted[:MOST_READ_FOLDERS])
            except Exception:
                log.info("the project's folders could not be opened to read for its session", exc_info=True)

    def _taken_out_of_the_queue(self, unit: Dict[str, Any], said: Dict[str, Any]) -> Dict[str, Any]:
        if said.get("waiting"):
            try:
                self.work.unwait(unit["id"])
            except Exception:
                log.debug("a session's run could not be taken out of the queue", exc_info=True)
            # NO ROOM IS NO NEWS OF THE PROJECT (the user, 2026-12-13): marked, so it is not written into its context.
            return {"error": f"no room for it now ({said.get('why') or 'waiting'}) - asked again later",
                    "no_room": True}
        return said

    def _unconfined(self, session: Dict[str, Any]) -> bool:
        try:
            return bool(self.unconfined_for(str(session.get("project") or "")))
        except Exception:
            log.info("whether a session runs without the sandbox could not be told - it runs in it", exc_info=True)
            return False

    # -- the engine's verbs ------------------------------------------------------------------------------------
    def begin(self, session: Dict[str, Any], instruction: str, urgent: bool) -> Dict[str, Any]:
        unit = self._unit(session)
        if unit is None:
            return {"error": "its piece of work could not be made"}
        self._read_only(unit, session.get("read_also") or [])
        said = self.work.start(unit, instruction, limits={}, packages="auto", sound=False, way="quick",
                               started_by=MODULE, call_task=TASK_URGENT if urgent else TASK_BACKGROUND,
                               live_key=f"work:{session['project']}", unconfined=self._unconfined(session),
                               # ITS PROJECT: its reviewer, its waits, its design loop (item 2b; reviewer.py).
                               stage={"project": str(session["project"]), "title": str(session.get("title") or "")})
        said = self._taken_out_of_the_queue(unit, said)
        if said.get("error"):
            return {"error": str(said["error"]), **({"no_room": True} if said.get("no_room") else {})}
        return {"run": str(said.get("run") or ""), "unit": unit["id"], "folder": str(said.get("folder") or "")}

    def carry_on(self, session: Dict[str, Any], words: str, urgent: bool) -> Dict[str, Any]:
        unit = self._unit(session)
        run_id = str(session.get("run") or "")
        if unit is None or not run_id:
            return {"error": "nothing to carry on"}
        self._read_only(unit, session.get("read_also") or [])
        said = self.work.continue_run(run_id, unit, packages="auto", instruction=words, sound=False,
                                      started_by=MODULE, call_task=TASK_URGENT if urgent else TASK_BACKGROUND,
                                      unconfined=self._unconfined(session))
        said = self._taken_out_of_the_queue(unit, said)
        if said.get("error"):
            return {"error": str(said["error"]), **({"no_room": True} if said.get("no_room") else {})}
        return {"run": str(said.get("run") or run_id), "unit": unit["id"]}

    def tell(self, run_id: str, words: str) -> bool:
        """Words for a run while it goes (WorkRuns.tell) - False when it is not going."""
        telling = getattr(self.work, "tell", None)
        return bool(telling(run_id, words)) if callable(telling) and run_id else False

    def state(self, run_id: str) -> Dict[str, Any]:
        """Where a run stands: {"going", "status", "tokens_in", "report", "handed", "left", "folder"}."""
        if not run_id:
            return {"going": False, "status": "no run"}
        going = bool(self.work.run_going(run_id))
        row = self.work.run(run_id) or {}
        plan = row.get("plan") or {}
        final = row.get("final") or {}
        tokens = sum(int((one.get("used") or {}).get("tokens_in") or 0) for one in plan.get("sessions") or []
                     if isinstance(one, dict))
        status = str(row.get("status") or ("running" if going else "gone"))
        if not going and status == "running":
            status = "ended"                     # its process gone without saying (the application closed)
        left = [str(one) for one in ((plan.get("todo") or {}).get("next") or [])]
        if not going and status != "done" and final.get("reason"):
            left.append(str(final["reason"]))
        return {"going": going, "status": status, "tokens_in": tokens,
                "report": str(final.get("answer") or plan.get("last_report") or ""),
                "handed": [one for one in plan.get("handed") or [] if isinstance(one, dict)],
                "left": left, "folder": str(row.get("folder") or ""),
                # ITEM 2b: what its reviewer said (and whether it stopped the run), the waits it set, its design loop.
                "review": dict(plan.get("stage_review") or {}),
                "waits": [one for one in plan.get("stage_waits") or [] if isinstance(one, dict)],
                # and what it said came of them (waiting_done; 2026-12-01)
                "waits_done": [one for one in plan.get("stage_waits_done") or [] if isinstance(one, dict)],
                "design": dict(plan.get("design") or {}),
                # Its reference step (references.py): the verdicts, why none, or that none was judged.
                "references": dict(plan.get("references") or {}),
                "changed": [str(one) for one in plan.get("changed_files") or []][:40],
                # Its tools' failures, kept by the run (agent/work/tool_failures.py; the user, 2026-11-24).
                "tool_failures": [one for one in plan.get("tool_failures") or [] if isinstance(one, dict)]}

    def hand(self, run_id: str, item: Dict[str, Any]) -> bool:
        """One more thing on an ended run's list of what it handed over (runner.py `add_handed`)."""
        adding = getattr(self.work, "add_handed", None)
        return bool(run_id and callable(adding) and adding(run_id, item))

    def stop(self, run_id: str) -> bool:
        return bool(run_id and self.work.stop(run_id))

    def pause(self, run_id: str) -> bool:
        return bool(run_id and self.work.pause(run_id))

    def resume(self, run_id: str) -> bool:
        return bool(run_id and self.work.resume(run_id))

    def pids(self, run_ids: List[str]) -> List[int]:
        """THE PROCESSES OF THESE RUNS (agent/work/child.py) - to measure a session's size by (allocator.py); 0 for a
        run in the application's own process, left out."""
        running = getattr(self.work, "_running", None) or {}
        out: List[int] = []
        for one in run_ids:
            run = running.get(str(one)) if one else None
            pid = int(getattr(run, "pid", 0) or 0) if run is not None else 0
            if pid:
                out.append(pid)
        return out

    def others_going(self, mine: List[str]) -> int:
        """The runs going that are not the sessions' own - the user's, a debugger's - counted against the room."""
        try:
            going = [one for one in self.work.going_now()]
        except Exception:
            return 0
        ids = set(mine)
        return sum(1 for one in going if str(one.get("run") or one.get("id") or "") not in ids)


__all__ = ["RunEngine", "SESSIONS_DIR", "SOURCE", "MODULE", "TASK_URGENT", "TASK_BACKGROUND", "folder_name"]
