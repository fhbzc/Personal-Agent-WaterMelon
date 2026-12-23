"""WHERE A CALENDAR ENTRY CAME FROM (the user, 2026-12-16: "你这种东西，source 也要记录（比如这个就可以记之前那个email的链接)"
- "可以"): the records an entry rests on, named by the model that added it by their ids (a thing's notification,
agent/things/notices.py; schedule_task in the chat and in work, agent/core/tools.py), read here - each its title, its
web address where it has one, and when it was - and kept with the entry, for the calendar to show under its "Why".

An item (state_items) is where it was seen: its own words, and the address of the first record of its evidence that has
one. A record of the screen or the browser (raw_events), a message, a state, a thing, a calendar entry: its own. An id
not found is left out - never guessed."""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, Iterable, List, Optional

log = logging.getLogger(__name__)

#: At most so many sources kept with one entry, each title at most so long.
SOURCES_MOST, TITLE_MOST = 5, 200


def _clip(value: Any, most: int = TITLE_MOST) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= most else text[:most - 1] + "…"


def _data(raw: Any) -> Dict[str, Any]:
    try:
        said = json.loads(raw or "{}") if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return {}
    return said if isinstance(said, dict) else {}


def _address(value: Any) -> str:
    text = str(value or "").strip()
    return text[:1000] if text.startswith(("http://", "https://")) else ""


def _event(db: Any, ident: str) -> Optional[Dict[str, Any]]:
    row = db.query_one("SELECT id, event_type, application, timestamp, data FROM raw_events WHERE id = ?", (ident,))
    if not row:
        return None
    data = _data(row["data"])
    return {"id": ident, "title": _clip(data.get("title") or data.get("window_title") or data.get("subject")
                                        or row["application"] or row["event_type"]),
            "url": _address(data.get("url") or data.get("page_url") or data.get("link")), "at": str(row["timestamp"] or "")}


def _item(db: Any, ident: str) -> Optional[Dict[str, Any]]:
    row = db.query_one("SELECT id, text, quote, seen_at, created_at, evidence FROM state_items WHERE id = ?", (ident,))
    if not row:
        return None
    out = {"id": ident, "title": _clip(row["text"] or row["quote"]), "url": "",
           "at": str(row["seen_at"] or row["created_at"] or "")}
    try:
        evidence = json.loads(row["evidence"] or "[]")
    except (TypeError, ValueError):
        evidence = []
    for one in evidence if isinstance(evidence, list) else []:
        seen = _event(db, str(one)) if str(one).startswith("event_") else None
        if seen and seen["url"]:
            out.update(url=seen["url"], seen_in=seen["title"])
            break
    return out


def _one(db: Any, ident: str) -> Optional[Dict[str, Any]]:
    if ident.startswith("item_"):
        return _item(db, ident)
    if ident.startswith("event_"):
        return _event(db, ident)
    if ident.startswith("msg_"):
        row = db.query_one("SELECT id, content, created_at FROM messages WHERE id = ?", (ident,))
        return {"id": ident, "title": _clip(row["content"]), "url": "", "at": str(row["created_at"] or "")} if row else None
    if ident.startswith("state_"):
        row = db.query_one("SELECT id, title, starts_at FROM states WHERE id = ?", (ident,))
        if not row:
            return None
        page = db.query_one("SELECT location FROM state_materials WHERE state_id = ? AND location LIKE 'http%' "
                            "ORDER BY created_at LIMIT 1", (ident,))
        return {"id": ident, "title": _clip(row["title"]), "url": _address(page["location"]) if page else "",
                "at": str(row["starts_at"] or "")}
    if ident.startswith("th_"):
        row = db.query_one("SELECT id, title, created_at FROM things WHERE id = ?", (ident,))
        return {"id": ident, "title": _clip(row["title"]), "url": "", "at": str(row["created_at"] or "")} if row else None
    if ident.startswith("task_"):
        row = db.query_one("SELECT id, title, scheduled_at FROM scheduled_tasks WHERE id = ?", (ident,))
        return {"id": ident, "title": _clip(row["title"]), "url": "", "at": str(row["scheduled_at"] or "")} if row else None
    return None


def sources_of(db: Any, ids: Iterable[Any]) -> List[Dict[str, Any]]:
    """The records of `ids`, as the calendar keeps them: {id, title, url, at} (an item's: `seen_in`, the page it was
    seen in) - in the order given, each once, at most SOURCES_MOST; an id not found left out."""
    out: List[Dict[str, Any]] = []
    if db is None or isinstance(ids, (str, bytes)):
        ids = [ids] if isinstance(ids, str) else []
    for raw in ids or []:
        ident = str(raw or "").strip().strip("[]")
        if not ident or any(one["id"] == ident for one in out):
            continue
        try:
            found = _one(db, ident)
        except Exception:
            log.debug("the source %s could not be read", ident, exc_info=True)
            found = None
        if found and (found["title"] or found["url"]):
            out.append({key: value for key, value in found.items() if value})
        if len(out) >= SOURCES_MOST:
            break
    return out


#: Said to the model of what it may give, in each place that adds to the calendar.
SOURCES_WORDS = ("the ids of the records it rests on, as you were given them (item_..., event_..., msg_..., "
                 "state_...) - kept with it, so the user can open where it came from (an email, a page)")
#: THE LINK THAT OPENS IT, WRITTEN BY THE MODEL (the user, 2026-12-16: "A ... 可以的") - a record's address is often only
#: where it was seen (an inbox, a list), not the thing itself.
SOURCE_LINK_WORDS = ("a web address that opens where it came from itself: the record's own address when that is the "
                     "thing (an email opened, the page); when it is only an inbox or a list, a search there that finds "
                     "it - e.g. Gmail: https://mail.google.com/mail/u/0/#search/ with from:<sender's address> "
                     "subject:<its subject>, URL-encoded. None you can make: leave it out")


def source_link(value: Any) -> str:
    """The model's link to where it came from, kept as written - only a web address."""
    return _address(" ".join(str(value or "").split()))
