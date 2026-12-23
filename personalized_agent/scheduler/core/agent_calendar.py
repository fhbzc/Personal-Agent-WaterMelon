"""THE USER'S CALENDAR, KEPT BY THE AGENT - READ, ADDED TO, CLOSED, NEVER DELETED (the user, 2026-11-23: "我有calender,
calender 在heartbeat的notification上有。这么来说，我的work agent是不是允许close calender event (或者chat之类的), 不能直接
删，只能close, 这样可以时刻maintain自己的calender (所有的calender都以自己的为准)").

The application's own calendar - the scheduler's events (scheduler/storage/store.py), what the heartbeat's
notifications read and the Calendar page shows - is the truth. Its three tools, for the chat (agent/core/tools.py),
the work sessions and the small batch (agent/work/tools.py):

  calendar_read   the events in a time range: title, start and end, where, people, its id, open or closed;
  calendar_add    a new event, the agent's own - the same path as the chat's scheduling (`schedule_task`);
  calendar_close  closed - cancelled, done, or no longer so - with why: it stays on the calendar, struck through,
                  is not reminded about (only what is pending runs), and the user can open it again
                  (Scheduler.close / reopen). Nothing is ever deleted from here.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from . import event_times
from ...common.record_sources import SOURCE_LINK_WORDS, SOURCES_WORDS

#: Of one repeating event, at most so many of its times in one read: of those told the newest, of those to come the next.
MOST_OF_ONE, MOST_AHEAD = 20, 15
#: How an event is closed.
CLOSE_HOW = ("cancelled", "done", "no longer so")
#: Read when no range is given: from a day back to so many days ahead; at most so many events.
BACK_DAYS, AHEAD_DAYS, MOST = 1, 14, 80
#: The states an event can be closed from (pending - waiting at its time - or disabled by the user).
OPEN_STATES = ("pending", "disabled")

#: The rule every prompt that has these tools is told (the user, 2026-11-23: "所有的calender都以自己的为准").
RULE = ("THE USER'S CALENDAR HERE IS THE TRUTH: read it (calendar_read) to find free times; keep it up to date - add "
        "what is agreed (calendar_add), close what no longer holds (calendar_close, with why); never delete.")

READ_WORDS = ("THE USER'S OWN CALENDAR - this application's, the one their reminders come from: the truth for their "
              "time. The events in a time range (local times, YYYY-MM-DD or YYYY-MM-DD HH:MM; none: from yesterday to "
              "two weeks ahead), each with its id, title, start and end (one said to be a guess is not known), when "
              "it reminds them if that is another time, where, people, and whether it is open or "
              "closed (and why). Read it to find free times before proposing one.")
ADD_WORDS = ("A NEW EVENT ON THE USER'S OWN CALENDAR - what was agreed: a meeting settled, a time they set. The same "
             "calendar their reminders come from; it only notifies. Title and description written for the user. "
             "'at_local' as the clock shows it (YYYY-MM-DD HH:MM) and 'zone' whose clock (\"user\" for theirs, or a "
             "place's Region/City); 'notify': 'notify' to remind them at its time, 'silent' to only keep it there. "
             "Something like it already there is said, not added twice.")
CLOSE_WORDS = ("CLOSE AN EVENT ON THE USER'S OWN CALENDAR that no longer holds - 'how': cancelled (called off), done, "
               "or no longer so (moved, replaced, untrue) - and 'why', which the calendar shows. It is NEVER deleted: "
               "it stays there struck through, is not reminded about, and the user can open it again. Its id from "
               "calendar_read.")

READ_SCHEMA = {"type": "object", "properties": {
    "start": {"type": "string", "description": "from, local: YYYY-MM-DD or YYYY-MM-DD HH:MM"},
    "end": {"type": "string", "description": "to, local: YYYY-MM-DD or YYYY-MM-DD HH:MM"},
    "closed": {"type": "boolean", "description": "the closed ones too (default true)"}}, "required": []}
ADD_SCHEMA = {"type": "object", "properties": {
    "title": {"type": "string"}, "description": {"type": "string", "description": "what it is, for the user"},
    "at_local": {"type": "string", "description": "YYYY-MM-DD HH:MM as the clock of 'zone' shows it"},
    "zone": {"type": "string", "description": "\"user\", or a place's Region/City"},
    "ends_local": {"type": "string", "description": "when it ends, on the same clock (optional)"},
    "notify": {"type": "string", "enum": ["silent", "notify"]},
    "place": {"type": "string", "description": "where, as it was given (optional)"},
    "people": {"type": "string", "description": "who it is with (optional)"},
    "rationale": {"type": "string", "description": "why it is added - what was agreed, and where"},
    "even_so": {"type": "boolean", "description": "true only when told something like it is there and it is "
                                                  "NOT the same thing"},
    "sources": {"type": "array", "items": {"type": "string"}, "description": SOURCES_WORDS},
    "source_link": {"type": "string", "description": SOURCE_LINK_WORDS}},
    "required": ["title", "description", "at_local", "zone", "notify"]}
CLOSE_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "the event's id, from calendar_read"},
    "how": {"type": "string", "enum": list(CLOSE_HOW)},
    "why": {"type": "string", "description": "why it no longer holds - shown on the calendar"}},
    "required": ["id", "how", "why"]}


def _clip(value: Any, most: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= most else text[:most - 1] + "…"


def _local(moment: Optional[datetime]) -> str:
    from ...common.times import shown
    return shown(moment)


def _moment(text: Any, end_of_day: bool = False) -> Optional[datetime]:
    """A local time the agent gives - YYYY-MM-DD or YYYY-MM-DD HH:MM, on this computer's clock (or with an offset)."""
    said = str(text or "").strip().replace("T", " ")
    if not said:
        return None
    try:
        moment = datetime.fromisoformat(said)
    except ValueError:
        return None
    if len(said) <= 10 and end_of_day:
        moment = moment.replace(hour=23, minute=59, second=59)
    if moment.tzinfo is None:
        moment = moment.astimezone()                 # this computer's own clock
    return moment.astimezone(timezone.utc)


