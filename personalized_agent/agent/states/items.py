"""WHAT MATTERS FOR ARRANGING WORK, AND WHO IS IN IT - kept apart from a state's words (the user,
2026-11-25).

Three recommendation letters were never drafted. The user had said "I'll draft it", and the words
reached the screen record - then were lost: in one state about two things, grouped into the other
thing's task whose summary kept that thing alone; in a detail cut at a thousand characters; in a
project record written from task summaries cut to 240. So what arranging work needs is said by
step_state on its own, as ITEMS, and carried by code - never by a summary - to the project record,
which says what each became:

  * an ITEM: `kind` - user_promised (the user will do it), asked_of_user (someone asked the user),
    waiting_on (someone else is to do a thing first), deadline, decision; `type` - what kind of
    thing it is, a label of ITEM TYPES (below); `text` - one English line; `quote` - the words it
    rests on, as they were; `who` - the people in it, a contact's id where the window's list had
    them, else their name; `due`; `condition` - what has to happen first.
  * PEOPLE in each state: each person in it - dealt with, named in the user's own chats, or taking part
    (the user, 2026-12-23: "提到什么的都行，一起参加活动也行") - their contact id or name, what
    they did, and what was seen of who they are (an account, an organisation, a role, how they
    stand to the user) with the events it rests on. Kept on the state (its metadata "people");
    the contacts' upkeep (step_people) reads them.

ITEM TYPES (the user, 2026-11-25: "type list, exact match"): fixed English labels with no names,
shown to step_state whole, the most used first, reused wherever one fits and added to only when
none does - so earlier requests of the same kind are found by an EXACT match of kind and type
(`precedents`, later). A label merged into another points to it (`merged_into`).

States are written in English (section 34.1), and so are the items; a quote keeps its own words.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

log = logging.getLogger(__name__)

#: What an item can be.
#: "came" - what the user or their agent's work waited for HAS COME (the user, 2026-12-01: Mozilla's approval read on
#: the screen, written in a state's detail only - the work step, reading items, never saw it).
#: "changed" - where a matter stands has changed: the user did what was theirs, or it was called off or moved (the user,
#: 2026-12-23: "这个要加上，对一个事情的状态变更记录" - a reply that declined an invitation was a state with no item, so
#: the thing stayed open and its reminder came two days later).
ITEM_KINDS = ("user_promised", "asked_of_user", "waiting_on", "deadline", "decision", "came", "changed")
#: At most this many items, and this many people, kept from one state.
MOST_ITEMS = 8
#: Six people (the user, 2026-12-23: "一个state最多6个人？ 如果超过就写你觉得最重要的6个人？") - the state step told so and
#: choosing them; named in the user's chats or taking part counts now, and each person a scene names is written again daily.
MOST_PEOPLE = 6
#: A state's detail is kept whole (the user, 2026-11-25: cut at 1000 it lost a promise) - only a
#: runaway is cut.
DETAIL_MOST = 20_000
#: The type list as step_state is shown it: the TYPES_MOST_USED most used labels, then the
#: TYPES_RECENT used most lately of the rest. Held short (2026-11-25): step_state's cache is
#: written every round and read almost never (11-24: 1.28M tokens written, 55K read), so every
#: label shown is paid at the writing price, 76 times a day. One not shown is added again under
#: a near name at worst, and the tidy merges the two.
TYPES_MOST_USED = 120
TYPES_RECENT = 30
TYPES_SHOWN = TYPES_MOST_USED + TYPES_RECENT
#: A label: at most this long.
LABEL_MOST = 60
#: TWO LABELS THIS ALIKE OR MORE are looked at by the tidy (the model of meanings' cosine, or shared words).
TIDY_CLOSE = 0.80


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


#: WHAT THE MODEL WROTE, KEPT AS WRITTEN (the user, 2026-12-02: the cuts taken out) - each field's old length is
#: now only a floor under this safety bound against a runaway.
WRITTEN_MOST = 20_000


def _clip(value: Any, most: int) -> str:
    return " ".join(str(value or "").split())[:max(most, WRITTEN_MOST)]


def label_of(value: Any) -> str:
    """A type label as kept: lower case, single spaces, no punctuation at its ends."""
    text = " ".join(str(value or "").replace("_", " ").split()).strip(" .,;:-'\"").lower()
    return text[:LABEL_MOST]


def _who_of(value: Any, ids: Callable[[str], str]) -> List[Dict[str, str]]:
    """The people of an item or a state: each {"id", "name"} - an id the window's list gave kept
    when it is a contact's, a name matched to one by code (`ids`) when it is exactly theirs."""
    out: List[Dict[str, str]] = []
    seen = set()
    for one in (value if isinstance(value, list) else [value] if value else []):
        if isinstance(one, dict):
            ident = _clip(one.get("id"), 80)
            name = _clip(one.get("name"), 120)
        else:
            text = _clip(one, 120)
            ident, name = (text, "") if text.startswith("person_") else ("", text)
        if ident and not ident.startswith("person_"):
            name, ident = name or ident, ""
        if not ident and name:
            ident = ids(name)
        key = ident or name.casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append({"id": ident, "name": name})
    return out


