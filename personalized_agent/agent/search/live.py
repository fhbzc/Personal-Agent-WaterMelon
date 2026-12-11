"""THE THINGS, THE CONTACTS AND THE ITEMS, READ FROM THEIR OWN TABLES AT EACH SEARCH (the user, 2026-11-28: "为什么不直接查
原表呢") - not copied into the search's own index, so none is a minute late, none changed and found as it was, and none
let go after KEEP_DAYS (a thing waiting two months, a contact not seen in two months). Few enough to read whole.

Each as the index keeps a document: its id, kind, when, source, people, tags and text - a thing's and an item's title
first (counted twice). And what a search may SHOW of each (`extras`, the tool's `show`): a thing's works with their
instructions' links, its log, its items; a contact's card.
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
    return {"id": row["id"], "kind": "person", "at": str(row.get("updated_at") or ""), "source": "contacts",
            "people": [row["id"]],
            "text": f"{row.get('name') or ''} {names}\n{row.get('summary') or ''}\n{row.get('recent') or ''}\n"
                    f"{ties} {row.get('org') or ''} {row.get('role') or ''}".strip()}


def item_doc(row: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": row["id"], "kind": "item", "at": str(row.get("seen_at") or row.get("created_at") or ""),
            "source": f"{row.get('kind') or ''} {row.get('type') or ''}".strip(),
            "tags": {"item_kind": row.get("kind") or "", "type": row.get("type") or "",
                     "state": row.get("state_id") or "", "thing": row.get("thing_id") or ""},
            "people": _ids(row.get("who")),
            "text": f"{row.get('text') or ''}\n{row.get('quote') or ''}\n{row.get('condition') or ''}".strip()}


THINGS = "SELECT id, type, title, status, class, why, instruction, waiting, who, updated_at FROM things"
PEOPLE = ("SELECT id, name, aliases, summary, recent, relationships, org, role, updated_at FROM connection_people "
          "WHERE deleted_at = ''")
ITEMS = ("SELECT id, kind, type, text, quote, condition, who, seen_at, created_at, state_id, thing_id FROM state_items "
         "WHERE scope = 'live'")


def docs(db: Any) -> List[Dict[str, Any]]:
    """Every thing, contact and item, as documents - [] for what cannot be read."""
    out: List[Dict[str, Any]] = []
    for sql, make in ((THINGS, thing_doc), (PEOPLE, person_doc), (ITEMS, item_doc)):
        try:
            out += [make(dict(row)) for row in db.query(sql)]
        except Exception:
            log.debug("a table could not be read for the search", exc_info=True)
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


__all__ = ["docs", "doc", "Extras", "SHOWN", "SHOWN_MOST", "thing_doc", "person_doc", "item_doc"]
