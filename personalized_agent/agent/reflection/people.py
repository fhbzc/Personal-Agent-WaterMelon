"""THE PEOPLE AS THE REFLECTION KNOWS THEM (trials C4/C5, 2026-12-20; the user: "每次涉及人的时候，都会自动调用和这个人关系的
那段话作为context"; "一句话summary + 一段话"; "根据activity进行提醒"). Nothing here calls a model.

- WHO A NAME IS: a contact by their name, another name of theirs or what they are called (connection_people), a name
  written "林小雨 (Rain)" by either part - never the people a record was linked to (that mis-attached: 240 of 317).
- WHAT IS OPEN WITH THEM: the promises, asks and waits with them of the last 30 days whose to-do is still open or
  waiting (or was closed only later than the moment asked of) - and, for the reflection's writing, every one of them
  with its to-do's status then."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

#: The head the lines are given under, where they are given with records (the trial's, people_lib.HEAD).
# EACH ONE WHOLE (the user, 2026-12-22: "无论大模型还是小模型，能不能都给没了结的事情+description"): the line, how they stand
# with the user (the reflection's paragraph) and what is open with them now - wherever people are given.
HEAD = ("PEOPLE IN THESE RECORDS (each one's line, how they stand with the user and what is open with them now; "
        "whole):")


def _list(value: Any) -> List[Any]:
    try:
        found = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    return found if isinstance(found, list) else []


def contacts(db: Any) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Set[str]]]:
    """The user's contacts (not themselves, not deleted) by id, and every name of theirs (lower case) -> their ids."""
    rows = {r["id"]: dict(r) for r in db.query(
        "SELECT * FROM connection_people WHERE (deleted_at IS NULL OR deleted_at = '') AND NOT COALESCE(is_self, 0)")}
    names: Dict[str, Set[str]] = {}
    for r in rows.values():
        alls = [r.get("name") or ""] + [x if isinstance(x, str) else ((x or {}).get("name") or (x or {}).get("as") or "")
                                        for x in _list(r.get("aliases")) + _list(r.get("called"))]
        r["_names"] = sorted({" ".join(str(n).split()) for n in alls if len(" ".join(str(n).split())) >= 2})
        for n in r["_names"]:
            names.setdefault(n.lower(), set()).add(r["id"])
    return rows, names


def card(r: Dict[str, Any]) -> str:
    """A contact as the people's call is shown them."""
    knows = "; ".join(str(k.get("what") or "") for k in _list(r.get("knows")) if isinstance(k, dict))[:600]
    ties = "; ".join(str(x) if isinstance(x, str) else json.dumps(x, ensure_ascii=False)
                     for x in _list(r.get("relationships")))[:600]
    parts = [f"id={r['id']} name={r['name']}", "other names: " + ", ".join(n for n in r["_names"] if n != r["name"]),
             f"relationship: {r.get('relationship') or ''} | closeness: {r.get('closeness') or ''} | ties: {ties}",
             f"org/role: {r.get('org') or ''} / {r.get('role') or ''} | location: {r.get('location') or ''}",
             f"line (written before): {r.get('summary') or ''}", f"recent (written before): {r.get('recent') or ''}",
             f"knows: {knows}"]
    return "\n".join(p for p in parts if not p.endswith(": ") and not p.endswith(":"))


def who(name: Any, names: Dict[str, Set[str]]) -> Set[str]:
    """The contacts a name the model wrote is - "林小雨 (Rain)" by either part."""
    n = " ".join(str(name).split()).lower()
    if n in names:
        return names[n]
    for part in [re.sub(r"\s*[(（].*?[)）]\s*", "", n)] + re.findall(r"[(（](.*?)[)）]", n):
        if part.strip() in names:
            return names[part.strip()]
    return set()


