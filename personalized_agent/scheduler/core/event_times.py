"""AN EVENT'S OWN TIME, APART FROM ITS REMINDER'S (the user, 2026-12-11: "会议和提醒时间就分开就行，单独改时间").

A calendar entry is a notification: its `scheduled_at` is when the user is reminded. What it reminds of - a meeting from
10:00 to 11:00, reminded of at 9:50 - was not on the calendar at all: the meeting stood at 9:50, with no end. It is kept
beside, in the entry's metadata:

    "event_time": {"starts": ISO, "ends": ISO or absent, "ends_guess": true when the end is the model's guess, "why":
                   what the guess rests on}

(its "event" is another thing: whether they are going or it may only interest them.)

Neither is worked out from the other: one moved leaves the other where it is. Of a repeating entry it is ONE of its times;
the others are as many intervals away as their reminders are (`event_of`). An entry with none stands at its reminder's
time, as before: a deadline's reminder, the user's own.

AN END NOT KNOWN IS NEVER FILLED IN BY CODE; one guessed is said to be, and never takes the place of one known
(agent/things/notices.py `timing_given`).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from ...common.events.models import iso, parse_iso
from .recurrence import step

#: Where it is kept on the task.
EVENT = "event_time"
#: A thing's event and a reminder of it: the reminder at most so long after its start, and so long before - further apart,
#: the thing's time is not what the reminder is of (a class moved, its old time still on the thing).
AFTER_START, BEFORE_START = timedelta(hours=2), timedelta(days=3)
#: How far an event may stand from its reminder (`edited` takes no more): what is looked through for the events of a day.
MARGIN = timedelta(days=31)
#: A guessed end at most so long after the start.
GUESS_MOST = timedelta(hours=24)
#: What an edit that parts the two further is told.
TOO_FAR = f"the reminder and the event are more than {MARGIN.days} days apart"
#: Not given - apart from given as empty (an end taken away).
UNSET = object()


def moment_of(value: Any) -> Optional[datetime]:
    """A time with its clock; None for a date alone (a day is not a start) and for words."""
    if isinstance(value, datetime):
        return value
    text = str(value or "").strip()
    return parse_iso(text) if len(text) > 10 else None


def made(starts: Optional[datetime], ends: Optional[datetime] = None, guess: bool = False, why: str = "",
         own: bool = False) -> Dict[str, Any]:
    """As it is kept. An end not after the start is none. `own`: of one run alone, not to be moved along a repeat."""
    if starts is None:
        return {}
    out: Dict[str, Any] = {"starts": iso(starts)}
    if ends is not None and ends > starts:
        out["ends"] = iso(ends)
        if guess:
            out["ends_guess"] = True
            if why:
                out["why"] = str(why)[:300]
    if own:
        out["own"] = True
    return out


def read(kept: Any) -> Optional[Dict[str, Any]]:
    """{"starts", "ends" (or None), "ends_guess", "why"}, its times as moments; None for none."""
    if not isinstance(kept, dict):
        return None
    starts = moment_of(kept.get("starts"))
    if starts is None:
        return None
    ends = moment_of(kept.get("ends"))
    return {"starts": starts, "ends": ends if ends is not None and ends > starts else None,
            "ends_guess": bool(kept.get("ends_guess")), "why": str(kept.get("why") or "")}


def _along(rule: Dict[str, Any], event: Dict[str, Any], moment: datetime) -> Dict[str, Any]:
    """A repeating entry's event as it is at its run reminded of at `moment`: the one of its times nearest to it."""
    every = int((rule or {}).get("every_seconds") or 0)
    if every <= 0:
        return event
    times = round((moment - event["starts"]).total_seconds() / every)
    if not times:
        return event
    starts = step(rule, event["starts"], times)
    return dict(event, starts=starts,
                ends=None if event["ends"] is None else starts + (event["ends"] - event["starts"]))


def event_of(task: Any, moment: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    """What the entry reminds of, at its run reminded of at `moment` (none said: the one it stands at)."""
    kept = (task.metadata or {}).get(EVENT)
    event = read(kept)
    moment = moment or task.scheduled_at
    if event is None or moment is None or not task.recurrence or kept.get("own"):
        return event
    return _along(task.recurrence, event, moment)


def kept_of(task: Any, moment: Optional[datetime] = None, own: bool = True) -> Dict[str, Any]:
    """`event_of`, as it is kept - of that run alone."""
    event = event_of(task, moment)
    return {} if event is None else made(event["starts"], event["ends"], event["ends_guess"], event["why"], own=own)


def shown_at(task: Any) -> Optional[datetime]:
    """Where the entry stands on the calendar: its event's start, else its reminder's time."""
    event = event_of(task)
    return event["starts"] if event is not None else task.scheduled_at


def from_timing(timing: Any, reminder: Optional[datetime], rule: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """A thing's time (agent/things/notices.py `timing`) as the event of its notification at `reminder`; {} when the thing
    has no start with a clock, or the two are too far apart to be of one another."""
    timing = timing if isinstance(timing, dict) else {}
    starts = moment_of(timing.get("starts"))
    if starts is None or reminder is None:
        return {}
    known = moment_of(timing.get("ends"))
    event = {"starts": starts, "ends": known or moment_of(timing.get("ends_guess")), "ends_guess": known is None,
             "why": str(timing.get("ends_why") or "")}
    if rule:
        event = _along(rule, event, reminder)
    if not reminder - AFTER_START <= event["starts"] <= reminder + BEFORE_START:
        return {}
    return made(event["starts"], event["ends"], event["ends_guess"], event["why"])


def margin_of(rule: Optional[Dict[str, Any]]) -> timedelta:
    """As MARGIN, for a repeating one: its event is the nearest to its reminder (`_along`), so within its interval; two
    days at least, for one of its times moved alone."""
    return max(timedelta(days=2), min(MARGIN, timedelta(seconds=int((rule or {}).get("every_seconds") or 0))))


def too_far(event: Optional[Dict[str, Any]], reminder: Optional[datetime]) -> bool:
    return event is not None and reminder is not None and abs(event["starts"] - reminder) > MARGIN


def edited(event: Optional[Dict[str, Any]], starts: Any = UNSET, ends: Any = UNSET) -> Dict[str, Any]:
    """THE USER'S EDIT OF AN EVENT'S TIME, as it is kept: what is not given stays - an end not given keeps the event's
    length as its start moves; one given is known, no guess; one given empty is taken away. ValueError, in words the user
    reads, when it cannot be."""
    begins = event["starts"] if event else None
    finishes = event["ends"] if event else None
    guess, why = bool(event and event["ends_guess"]), event["why"] if event else ""
    if starts is not UNSET:
        wanted = moment_of(starts)
        if wanted is None:
            raise ValueError("an event's start must be a date and a time")
        if finishes is not None and begins is not None:
            finishes += wanted - begins
        begins = wanted
    if ends is not UNSET:
        finishes, guess, why = (moment_of(ends) if ends not in (None, "") else None), False, ""
        if ends not in (None, "") and finishes is None:
            raise ValueError("an event's end must be a date and a time")
    if begins is None:
        raise ValueError("an event's end needs its start")
    if finishes is not None and finishes <= begins:
        raise ValueError("the event ends before it starts")
    return made(begins, finishes, guess, why)


__all__ = ["EVENT", "MARGIN", "TOO_FAR", "margin_of", "too_far", "GUESS_MOST", "UNSET", "moment_of", "made", "read", "event_of", "kept_of", "shown_at",
           "from_timing", "edited"]