def state_of(task: Any) -> str:
    """"open" - waiting at its time; "closed" - closed or cancelled; else what became of it (told, failed)."""
    status = str(getattr(task, "status", "") or "")
    if status == "pending":
        return "open"
    if status == "disabled":
        return "open, disabled by the user (not reminded)"
    if status in ("closed", "cancelled"):
        return "closed"
    return {"completed": "told already", "running": "being told now"}.get(status, status)


def event_view(task: Any) -> Dict[str, Any]:
    """ONE EVENT AS THE AGENT IS GIVEN IT."""
    metadata = task.metadata if isinstance(task.metadata, dict) else {}
    details = metadata.get("details") if isinstance(metadata.get("details"), dict) else {}
    # ITS OWN TIME, ITS REMINDER'S BESIDE IT (event_times.py; the user, 2026-12-11) - an end guessed said to be.
    event = event_times.event_of(task)
    end = _local(event["ends"]) if event and event["ends"] else ""
    if end and event["ends_guess"]:
        end += " - a guess, not known" + (f": {_clip(event['why'], 200)}" if event["why"] else "")
    out: Dict[str, Any] = {
        "id": task.id, "title": _clip(task.title, 200), "start": _local(event_times.shown_at(task)),
        "end": end or _clip(details.get("ends") or details.get("end") or details.get("ends_at") or "", 40),
        "reminds_at": _local(task.scheduled_at) if event else "",
        "where": _clip(details.get("place") or details.get("location") or details.get("where") or "", 200),
        "people": _clip(details.get("people") or details.get("with") or "", 300),
        "state": state_of(task), "notifies": bool((task.task_payload or {}).get("notify_user", True)),
        "what": _clip((task.task_payload or {}).get("message") or task.description, 300)}
    if task.recurrence:
        from .recurrence import describe
        out["repeats"] = describe(task.recurrence)
    if out["state"] == "closed":
        kind = "closed" if task.status == "closed" else "cancelled"
        out["closed"] = {"how": str(metadata.get("closed_how") or ("cancelled" if kind == "cancelled" else "done")),
                         "why": _clip(metadata.get(f"{kind}_reason"), 300), "by": str(metadata.get(f"{kind}_by") or ""),
                         "at": str(metadata.get(f"{kind}_at") or "")[:16]}
    return {key: value for key, value in out.items() if value not in ("", None)}


def events_between(store: Any, start: datetime, end: datetime, limit: int = 5000) -> List[Any]:
    """THE EVENTS FROM `start` TO `end`, A REPEATING ONE AT EACH OF ITS TIMES (the user, 2026-12-11: today's weekly meeting
    was not there for the agent once its reminder had come - the row says its next run only - and the time read as free):
    each a task as it is at that time, oldest first; one already told stays, "told already". By the events' own times
    (event_times.py): a reminder of the evening before is found with its event's day."""
    from . import series
    out = [task for task in store.list(start=start - event_times.MARGIN, end=end + event_times.MARGIN, limit=limit)
           if not (task.recurrence and task.execution_type == "notification" and task.status in series.LIVE)
           and start <= event_times.shown_at(task) <= end]
    for task in series.repeating(store, start):
        ahead = [one for _index, one, _entry in series.ahead_between(task, start, end)][:MOST_AHEAD]
        told = series.told_between(task, start, end)
        out.extend([*told[-(MOST_OF_ONE - len(ahead)):], *ahead])
    return sorted(out, key=event_times.shown_at)


