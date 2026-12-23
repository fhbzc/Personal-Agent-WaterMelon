"""A THING'S OWN NOTIFICATIONS (the user, 2026-12-03: "时间这种东西，能不能把info留着，具体notification怎么发，交给work自己
定？（包括相关的close notification, 也由事自己定?)"; "所有要notify的work作为一个事"; "你直接切换").

THE HEARTBEAT'S NOTIFICATIONS STEP IS NOT RUN ANY MORE (heartbeat/core/heartbeat.py PAUSED_STEPS): every notification the
agent sets is a THING'S, set, changed and closed by the work step as it keeps that thing (work_step.py) - no thing, no
notification. The user's own reminders and the chat's are as they were.

  * ITS TIME, AS INFORMATION ON THE THING (`timing`): when an event starts and ends, where, its link, how it repeats,
    the time as its source wrote it - kept whatever is told of it.
  * ITS NOTIFICATIONS, THE WORK STEP'S TO SET (`apply`): each a timed entry on the calendar (scheduled_tasks, made by
    "agent", its metadata naming the thing and the notification's PURPOSE): before its deadline, as it starts, along the
    way, when it should be done - or one that may interest them, on the calendar quietly, never told.
  * AT ITS TIME (`at_time`, by the scheduler's executor): its thing still going on - else not told; then, with the facts
    CODE works out at that moment (whether it is the thing's last before its deadline or start, how long is left, when
    the next report is, whether the deadline comes before it), handed to THE NOTIFICATION MODEL, which says by its md's
    rules whether it pops now or waits for the report (the user, 2026-12-03: "可以" - "通知模型怎么知道这个是截止前最后一次").
  * AN EVENT'S TIME GONE BY (`tidy`): a thing that is an event, its end (or its start and EVENT_HOURS) passed, is woken
    once for the work step to judge - done, or what is left.

Nothing here judges: what to tell, when, and whether a notification still stands are the work step's.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

from ...scheduler.core import event_times
from ...scheduler.core.series import event_now

log = logging.getLogger(__name__)

#: WHAT A NOTIFICATION IS FOR - the work step names one; the notification model is told it.
PURPOSES = {
    "before_due": "before its deadline",
    "event_start": "as its event starts",
    "along_the_way": "along the way, before its deadline",
    "should_be_done": "when what it waits for should be done",
    "may_interest": "an event that may interest them - on the calendar quietly, never told",
}
QUIET = "may_interest"
#: Who made it, on the calendar entry (its metadata's "created_by").
MADE_BY = "work"
#: A thing's notifications waiting, at most.
MOST_EACH = 6
#: An event with no end is over this long after it starts.
EVENT_HOURS = 2.0
#: The timing a thing keeps: when an event starts and ends, where, its link, how it repeats, as written, whose clock.
#: An end its source did not write is the work step's guess, kept apart from a known one, with what it rests on (the user,
#: 2026-12-11: "让model选类似会议的时间长度进行判断").
TIMING_KEYS = ("starts", "ends", "ends_guess", "ends_why", "place", "link", "repeat", "as_written")
SOURCE = "a thing's notification at its time"
#: AN OLD REMINDER TO BE PUT TO ITS THING (migrations/m0012_old_reminders_to_things.py): its metadata's mark; how many
#: are given to the work step at once; how often one is given before it is left as it was.
TO_ARRANGE = "to_arrange"
ARRANGE_MOST = 20
ARRANGE_OFFERED = 2
#: How a thing woken because its event's time has passed is known (`tidy`): its woken_why begins so.
EVENT_OVER = "Its event's time has passed"


def _clip(value: Any, most: int) -> str:
    return " ".join(str(value or "").split())[:most]


def _moment(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        found = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if len(text) == 10:                                   # a date alone: its day's end, on the user's clock
        found = (found + timedelta(days=1) - timedelta(seconds=1)).astimezone()
    return found if found.tzinfo is not None else found.astimezone()


def timing_given(said: Any, before: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """A THING'S TIMING FROM WHAT THE WORK STEP WROTE, kept over what it had: a time as a due is (`due_given` - a place's
    clock turned into its moment, in UTC; a date alone as it is); its place, link and words as they were. A start moved
    alone takes its end along, its length kept. AN END GUESSED ("ends_guess", "ends_why") is kept only where none is
    known, and goes when one is."""
    from ...scheduler.core.event_times import GUESS_MOST, moment_of
    from ...scheduler.core.given import due_given
    out = dict(before or {})
    if not isinstance(said, dict):
        return out
    for key in ("starts", "ends"):
        if said.get(key):
            out[key] = due_given(said[key])[0]
    was, starts = moment_of((before or {}).get("starts")), moment_of(out.get("starts"))
    if was is not None and starts is not None and starts != was:
        for key in ("ends", "ends_guess"):
            kept = moment_of(out.get(key))
            if kept is not None and not said.get(key):
                out[key] = (kept + (starts - was)).isoformat()
    if out.get("ends"):
        out.pop("ends_guess", None)
        out.pop("ends_why", None)
    elif said.get("ends_guess"):
        guess = moment_of(due_given(said["ends_guess"])[0])
        if guess is not None and starts is not None and starts < guess <= starts + GUESS_MOST:
            out["ends_guess"], out["ends_why"] = guess.isoformat(), _clip(said.get("ends_why"), 300)
    for key, most in (("place", 300), ("link", 600), ("as_written", 160)):
        if said.get(key) is not None:
            out[key] = _clip(said.get(key), most)
    if said.get("repeat") is not None:
        out["repeat"] = said["repeat"] if isinstance(said["repeat"], dict) else _clip(said["repeat"], 120)
    return {key: value for key, value in out.items() if value not in ("", None, {})}


class ThingNotices:
    """A thing's notifications on the calendar. `scheduler`: the Scheduler (create_task, update_task, store);
    `things`: the things; `board`: their logs; `notify`: the notification model (`others`) - None, told as a reminder
    at its time is; `next_report()`: when the next report is made, or None."""

    def __init__(self, scheduler: Any, things: Any, board: Any = None, notify: Any = None,
                 next_report: Optional[Callable[[], Optional[datetime]]] = None,
                 clock: Optional[Callable[[], datetime]] = None) -> None:
        self.scheduler, self.things, self.board, self.notify = scheduler, things, board, notify
        self.next_report = next_report
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    @property
    def db(self) -> Any:
        return self.things.db

    def _log(self, thing_id: str, what: str, **data: Any) -> None:
        if self.board is None:
            return
        try:
            self.board.append(thing_id, "work", what, data=data)
        except Exception:
            log.debug("a thing's notification could not be logged", exc_info=True)

    # -- what it has ------------------------------------------------------------------------------------------------
    def of(self, thing_id: str, waiting_only: bool = True) -> List[Any]:
        """Its notifications on the calendar, the soonest first - those still to come (`waiting_only`), or all."""
        store = getattr(self.scheduler, "store", None)
        if store is None or not thing_id:
            return []
        sql = ("SELECT id FROM scheduled_tasks WHERE json_extract(metadata, '$.thing') = ? "
               "AND json_extract(metadata, '$.created_by') = ?")
        if waiting_only:
            sql += " AND status = 'pending'"
        found = []
        for row in self.db.query(sql + " ORDER BY scheduled_at", (thing_id, MADE_BY)):
            task = store.get(row["id"])
            if task is not None:
                found.append(task)
        return found

    def lines_of(self, thing_id: str) -> List[str]:
        """Its notifications still to come, as the work step is shown them: id, when (the user's clock), purpose, title."""
        out = []
        for task in self.of(thing_id):
            purpose = str((task.metadata or {}).get("purpose") or "")
            when = task.scheduled_at.astimezone().strftime("%Y-%m-%d %H:%M") if task.scheduled_at else "?"
            repeats = " (repeats)" if task.recurrence else ""
            out.append(f"[{task.id}] {when}{repeats} · {purpose or 'reminder'} · {_clip(task.title, 160)}")
        return out

    # -- set, changed, closed by the work step ------------------------------------------------------------------------
    def apply(self, thing: Dict[str, Any], said: Any, why_default: str = "") -> Dict[str, Any]:
        """THE WORK STEP'S WORD ON A THING'S NOTIFICATIONS: {"add": [...], "change": [...], "cancel": [...]} - each
        carried out as said, its own alone (a change or a cancel of another thing's is refused). What came of each."""
        out: Dict[str, Any] = {"added": [], "changed": [], "cancelled": [], "refused": []}
        if not isinstance(said, dict) or not thing:
            return out
        own = {task.id: task for task in self.of(thing["id"])}
        for one in said.get("cancel") or []:
            ident = str((one or {}).get("id") if isinstance(one, dict) else one or "").strip()
            task = own.get(ident)
            if task is None:
                out["refused"].append({"id": ident, "why": "not one of its notifications still to come"})
                continue
            why = _clip((one or {}).get("why") if isinstance(one, dict) else "", 300) or why_default
            self.close(task, why or "the work step closed it")
            own.pop(ident, None)
            out["cancelled"].append(ident)
        for one in said.get("change") or []:
            if not isinstance(one, dict):
                continue
            task = own.get(str(one.get("id") or "").strip())
            if task is None:
                out["refused"].append({"id": str(one.get("id") or ""), "why": "not one of its notifications to come"})
                continue
            made = self._change(thing, task, one)
            (out["changed"] if made.get("ok") else out["refused"]).append(made)
        for one in said.get("add") or []:
            if not isinstance(one, dict):
                continue
            if len(own) >= MOST_EACH:
                out["refused"].append({"title": _clip(one.get("title"), 80),
                                       "why": f"it has {MOST_EACH} to come already"})
                continue
            made = self._add(thing, one)
            if made.get("ok"):
                own[made["id"]] = made["task"]
                out["added"].append({key: value for key, value in made.items() if key != "task"})
            else:
                out["refused"].append(made)
        return out

    def _when(self, one: Dict[str, Any]) -> tuple:
        from ...scheduler.core.given import time_given
        when, note, error = time_given({"at_local": one.get("at_local"), "zone": one.get("zone") or "user",
                                        "as_written": one.get("as_written") or ""})
        if when is None:
            return None, {}, error or "no time"
        if when < self.clock() - timedelta(minutes=1):
            return None, {}, "its time has passed"
        return max(when, self.clock() + timedelta(minutes=1)), note, ""

    def _add(self, thing: Dict[str, Any], one: Dict[str, Any]) -> Dict[str, Any]:
        from ...agent.feedback.templates import PASSIVE, REMINDER
        from ...common.events.models import ScheduledTask
        from ...common.reason import BY_AGENT
        title, message = _clip(one.get("title"), 200), str(one.get("message") or "").strip()[:1500]
        purpose = str(one.get("purpose") or "").strip()
        purpose = purpose if purpose in PURPOSES else "before_due"
        why = _clip(one.get("why"), 600)
        if not title or not message or not why:
            return {"ok": False, "title": title, "why": "a notification needs its title, message and why"}
        when, note, error = self._when(one)
        if when is None:
            return {"ok": False, "title": title, "why": error}
        recurrence: Dict[str, Any] = {}
        if one.get("repeat"):
            from ...scheduler.core.recurrence import RecurrenceError, parse_recurrence
            try:
                recurrence = parse_recurrence(one["repeat"], zone=note.get("zone"))
            except RecurrenceError as exc:
                return {"ok": False, "title": title, "why": f"its repeat could not be read: {exc}"}
        timing = thing.get("timing") if isinstance(thing.get("timing"), dict) else {}
        details = {key: timing[key] for key in ("place", "link") if timing.get(key)}
        # WHERE IT CAME FROM (the user, 2026-12-16: "source 也要记录"; common/record_sources.py)
        from ...common.record_sources import source_link, sources_of
        sources = sources_of(self.db, one.get("sources") or [])
        opens = source_link(one.get("source_link"))
        event = event_times.from_timing(timing, when, recurrence) if purpose == "event_start" else {}
        task = self.scheduler.create_task(ScheduledTask(
            title=title, description=message, scheduled_at=when, execution_type="notification",
            task_payload={"message": message, "notify_user": purpose != QUIET,
                          "template": REMINDER if purpose in ("before_due", "along_the_way") else PASSIVE},
            metadata={"created_by": MADE_BY, "thing": thing["id"], "purpose": purpose,
                      "created_by_step": "the work step - a thing's notification",
                      "notification_type": "explore" if purpose == QUIET else
                      "reminder" if purpose in ("before_due", "along_the_way") else "notice",
                      **({"event": "explore"} if purpose == QUIET else {}),
                      **({"details": details} if details else {}), "time": note,
                      **({"sources": sources} if sources else {}),
                      **({"source_link": opens} if opens else {}),
                      **({event_times.EVENT: event} if event else {})},
            timezone_name=str(note.get("zone") or "UTC"), created_by=BY_AGENT, reason=why, recurrence=recurrence))
        self._log(thing["id"], f"A notification set for {when.astimezone():%Y-%m-%d %H:%M} "
                               f"({PURPOSES[purpose]}): {title}", notification=task.id, purpose=purpose)
        return {"ok": True, "id": task.id, "title": title, "at": when.isoformat(), "purpose": purpose, "task": task}

    def _change(self, thing: Dict[str, Any], task: Any, one: Dict[str, Any]) -> Dict[str, Any]:
        fields: Dict[str, Any] = {}
        metadata = dict(task.metadata or {})
        payload = dict(task.task_payload or {})
        if _clip(one.get("title"), 200):
            fields["title"] = _clip(one.get("title"), 200)
        if str(one.get("message") or "").strip():
            fields["description"] = payload["message"] = str(one["message"]).strip()[:1500]
        if one.get("at_local"):
            when, note, error = self._when(one)
            if when is None:
                return {"ok": False, "id": task.id, "why": error}
            fields["scheduled_at"], fields["timezone_name"] = when, str(note.get("zone") or task.timezone_name)
            metadata["time"] = note
        moved = str(one.get("thing") or "").strip()
        if moved and moved != metadata.get("thing"):
            # MOVED TO ANOTHER THING (an event kept on its own when the decision about it is let go).
            other = self.things.get(moved)
            if other is None or other.get("status") in ("done", "closed"):
                return {"ok": False, "id": task.id, "why": f"no thing going on to move it to: {moved}"}
            metadata["thing"] = moved
            fields["moved"] = moved
        purpose = str(one.get("purpose") or "").strip()
        if purpose in PURPOSES:
            metadata["purpose"] = purpose
            payload["notify_user"] = purpose != QUIET
        if metadata.get("purpose") != "event_start":
            metadata.pop(event_times.EVENT, None)
        elif "moved" in fields or not metadata.get(event_times.EVENT):
            event = event_times.from_timing((other if "moved" in fields else thing).get("timing"),
                                            fields.get("scheduled_at") or task.scheduled_at, task.recurrence)
            if event:
                metadata[event_times.EVENT] = event
        why = _clip(one.get("why"), 600)
        metadata["updates"] = [*list(metadata.get("updates") or [])[-19:],
                               {"by": "the work step", "at": self.clock().isoformat(), "why": why,
                                "changed": sorted(fields) + (["purpose"] if purpose in PURPOSES else [])}]
        moved = fields.pop("moved", "")
        self.scheduler.update_task(task.id, task_payload=payload, metadata=metadata, **fields)
        if moved:
            self._log(moved, f"A notification moved here from {thing['id']}: {fields.get('title') or task.title}",
                      notification=task.id)
            fields["thing"] = moved
        self._log(thing["id"], f"A notification changed: {fields.get('title') or task.title}"
                  + (f" - {why}" if why else ""), notification=task.id)
        return {"ok": True, "id": task.id, "changed": sorted(fields)}

    def timed(self, before: Any, thing: Dict[str, Any]) -> int:
        """ITS EVENT'S TIME CHANGED (the thing as it was, and is): put on its notifications that tell its start, beside
        their own time - the reminders stay where they are, the work step moves those itself. Not changed for one - as it
        was, or a weekly one's start said for the next week: it is not touched, so what the user set on it in the calendar
        stands. How many."""
        was, now = ((one or {}).get("timing") if isinstance((one or {}).get("timing"), dict) else {}
                    for one in (before, thing))
        done = 0
        for task in self.of(thing["id"]):
            if (task.metadata or {}).get("purpose") != "event_start":
                continue
            metadata = {key: value for key, value in (task.metadata or {}).items() if key != event_times.EVENT}
            event = event_times.from_timing(now, task.scheduled_at, task.recurrence)
            if event == event_times.from_timing(was, task.scheduled_at, task.recurrence):
                continue
            if event:
                metadata[event_times.EVENT] = event
            if metadata != task.metadata:
                self.scheduler.update_task(task.id, metadata=metadata)
                done += 1
        return done

    def edited(self, task: Any) -> bool:
        """THE USER MOVED AN EVENT IN THE CALENDAR: its thing's time follows, or the work step would set the old one
        again; its end too, known now or taken away; and the event of its other reminders. False when it is of no
        thing."""
        metadata = getattr(task, "metadata", None) or {}
        thing = self.things.get(str(metadata["thing"])) if metadata.get("thing") else None
        event = event_times.event_of(task)
        if thing is None or event is None or metadata.get("purpose") != "event_start":
            return False
        timing = {key: value for key, value in (thing.get("timing") or {}).items()
                  if key not in ("starts", "ends", "ends_guess", "ends_why", "as_written")}
        timing["starts"] = event["starts"].astimezone(timezone.utc).isoformat()
        if event["ends"] is not None:
            timing["ends_guess" if event["ends_guess"] else "ends"] = event["ends"].astimezone(timezone.utc).isoformat()
            if event["ends_guess"] and event["why"]:
                timing["ends_why"] = event["why"]
        self.things.update(thing["id"], by="the user, in the calendar", timing=timing)
        for other in self.of(thing["id"]):
            meta = other.metadata or {}
            if other.id == task.id or meta.get("purpose") != "event_start" or other.recurrence != task.recurrence:
                continue
            found = event_times.from_timing(timing, other.scheduled_at, other.recurrence)
            if found:
                self.scheduler.update_task(other.id, metadata=dict(meta, **{event_times.EVENT: found}))
        return True

    def close(self, task: Any, why: str) -> None:
        """One of its notifications closed - kept on the calendar with why, never told."""
        metadata = dict(task.metadata or {})
        metadata.update({"closed_by": "the work step", "closed_reason": _clip(why, 400),
                         "closed_at": self.clock().isoformat()})
        self.scheduler.update_task(task.id, status="closed", lease_token=None, metadata=metadata)
        thing = str(metadata.get("thing") or "")
        if thing:
            self._log(thing, f"A notification closed: {task.title} - {_clip(why, 300)}", notification=task.id)

    # -- at its time --------------------------------------------------------------------------------------------------
    @staticmethod
    def is_ours(task: Any) -> bool:
        meta = getattr(task, "metadata", None) or {}
        return meta.get("created_by") == MADE_BY and bool(meta.get("thing"))

    def facts(self, task: Any, thing: Dict[str, Any], now: Optional[datetime] = None) -> Dict[str, Any]:
        """WHAT CODE KNOWS OF IT AT ITS TIME, for the notification model: its purpose; its thing, how it stands; its
        deadline or its event's start and how long is left; whether it is the thing's LAST notification before then (none
        other of the thing's still to come by then); when the next report is, and whether the deadline comes first."""
        now = now or self.clock()
        purpose = str((task.metadata or {}).get("purpose") or "before_due")
        timing = thing.get("timing") if isinstance(thing.get("timing"), dict) else {}
        # Its own event's, where it has one: a weekly thing's `starts` may still say a week gone by.
        event = event_now(task) if purpose == "event_start" else None
        point_name, point = ("its event's start", event["starts"] if event else _moment(timing.get("starts"))) \
            if purpose == "event_start" \
            else ("its deadline", _moment(thing.get("due")))
        if point is None:
            point_name, point = (("its deadline", _moment(thing.get("due"))) if timing.get("starts") is None
                                 else ("its event's start", _moment(timing.get("starts"))))
        out: Dict[str, Any] = {"purpose": PURPOSES.get(purpose, purpose), "thing": _clip(thing.get("title"), 200),
                               "thing_status": thing.get("status") or ""}
        if timing.get("place"):
            out["place"] = timing["place"]
        if timing.get("link"):
            out["link"] = timing["link"]
        later = [other for other in self.of(thing["id"]) if other.id != task.id and other.scheduled_at
                 and other.scheduled_at > (task.scheduled_at or now)
                 and str((other.metadata or {}).get("purpose") or "") != QUIET]
        if point is not None:
            out[point_name.replace("its ", "").replace("'s ", "_").replace(" ", "_")] = \
                point.astimezone().strftime("%Y-%m-%d %H:%M")
            out["hours_left"] = round((point - now).total_seconds() / 3600.0, 1)
            later = [other for other in later if other.scheduled_at <= point]
            out["last_before_it"] = not later
        else:
            out["last_before_it"] = not later
        upcoming = None
        if callable(self.next_report):
            try:
                upcoming = self.next_report()
            except Exception:
                upcoming = None
        if upcoming is not None:
            out["next_report"] = upcoming.astimezone().strftime("%Y-%m-%d %H:%M")
            if point is not None:
                out["comes_before_the_next_report"] = point <= upcoming
        return out

    def at_time(self, task: Any) -> Optional[str]:
        """A THING'S NOTIFICATION, ITS TIME COME (the scheduler's executor): its thing over - not told, why; else handed
        to the notification model with its facts - what came of it. None: told as a reminder at its time is (no thing
        store, or no notification model running)."""
        thing = self.things.get(str((task.metadata or {}).get("thing") or ""))
        if thing is None:
            return "not told: its thing is no longer kept"
        if thing.get("status") in ("done", "closed"):
            self._log(thing["id"], f"A notification not told - the thing is {thing['status']}: {task.title}",
                      notification=task.id)
            # SAID IN THE NEXT REPORT, as one no longer so is (app.py `_still_so_notice`).
            try:
                from ..reports import did
                did(self.db, "notification_outdated", f"Not told, its thing is {thing['status']}: {task.title}",
                    _clip(thing.get("closed_why"), 300), ref=str(task.id), source="scheduler")
            except Exception:
                log.debug("a notification not told could not be said in the report", exc_info=True)
            return f"not told: its thing is {thing['status']}"
        if self.notify is None or not getattr(self.notify, "taking", True):
            return None
        facts = self.facts(task, thing)
        message = str((task.task_payload or {}).get("message") or task.description or task.title)
        record = self.notify.others(SOURCE, task.title, message, why=str(task.reason or ""), when="",
                                    kind=str((task.metadata or {}).get("notification_type") or "reminder"),
                                    place=facts.get("place") or "", facts=facts, task_id=task.id,
                                    thing=thing["id"], builtin="calendar_reminder")
        self._log(thing["id"], f"A notification's time came - handed to the notification model: {task.title}",
                  notification=task.id, facts=facts)
        return f"handed to the notification model ({(record or {}).get('id') or ''})".strip()

    # -- the old notifications step's reminders, put to their things (migrations/m0012) -------------------------------
    def to_arrange(self, most: int = ARRANGE_MOST) -> List[Any]:
        """The old reminders still to come, marked to be put to a thing or closed - the soonest first."""
        store = getattr(self.scheduler, "store", None)
        if store is None:
            return []
        rows = self.db.query("SELECT id FROM scheduled_tasks WHERE status = 'pending' AND "
                             "json_extract(metadata, '$.to_arrange') = 1 ORDER BY scheduled_at LIMIT ?", (int(most),))
        return [task for task in (store.get(row["id"]) for row in rows) if task is not None]

    def arrange(self, task_id: str, thing_id: str, purpose: str = "", why: str = "") -> Dict[str, Any]:
        """AN OLD REMINDER PUT TO ITS THING - one going on - as one of its notifications; to none ("" / "none"):
        closed, said in the next report."""
        store = getattr(self.scheduler, "store", None)
        task = store.get(str(task_id or "")) if store is not None else None
        if task is None or not (task.metadata or {}).get(TO_ARRANGE) or task.status != "pending":
            return {"ok": False, "id": task_id, "why": "not an old reminder waiting to be arranged"}
        metadata = {key: value for key, value in (task.metadata or {}).items() if key != TO_ARRANGE}
        if not thing_id or thing_id == "none":
            metadata.update({"closed_by": "the work step - an old reminder of no thing going on",
                             "closed_reason": _clip(why, 400) or "of no thing going on",
                             "closed_at": self.clock().isoformat()})
            self.scheduler.update_task(task.id, status="closed", lease_token=None, metadata=metadata)
            try:
                from ..reports import did
                did(self.db, "notification_outdated", f"An old reminder closed - of no thing going on: {task.title}",
                    _clip(why, 300), ref=str(task.id), source="work step")
            except Exception:
                log.debug("an old reminder closed could not be said in the report", exc_info=True)
            return {"ok": True, "id": task.id, "closed": True}
        thing = self.things.get(thing_id)
        if thing is None or thing.get("status") in ("done", "closed"):
            return {"ok": False, "id": task.id, "why": f"no thing going on: {thing_id}"}
        old_type = str(metadata.get("notification_type") or "")
        purpose = purpose if purpose in PURPOSES else (QUIET if old_type == "explore" else
                                                       "event_start" if old_type == "notice" else "before_due")
        metadata.update({"created_by": MADE_BY, "created_by_before": "heartbeat", "thing": thing["id"],
                         "purpose": purpose, "arranged": {"at": self.clock().isoformat(), "why": _clip(why, 300)}})
        event = event_times.from_timing(thing.get("timing"), task.scheduled_at, task.recurrence) \
            if purpose == "event_start" else {}
        if event:
            metadata[event_times.EVENT] = event
        payload = dict(task.task_payload or {}, notify_user=purpose != QUIET)
        self.scheduler.update_task(task.id, metadata=metadata, task_payload=payload)
        self._log(thing["id"], f"An old reminder put to it ({PURPOSES[purpose]}): {task.title}", notification=task.id)
        return {"ok": True, "id": task.id, "thing": thing["id"], "purpose": purpose}

    def offered(self, task_id: str) -> None:
        """An old reminder given and not arranged: given again next time - at most ARRANGE_OFFERED times, then left
        as it was (told at its time, read again first)."""
        store = getattr(self.scheduler, "store", None)
        task = store.get(str(task_id or "")) if store is not None else None
        if task is None:
            return
        metadata = dict(task.metadata or {})
        metadata["arrange_offered"] = int(metadata.get("arrange_offered") or 0) + 1
        if metadata["arrange_offered"] >= ARRANGE_OFFERED:
            metadata.pop(TO_ARRANGE, None)
        self.scheduler.update_task(task.id, metadata=metadata)

    # -- an event's time gone by -------------------------------------------------------------------------------------
    def tidy(self, now: Optional[datetime] = None) -> List[str]:
        """AN EVENT'S TIME GONE BY, JUDGED ONCE BY THE WORK STEP (the user, 2026-12-03: "判断一次" - code closes nothing:
        a meeting of several days, work after it, a weekly one not said to repeat): a thing going on whose event has
        ended (its end, or its start and EVENT_HOURS) and that does not repeat - woken once, the work step told, to say
        whether it is done or what is left. The ids woken."""
        now = now or self.clock()
        woken = []
        for thing in self.things.active(("open", "waiting")):
            timing = thing.get("timing") if isinstance(thing.get("timing"), dict) else {}
            if not timing.get("starts") or timing.get("repeat"):
                continue
            starts = _moment(timing.get("starts"))
            ends = _moment(timing.get("ends")) or (starts + timedelta(hours=EVENT_HOURS) if starts else None)
            guess = _moment(timing.get("ends_guess"))
            if not timing.get("ends") and ends is not None and guess is not None:
                ends = max(ends, guess)                   # a guess never has it judged sooner, only later
            if ends is None or ends > now or timing.get("over_told") == timing.get("starts"):
                continue
            # Once for this time: a time moved later is judged again when it too has passed.
            self.things.update(thing["id"], timing=dict(timing, over_told=timing.get("starts")))
            self.things.wake(thing["id"], f"{EVENT_OVER}: it was on {starts.astimezone():%Y-%m-%d %H:%M}"
                             + (f" till {ends.astimezone():%Y-%m-%d %H:%M}" if timing.get("ends") else "")
                             + ". Judge it: done, or what is still left (several days, something to do after it, it "
                               "repeats).", by="code: its event's time has passed", open_it=False)
            woken.append(thing["id"])
        return woken


__all__ = ["ThingNotices", "PURPOSES", "QUIET", "MADE_BY", "timing_given", "TIMING_KEYS", "EVENT_HOURS", "EVENT_OVER"]
