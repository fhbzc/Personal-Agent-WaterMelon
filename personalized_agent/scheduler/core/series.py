"""One occurrence of a repeating task, changed without changing the rest.

A calendar shows a repeating task as many blocks, and the user expects to be
able to act on one of them - to delete Thursday's without deleting Thursday's
forever. That is the "this event / all events" choice every calendar asks, and
it needs somewhere to record the answer, because the blocks themselves are not
stored (section 52.3: a repeating task is one row).

So the row carries two things beyond its rule:

**A series anchor.** ``scheduled_at`` was doing two jobs - marking where the
next run happens *and* anchoring the grid every later occurrence is computed
from. Those agree until one occurrence is moved, at which point moving
Thursday to Friday drags every following week onto Fridays too. The anchor
separates them: the grid is ``anchor + index x interval`` and never moves,
while ``scheduled_at`` says when the next run actually happens.

**Overrides, by occurrence index.** One entry per occurrence the user has
touched:

    {"skipped": true}                  deleted, this one only
    {"scheduled_at": "...", ...}       moved, or retitled, this one only

An override is deliberately sparse - it holds what was changed and nothing
else, so a later edit to the series title still reaches an occurrence whose
time was moved. Overriding by copying the whole block would freeze it at the
moment it was touched, which is the bug that makes calendars show a stale
title on one week of a series.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from ...common.events.models import iso, parse_iso
from .event_times import EVENT, MARGIN, event_of, kept_of, made, margin_of, read, shown_at
from .recurrence import step

log = logging.getLogger(__name__)

#: Where the grid starts, and what has been changed one occurrence at a time.
SERIES_ANCHOR = "series_anchor"
OVERRIDES = "occurrence_overrides"

#: Which of the two things the user meant by acting on a block.
THIS_OCCURRENCE = "this"
WHOLE_SERIES = "all"
SCOPES = (THIS_OCCURRENCE, WHOLE_SERIES)

#: Fields an override may carry. Anything else belongs to the series: an
#: occurrence is a time, not a separate task, and letting it diverge further
#: would make "all events" unable to reach it.
OVERRIDABLE = ("scheduled_at", "title", "description", EVENT)


def parse_block_id(raw: Any) -> Tuple[str, Optional[int]]:
    """Split ``task_123#7`` into the row that owns it and which run it is.

    A block with no index is the live row itself, which is why the index is
    ``None`` rather than zero - "no particular occurrence" and "occurrence
    zero" are different things.
    """
    text = str(raw or "")
    if "#" not in text:
        return text, None
    task_id, _, suffix = text.partition("#")
    try:
        return task_id, int(suffix)
    except ValueError:
        return task_id, None


def interval_of(task: Any) -> Optional[timedelta]:
    rule = task.recurrence or {}
    seconds = rule.get("every_seconds")
    if not seconds:
        return None
    return timedelta(seconds=int(seconds))


def anchor_of(task: Any) -> Optional[datetime]:
    """Where occurrence zero sits.

    Derived for a task made before anchors existed, or one whose anchor was
    lost: the grid it has been running on is ``scheduled_at`` minus the runs
    behind it. That reconstructs the original grid exactly as long as no
    occurrence has been moved, which is true of every task that predates this.
    """
    stored = parse_iso((task.metadata or {}).get(SERIES_ANCHOR))
    if stored is not None:
        return stored
    interval = interval_of(task)
    if interval is None or task.scheduled_at is None:
        return task.scheduled_at
    return step(task.recurrence, task.scheduled_at, -int(task.runs or 0))


def grid_moment(task: Any, index: int) -> Optional[datetime]:
    """When occurrence ``index`` falls, before any override is applied."""
    anchor = anchor_of(task)
    interval = interval_of(task)
    if anchor is None:
        return None
    if interval is None:
        return anchor if index == 0 else None
    # On the clock of the repeat's zone for whole days (recurrence.step).
    return step(task.recurrence, anchor, index)


def overrides_of(task: Any) -> Dict[str, Dict[str, Any]]:
    raw = (task.metadata or {}).get(OVERRIDES)
    return dict(raw) if isinstance(raw, dict) else {}


def override_for(task: Any, index: int) -> Dict[str, Any]:
    entry = overrides_of(task).get(str(index))
    return dict(entry) if isinstance(entry, dict) else {}


def is_skipped(task: Any, index: int) -> bool:
    return bool(override_for(task, index).get("skipped"))


def with_override(task: Any, index: int, changes: Dict[str, Any]) -> Dict[str, Any]:
    """The task's metadata with one occurrence's override merged in.

    Returns metadata rather than writing it, so the caller decides whether this
    is a store update, and so nothing is half-applied if it refuses.
    """
    metadata = dict(task.metadata or {})
    # Record the anchor the moment anything is overridden. After this the grid
    # must not be re-derived from scheduled_at, because scheduled_at may be
    # about to move off it.
    if SERIES_ANCHOR not in metadata:
        anchor = anchor_of(task)
        if anchor is not None:
            metadata[SERIES_ANCHOR] = iso(anchor)
    overrides = dict(overrides_of(task))
    entry = dict(overrides.get(str(index)) or {})
    entry.update(changes)
    overrides[str(index)] = entry
    metadata[OVERRIDES] = overrides
    return metadata


def skip(task: Any, index: int) -> Dict[str, Any]:
    """Metadata with one occurrence removed - "delete this event"."""
    return with_override(task, index, {"skipped": True})


def apply_override(block: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Lay one occurrence's changes over the series' own fields."""
    for key in OVERRIDABLE:
        if key in override and override[key]:
            block[key] = override[key]
    if override:
        block["overridden"] = True
    return block


