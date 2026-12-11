"""THE THINGS (v4-light, the user, 2026-11-25: "取消grouping ... 直接从screen -> work/notification/people").

A THING is one matter to be done, decided or waited on - "Lin Yue's recommendation letter", "the reply to the
journal" - not a project, not a stretch of time. Each has:

  * its TYPE, a label of the item types (agent/states/items.py): earlier things of the same kind are found by it;
  * its STATUS: open (to be done), waiting (on someone or something - `waiting`: what for, from whom, how its coming
    is seen, until when), done, closed (the user closed it, or nothing is to be done) - no "working": whether a
    work is on it is read from its works (the user, 2026-11-27) - and `prepare`: waiting, but its work may be made now and handed over when what it waits for comes;
  * its CLASS, as the work step said: mine, small, session, skip, unsure - with why, the instruction, the question;
  * WHO is in it (contact ids), its DUE date;
  * its ITEMS - the states' items that are its news (state_items.thing_id) - and its LOG, every step of it
    (agent/things/board.py: one folder each, as a project's change log was).

Written by the work step (work_step.py); WOKEN by code when what it waits for comes (`wake`) - a wait's arrival, a
quick reply on a notification, a Society thread's answer; CLOSED by the user from the chat (`close`).
"""

from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence

log = logging.getLogger(__name__)

STATUSES = ("open", "waiting", "done", "closed")
ACTIVE = ("open", "waiting")
CLASSES = ("mine", "small", "session", "skip", "unsure")
#: A thing's candidates for one item, at most.
MOST_CANDIDATES = 30
#: ENDED THINGS AMONG THEM TOO (the user, 2026-11-27: "把closed也放上，如果closed太多就放最近的X个"): of each type and
#: each person, the latest this many done or closed - so news of one opens it again rather than making a new one.
ENDED = ("done", "closed")
ENDED_SHOWN = 10


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clip(value: Any, most: int) -> str:
    return " ".join(str(value or "").split())[:most]


def _loads(text: Any, default: Any) -> Any:
    try:
        value = json.loads(text or "")
    except (TypeError, ValueError):
        return default
    return value if isinstance(value, type(default)) else default