def read_items(raw: Any, ids: Callable[[str], str] = lambda name: "",
               again: Optional[Callable[[Dict[str, Any]], Any]] = None) -> List[Dict[str, Any]]:
    """A state's items as the model gave them, held to the rules: a kind of ITEM_KINDS, a text,
    the rest cut to size - at most MOST_ITEMS. Its `due` read as every due is (scheduler/core/given.py
    `due_given`: a place's clock and the place, kept in UTC); `again(item)`: how a zone refused is asked once more."""
    from ...scheduler.core.given import due_given
    out = []
    for one in (raw if isinstance(raw, list) else []):
        if not isinstance(one, dict):
            continue
        kind = str(one.get("kind") or "").strip().lower()
        text = _clip(one.get("text"), 400)
        if kind not in ITEM_KINDS or not text:
            continue
        out.append({"kind": kind, "type": label_of(one.get("type")), "text": text,
                    "quote": _clip(one.get("quote"), 600),
                    # What acting on it takes, as shown - a number, an address, a time and place (2026-12-01).
                    "details": _clip(one.get("details"), 600),
                    # Where its words were read: event ids (the user, 2026-12-01).
                    "evidence": [_clip(e, 80) for e in (one.get("evidence") if isinstance(
                        one.get("evidence"), list) else []) if _clip(e, 80)],
                    "who": _who_of(one.get("who"), ids),
                    "due": due_given(one.get("due"), again(one) if again is not None and isinstance(
                        one.get("due"), dict) else None)[0],
                    "condition": _clip(one.get("condition"), 300),
                    "type_new_why": _clip(one.get("type_new_why"), 200)})
        if len(out) >= MOST_ITEMS:
            break
    return out


def read_people(raw: Any, ids: Callable[[str], str] = lambda name: "") -> List[Dict[str, Any]]:
    """A state's people as the model gave them: each {"id", "name", "did", "seen": [{"what",
    "evidence"}]} - at most MOST_PEOPLE."""
    out = []
    for one in (raw if isinstance(raw, list) else []):
        if not isinstance(one, dict):
            continue
        who = _who_of([one], ids)
        if not who:
            continue
        seen = []
        for fact in (one.get("seen") if isinstance(one.get("seen"), list) else []):
            if isinstance(fact, dict) and _clip(fact.get("what"), 300):
                seen.append({"what": _clip(fact.get("what"), 300),
                             "evidence": [_clip(e, 80) for e in (fact.get("evidence") or [])
                                          if _clip(e, 80)]})
            elif isinstance(fact, str) and fact.strip():
                seen.append({"what": _clip(fact, 300), "evidence": []})
        wrote = [str(words).strip()[:WRITTEN_MOST] for words in (one.get("user_wrote") or [])
                 if isinstance(words, str) and str(words).strip()]
        out.append({**who[0], "did": _clip(one.get("did"), 400), "seen": seen, "user_wrote": wrote})
        if len(out) >= MOST_PEOPLE:
            break
    return out