def named_in(text: str, names: Dict[str, Set[str]]) -> List[str]:
    """The contacts named in a text: a Chinese name anywhere in it, a Latin one as a whole word - the longest first."""
    low, out = str(text or "").lower(), []
    for n, ids in sorted(names.items(), key=lambda kv: -len(kv[0])):
        if len(n) < 2:
            continue
        hit = (n in low) if re.search(r"[^\x00-\x7f]", n) else re.search(
            r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])", low)
        if hit:
            out += [i for i in sorted(ids) if i not in out]
    return out


def named_counts(text: str, names: Dict[str, Set[str]]) -> Dict[str, int]:
    """How often each contact is named in a text (as `named_in` finds a name), the most named first."""
    low, out = str(text or "").lower(), {}
    for n, ids in names.items():
        if len(n) < 2:
            continue
        times = low.count(n) if re.search(r"[^\x00-\x7f]", n) else len(re.findall(
            r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])", low))
        for i in ids if times else ():
            out[i] = max(out.get(i, 0), times)
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def items_by_person(db: Any, at: str) -> Dict[str, List[str]]:
    """For the people's call: each person's promises, asks and waits of the 30 days before `at` (UTC ISO), each with
    the status its to-do had then."""
    out: Dict[str, List[str]] = {}
    for r in db.query(
            "SELECT i.kind, i.text, i.quote, i.who, i.due, i.seen_at, t.status, t.closed_at, t.title FROM state_items i "
            "LEFT JOIN things t ON t.id = substr(i.became, 7) WHERE i.who LIKE '%person_%' AND i.seen_at < ? "
            "AND i.seen_at > datetime(?, '-30 days')", (at, at)):
        if r["closed_at"] and r["closed_at"] < at:
            state = f"to-do {r['status']} {r['closed_at'][:10]}"
        elif r["title"]:
            state = "to-do open then"
        else:
            state = "no to-do"
        line = (f"- {str(r['seen_at'])[:10]} {r['kind']}: {r['text']}" + (f" (due {r['due']})" if r["due"] else "")
                + f" [{state}]" + (f"\n  said: {str(r['quote'])[:240]}" if r["quote"] else ""))
        for p in _list(r["who"]):
            if isinstance(p, dict) and p.get("id"):
                out.setdefault(p["id"], []).append(line)
    return out


def open_items(db: Any, at: str) -> Dict[str, List[str]]:
    """What is open with each person at `at` (UTC ISO): of the 30 days before it, the promises, asks and waits whose
    to-do is open or waiting, or was closed only later."""
    out: Dict[str, List[str]] = {}
    for r in db.query(
            "SELECT i.kind, i.text, i.who, i.due, i.seen_at FROM state_items i JOIN things t ON t.id = substr(i.became, 7) "
            "WHERE i.who LIKE '%person_%' AND i.seen_at < ? AND i.seen_at > datetime(?, '-30 days') "
            "AND (t.status IN ('open', 'waiting') OR t.closed_at > ?)", (at, at, at)):
        for p in _list(r["who"]):
            if isinstance(p, dict) and p.get("id"):
                out.setdefault(p["id"], []).append(f"{str(r['seen_at'])[:10]} {r['kind']}: {r['text']}"
                                                   + (f" (due {r['due']})" if r["due"] else ""))
    return out


def lines(pids: Iterable[str], notes: Dict[str, Dict[str, Any]], opened: Dict[str, List[str]],
          shown: Optional[Set[str]] = None) -> List[str]:
    """Each person's line, with what is open with them - those with no note, or `shown` already, left out (and added
    to `shown`)."""
    shown = set() if shown is None else shown
    got = [p for p in dict.fromkeys(pids) if p in notes and p not in shown]
    shown.update(got)
    out: List[str] = []
    for p in got:
        out.append(f"{p} {notes[p].get('name', '')} ({notes[p].get('at', '')}): {notes[p].get('line', '')}")
        if notes[p].get("paragraph"):
            out.append(f"    how they stand: {notes[p]['paragraph']}")
        out += [f"    open with them: {x}" for x in opened.get(p, [])]
    return out


__all__ = ["HEAD", "contacts", "card", "who", "named_in", "named_counts", "items_by_person", "open_items", "lines"]