class Things:
    """The things, over the application's database."""

    JSON = {"choices": [], "together_with": [], "who": [], "waiting": {}, "timing": {}}

    def __init__(self, db: Any, items: Any = None) -> None:
        #: `items`: agent/states/items.py Items - the types, and the items that are a thing's news.
        self.db, self.items = db, items
        self._lock = threading.Lock()

    # -- one ------------------------------------------------------------------------------------------------------
    def _row(self, row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if row is None:
            return None
        out = dict(row)
        for key, default in self.JSON.items():
            out[key] = _loads(out.get(key), type(default)())
        out["urgent"] = bool(out.get("urgent"))
        out["prepare"] = bool(out.get("prepare"))
        return out

    def get(self, thing_id: str) -> Optional[Dict[str, Any]]:
        return self._row(self.db.query_one("SELECT * FROM things WHERE id = ?", (str(thing_id or ""),)))

    def add(self, title: str, type_: str = "", who: Sequence[Dict[str, str]] = (), due: str = "",
            status: str = "open", waiting: Optional[Dict[str, Any]] = None, prepare: bool = False,
            source: str = "screen") -> Dict[str, Any]:
        ident = "th_" + uuid.uuid4().hex[:16]
        at = now_iso()
        label = self.items.canonical(type_) if self.items is not None and type_ else _clip(type_, 60)
        self.db.execute(
            "INSERT INTO things (id, type, title, status, who, due, waiting, prepare, word_at, source, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ident, label, _clip(title, 300), status if status in STATUSES else "open",
             json.dumps(list(who or []), ensure_ascii=False), _clip(due, 80),
             json.dumps(dict(waiting or {}), ensure_ascii=False), int(bool(prepare)), at, source, at, at))
        return self.get(ident) or {}

    def update(self, thing_id: str, by: str = "", **fields: Any) -> Optional[Dict[str, Any]]:
        """Fields changed - those of the table only; JSON ones given as values. `by`: who changed it, said in its log
        when its status changes (`status_log`)."""
        allowed = {"type", "title", "status", "class", "urgent", "why", "instruction", "question", "ask", "choices",
                   "together_with", "who", "due", "waiting", "prepare", "word_at", "woken_at", "woken_why",
                   "closed_at", "closed_why", "approval", "timing"}
        sets, args = [], []
        for key, value in fields.items():
            if key not in allowed:
                continue
            if key in self.JSON:
                value = json.dumps(value if value is not None else type(self.JSON[key])(), ensure_ascii=False)
            elif key in ("urgent", "prepare"):
                value = int(bool(value))
            elif key == "status" and value not in STATUSES:
                continue
            elif key == "class" and value not in CLASSES and value != "":
                continue
            sets.append(f"{'class' if key == 'class' else key} = ?")
            args.append(value)
        if not sets:
            return self.get(thing_id)
        before = self.get(thing_id) if "status" in fields else None
        sets.append("updated_at = ?")
        args.append(now_iso())
        self.db.execute(f"UPDATE things SET {', '.join(sets)} WHERE id = ?", tuple(args + [thing_id]))
        after = self.get(thing_id)
        changed = before is not None and after is not None and before["status"] != after["status"]
        logged = getattr(self, "status_log", None)
        if changed and logged is not None:
            # EVERY CHANGE OF ITS STATUS IN ITS LOG, WHOEVER MADE IT (the user, 2026-11-27: "补上这些状态") - a wait
            # that came, a work session's wait, the Work panel's buttons, the user's word, the work step, the check.
            why = fields.get("closed_why") or fields.get("woken_why") or fields.get("why") or ""
            try:
                logged(thing_id, before["status"], after["status"], _clip(by, 120), _clip(why, 400))
            except Exception:
                log.debug("a thing's change of status could not be logged", exc_info=True)
        hook = getattr(self, "on_status", None)
        if hook is not None and changed:
            # ITS STATUS CHANGED: the Work panel's cards follow it (the user, 2026-11-26).
            try:
                hook(thing_id, after["status"])
            except Exception:
                log.debug("a thing's change of status could not be told", exc_info=True)
        return after

    # -- many -----------------------------------------------------------------------------------------------------
    def active(self, statuses: Sequence[str] = ACTIVE, most: int = 500) -> List[Dict[str, Any]]:
        rows = self.db.query(f"SELECT * FROM things WHERE status IN ({','.join('?' * len(statuses))}) "
                             "ORDER BY updated_at DESC LIMIT ?", (*statuses, int(most)))
        return [self._row(row) for row in rows]

    def all(self, most: int = 2000) -> List[Dict[str, Any]]:
        return [self._row(row) for row in self.db.query("SELECT * FROM things ORDER BY updated_at DESC LIMIT ?",
                                                        (int(most),))]

    def of_type(self, label: str, statuses: Sequence[str] = ACTIVE, most: int = MOST_CANDIDATES) -> List[Dict[str, Any]]:
        labels = self.items.labels_of(label) if self.items is not None else [label]
        if not labels:
            return []
        rows = self.db.query(f"SELECT * FROM things WHERE type IN ({','.join('?' * len(labels))}) AND status IN "
                             f"({','.join('?' * len(statuses))}) ORDER BY updated_at DESC LIMIT ?",
                             (*labels, *statuses, int(most)))
        return [self._row(row) for row in rows]

    def of_person(self, person_id: str, statuses: Sequence[str] = ACTIVE,
                  most: int = MOST_CANDIDATES) -> List[Dict[str, Any]]:
        rows = self.db.query(f"SELECT * FROM things WHERE who LIKE ? AND status IN ({','.join('?' * len(statuses))}) "
                             "ORDER BY updated_at DESC LIMIT ?",
                             (f'%"id": "{person_id}"%', *statuses, int(most)))
        return [self._row(row) for row in rows]

    def candidates(self, items: Iterable[Dict[str, Any]], most: int = MOST_CANDIDATES,
                   ended_shown: int = ENDED_SHOWN) -> List[Dict[str, Any]]:
        """THE THINGS AN ITEM MAY BE NEWS OF (the user, 2026-11-25: "先找可能的之前的type ... 处理那些type下的东西"): those
        of its type, and those of the people in it - the latest first, at most `most` in all - and after them THE ENDED
        ONES of the same (the user, 2026-11-27), the latest `ended_shown` of each type and each person."""
        found: Dict[str, Dict[str, Any]] = {}
        ended: Dict[str, Dict[str, Any]] = {}
        for item in items:
            if item.get("type"):
                for one in self.of_type(item["type"]):
                    found.setdefault(one["id"], one)
                for one in self.of_type(item["type"], ENDED, ended_shown):
                    ended.setdefault(one["id"], one)
            for person in item.get("who") or []:
                if person.get("id"):
                    for one in self.of_person(person["id"]):
                        found.setdefault(one["id"], one)
                    for one in self.of_person(person["id"], ENDED, ended_shown):
                        ended.setdefault(one["id"], one)
        rows = sorted(found.values(), key=lambda one: str(one.get("updated_at") or ""), reverse=True)[:most]
        return rows + sorted(ended.values(), key=lambda one: str(one.get("closed_at") or one.get("updated_at") or ""),
                             reverse=True)

    def search(self, words: str = "", status: str = "", type_: str = "", who: str = "",
               most: int = 40) -> List[Dict[str, Any]]:
        sql, args = "SELECT * FROM things WHERE 1 = 1", []
        if status:
            sql += " AND status = ?"
            args.append(status)
        if type_:
            labels = self.items.labels_of(type_) if self.items is not None else [type_]
            sql += f" AND type IN ({','.join('?' * max(1, len(labels)))})"
            args += labels or [type_]
        if who:
            sql += " AND who LIKE ?"
            args.append(f'%"id": "{who}"%' if who.startswith("person_") else f"%{who}%")
        if not str(words or "").strip():
            return [self._row(row) for row in self.db.query(sql + " ORDER BY updated_at DESC LIMIT ?",
                                                            tuple(args + [int(most)]))]
        # BY WORDS, RANKED BY THE MATCH as every search by words is (common/keyword_rank.py; the user, 2026-11-28):
        # Chinese in pairs, one keyword found is enough, the title counted twice.
        from ...common.keyword_rank import rank_texts
        rows = [self._row(row) for row in self.db.query(sql + " ORDER BY updated_at DESC", tuple(args))]
        return [one for _score, one in rank_texts(words, rows, lambda one: {
            "title": one.get("title"), "body": f"{one.get('why') or ''} {one.get('instruction') or ''}"},
            {"title": 2.0})][:int(most)]

    # -- woken, closed --------------------------------------------------------------------------------------------
    def wake(self, thing_id: str, why: str, by: str = "code: what it waited for came",
             open_it: bool = True) -> Optional[Dict[str, Any]]:
        """WHAT IT WAITED FOR CAME (by code: a quick reply, the user's answer): open again, with news - the work step
        takes it up at once. `open_it` False - WHAT MAY HAVE COME (the user, 2026-12-01: only the work step judges):
        marked, with news, its status as it is - the work step opens it, or keeps it waiting."""
        thing = self.get(thing_id)
        if thing is None or thing["status"] in ("done", "closed"):
            return None
        at = now_iso()
        status = "open" if thing["status"] == "waiting" and open_it else thing["status"]
        return self.update(thing_id, by=by, status=status, woken_at=at, woken_why=_clip(why, 400), word_at=at)

    def woken(self) -> List[Dict[str, Any]]:
        """The things woken since the work step last took them (`taken`)."""
        return [self._row(row) for row in self.db.query(
            "SELECT * FROM things WHERE woken_at != '' AND status IN ('open', 'waiting') "
            "ORDER BY woken_at")]

    def taken(self, thing_ids: Iterable[str]) -> None:
        for ident in thing_ids:
            self.db.execute("UPDATE things SET woken_at = '' WHERE id = ?", (ident,))

    def close(self, thing_id: str, why: str, status: str = "closed", by: str = "") -> Optional[Dict[str, Any]]:
        at = now_iso()
        return self.update(thing_id, by=by, status=status if status in ("done", "closed") else "closed", closed_at=at,
                           closed_why=_clip(why, 400))


__all__ = ["Things", "STATUSES", "ACTIVE", "ENDED", "CLASSES", "MOST_CANDIDATES", "ENDED_SHOWN", "now_iso"]
