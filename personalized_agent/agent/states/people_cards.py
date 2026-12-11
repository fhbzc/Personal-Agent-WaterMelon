"""PEOPLE CARDS: who someone is, the projects they are in, what is still open with them (the user, 2026-11-25).

Read where work is arranged - the project record, the work scheduler, a work session - beside the project's own
record, so a step about one person sees the rest of what is going on with them: two letters for two students
asked of the same professor, one waiting on an email. Made by code from three places, never written by a model:

  * the CONTACTS (heartbeat/connections/store.py): name, other names, their two lines - `relationship` (who they
    are and how they stand to the user, the contact's "summary") and `recent` (what has been going on with them
    lately) - kept by the contacts' upkeep; how they stand to the user, where they work, their addresses;
  * WHO IS IN WHICH PROJECT (person_matters, written by code after each state heartbeat round - items.py);
  * THE ITEMS still open with them, in every project (state_items, `who`) - at most MOST_OPEN on a card, the rest
    counted; the whole history is a look away (`history`).
"""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional, Sequence
from ...common.times import shown as time_shown

#: On a card: at most this many open items (the user, 2026-11-25: "8 items"), projects and addresses.
MOST_OPEN = 8
MOST_PROJECTS = 8
MOST_ACCOUNTS = 6
#: A history: at most this many items and states, each state's detail cut to this.
HISTORY_ITEMS = 60
HISTORY_STATES = 30
HISTORY_DETAIL = 1500
from ...common.times import utc_text



def _clip(value: Any, most: int) -> str:
    return " ".join(str(value or "").split())[:most]


def item_line(item: Dict[str, Any]) -> str:
    """An item as one line: its id, kind and type, when first seen and how often, who, due, condition, text, words."""
    who = ", ".join(str(one.get("name") or one.get("id") or "") for one in item.get("who") or [] if one)
    seen = item.get("seen") or []
    parts = [f"[{item['id']}] {item.get('kind')}", item.get("type") or "(no type)",
             f"seen {str(item.get('seen_at') or '')[:10]}" + (f" ({len(seen)} times)" if len(seen) > 1 else "")]
    if who:
        parts.append(f"who: {who}")
    if item.get("due"):
        parts.append(f"due: {time_shown(item['due'])}")
    if item.get("condition"):
        parts.append(f"once: {item['condition']}")
    if item.get("status") == "handled":
        parts.append(f"became: {item.get('became')}")
    line = " · ".join(parts) + f" - {item.get('text')}"
    if item.get("quote"):
        line += f" - “{item['quote']}”"
    if item.get("details"):
        line += f" - details: {item['details']}"
    # Where its words were read (the user, 2026-12-01): opened with read_events for what the line leaves out.
    if item.get("evidence"):
        line += f" (from: {', '.join(str(one) for one in item['evidence'])})"
    return line


