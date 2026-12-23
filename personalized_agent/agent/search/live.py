"""THE THINGS, THE CONTACTS AND THE ITEMS, READ FROM THEIR OWN TABLES AT EACH SEARCH (the user, 2026-11-28: "为什么不直接查
原表呢") - not copied into the search's own index, so none is a minute late, none changed and found as it was, and none
let go after KEEP_DAYS (a thing waiting two months, a contact not seen in two months). Few enough to read whole.

Each as the index keeps a document: its id, kind, when, source, people, tags and text - a thing's and an item's title
first (counted twice). And what a search may SHOW of each (`extras`, the tool's `show`): a thing's works with their
instructions' links, its log, its items; a contact's card.

AND THE LINKS (overlay.py; the user, 2026-12-14: "建立一个新的entity, 里面可以link to 其它entity"): each its title and
description, its members given with it ("links").

AND THE CALENDAR'S REMINDERS (the user, 2026-12-15: "日历提醒不进索引； 这个可以做进去"; kind "reminder"): each entry of the
user's own calendar - its title, message, notes, when, where, with whom and its state (tag status: open, done or
closed) - read from scheduled_tasks at each search like the rest, so one changed, told, closed or deleted is found as
it is now, and every one kept before is found from the first search.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Dict, List, Optional, Sequence
from ...common.times import shown as time_shown

log = logging.getLogger(__name__)

#: What `show` may ask for, by kind.
SHOWN = {"thing": ("works", "log", "items"), "person": ("card",)}
#: The found ones given what `show` asks for, at most; a thing's log entries and items, at most.
SHOWN_MOST, LOG_MOST, ITEMS_MOST = 5, 5, 8


def _loads(text: Any, default: Any) -> Any:
    try:
        said = json.loads(text) if text else default
    except (TypeError, ValueError):
        return default
    return said if isinstance(said, type(default)) else default


def _ids(who: Any) -> List[str]:
    return [str(one.get("id")) for one in _loads(who, []) if isinstance(one, dict) and one.get("id")]


def thing_doc(row: Dict[str, Any]) -> Dict[str, Any]:
    waits = _loads(row.get("waiting"), {})
    names = " ".join(str(one.get("name") or "") for one in _loads(row.get("who"), []) if isinstance(one, dict))
    return {"id": row["id"], "kind": "thing", "at": str(row.get("updated_at") or ""),
            "source": f"{row.get('status') or ''} {row.get('type') or ''}".strip(),
            "tags": {"status": row.get("status") or "", "type": row.get("type") or "", "class": row.get("class") or ""},
            "people": _ids(row.get("who")),
            "text": f"{row.get('title') or ''}\n{row.get('why') or ''}\n{row.get('instruction') or ''}\n"
                    f"{waits.get('for') or ''} {waits.get('from') or ''} {names}".strip()}


def person_doc(row: Dict[str, Any]) -> Dict[str, Any]:
    names = " ".join(str(one) for one in _loads(row.get("aliases"), []))
    ties = " ".join(str(one) for one in _loads(row.get("relationships"), []))
    # WHAT THEY KNOW AND THEIR TAGS, FOUND BY TOO (the user, 2026-12-16: "好的" - one who knows robots was not found by
    # "ROS2"): each wording of what they know (shown or only inferred) and each tag.
    knows = " ".join(str(one.get("what") or "") for one in _loads(row.get("knows"), []) if isinstance(one, dict))
    tags = " ".join(str(one) for one in _loads(row.get("tags"), []) if isinstance(one, str))
    return {"id": row["id"], "kind": "person", "at": str(row.get("updated_at") or ""), "source": "contacts",
            "people": [row["id"]],
            "text": f"{row.get('name') or ''} {names}\n{row.get('summary') or ''}\n{row.get('recent') or ''}\n"
                    f"{ties} {row.get('org') or ''} {row.get('role') or ''}\n{knows}\n{tags}".strip()}


def item_doc(row: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": row["id"], "kind": "item", "at": str(row.get("seen_at") or row.get("created_at") or ""),
            "source": f"{row.get('kind') or ''} {row.get('type') or ''}".strip(),
            "tags": {"item_kind": row.get("kind") or "", "type": row.get("type") or "",
                     "state": row.get("state_id") or "", "thing": row.get("thing_id") or ""},
            "people": _ids(row.get("who")),
            "text": f"{row.get('text') or ''}\n{row.get('quote') or ''}\n{row.get('condition') or ''}".strip()}


#: A CALENDAR REMINDER'S STATUS for the search (the user, 2026-12-15: "日历提醒不进索引； 这个可以做进去"): open - waiting at
#: its time, or turned off by the user; done - told, or closed as done; closed - closed otherwise, or cancelled; any
#: other as its row says it (agent_calendar.state_of gives the same in words, in its text). Waiting to be confirmed
#: (awaiting_verification) is open too (the user, 2026-12-15: "好的").
REMINDER_OPEN = ("pending", "disabled", "running", "awaiting_verification")
REMINDER_CLOSED = ("closed", "cancelled")


def _reminder_status(task: Any) -> str:
    status = str(task.status or "")
    if status in REMINDER_OPEN:
        return "open"
    if status == "completed":
        return "done"
    if status in REMINDER_CLOSED:
        how = str((task.metadata or {}).get("closed_how") or "") if isinstance(task.metadata, dict) else ""
        return "done" if status == "closed" and how == "done" else "closed"
    return status


def reminder_doc(row: Dict[str, Any]) -> Dict[str, Any]:
    """A CALENDAR REMINDER (the scheduler's notification - scheduler/core/agent_calendar.py; the user, 2026-12-15:
    "日历提醒不进索引； 这个可以做进去"): read from its own table at each search as the things are, so one moved, told,
    closed or deleted is found as it is now. Its title first (counted twice), its message and notes, when on the user's
    clock (its event's time, its reminder's beside it), where and with whom, and its state."""
    from ...common.events.models import ScheduledTask, iso
    from ...scheduler.core import event_times
    from ...scheduler.core.agent_calendar import event_view
    task = ScheduledTask.from_row(row)
    view = event_view(task)
    event = event_times.event_of(task)
    message = " ".join(str((task.task_payload or {}).get("message") or "").split())[:1000]
    notes = " ".join(str(task.description or "").split())[:1000]
    when = "When: " + str(view.get("start") or "") + (f" to {view['end']}" if view.get("end") else "") + (
        f"; reminds at {view['reminds_at']}" if view.get("reminds_at") and view.get("reminds_at") != view.get("start")
        else "") + (f"; repeats {view['repeats']}" if view.get("repeats") else "")
    closed = view.get("closed") if isinstance(view.get("closed"), dict) else {}
    state = str(view.get("state") or "") + (f" ({closed.get('how')}: {closed.get('why')})" if closed.get("why") else "")
    title = " ".join(str(task.title or "").split())[:300]
    return {"id": task.id, "kind": "reminder", "at": iso(event_times.shown_at(task)) or "",
            "ends": iso(event["ends"]) if event and event.get("ends") else "", "source": "calendar",
            "tags": {"status": _reminder_status(task)}, "people": [],
            "text": "\n".join(one for one in (
                title, message if message != title else "", notes if notes not in (message, title) else "", when,
                " ".join(filter(None, [str(view.get("where") or ""), str(view.get("people") or "")])),
                "State: " + state) if one.strip()).strip()}


def link_doc(row: Dict[str, Any]) -> Dict[str, Any]:
    """A LINK AS A DOCUMENT - its members' people, sources and tags its own, and their span of time its time (its
    facets, overlay.py; the user, 2026-12-16 - "好的"); when it was made kept ("made_at"): a search as of a moment
    before it never finds it (index.py, `as_of`)."""
    facets = row.get("facets") if isinstance(row.get("facets"), dict) else _loads(row.get("facets"), {})
    facets = facets if isinstance(facets, dict) else {}
    sources = [str(one) for one in facets.get("sources") or [] if str(one)]
    tags = {str(key): [str(one) for one in values] for key, values in (facets.get("tags") or {}).items()
            if isinstance(values, list) and values}
    made = str(row.get("made_at") or row.get("at") or "")
    began, ended = str(facets.get("from") or ""), str(facets.get("to") or "")
    return {"id": row["id"], "kind": "link", "at": began or made, "source": " | ".join(["links"] + sources),
            **({"ends": ended} if ended and ended != began else {}),
            "made_at": made, "tags": tags, "people": [str(one) for one in facets.get("people") or [] if str(one)],
            "links": [one for one in (row.get("members") if isinstance(row.get("members"), list)
                                     else _loads(row.get("members"), [])) if isinstance(one, dict)],
            "text": f"{row.get('title') or ''}\n{row.get('description') or ''}".strip()}


THINGS = "SELECT id, type, title, status, class, why, instruction, waiting, who, updated_at FROM things"
PEOPLE = ("SELECT id, name, aliases, summary, recent, relationships, org, role, knows, tags, updated_at FROM "
          "connection_people "
          "WHERE deleted_at = ''")
ITEMS = ("SELECT id, kind, type, text, quote, condition, who, seen_at, created_at, state_id, thing_id FROM state_items "
         "WHERE scope = 'live'")
#: The calendar's own entries alone - a notification; never a background task (a model's, a work's, a check).
REMINDERS = "SELECT * FROM scheduled_tasks WHERE execution_type = 'notification'"


#: Each reminder's document as it was made, by its id, with the row (and the computer's clock) it was made from: made
#: again only when one of them changed - some 400 rows were made anew at every search, 60-80 ms (2026-12-15).
_REMINDERS_MADE: Dict[str, Any] = {}


def reminders(rows: Any) -> List[Dict[str, Any]]:
    """Every reminder of the calendar (all its rows) as a document - one that cannot be made left out alone, so an odd
    row never hides the rest; one deleted is forgotten here too."""
    from datetime import datetime
    clock = str(datetime.now().astimezone().utcoffset())
    out, seen = [], set()
    for row in rows:
        try:
            said = dict(row)
            ident, sign = str(said.get("id") or ""), (clock, tuple(said.values()))
            seen.add(ident)
            kept = _REMINDERS_MADE.get(ident)
            if kept is None or kept[0] != sign:
                kept = (sign, reminder_doc(said))
                _REMINDERS_MADE[ident] = kept
            out.append(dict(kept[1]))
        except Exception:
            log.debug("a reminder could not be made a document for the search", exc_info=True)
    for gone in [one for one in list(_REMINDERS_MADE) if one not in seen]:
        _REMINDERS_MADE.pop(gone, None)
    return out


def docs(db: Any) -> List[Dict[str, Any]]:
    """Every thing, contact, item and calendar reminder, as documents - [] for what cannot be read."""
    out: List[Dict[str, Any]] = []
    for sql, make in ((THINGS, thing_doc), (PEOPLE, person_doc), (ITEMS, item_doc)):
        try:
            out += [make(dict(row)) for row in db.query(sql)]
        except Exception:
            log.debug("a table could not be read for the search", exc_info=True)
    # THE CALENDAR'S REMINDERS (the user, 2026-12-15: "日历提醒不进索引； 这个可以做进去") - each its own, from its row now.
    try:
        out += reminders(db.query(REMINDERS))
    except Exception:
        log.debug("the calendar could not be read for the search", exc_info=True)
    # THE LINKS as the search sees them now (overlay.py - a change tried, on the thread that tries it).
    from .overlay import links_now
    out += [link_doc(one) for one in links_now(db)]
    return out


def doc(db: Any, ident: str) -> Optional[Dict[str, Any]]:
    """One of them by its id - None when none is."""
    ident = str(ident or "")
    for sql, make, where in ((THINGS, thing_doc, " WHERE id = ?"), (PEOPLE, person_doc, " AND id = ?"),
                             (ITEMS, item_doc, " AND id = ?")):
        try:
            row = db.query_one(sql + where, (ident,))
        except Exception:
            row = None
        if row is not None:
            return make(dict(row))
    # A CALENDAR REMINDER (the user, 2026-12-15: "日历提醒不进索引； 这个可以做进去").
    try:
        row = db.query_one(REMINDERS + " AND id = ?", (ident,))
        if row is not None:
            return reminder_doc(dict(row))
    except Exception:
        log.debug("a reminder could not be read for the search", exc_info=True)
    from .overlay import links_now
    for one in links_now(db):
        if one.get("id") == ident:
            return link_doc(one)
    return None


class Extras:
    """WHAT A SEARCH MAY SHOW OF WHAT IT FOUND (`show`): a thing's works with their instructions' links (`works`), its
    log (`board`), its items (the database); a contact's card (`cards`). Each callable may be missing: then it is not
    shown."""

    def __init__(self, db: Any = None, works: Optional[Callable[[str], List[Dict[str, Any]]]] = None,
                 board: Any = None, cards: Any = None) -> None:
        self.db, self.works, self.board, self.cards = db, works, board, cards

    def of(self, kind: str, ident: str, wanted: Sequence[str]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for one in wanted:
            if one not in SHOWN.get(kind, ()):
                continue
            try:
                said = getattr(self, "_" + one)(ident)
            except Exception:
                log.debug("what a search shows could not be read: %s", one, exc_info=True)
                continue
            if said:
                out[one] = said
        return out

    def _works(self, ident: str) -> List[Dict[str, Any]]:
        if self.works is None:
            return []
        return [{key: one[key] for key in ("kind", "title", "state", "at", "made", "open") if one.get(key)}
                for one in self.works(ident)]

    def _log(self, ident: str) -> List[str]:
        if self.board is None:
            return []
        recent = (self.board.context(ident) or {}).get("recent") or []
        return [f"{time_shown(one.get('at'))} {one.get('source', '')}: {' '.join(str(one.get('what') or '').split())[:400]}"
                + (f" - \"{' '.join(str(one.get('words')).split())[:300]}\"" if one.get("words") else "")
                for one in recent[-LOG_MOST:]]

    def _items(self, ident: str) -> List[Dict[str, Any]]:
        if self.db is None:
            return []
        return [{"id": row["id"], "kind": row["kind"], "text": row["text"], "seen": time_shown(row["seen_at"])}
                for row in self.db.query("SELECT id, kind, text, seen_at FROM state_items WHERE thing_id = ? "
                                         "ORDER BY seen_at DESC LIMIT ?", (ident, ITEMS_MOST))]

    def _card(self, ident: str) -> str:
        if self.cards is None:
            return ""
        card = self.cards.card(ident)
        return self.cards.card_text(card) if card else ""


__all__ = ["docs", "doc", "Extras", "SHOWN", "SHOWN_MOST", "thing_doc", "person_doc", "item_doc", "link_doc", "reminder_doc", "reminders"]