class Items:
    """The items, their types and who is in which project - over the application's database."""

    def __init__(self, db: Any, scope: str = "live", connections: Any = None,
                 close_labels: Optional[Callable[[str, Sequence[str]], List[str]]] = None) -> None:
        #: `connections`: the contacts' store (heartbeat/connections/store.py), for names to ids.
        #: `close_labels(label, labels)`: the labels close to a new one, to be tidied (none: none).
        self.db, self.scope, self.connections = db, scope, connections
        self.close_labels = close_labels
        self._lock = threading.Lock()
        self._names: Optional[Dict[str, List[str]]] = None

    # -- names to contacts ------------------------------------------------------------------------
    def forget_names(self) -> None:
        self._names = None

    def contact_id(self, name: str) -> str:
        """The contact exactly named so - by their name or another name of theirs, compared as
        the contacts compare names - when exactly one is; else ""."""
        if self.connections is None or not str(name or "").strip():
            return ""
        from ...heartbeat.connections.people import standing_word
        from ...heartbeat.connections.store import name_key
        if self._names is None:
            names: Dict[str, List[str]] = {}
            try:
                people = self.connections.people()
            except Exception:
                people = []
            for person in people:
                for one in [person.get("name"), *(person.get("aliases") or [])]:
                    key = name_key(one)
                    if key and not standing_word(one) and person["id"] not in names.get(key, []):
                        names.setdefault(key, []).append(person["id"])
            self._names = names
        found = self._names.get(name_key(name), [])
        return found[0] if len(found) == 1 else ""

    # -- the types --------------------------------------------------------------------------------
    def canonical(self, label: str) -> str:
        """A label followed through what it was merged into."""
        at, seen = label_of(label), set()
        while at and at not in seen:
            seen.add(at)
            row = self.db.query_one("SELECT merged_into FROM item_types WHERE label = ?", (at,))
            if not row or not row.get("merged_into"):
                return at
            at = label_of(row["merged_into"])
        return at

    def types(self, most: int = TYPES_SHOWN) -> List[Dict[str, Any]]:
        return self.db.query("SELECT label, count, last_used FROM item_types WHERE merged_into = '' "
                             "ORDER BY count DESC, last_used DESC, label LIMIT ?", (int(most),))

    def types_text(self) -> str:
        """The list as step_state reads it: the TYPES_MOST_USED most used labels, then the
        TYPES_RECENT used most lately of the rest - a label a line, how often used."""
        rows = self.types(TYPES_MOST_USED)
        shown = {row["label"] for row in rows}
        recent = [row for row in self.db.query(
            "SELECT label, count, last_used FROM item_types WHERE merged_into = '' "
            "ORDER BY last_used DESC, label LIMIT ?", (TYPES_SHOWN,)) if row["label"] not in shown]
        rows = rows + recent[:TYPES_RECENT]
        return "\n".join(f"  {row['label']} ({row['count']})" for row in rows)

    def use_type(self, label: str, why: str = "", at: str = "") -> str:
        """The label an item is kept under: an existing one (merged ones followed), counted once
        more; a new one added - and the labels close to it set to be tidied."""
        label = self.canonical(label)
        if not label:
            return ""
        at = at or _now()
        with self._lock:
            row = self.db.query_one("SELECT label FROM item_types WHERE label = ?", (label,))
            if row:
                self.db.execute("UPDATE item_types SET count = count + 1, last_used = ? WHERE label = ?",
                                (at, label))
                return label
            # Looked at by the tidy (`tidy_types`) - not here: step one's writing never waits on the model of
            # meanings.
            self.db.execute("INSERT INTO item_types (label, count, last_used, added_at, added_why, "
                            "to_tidy) VALUES (?, 1, ?, ?, ?, '')", (label, at, at, _clip(why, 200)))
            return label

    # -- the types tidied: near names for one kind made one (the user, 2026-11-25) --------------------------------
    def labels_to_tidy(self) -> List[str]:
        return [row["label"] for row in self.db.query(
            "SELECT label FROM item_types WHERE to_tidy = '' AND merged_into = '' ORDER BY added_at")]

    def close_pairs(self, embed: Optional[Callable[[List[str]], Any]] = None,
                    close: float = TIDY_CLOSE) -> List[tuple]:
        """THE NEW LABELS AND THE ONES NEAR THEM: each label not looked at yet, with the (at most 3) existing labels
        closest to it in meaning - by the model of meanings when there is one (`embed`), else by shared words -
        above `close`. Each looked-at label is marked so, its near ones kept."""
        new = self.labels_to_tidy()
        if not new:
            return []
        every = [row["label"] for row in self.types(10_000)]
        vectors: Dict[str, Any] = {}
        if embed is not None:
            try:
                found = embed(every)
                vectors = {label: vector for label, vector in zip(every, found or []) if vector}
            except Exception:
                vectors = {}

        def alike(a: str, b: str) -> float:
            if a in vectors and b in vectors:
                va, vb = vectors[a], vectors[b]
                dot = sum(x * y for x, y in zip(va, vb))
                na = sum(x * x for x in va) ** 0.5
                nb = sum(y * y for y in vb) ** 0.5
                return dot / (na * nb) if na and nb else 0.0
            # No model of meanings: the words they share, a plural as its word ("requests" is "request").
            def words(text: str) -> set:
                return {one[:-1] if len(one) > 3 and one.endswith("s") else one for one in text.split()}
            wa, wb = words(a), words(b)
            return len(wa & wb) / len(wa | wb) if wa | wb else 0.0

        pairs = []
        for label in new:
            near = sorted(((alike(label, other), other) for other in every if other != label), reverse=True)
            kept = [(round(score, 3), other) for score, other in near[:3] if score >= close]
            self.db.execute("UPDATE item_types SET to_tidy = ? WHERE label = ?",
                            (json.dumps([other for _s, other in kept]), label))
            pairs += [(label, other, score) for score, other in kept]
        return pairs

    def merge_types(self, keep: str, gone: str, why: str = "") -> bool:
        """Two labels for one kind of thing made one: `gone` points to `keep`, its count added there. The items
        keep the words they were written with (found through `labels_of`)."""
        keep, gone = self.canonical(keep), self.canonical(gone)
        if not keep or not gone or keep == gone:
            return False
        row = self.db.query_one("SELECT count FROM item_types WHERE label = ?", (gone,))
        if row is None:
            return False
        self.db.execute("UPDATE item_types SET merged_into = ?, added_why = ? WHERE label = ?",
                        (keep, _clip(f"merged into {keep}: {why}", 200), gone))
        self.db.execute("UPDATE item_types SET count = count + ? WHERE label = ?", (int(row["count"] or 0), keep))
        return True

    def tidy_types(self, decide: Callable[[List[tuple]], List[Dict[str, Any]]],
                   embed: Optional[Callable[[List[str]], Any]] = None) -> Dict[str, Any]:
        """THE TIDY: the new labels' near ones found (`close_pairs`), and `decide(pairs)` - the small model - says of
        each pair whether it is one kind of thing and which label stays; those are merged."""
        pairs = self.close_pairs(embed)
        if not pairs:
            return {"pairs": 0, "merged": 0}
        merged = 0
        for one in decide(pairs) or []:
            if not isinstance(one, dict) or one.get("same") is not True:
                continue
            a, b = label_of(one.get("a")), label_of(one.get("b"))
            keep = label_of(one.get("keep")) or b
            gone = a if keep == b else b
            if {a, b} != {keep, gone}:
                continue
            merged += int(self.merge_types(keep, gone, str(one.get("why") or "")))
        return {"pairs": len(pairs), "merged": merged}

    # -- the items --------------------------------------------------------------------------------
    def add_for_state(self, state_id: str, seen_at: str, items: Sequence[Dict[str, Any]]) -> List[str]:
        """A state's items, kept - each its type counted - open, with no project yet."""
        made = []
        now = _now()
        # ONE CLOCK (common/times.py, 2026-11-28): when it was seen kept in UTC, as every moment is.
        from ...common.times import utc_text
        seen_at = utc_text(seen_at) if seen_at else seen_at
        for one in items:
            label = self.use_type(one.get("type") or "", one.get("type_new_why") or "", now)
            ident = "item_" + uuid.uuid4().hex[:16]
            self.db.execute(
                "INSERT INTO state_items (id, state_id, scope, kind, type, text, quote, who, due, "
                "condition, details, evidence, seen_at, seen, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ident, state_id, self.scope, one["kind"], label, one["text"], one.get("quote") or "",
                 json.dumps(self._named([dict(person) if isinstance(person, dict) else person
                                         for person in one.get("who") or []]), ensure_ascii=False),
                 one.get("due") or "",
                 one.get("condition") or "", one.get("details") or "", json.dumps(one.get("evidence") or []),
                 seen_at or now,
                 json.dumps([[state_id, seen_at or now]]), now))
            made.append(ident)
        return made

    def of_state(self, state_id: str) -> List[Dict[str, Any]]:
        return [self._row(row) for row in self.db.query(
            "SELECT * FROM state_items WHERE state_id = ? ORDER BY created_at, id", (state_id,))]

    def get(self, item_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM state_items WHERE id = ?", (item_id,))
        return self._row(row) if row else None

    # -- carried to the projects (code, after each round of the state heartbeat) -------------------
    def sync_tasks(self, tasks: Sequence[Dict[str, Any]],
                   people_of: Callable[[str], List[Dict[str, Any]]]) -> Dict[str, int]:
        """THE ITEMS AND THE PEOPLE OF THESE TASKS' STATES, TO THE TASKS' PROJECTS: each item's
        project set to its state's task's (a routine task's: none); a row of person_matters for
        each person a state names - its people (`people_of(state_id)`, the state's metadata
        "people") and its items' - with a contact id; then the same item seen twice in a project
        made one. Run again over the same tasks it changes nothing."""
        touched: set = set()
        carried = linked = 0
        for task in tasks:
            pid = "" if task.get("kind") == "routine" else str(task.get("project_id") or "")
            tid = str(task.get("id") or "")
            for sid in task.get("states") or []:
                sid = str(sid)
                rows = self.db.query("SELECT id, project_id, who, seen_at FROM state_items WHERE state_id = ?",
                                     (sid,))
                for row in rows:
                    if row["project_id"] != pid:
                        self.db.execute("UPDATE state_items SET project_id = ? WHERE id = ?", (pid, row["id"]))
                        carried += 1
                    touched.add(pid)
                people = set()
                try:
                    people |= {str(one.get("id")) for one in people_of(sid) or [] if one.get("id")}
                except Exception:
                    pass
                for row in rows:
                    people |= {str(one.get("id")) for one in self._row(row)["who"] if one.get("id")}
                self.db.execute("DELETE FROM person_matters WHERE state_id = ? AND scope = ?", (sid, self.scope))
                if not pid:
                    continue
                from ...common.times import utc_text
                at = str(utc_text(task.get("ends_at") or task.get("starts_at") or task.get("written_at") or _now()))
                for person in sorted(people):
                    self.db.execute(
                        "INSERT OR REPLACE INTO person_matters (person_id, project_id, scope, task_id, state_id, at) "
                        "VALUES (?, ?, ?, ?, ?, ?)", (person, pid, self.scope, tid, sid, at))
                    linked += 1
        merged = sum(self.merge_same(pid) for pid in touched if pid)
        return {"carried": carried, "linked": linked, "merged": merged}

    @staticmethod
    def _same_key(row: Dict[str, Any]) -> tuple:
        said = " ".join(str(row.get("quote") or "").split()).casefold()
        text = " ".join(str(row.get("text") or "").split()).casefold()
        return (row.get("kind"), row.get("type"), said or text)

    def merge_same(self, project_id: str) -> int:
        """The same item seen in several states of one project - the same kind, type and words -
        made one: the first seen kept, every sighting on it, the rest handled as the same."""
        rows = [self._row(row) for row in self.db.query(
            "SELECT * FROM state_items WHERE scope = ? AND project_id = ? AND status = 'open' "
            "ORDER BY seen_at, created_at, id", (self.scope, project_id))]
        first: Dict[tuple, Dict[str, Any]] = {}
        merged = 0
        now = _now()
        for row in rows:
            key = self._same_key(row)
            kept = first.get(key)
            if kept is None:
                first[key] = row
                continue
            seen = list(kept["seen"]) + [one for one in row["seen"] if one not in kept["seen"]]
            kept["seen"] = seen
            self.db.execute("UPDATE state_items SET seen = ? WHERE id = ?", (json.dumps(seen), kept["id"]))
            self.db.execute("UPDATE state_items SET status = 'handled', became = ?, handled_at = ? WHERE id = ?",
                            (f"same:{kept['id']}", now, row["id"]))
            merged += 1
        return merged

    # -- earlier things of the same kind (the user, 2026-11-25: "type list, exact match") ------------------------------
    def labels_of(self, label: str) -> List[str]:
        """Every label that is this one: itself and those merged into it, however far back."""
        target = self.canonical(label)
        if not target:
            return []
        out, frontier = [target], [target]
        while frontier:
            rows = self.db.query(f"SELECT label FROM item_types WHERE merged_into IN "
                                 f"({','.join('?' * len(frontier))})", tuple(frontier))
            frontier = [row["label"] for row in rows if row["label"] not in out]
            out += frontier
        return out

    def precedents(self, kind: str, label: str, besides: Sequence[str] = (), before: str = "",
                   most: int = 5) -> List[Dict[str, Any]]:
        """EARLIER THINGS OF THE SAME KIND: items of the same kind and type (merged labels counted as one) in any
        project - handled ones first, the newest first - each with what it became and what the user did after:
        the next states with the same people."""
        labels = self.labels_of(label)
        if not labels or kind not in ITEM_KINDS:
            return []
        sql = (f"SELECT * FROM state_items WHERE scope = ? AND kind = ? AND type IN ({','.join('?' * len(labels))})"
               " AND became NOT LIKE 'same:%'")
        args: List[Any] = [self.scope, kind, *labels]
        if before:
            from ...common.times import utc_text
            sql += " AND seen_at < ?"
            args.append(utc_text(before))
        rows = [self._row(row) for row in self.db.query(
            sql + " ORDER BY CASE status WHEN 'handled' THEN 0 ELSE 1 END, seen_at DESC LIMIT ?",
            tuple(args + [most + len(besides)]))]
        out = []
        for row in rows:
            if row["id"] in besides:
                continue
            people = [one["id"] for one in row["who"] if one.get("id")]
            after: List[Dict[str, Any]] = []
            if people:
                after = self.db.query(
                    f"SELECT DISTINCT state_id, MIN(at) AS at FROM person_matters WHERE scope = ? AND person_id IN "
                    f"({','.join('?' * len(people))}) AND at > ? AND state_id != ? GROUP BY state_id ORDER BY at LIMIT 3",
                    (self.scope, *people, row["seen_at"], row["state_id"]))
            row["after"] = [{"state": one["state_id"], "at": one["at"]} for one in after]
            out.append(row)
            if len(out) >= most:
                break
        return out

    def relink_names(self, since: str = "") -> int:
        """THE NAMES NOT YET A CONTACT'S, LOOKED AT AGAIN - after the contacts' upkeep added people: an item's who
        written by a name only is given the contact's id when the name is now exactly theirs, and the person is
        put in the item's project - AND IN ITS THING AND ITS STATE (the user, 2026-12-23: "联系人表更新后，名字对上 id
        的人，同时补到这条事项所属的事情上，以及那条记录的 people 上": a thing made while its person was not yet a
        contact had no one in it, so nothing of that person led to it)."""
        self.forget_names()
        sql = "SELECT * FROM state_items WHERE scope = ? AND who LIKE ?"
        args: List[Any] = [self.scope, '%"id": ""%']
        if since:
            from ...common.times import utc_text
            sql += " AND seen_at >= ?"
            args.append(utc_text(since))
        linked, again = 0, []
        for row in self.db.query(sql + " LIMIT 2000", tuple(args)):
            who = self._row(row)["who"]
            changed = False
            for one in who:
                if not one.get("id") and one.get("name"):
                    ident = self.contact_id(one["name"])
                    if ident:
                        one["id"], changed = ident, True
                        self._link_in_thing(str(row.get("thing_id") or ""), one["name"], ident)
                        if self._link_in_state(str(row.get("state_id") or ""), one["name"], ident):
                            again.append(str(row["state_id"]))
                        if row.get("project_id"):
                            self.db.execute(
                                "INSERT OR IGNORE INTO person_matters (person_id, project_id, scope, task_id, "
                                "state_id, at) VALUES (?, ?, ?, '', ?, ?)",
                                (ident, row["project_id"], self.scope, row["state_id"], row["seen_at"]))
                        linked += 1
            if changed:
                self.db.execute("UPDATE state_items SET who = ? WHERE id = ?",
                                (json.dumps(who, ensure_ascii=False), row["id"]))
        if again:
            # ... and the search index reads those states again, their people now with ids (search/indexer.py).
            try:
                from ..search.indexer import read_again
                read_again(self.db, again)
            except Exception:
                log.warning("the states given ids could not be put to the search again", exc_info=True)
        return linked

    def _link_in_thing(self, thing_id: str, name: str, ident: str) -> None:
        """The person in the item's thing: its entry of that name given the id, or the person added to its who."""
        if not thing_id:
            return
        row = self.db.query_one("SELECT who FROM things WHERE id = ?", (thing_id,))
        if not row:
            return
        try:
            who = json.loads(row.get("who") or "[]")
        except (TypeError, ValueError):
            return
        if not isinstance(who, list) or any(isinstance(one, dict) and one.get("id") == ident for one in who):
            return
        named = next((one for one in who if isinstance(one, dict) and not one.get("id")
                      and self.contact_id(one.get("name") or "") == ident), None)
        if named is not None:
            named["id"] = ident
        else:
            who.append({"id": ident, "name": name})
        self.db.execute("UPDATE things SET who = ? WHERE id = ?", (json.dumps(who, ensure_ascii=False), thing_id))

    def _link_in_state(self, state_id: str, name: str, ident: str) -> bool:
        """The person in the item's state: its people's entry of that name, with no id yet, given the id. Whether
        it was."""
        if not state_id:
            return False
        row = self.db.query_one("SELECT metadata FROM states WHERE id = ?", (state_id,))
        if not row:
            return False
        try:
            meta = json.loads(row.get("metadata") or "{}")
        except (TypeError, ValueError):
            return False
        people = meta.get("people") if isinstance(meta, dict) else None
        if not isinstance(people, list):
            return False
        named = [one for one in people if isinstance(one, dict) and not one.get("id") and self.contact_id(one.get("name") or "") == ident]
        if not named:
            return False
        for one in named:
            one["id"] = ident
        self.db.execute("UPDATE states SET metadata = ? WHERE id = ?", (json.dumps(meta, ensure_ascii=False), state_id))
        return True

    def mark(self, became: Dict[str, str]) -> int:
        """Items handled: item id -> what each became (todo:<id>, wait:<id>, same:<item>, none:<why>). Only open
        ones are changed."""
        now, done = _now(), 0
        for ident, said in became.items():
            cursor = self.db.execute("UPDATE state_items SET status = 'handled', became = ?, handled_at = ? "
                                     "WHERE id = ? AND status = 'open'", (str(said)[:300], now, ident))
            done += int(getattr(cursor, "rowcount", 0) or 0)
        return done

    def of_project(self, project_id: str, status: str = "open") -> List[Dict[str, Any]]:
        sql = "SELECT * FROM state_items WHERE scope = ? AND project_id = ?"
        args: List[Any] = [self.scope, project_id]
        if status:
            sql += " AND status = ?"
            args.append(status)
        return [self._row(row) for row in self.db.query(sql + " ORDER BY seen_at, id", tuple(args))]

    def _row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(row)
        for key in ("who", "seen", "evidence"):
            try:
                out[key] = json.loads(out.get(key) or "[]")
            except (TypeError, ValueError):
                out[key] = []
        out["who"] = self._named(out["who"])
        return out

    def _named(self, who: Any) -> Any:
        """EACH PERSON WITH A CONTACT'S ID AND NO NAME GIVEN THE CONTACT'S NAME, BY CODE (the user, 2026-12-13: "如果有id
        没有名字就自动补全（如果能补的话)"): the state step at times writes a person as their id alone - kept so, the work
        reading the item had an id to look up or guess at. Named as they are kept now; an id of no contact (or of one
        deleted) left as it is. Done as an item is kept, and as one is read - those kept before too."""
        if not isinstance(who, list):
            return who
        for one in who:
            if isinstance(one, dict) and str(one.get("id") or "").startswith("person_") \
                    and not str(one.get("name") or "").strip():
                name = self._contact_name(str(one["id"]))
                if name:
                    one["name"] = name
        return who

    def _contact_name(self, ident: str) -> str:
        """A contact's name by their id - "" when there is none (connection_people; read only)."""
        try:
            row = self.db.query_one("SELECT name FROM connection_people WHERE id = ? AND COALESCE(deleted_at, '') = ''",
                                    (ident,))
        except Exception:                                  # no contacts kept here
            return ""
        return _clip(row["name"], 120) if row and row["name"] else ""


def who_names(who: Iterable[Dict[str, str]]) -> List[str]:
    return [str(one.get("name") or one.get("id") or "") for one in who if one]


__all__ = ["ITEM_KINDS", "MOST_ITEMS", "MOST_PEOPLE", "DETAIL_MOST", "TYPES_SHOWN", "Items",
           "label_of", "read_items", "read_people", "who_names"]
