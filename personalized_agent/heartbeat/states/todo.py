"""The next steps on a piece of work, kept between rounds.

Only the TOP of what the user sees carries a list: a project, or a task
that is in no project. A task inside a project is a part of something the
project already describes, and two lists for one piece of work would be
two answers to "what is next" that disagree.

The list is the model's, and the user's as well. The model writes it each
time it describes the work; the user may add a step, delete one, or mark
one finished in between, and what they changed is shown to the next call
once - which follows it where it can and says so where it does not. So the list lives
in the work's own description, `described["todo"]`, and the user's edits
since the last answer in `described["todo_changes"]`.

ONE WRITER FOR THESE KEYS. A round holds its tasks in memory for minutes
and saves them as it goes, and the user's edits arrive through the page
in between. Had the round's save written its own copy of the list, an
edit made while a round ran would be undone by the next save without
anyone noticing - so every save carries forward whatever the row has for
these keys (`carried`), and only `change` writes them, under one lock.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

log = logging.getLogger(__name__)

#: What a description holds about its next steps. Written only by `change`.
KEYS = ("todo", "todo_changes", "todo_note", "todo_at", "todo_asking", "todo_log", "plan_due")

#: How long one step may be. A step is a line, not a paragraph.
LONGEST = 300

#: Held while a row's description is read and written back, by `change`
#: and by the saves that carry these keys forward - so the two cannot
#: interleave and drop an edit between a read and a write.
LOCK = threading.RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _same(text: Any) -> str:
    """A step as it is matched: its words, not its spacing or capitals."""
    return " ".join(str(text or "").split()).casefold()


def _clean(text: Any) -> str:
    return " ".join(str(text or "").split())[:LONGEST]


def items(described: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The steps a description holds, each with an id and its text."""
    out: List[Dict[str, Any]] = []
    for one in (described or {}).get("todo") or []:
        if isinstance(one, dict) and _clean(one.get("text")):
            out.append(dict(one))
    return out


#: The kinds of change made since the list was last written, in the order
#: they are told: the user's - and the steps the agent heartbeat ticked,
#: each from what it saw (`ticked`), which the user may take back.
CHANGES = ("added", "removed", "finished", "agent_finished")


def changes(described: Optional[Dict[str, Any]]) -> Dict[str, List[str]]:
    """What the user added, deleted and marked finished since the last
    answer."""
    held = (described or {}).get("todo_changes") or {}
    if not isinstance(held, dict):
        held = {}
    return {kind: [_clean(one) for one in held.get(kind) or [] if _clean(one)]
            for kind in CHANGES}


def ticked(described: Dict[str, Any], which: str, why: str,
           evidence: Sequence[str] = ()) -> Dict[str, Any]:
    """The keys after THE AGENT HEARTBEAT marks a step finished, by its id -
    from what it saw the user do: ticked at once, saying so and why, and
    told to the next call that writes the list. The user may take it back
    (`unfinished`); a step the user has ticked already is left as it is."""
    steps = items(described)
    done = next((one for one in steps if str(one.get("id")) == str(which)),
                None)
    if done is None:
        raise LookupError("no such step")
    out = {key: described.get(key) for key in KEYS if key in described}
    if done.get("done"):
        return out
    done.update(done=True, done_at=_now(), done_by="agent",
                done_why=_clean(why)[:LONGEST],
                done_evidence=[str(one)[:80] for one in evidence or []][:8])
    held = changes(described)
    text = _clean(done.get("text"))
    if _same(text) not in {_same(one) for one in held["agent_finished"]}:
        held["agent_finished"].append(text)
    out["todo"] = steps
    out["todo_changes"] = held
    return out


# -- the rows -----------------------------------------------------------------
def carried(db: Any, table: str, scope: str,
            things: Sequence[Any]) -> None:
    """Each thing's description given the to-do keys its row already has.

    Called by the saves, with `LOCK` held across the read and the write
    that follows it. A thing with no row yet keeps its own - that is the
    first write of a new task, or of one made from another.
    """
    ids = [str(getattr(one, "id", "") or "") for one in things]
    ids = [one for one in ids if one]
    if db is None or not ids:
        return
    held: Dict[str, Dict[str, Any]] = {}
    try:
        for start in range(0, len(ids), 400):
            part = ids[start:start + 400]
            rows = db.query(f"SELECT id, described FROM {table} WHERE scope = ? "
                            f"AND id IN ({', '.join('?' for _ in part)})",
                            (scope, *part))
            for row in rows:
                try:
                    said = json.loads(dict(row).get("described") or "{}")
                except (TypeError, ValueError):
                    said = {}
                held[str(dict(row).get("id"))] = (
                    said if isinstance(said, dict) else {})
    except Exception:            # pragma: no cover - a read, not the save
        log.debug("could not read the to-do lists before saving",
                  exc_info=True)
        return
    for one in things:
        if str(getattr(one, "id", "")) not in held:
            continue
        stored = held[str(one.id)]
        mine = dict(getattr(one, "described", None) or {})
        for key in KEYS:
            if key in stored:
                mine[key] = stored[key]
            else:
                mine.pop(key, None)
        one.described = mine


def change(db: Any, table: str, scope: str, which: str,
           how: Callable[[Dict[str, Any]], Dict[str, Any]]
           ) -> Optional[Dict[str, Any]]:
    """Read one row's description, change its to-do keys, write it back.

    `how` is given the description as the row has it and returns the
    to-do keys it should have; a key returned as None is taken out. The
    other keys of the description are not touched. Returns the
    description written, or None when there is no such row.
    """
    if db is None:
        return None
    with LOCK:
        row = db.query_one(f"SELECT described FROM {table} "
                           f"WHERE id = ? AND scope = ?", (which, scope))
        if row is None:
            return None
        try:
            described = json.loads(dict(row).get("described") or "{}")
        except (TypeError, ValueError):
            described = {}
        if not isinstance(described, dict):
            described = {}
        for key, value in how(dict(described)).items():
            if key not in KEYS:
                continue
            if value is None:
                described.pop(key, None)
            else:
                described[key] = value
        db.execute(f"UPDATE {table} SET described = ? "
                   f"WHERE id = ? AND scope = ?",
                   (json.dumps(described), which, scope))
        return described


def drawn(described: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """What the page is sent about a list: the steps, and whether the
    user has changes the model has not seen yet."""
    held = described or {}
    return {"todo": items(held), "todo_changes": changes(held),
            "todo_note": str(held.get("todo_note") or ""),
            "todo_at": str(held.get("todo_at") or "")}


__all__ = ["KEYS", "LOCK", "CHANGES",
           "items", "changes", "ticked",
           "carried", "change",
           "drawn"]