def read(scheduler: Any, args: Optional[Dict[str, Any]] = None, now: Optional[datetime] = None) -> Dict[str, Any]:
    """calendar_read: {"from", "to", "events": [...], "rule"} - the events in the range, oldest first."""
    args = args if isinstance(args, dict) else {}
    store = getattr(scheduler, "store", None)
    if store is None:
        return {"error": "there is no calendar here"}
    now = now or datetime.now(timezone.utc)
    start = _moment(args.get("start")) or now - timedelta(days=BACK_DAYS)
    end = _moment(args.get("end"), end_of_day=True) or now + timedelta(days=AHEAD_DAYS)
    if end < start:
        return {"error": "the end is before the start"}
    try:
        rows = events_between(store, start, end)
    except Exception as exc:
        return {"error": f"the calendar could not be read ({type(exc).__name__})"}
    closed_too = args.get("closed") is not False
    events = [event_view(task) for task in rows if task.execution_type == "notification"
              and (closed_too or state_of(task) != "closed")]
    return {"from": _local(start), "to": _local(end), "events": events[:MOST],
            **({"more": len(events) - MOST} if len(events) > MOST else {}), "rule": RULE}


def add(schedule: Optional[Callable[[Dict[str, Any]], Any]], scheduler: Any, args: Dict[str, Any],
        by: str = "") -> Dict[str, Any]:
    """calendar_add: through the chat's own `schedule_task` (`schedule(args)`), the same checks and the same calendar -
    with who added it, and its end and people kept in its details."""
    if schedule is None:
        return {"error": "nothing can be put on the calendar from here"}
    args = dict(args) if isinstance(args, dict) else {}
    people, ends = _clip(args.pop("people", ""), 300), _clip(args.pop("ends_local", ""), 40)
    if by:
        args["rationale"] = " ".join(filter(None, [f"Added by {by}.", str(args.get("rationale") or "").strip()]))
    said = schedule(args)
    ident = str((said or {}).get("task_id") or "") if isinstance(said, dict) else ""
    store = getattr(scheduler, "store", None)
    if ident and store is not None and (people or ends or by):
        task = store.get(ident)
        if task is not None:
            metadata = dict(task.metadata or {})
            details = dict(metadata.get("details") or {})
            details.update({key: value for key, value in (("people", people), ("ends", ends)) if value})
            if details:
                metadata["details"] = details
            if by:
                metadata["added_by"] = by
            store.update(ident, metadata=metadata)
    return said if isinstance(said, dict) else {"error": "it could not be added"}


def close(scheduler: Any, args: Dict[str, Any], by: str) -> Dict[str, Any]:
    """calendar_close: closed with how and why - never deleted."""
    args = args if isinstance(args, dict) else {}
    ident = str(args.get("id") or args.get("task_id") or "").strip()
    how = str(args.get("how") or "").strip().lower()
    why = " ".join(str(args.get("why") or "").split())
    store = getattr(scheduler, "store", None)
    if store is None or not hasattr(scheduler, "close"):
        return {"error": "there is no calendar here"}
    if how not in CLOSE_HOW:
        return {"error": f"how: one of {', '.join(CLOSE_HOW)}"}
    if not why:
        return {"error": "say why it no longer holds: the calendar shows it"}
    task = store.get(ident) if ident else None
    if task is None:
        return {"error": f"no event {ident!r} on the calendar - calendar_read gives their ids"}
    if state_of(task) == "closed":
        return {"error": "it is closed already", "event": event_view(task)}
    if task.status not in OPEN_STATES:
        return {"error": f"it is {state_of(task)}: there is nothing left to close"}
    closed = scheduler.close(ident, how=how, why=why[:1000], by=by or "the agent")
    if closed is None:
        return {"error": "it could not be closed"}
    return {"closed": True, "event": event_view(closed),
            "said": "Closed - it stays on the calendar, struck through, and is not reminded about; the user can open "
                    "it again."}


__all__ = ["CLOSE_HOW", "RULE", "READ_WORDS", "ADD_WORDS", "CLOSE_WORDS", "READ_SCHEMA", "ADD_SCHEMA", "CLOSE_SCHEMA",
           "read", "add", "close", "event_view", "events_between", "state_of"]
