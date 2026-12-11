"""ROUTINES - WORK DONE AGAIN AND AGAIN, EACH AT ITS TIME (the user, 2026-11-26: "你应该加一个工具，是edit routinue task的。
就是work或者user都可以要求加routinue task (比如每隔一段时间一次），你需要有一个natural的scheduler结构，到点就被call"; at its time,
"按任务选两种"; a work's own: "这个让模型自己判断，需要我点头或者不需要 ... 但是不需要我点头模型也要告知我scheudle了").

A routine is an entry of the application's own scheduler with a repeat (execution "routine" - the one kind besides a
notification the scheduler runs): at each of its times the scheduler calls it (`fire`), one of two ways, said when it
is made -
  "answer"  the agent answers its instruction in one turn, with its tools - light: a look, a check;
  "work"    a work is started with it (agent/work/chat_work.py, as the chat's assign_work) - to make something.
What came of it goes to the notification model as a work's result does - told now or kept for the report, never
dropped - and is an activity of the Work panel (agent/work/activity.py).

The `routine` tool - the chat's and a work's - adds, changes, pauses, removes and lists them:
  - asked in the chat (the user's own words): made at once;
  - asked by a work: the work judges whether the user must say yes first ("ask_user") - then it waits as an approval
    (the Work drawer's Approvals) and starts on the yes; else it starts now, and the user is told it was scheduled,
    through the notification model as any work's result.
A routine never makes routines: its own turns go without the tool (agent_core WITHHELD_FROM "scheduler").
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger(__name__)

HOWS = ("answer", "work")
UNITS = {"minutes": 60, "hours": 3600, "days": 86400, "weeks": 7 * 86400}
#: At least this long between two runs, by how it runs - a work is heavy.
LEAST_SECONDS = {"answer": 15 * 60, "work": 60 * 60}
#: At most so many routines going at once.
MOST_GOING = 20
#: The kind of approval a work's routine waits as (agent/approvals.py carriers).
APPROVAL_KIND = "routine_add"
#: Its instruction, at most so long.
INSTRUCTION_CHARS = 4000

TOOL_WORDS = (
    "ROUTINES: SOMETHING DONE AGAIN AND AGAIN, EACH AT ITS TIME - add, change, pause, remove or list them. A routine "
    "runs by itself at each of its times: 'how' is 'answer' for something light (look at something, check it, sum it "
    "up - the agent answers once with its tools) or 'work' for something to MAKE (a report, a draft, a page - a work "
    "is started). Its result reaches the user as a work's result does - told now or in their report. "
    "Use it when the user (or the work you are doing) wants something done regularly - 'every morning', 'every two "
    "hours', 'each Monday at 9'; NOT for a one-time reminder (schedule_task). "
    "ADD: title (what the user sees, a few words), instruction (everything to do each time, in full - the run reads "
    "nothing else), how, every + unit (minutes|hours|days|weeks), starts (YYYY-MM-DD HH:MM on the user's clock - "
    "its first time; left out, one interval from now), until (YYYY-MM-DD HH:MM) or count to stop it, why. "
    "CHANGE: id and what changes (title, instruction, how, every + unit, starts, until, count), or paused true/false. "
    "REMOVE: id and why. LIST: its routines, each with its id. "
    "From a work: say 'ask_user' - true when the user should say yes before it starts (it costs much, it reaches "
    "other people, it is not plainly part of what they asked), false when it is plainly what they want; either way "
    "the user is told.")


def schema(work: bool) -> Dict[str, Any]:
    properties: Dict[str, Any] = {
        "action": {"type": "string", "enum": ["add", "change", "remove", "list"]},
        "id": {"type": "string", "description": "the routine's id - to change or remove it"},
        "title": {"type": "string"},
        "instruction": {"type": "string", "description": "what to do each time, in full"},
        "how": {"type": "string", "enum": list(HOWS)},
        "every": {"type": "integer", "minimum": 1},
        "unit": {"type": "string", "enum": list(UNITS)},
        "starts": {"type": "string", "description": "YYYY-MM-DD HH:MM on the user's clock: its first time"},
        "until": {"type": "string", "description": "YYYY-MM-DD HH:MM on the user's clock: its last"},
        "count": {"type": "integer", "minimum": 1, "description": "how many times in all"},
        "paused": {"type": "boolean", "description": "to change: true pauses it, false starts it again"},
        "why": {"type": "string"}}
    if work:
        properties["ask_user"] = {"type": "boolean",
                                  "description": "true: the user says yes before it starts; false: it starts now "
                                                 "and they are told"}
    return {"type": "object", "properties": properties, "required": ["action"], "additionalProperties": False}


def _clip(text: Any, most: int) -> str:
    said = " ".join(str(text or "").split())
    return said if len(said) <= most else said[:most - 1] + "…"


class Routines:
    """The routines on the scheduler: made, changed, paused, removed, listed - and each run at its time (`fire`)."""

    def __init__(self, app: Any, clock: Optional[Callable[[], datetime]] = None) -> None:
        self.app = app
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    @property
    def scheduler(self) -> Any:
        return self.app.scheduler

    # -- the tool ----------------------------------------------------------------------------------------------------
    def tool(self, args: Dict[str, Any], by: str = "user", run: str = "", work_title: str = "") -> Dict[str, Any]:
        """THE `routine` TOOL. `by` "user" (the chat) or "work" (a work's run `run`, called `work_title`)."""
        action = str(args.get("action") or "").strip().lower()
        try:
            if action == "add":
                return self.add(args, by, run, work_title)
            if action == "change":
                return self.change(args, by)
            if action == "remove":
                return self.remove(str(args.get("id") or ""), str(args.get("why") or ""), by)
            if action == "list":
                return {"routines": self.listed()}
        except ValueError as exc:
            return {"error": str(exc)}
        return {"error": "action is one of add, change, remove, list"}

    def _read(self, args: Dict[str, Any], keep: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Its fields, checked - each kept from `keep` (the routine as it is) when not given."""
        keep = keep or {}
        how = str(args.get("how") or keep.get("how") or "").strip().lower()
        if how not in HOWS:
            raise ValueError("how is 'answer' (light: a look, a check) or 'work' (something to make)")
        instruction = str(args.get("instruction") or keep.get("instruction") or "").strip()
        if not instruction:
            raise ValueError("say in 'instruction' everything to do each time, in full")
        title = _clip(args.get("title") or keep.get("title") or instruction, 120)
        unit = str(args.get("unit") or keep.get("unit") or "").strip().lower()
        try:
            every = int(args.get("every") or keep.get("every") or 0)
        except (TypeError, ValueError):
            every = 0
        if unit not in UNITS or every < 1:
            raise ValueError("say how often: every (a number) and unit (minutes|hours|days|weeks)")
        if every * UNITS[unit] < LEAST_SECONDS[how]:
            least = LEAST_SECONDS[how] // 60
            raise ValueError(f"a routine that runs as '{how}' runs at most every {least} minutes")
        return {"how": how, "instruction": instruction[:INSTRUCTION_CHARS], "title": title, "every": every,
                "unit": unit}

    def _when(self, starts: str, every: int, unit: str) -> Any:
        """Its first time: as given on the user's clock, or one interval from now."""
        from ..scheduler.core.given import time_given
        if not str(starts or "").strip():
            first = datetime.now().astimezone() + timedelta(seconds=every * UNITS[unit])
            starts = first.strftime("%Y-%m-%d %H:%M")
        when, said, refused = time_given({"at_local": str(starts), "zone": "user"}, None)
        if when is None:
            raise ValueError(refused or "starts is YYYY-MM-DD HH:MM on the user's clock")
        return when, said

    def _rule(self, read: Dict[str, Any], args: Dict[str, Any], zone: str) -> Dict[str, Any]:
        from ..scheduler.core.recurrence import RecurrenceError, parse_recurrence
        raw: Dict[str, Any] = {"every": read["every"], "unit": read["unit"]}
        if args.get("until"):
            raw["until"] = str(args["until"])
        if args.get("count"):
            raw["count"] = int(args["count"])
        try:
            return parse_recurrence(raw, zone=zone)
        except RecurrenceError as exc:
            raise ValueError(f"the repeat cannot be read: {exc}") from exc

    def add(self, args: Dict[str, Any], by: str = "user", run: str = "", work_title: str = "") -> Dict[str, Any]:
        read = self._read(args)
        if len(self.listed()) >= MOST_GOING:
            raise ValueError(f"{MOST_GOING} routines are going already - remove one first")
        when, said = self._when(str(args.get("starts") or ""), read["every"], read["unit"])
        self._rule(read, args, said["zone"])            # read now: a repeat that cannot be is said now
        why = _clip(args.get("why"), 600)
        made = {**read, "by": by, "run": run, "work": _clip(work_title, 200), "why": why,
                "starts": when.isoformat(), "zone": said["zone"],
                **({"until": str(args["until"])} if args.get("until") else {}),
                **({"count": int(args["count"])} if args.get("count") else {})}
        if by == "work" and args.get("ask_user") is not False:
            # THE WORK JUDGED THE USER SAYS YES FIRST (or said nothing): an approval in the Work drawer; on the yes,
            # made (`made_on_yes`).
            approvals = getattr(self.app, "approvals", None)
            if approvals is None:
                raise ValueError("nothing here can ask the user - say ask_user false only if it is plainly wanted")
            ident = approvals.hold("work", APPROVAL_KIND, _clip(f"A routine: {read['title']}", 300), made,
                                   why=why or f"{work_title} would run this {self._every_words(read)}",
                                   detail=_clip(read["instruction"], 1500))
            return {"asked": ident, "said": "The user is asked to say yes before it starts - it waits in their "
                                            "Approvals. Tell them so in one line."}
        task = self._create(made)
        if by == "work":
            self._tell_scheduled(task, made)
        return {"id": task.id, "first": said.get("wall") or when.isoformat(), "repeats": self._repeats(task),
                "said": "Scheduled." + (" The user is told." if by == "work" else "")}

    def made_on_yes(self, payload: Dict[str, Any]) -> None:
        """THE USER SAID YES to a work's routine (agent/approvals.py carrier APPROVAL_KIND): made now - its first time
        moved on if it has gone by meanwhile."""
        made = dict(payload)
        starts = str(made.get("starts") or "")
        if not starts or datetime.fromisoformat(starts) < self.clock():
            made["starts"] = self._when("", int(made["every"]), str(made["unit"]))[0].isoformat()
        self._create(made)

    def _create(self, made: Dict[str, Any]) -> Any:
        from ..common.events.models import ScheduledTask
        from ..common.reason import BY_AGENT, BY_USER
        when = datetime.fromisoformat(made["starts"])
        task = ScheduledTask(
            title=made["title"], description=_clip(made["instruction"], 600), scheduled_at=when,
            execution_type="routine",
            task_payload={"instruction": made["instruction"], "notify_user": False,
                          "routine": {key: made.get(key) for key in ("how", "by", "run", "work", "why", "every", "unit")}},
            metadata={"created_by": made["by"], "routine": True, "rationale": made.get("why") or "",
                      **({"made_by_work": made["work"]} if made.get("work") else {})},
            recurrence=self._rule(made, made, made.get("zone") or "user"), timezone_name=made.get("zone") or "user",
            created_by=BY_USER if made["by"] == "user" else BY_AGENT,
            reason=made.get("why") or ("asked by the user" if made["by"] == "user" else f"asked by {made.get('work')}"))
        created = self.scheduler.create_task(task)
        log.info("a routine made: %s (%s, %s)", created.title, made["how"], self._repeats(created))
        return created

    def _tell_scheduled(self, task: Any, made: Dict[str, Any]) -> None:
        """A WORK'S ROUTINE STARTED WITHOUT THE USER'S YES - THEY ARE TOLD (the user, 2026-11-26): through the notification
        model as a work's result is (now or in the report, never dropped) - an activity of the Work panel with it."""
        words = (f"{made.get('work') or 'A work'} scheduled a routine: {made['title']} - {self._repeats(task)}, "
                 f"first at {task.scheduled_at.astimezone().strftime('%Y-%m-%d %H:%M')}. "
                 f"Each time: {_clip(made['instruction'], 300)}")
        self._hand_over(made["title"], "scheduled a routine - you can pause or remove it", words, made.get("run") or "",
                        made.get("work") or made["title"], routine=task.id)

    # -- changed, removed, listed -------------------------------------------------------------------------------------
    def _routine(self, ident: str) -> Any:
        task = self.scheduler.store.get(str(ident or ""))
        if task is None or not (task.task_payload or {}).get("routine"):
            raise ValueError("no routine of that id - list them to see their ids")
        return task

    def change(self, args: Dict[str, Any], by: str = "user") -> Dict[str, Any]:
        task = self._routine(str(args.get("id") or ""))
        payload = dict(task.task_payload or {})
        routine = dict(payload.get("routine") or {})
        if "paused" in args and len([key for key in args if key not in ("action", "id", "why")]) == 1:
            if args["paused"]:
                self.scheduler.disable(task.id)
                return {"id": task.id, "paused": True}
            self.scheduler.enable(task.id)
            return {"id": task.id, "paused": False}
        keep = {"how": routine.get("how"), "instruction": payload.get("instruction"), "title": task.title,
                "every": routine.get("every"), "unit": routine.get("unit")}
        read = self._read(args, keep)
        asked: Dict[str, Any] = {}
        if read["title"] != task.title:
            asked["title"] = read["title"]
        if args.get("starts"):
            asked["at"] = self._when(str(args["starts"]), read["every"], read["unit"])[0]
        if any(args.get(key) for key in ("every", "unit", "until", "count")):
            asked["repeat"] = {"every": read["every"], "unit": read["unit"],
                               **({"until": str(args["until"])} if args.get("until") else {}),
                               **({"count": int(args["count"])} if args.get("count") else {})}
        if asked:
            from ..scheduler.core.editing import EditRefused
            try:
                self.scheduler.edit_task(task.id, **asked)
            except EditRefused as exc:
                raise ValueError(str(exc)) from exc
        routine.update(how=read["how"], every=read["every"], unit=read["unit"])
        payload.update(instruction=read["instruction"], routine=routine)
        self.scheduler.update_task(task.id, task_payload=payload, description=_clip(read["instruction"], 600))
        if "paused" in args:
            (self.scheduler.disable if args["paused"] else self.scheduler.enable)(task.id)
        return {"id": task.id, "changed": True, "repeats": self._repeats(self.scheduler.store.get(task.id))}

    def remove(self, ident: str, why: str = "", by: str = "user") -> Dict[str, Any]:
        task = self._routine(ident)
        self.scheduler.cancel(task.id, reason=_clip(why, 300) or "the routine was removed", by=by)
        return {"id": task.id, "removed": True}

    def listed(self) -> List[Dict[str, Any]]:
        """Every routine going or paused: its id, title, how, how often, next time, who asked for it."""
        out = []
        for status in ("pending", "running", "disabled"):
            try:
                tasks = self.scheduler.store.list(status=status, limit=500)
            except Exception:
                tasks = []
            for task in tasks:
                routine = (task.task_payload or {}).get("routine")
                if not routine:
                    continue
                out.append({"id": task.id, "title": task.title, "how": routine.get("how"),
                            "repeats": self._repeats(task), "paused": task.status == "disabled",
                            "next": task.scheduled_at.astimezone().strftime("%Y-%m-%d %H:%M") if task.scheduled_at
                            else "", "by": routine.get("by"), "work": routine.get("work") or "",
                            "instruction": _clip((task.task_payload or {}).get("instruction"), 300)})
        return out

    # -- at its time ---------------------------------------------------------------------------------------------------
    def fire(self, task: Any) -> str:
        """CALLED AT ITS TIME (scheduler/execution/executors.py `_agent_task`): done as it says, its result handed to the
        notification model. What it came to, in a line."""
        payload = task.task_payload or {}
        routine = payload.get("routine") or {}
        instruction = str(payload.get("instruction") or task.description or task.title)
        if routine.get("how") == "work":
            works = getattr(self.app, "chat_work", None)
            if works is None:
                return "no work can be started here"
            said = works.start({"instruction": instruction, "title": task.title, "routine": task.id,
                                "details": f"A ROUTINE, run at its time ({self._repeats(task)}): do it as it says."})
            return f"a work started: {said.get('error') or said.get('id') or said}"[:300]
        answer = self.app.agent.scheduled_runner(
            f"A ROUTINE OF THE USER'S, RUN AT ITS TIME ({self._repeats(task)}) - {task.title}:\n\n{instruction}",
            {"task_id": task.id, "origin": "scheduler"})
        self._hand_over(task.title, "done", str(answer or ""), "", task.title, routine=task.id)
        return _clip(answer, 300)

    def _hand_over(self, title: str, status: str, summary: str, run: str, work_title: str, routine: str = "") -> None:
        """To the notification model, as a work's result: told now or kept for the report, never dropped - and an
        activity of the Work panel, under its routine's one card (`routine`). No model running: one notification
        straight through the delivery."""
        model = getattr(self.app, "notify_model", None)
        handoff = getattr(getattr(self.app, "work_stage", None), "handoff", None)
        if model is not None and handoff is not None and getattr(model, "taking", False):
            entry = handoff.add("deliverable", {
                "source": "routine", "project": "", "project_title": title, "work_title": work_title,
                "status": status, "run": run, "summary": _clip(summary, 1500), "items": [], "deliverable": [],
                "hints": {"waits_for_user": False}, **({"routine": routine} if routine else {})})
            if entry is not None:
                model.handed(entry)
                return
        delivery = getattr(self.app, "delivery", None)
        if delivery is not None:
            try:
                delivery.send("agent_work", _clip(title, 200), _clip(summary, 1500), kind="info",
                              dedupe_key=f"routine:{title}:{self.clock().isoformat()[:16]}")
            except Exception:
                log.info("a routine's result could not be told", exc_info=True)

    # -- words -------------------------------------------------------------------------------------------------------
    @staticmethod
    def _every_words(read: Dict[str, Any]) -> str:
        return f"every {read['every']} {read['unit'] if read['every'] != 1 else read['unit'][:-1]}"

    @staticmethod
    def _repeats(task: Any) -> str:
        from ..scheduler.core.recurrence import describe
        try:
            return describe(task.recurrence or {})
        except Exception:
            return ""


__all__ = ["Routines", "schema", "TOOL_WORDS", "APPROVAL_KIND", "HOWS", "UNITS", "LEAST_SECONDS", "MOST_GOING"]