def next_unskipped(task: Any, index: int, limit: int = 500) -> Tuple[int, Optional[datetime]]:
    """The first occurrence at or after ``index`` the user has not deleted.

    Used when the series has to move past a skipped run: the row cannot simply
    advance by one, because the user may have deleted several in a row and the
    scheduler would then stop on one that is not supposed to happen.
    """
    interval = interval_of(task)
    if interval is None:
        return index, grid_moment(task, index)
    count = (task.recurrence or {}).get("count")
    until = parse_iso((task.recurrence or {}).get("until")) \
        if isinstance((task.recurrence or {}).get("until"), str) \
        else (task.recurrence or {}).get("until")
    for step in range(limit):
        candidate = index + step
        if count is not None and candidate >= int(count):
            return candidate, None
        moment = grid_moment(task, candidate)
        if moment is None:
            return candidate, None
        if until is not None and moment > until:
            return candidate, None
        if not is_skipped(task, candidate):
            entry = override_for(task, candidate)
            moved = parse_iso(entry.get("scheduled_at"))
            return candidate, moved or moment
    return index, None


def next_on_grid(task: Any, index: int, now: datetime) -> Tuple[int, Optional[datetime]]:
    """THE NEXT RUN AFTER ONE HAS RUN, ON THE SERIES' GRID (the user, 2026-12-03: "能不能用google calender的organize
    方法"; a side agent found, and a run proved, that the next run was stepped from the last time only - a run deleted
    "only this one" ran all the same, and one run moved dragged every later one with it): the first occurrence at or
    after `index` not deleted, at its own time if it was moved, and still ahead of `now` - those missed while the
    application was closed are passed over, as `recurrence.next_occurrence` does. (index, None) when none is left."""
    interval = interval_of(task)
    moment = grid_moment(task, index)
    if interval is not None and moment is not None and moment < now:
        index += max(0, int((now - moment).total_seconds() // interval.total_seconds()) - 1)
    for _ in range(1000):
        index, moment = next_unskipped(task, index)
        if moment is None or moment > now:
            return index, moment
        index += 1
    return index, None


def this_run(task: Any) -> Any:
    """THE TASK AS THIS RUN TELLS IT: an occurrence given its own title or words ("only this one") is told with them -
    before, only the calendar showed them and the notification went out with the series' own."""
    if not task.recurrence:
        return task
    entry = override_for(task, int(task.runs or 0))
    if not (entry.get("title") or entry.get("description")):
        return task
    import dataclasses
    payload = dict(task.task_payload or {})
    if entry.get("description"):
        payload["message"] = entry["description"]
    return dataclasses.replace(task, title=entry.get("title") or task.title,
                               description=entry.get("description") or task.description, task_payload=payload)


def event_now(task: Any) -> Optional[Dict[str, Any]]:
    """The event of the run now waiting or being told (event_times.py `event_of`) - its own, if that one alone was moved."""
    entry = override_for(task, int(task.runs or 0)) if task.recurrence else {}
    return read(entry.get(EVENT)) or event_of(task)


#: THE TIMES ALREADY TOLD (the user, 2026-12-11: a weekly meeting was gone from the calendar the minute its reminder
#: came, ten minutes before it began): each run of a repeating event kept in its metadata as it is told - its time, and
#: its own title or words if it had them - so the calendar keeps it on its day, as it keeps a one-off. Kept as they
#: were, not worked out from the rule: a later edit of the time or the repeat does not move what is past, and a run
#: missed while the application was closed is not said to have been told. The newest so many.
TOLD = "told"
TOLD_KEPT = 60
#: A repeating event in these states still comes: drawn at each of its times to come.
LIVE = ("pending", "running", "disabled")


def told_of(task: Any) -> List[Dict[str, Any]]:
    """The runs already told, oldest first: {"at", its event's time if it has one (event_times.py), and its own "title" and
    "description" if it had them}. Of an event that ran before they were kept, its last one, by when it last ran."""
    kept = (task.metadata or {}).get(TOLD)
    if isinstance(kept, list):
        out = [dict(one, at=parse_iso(one.get("at"))) for one in kept if isinstance(one, dict)]
        return sorted((one for one in out if one["at"] is not None), key=lambda one: one["at"])
    index, interval = int(task.runs or 0) - 1, interval_of(task)
    if index < 0 or interval is None or task.last_run_at is None:
        return []
    entry = override_for(task, index)
    moment = parse_iso(entry.get("scheduled_at")) or grid_moment(task, index)
    if moment is None or entry.get("skipped") or not moment <= task.last_run_at < moment + interval:
        return []
    return [_told(task, moment, index, entry)]


def with_told(task: Any) -> List[Dict[str, Any]]:
    """What `TOLD` is once `task`'s waiting run has been told: those before it, and it."""
    index = int(task.runs or 0)
    now = _told(task, task.scheduled_at, index, override_for(task, index))
    return [dict(one, at=iso(one["at"])) for one in [*told_of(task), now]][-TOLD_KEPT:]


def _told(task: Any, moment: datetime, index: int, entry: Dict[str, Any]) -> Dict[str, Any]:
    event = entry.get(EVENT) or kept_of(task, grid_moment(task, index))
    return {"at": moment, **{key: entry[key] for key in ("title", "description") if entry.get(key)},
            **({EVENT: event} if event else {})}


def told_between(task: Any, start: datetime, end: datetime) -> List[Any]:
    """The runs told whose time on the calendar - the event's, else the reminder's - is from `start` to `end`, each as the
    task was at it. One that has ended (completed) stands in its own row at its last time: that one is not given twice."""
    runs = [_at(task, one["at"], one, status="completed") for one in told_of(task)
            if not (task.status not in LIVE and one["at"] == task.scheduled_at)]
    return [one for one in runs if start <= shown_at(one) <= end]


def ahead_between(task: Any, start: datetime, end: datetime, limit: int = 400) -> List[Tuple[int, Any, Dict[str, Any]]]:
    """The runs still to come whose time on the calendar is from `start` to `end`: (index, the task as it is at that run,
    what was changed of that one alone). One deleted alone is left out."""
    from .recurrence import occurrences
    anchor = anchor_of(task)
    if anchor is None or task.status not in LIVE:
        return []
    out, margin = [], margin_of(task.recurrence)       # one moved into the window, or reminded of outside it
    for index, moment in occurrences(task.recurrence, anchor, 0, start - margin, end + margin, limit=limit):
        entry = override_for(task, index)
        if index < int(task.runs or 0) or entry.get("skipped"):
            continue
        run = _at(task, parse_iso(entry.get("scheduled_at")) or moment,
                  dict(entry, **{EVENT: entry.get(EVENT) or kept_of(task, moment)}))
        if start <= shown_at(run) <= end:
            out.append((index, run, entry))
    return out


def repeating(store: Any, start: datetime) -> List[Any]:
    """The repeating events that may have a run from `start` on, to come or told: those that still come, wherever their
    next run is, and those ended or closed since."""
    found: Dict[str, Any] = {}
    for rows in [store.list(status=status, limit=1000) for status in LIVE] + [store.list(start=start - MARGIN, limit=2000)]:
        for task in rows:
            if task.recurrence and task.execution_type == "notification":
                found.setdefault(task.id, task)
    return list(found.values())


def _at(task: Any, moment: datetime, entry: Dict[str, Any], status: str = "") -> Any:
    """The task as it is at one of its runs: that run's time and its event's, and its own title and words if it has them."""
    import dataclasses
    event = read(entry.get(EVENT))
    metadata = {key: value for key, value in (task.metadata or {}).items() if key != EVENT}
    if event is not None:
        metadata[EVENT] = made(event["starts"], event["ends"], event["ends_guess"], event["why"], own=True)
    payload = dict(task.task_payload or {})
    if entry.get("description"):
        payload["message"] = entry["description"]
    return dataclasses.replace(task, scheduled_at=moment, title=entry.get("title") or task.title, task_payload=payload,
                               description=entry.get("description") or task.description, status=status or task.status,
                               metadata=metadata)


#: "This and the ones after" - the third choice every calendar offers, beside "this one" and "all".
FOLLOWING = "following"


__all__ = ["SERIES_ANCHOR", "OVERRIDES", "THIS_OCCURRENCE", "WHOLE_SERIES", "SCOPES", "FOLLOWING",
           "OVERRIDABLE", "parse_block_id", "interval_of", "anchor_of", "grid_moment",
           "overrides_of", "override_for", "is_skipped", "with_override", "skip",
           "apply_override", "next_unskipped", "next_on_grid", "this_run",
           "EVENT", "event_now", "TOLD", "LIVE", "told_of", "with_told", "told_between", "ahead_between", "repeating"]