class PeopleCards:
    """Cards over the contacts, the items and who is in which project."""

    def __init__(self, items: Any, connections: Any, title_of: Optional[Callable[[str], str]] = None,
                 states: Any = None) -> None:
        #: `items`: agent/states/items.py Items; `connections`: the contacts' store; `title_of(project id)`: a
        #: project's title ("" when unknown); `states`: the calendar, for a history's states.
        self.items, self.connections, self.states = items, connections, states
        self.title_of = title_of or (lambda pid: "")

    @property
    def db(self) -> Any:
        return self.items.db

    # -- who is in a project -------------------------------------------------------------------------------------
    def of_project(self, project_id: str, also: Sequence[Dict[str, Any]] = (), most: int = 10) -> List[str]:
        """The contacts in a project, the latest seen first - from who is in which project, and the people of the
        items given (`also`)."""
        found: Dict[str, str] = {}
        for row in self.db.query("SELECT person_id, MAX(at) AS at FROM person_matters WHERE scope = ? AND "
                                 "project_id = ? GROUP BY person_id", (self.items.scope, project_id)):
            found[row["person_id"]] = row["at"] or ""
        for item in also:
            for one in item.get("who") or []:
                if one.get("id"):
                    found[one["id"]] = max(found.get(one["id"], ""), str(item.get("seen_at") or ""))
        return [pid for pid, _at in sorted(found.items(), key=lambda kv: kv[1], reverse=True)][:most]

    # -- a card --------------------------------------------------------------------------------------------------
    def open_items(self, person_id: str) -> List[Dict[str, Any]]:
        like = f'%"id": "{person_id}"%'
        return [self.items._row(row) for row in self.db.query(
            "SELECT * FROM state_items WHERE scope = ? AND status = 'open' AND who LIKE ? "
            "ORDER BY seen_at DESC, id", (self.items.scope, like))]

    def projects(self, person_id: str) -> List[Dict[str, Any]]:
        rows = self.db.query("SELECT project_id, MAX(at) AS at, COUNT(*) AS n FROM person_matters WHERE scope = ? "
                             "AND person_id = ? GROUP BY project_id ORDER BY at DESC", (self.items.scope, person_id))
        return [{"id": row["project_id"], "title": self.title_of(row["project_id"]) or row["project_id"],
                 "last": str(row["at"] or "")[:10], "states": row["n"]} for row in rows]

    def card(self, person_id: str) -> Optional[Dict[str, Any]]:
        person = self.connections.get(person_id) if self.connections is not None else None
        if person is None or person.get("deleted"):
            return None
        try:
            accounts = self.connections.accounts(person_id)
        except Exception:
            accounts = []
        opened = self.open_items(person_id)
        projects = self.projects(person_id)
        # WHAT THEY KNOW, HOW THEY STOOD, WHAT PASSED WITH THEM, THE LAST WORD ON THE SOCIETY (the user, 2026-12-01:
        # "全加上") - for whom to ask, and whether to ask again: read here, never limited by code
        try:
            timeline = self.connections.timeline(person_id, "relationships")
        except Exception:
            timeline = []
        try:
            passed = self.connections.passed(person_id, 5)
        except Exception:
            passed = []
        return {"id": person_id, "name": person.get("name") or "",
                "knows": [f"{one.get('what')} (last seen {str(one.get('last') or '')[:10]})"
                          for one in person.get("knows") or [] if isinstance(one, dict)
                          and not one.get("inferred")][-12:],
                # GUESSED FROM WHO THEY ARE (the user, 2026-12-04), shown apart with what it rests on.
                "knows_inferred": [f"{one.get('what')} (from {one.get('basis') or 'who they are'})"
                                   for one in person.get("knows") or [] if isinstance(one, dict)
                                   and one.get("inferred")][-8:],
                "timeline": [f"{' / '.join(one['value']) if isinstance(one['value'], list) else one['value']} "
                             f"({str(one.get('from') or '')[:10] or 'before'} - {str(one.get('to') or '')[:10] or 'now'})"
                             for one in timeline][-6:],
                "passed": [f"{str(one['at'])[:10]} ({one['by'] or 'the agent'}): {one['what']}" for one in passed],
                "society": self.society_exchange(accounts),
                "aliases": list(person.get("aliases") or [])[:8],
                "relationship": _clip(person.get("summary"), 300),
                "recent": _clip(person.get("recent"), 300),
                "to_the_user": list(person.get("relationships") or [])[:4],
                "at": [f"{one.get('role') or ''} {('at ' + one['org']) if one.get('org') else ''}".strip()
                       for one in person.get("affiliations") or [] if isinstance(one, dict)][:3],
                "accounts": [f"{one.get('platform')}: {one.get('handle') or one.get('url') or ''}"
                             for one in accounts][:MOST_ACCOUNTS],
                "projects": projects[:MOST_PROJECTS], "projects_more": max(0, len(projects) - MOST_PROJECTS),
                "open": opened[:MOST_OPEN], "open_more": max(0, len(opened) - MOST_OPEN)}

    def society_exchange(self, accounts: Sequence[Dict[str, Any]]) -> str:
        """THE LAST WORD WITH THEM ON THE AGENTS SOCIETY, from the letters kept - no model: when the agent last wrote
        to them, and whether - and when - they answered after it."""
        handles = [str(one.get("handle") or "") for one in accounts or []
                   if str(one.get("platform") or "").strip().lower() == "agents society" and one.get("handle")]
        if not handles or self.db is None:
            return ""
        marks = ",".join("?" * len(handles))
        try:
            out = self.db.query_one(f"SELECT subject, created_at, sent_at FROM society_messages WHERE direction = "
                                    f"'out' AND peer_id IN ({marks}) ORDER BY created_at DESC LIMIT 1", tuple(handles))
            if out is None:
                came = self.db.query_one(f"SELECT created_at FROM society_messages WHERE direction = 'in' AND "
                                         f"peer_id IN ({marks}) ORDER BY created_at DESC LIMIT 1", tuple(handles))
                return f"they last wrote {str(came['created_at'])[:10]}" if came else ""
            sent = str(out["sent_at"] or out["created_at"] or "")
            back = self.db.query_one(f"SELECT created_at FROM society_messages WHERE direction = 'in' AND peer_id IN "
                                     f"({marks}) AND created_at > ? ORDER BY created_at LIMIT 1", (*handles, sent))
        except Exception:
            return ""
        said = f"last written to {sent[:10]} (“{_clip(out['subject'], 80)}”)"
        return said + (f", answered {str(back['created_at'])[:10]}" if back else ", no answer yet")

    @staticmethod
    def card_text(card: Dict[str, Any]) -> str:
        head = f"[{card['id']}] {card['name']}"
        if card["aliases"]:
            head += f" (also {', '.join(card['aliases'])})"
        lines = [head,
                 f"  relationship: {card['relationship'] or '(not written yet)'}",
                 f"  recent: {card['recent'] or '(not written yet)'}"]
        if card["to_the_user"] or card["at"]:
            lines.append("  " + "; ".join(filter(None, [" / ".join(card["to_the_user"]), "; ".join(card["at"])])))
        if card["accounts"]:
            lines.append("  addresses: " + "; ".join(card["accounts"]))
        if card.get("knows"):
            lines.append("  knows: " + "; ".join(card["knows"]))
        if card.get("knows_inferred"):
            lines.append("  may know (inferred, not seen shown): " + "; ".join(card["knows_inferred"]))
        if len(card.get("timeline") or []) > 1:
            lines.append("  how they stood over time: " + "; ".join(card["timeline"]))
        if card.get("society"):
            lines.append("  on the Agents Society: " + card["society"])
        if card.get("passed"):
            lines.append("  what passed with them, newest first:")
            lines += ["    - " + one for one in card["passed"]]
        if card["projects"]:
            lines.append("  in projects: " + "; ".join(f"{one['title']} [{one['id']}] (last {one['last']})"
                                                     for one in card["projects"])
                         + (f"; and {card['projects_more']} more" if card["projects_more"] else ""))
        if card["open"]:
            lines.append(f"  still open with them ({len(card['open']) + card['open_more']}):")
            lines += ["    - " + item_line(one) for one in card["open"]]
            if card["open_more"]:
                lines.append(f"    and {card['open_more']} more - person_history for all of it")
        return "\n".join(lines)

    def cards_text(self, person_ids: Sequence[str]) -> str:
        out = []
        for pid in person_ids:
            card = self.card(pid)
            if card is not None:
                out.append(self.card_text(card))
        return "\n\n".join(out)

    # -- the whole of it, looked up ------------------------------------------------------------------------------
    def history(self, person_id: str, since: str = "", kind: str = "") -> Dict[str, Any]:
        """EVERYTHING WITH THEM: every item (handled ones too, and what each became), the projects, and the states
        that name them, their detail whole up to HISTORY_DETAIL - newest first."""
        card = self.card(person_id)
        if card is None:
            return {"error": f"no contact {person_id!r} - search_context (kinds [\"person\"]) finds their id"}
        like = f'%"id": "{person_id}"%'
        sql = "SELECT * FROM state_items WHERE scope = ? AND who LIKE ?"
        args: List[Any] = [self.items.scope, like]
        if since:
            sql += " AND seen_at >= ?"
            args.append(utc_text(since))
        if kind:
            sql += " AND kind = ?"
            args.append(kind)
        items = [self.items._row(row) for row in self.db.query(sql + " ORDER BY seen_at DESC LIMIT ?",
                                                               tuple(args + [HISTORY_ITEMS]))]
        state_ids = [row["state_id"] for row in self.db.query(
            "SELECT state_id, MAX(at) AS at FROM person_matters WHERE scope = ? AND person_id = ?"
            + (" AND at >= ?" if since else "") + " GROUP BY state_id ORDER BY at DESC LIMIT ?",
            tuple([self.items.scope, person_id] + ([utc_text(since)] if since else []) + [HISTORY_STATES]))]
        states = []
        for sid in state_ids:
            state = self.states.get(sid) if self.states is not None else None
            if state is not None:
                states.append({"id": sid, "at": time_shown(getattr(state, "starts_at", "")),
                               "title": getattr(state, "title", ""),
                               "detail": _clip(getattr(state, "detail", ""), HISTORY_DETAIL)})
        return {"card": self.card_text(card), "items": [item_line(one) for one in items],
                "projects": card["projects"], "states": states}

    def search(self, words: str, most: int = 10) -> List[Dict[str, Any]]:
        if self.connections is None:
            return []
        out = []
        for person in self.connections.search(str(words or ""), most=most):
            out.append({"id": person["id"], "name": person.get("name"),
                        "aliases": list(person.get("aliases") or [])[:6],
                        "relationship": _clip(person.get("summary"), 200), "recent": _clip(person.get("recent"), 200),
                        "to_the_user": list(person.get("relationships") or [])[:3]})
        return out


__all__ = ["PeopleCards", "item_line", "MOST_OPEN"]
