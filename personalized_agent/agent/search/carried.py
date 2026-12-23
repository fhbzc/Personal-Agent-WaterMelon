"""WHAT THE CHAT USED BEFORE, CARRIED INTO ITS NEXT SESSION (the user, 2026-12-20: "chat的时候，能不能有一个context的
cache, 比如之前一个model搜索找到的话被model标为used, 这个context就留着，下一次如果是同一个topic继续给，好多次没用了再删掉
cache" - "好").

A side-panel session kept alive holds everything its turns searched and read; begun again (idle past the hour, or not
to be resumed) it is given the conversation's words and nothing of what was found - not even what was used, the "Used:"
line being taken off every answer (common/used_results.py). So a new session's opening carries the records the chat
used before (table used_entities, place "chat"): each its type and id, the day last used, its title and the first
~100 characters of what was seen of it (the user: "只给标题，是不是描述给100个字之类？" - "好"). Each is numbered c1, c2,
... for that session; named in an answer's "Used:" line it is used again. Which of them matter to what is asked is the
model's to judge; it opens one whole by its id.

LET GO WHEN NOT USED (the user: "好多次没用了再删掉"): a record carried into a session and not used in it counts once;
FIVE such sessions in a row and it is no longer carried - until a search finds it and it is used again. At most THIRTY,
the most lately used. A file now in a private folder is never carried (common/privacy_folders.py).

Nothing here judges: the code keeps what the model named and counts the sessions it was given in. Kept in the
database's kv table (`chat_carried.<conversation>`): the session's numbers, and each record's count.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List

log = logging.getLogger(__name__)

#: How many are carried at most, the most lately used; after how many sessions given and not used one is let go;
#: how much of what was seen of each is said.
CARRIED_MOST, LET_GO_AFTER, DESCRIBED_CHARS = 30, 5, 100
#: Where a conversation's carried records are kept (kv).
KEPT = "chat_carried.{0}"
#: The place whose uses are carried (common/used_results.py PLACES).
PLACE = "chat"

HEAD = ("[RECORDS YOU USED IN EARLIER SESSIONS OF THIS CHAT - carried over, since this session does not hold what "
        "they found. Each: its number for this session, its id, the day last used, its title and the start of what "
        "you saw of it. They may have nothing to do with what is asked now: use one only when it bears on it, and "
        "open it whole by its id when the start is not enough. One that helped: name its number in your Used line, "
        "as any other (Used: r3, c2).]\n")

_FIELDS = ("title", "name", "subject", "summary", "insight", "description", "detail", "text", "said", "snippet",
           "content", "words", "card")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _flat(value: Any) -> str:
    return " ".join(str(value or "").split())


def _cut(words: str, most: int) -> str:
    """At most about `most` characters: at a sentence's end where one is near, else at a word's, with "…"."""
    if len(words) <= most:
        return words
    near = words[:most + 40]
    ends = [found.end() for found in re.finditer(r"[.!?。！？](\s|$)", near) if found.end() >= most * 0.6]
    if ends:
        return near[:ends[0]].rstrip()
    cut = words[:most]
    space = cut.rfind(" ")
    return (cut[:space] if space >= most * 0.6 else cut).rstrip(" ,;:-") + "…"


def described(entity: Dict[str, Any]) -> str:
    """ITS TITLE AND THE FIRST ~100 CHARACTERS OF WHAT WAS SEEN OF IT - its words, not the JSON it came in. A title
    that is only the start of its words (a title cut from them) is not said apart: its words are, ~100 past it."""
    seen = str(entity.get("seen") or "")
    words = seen
    try:
        found = json.loads(seen) if seen.lstrip().startswith("{") else None
    except ValueError:
        found = None
    if isinstance(found, dict):
        words = " ".join(_flat(found.get(key)) for key in _FIELDS
                         if isinstance(found.get(key), str) and found.get(key).strip())
    words, title = _flat(words), _flat(entity.get("title"))
    if title and words.startswith(title):
        return _cut(words, len(title) + DESCRIBED_CHARS)
    about = _cut(words, DESCRIBED_CHARS)
    return f"{title} - {about}" if title and about else (title or about)


def _kept(db: Any, conversation: str) -> Dict[str, Any]:
    try:
        row = db.query_one("SELECT value FROM kv WHERE key = ?", (KEPT.format(conversation),))
        said = json.loads(row["value"] or "{}") if row is not None else {}
        return said if isinstance(said, dict) else {}
    except Exception:
        log.debug("the carried records could not be read back", exc_info=True)
        return {}


def _keep(db: Any, conversation: str, said: Dict[str, Any]) -> None:
    try:
        db.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                   (KEPT.format(conversation), json.dumps(said, ensure_ascii=False)))
    except Exception:
        log.debug("the carried records could not be kept", exc_info=True)


def _key(entity: Dict[str, Any]) -> str:
    return f"{entity.get('type') or ''}|{entity.get('id') or ''}"


def _uses(db: Any) -> List[Dict[str, Any]]:
    """Every record the chat used, each once - the latest use, with the fullest seen of it and its title then."""
    out: Dict[str, Dict[str, Any]] = {}
    try:
        rows = db.query("SELECT at, entities FROM used_entities WHERE place = ? ORDER BY at, rowid", (PLACE,))
    except Exception:
        log.debug("what the chat used could not be read", exc_info=True)
        return []
    for row in rows:
        try:
            entities = json.loads(row["entities"] or "[]")
        except ValueError:
            continue
        for one in entities if isinstance(entities, list) else []:
            if not isinstance(one, dict) or not one.get("id"):
                continue
            key = _key(one)
            had = out.get(key, {})
            seen = str(one.get("seen") or "")
            out[key] = {"type": str(one.get("type") or ""), "id": str(one["id"]),
                        "title": str(one.get("title") or had.get("title") or ""),
                        "seen": seen if len(seen) >= len(str(had.get("seen") or "")) else had.get("seen", ""),
                        "used_at": str(row["at"] or "")}
    return sorted(out.values(), key=lambda one: one["used_at"], reverse=True)


def _private(entity: Dict[str, Any]) -> bool:
    if entity.get("type") != "file":
        return False
    try:
        from ...common.privacy_folders import is_private
        return bool(is_private(entity.get("id")))
    except Exception:
        return True                       # not known to be open: not carried


def carried(db: Any, conversation: str) -> List[Dict[str, Any]]:
    """The records to carry into a session of this conversation begun now, the most lately used first: those not let
    go - given in LET_GO_AFTER sessions running and used in none - at most CARRIED_MOST."""
    if db is None or not conversation:
        return []
    counts = (_kept(db, conversation).get("counts") or {})
    out = []
    for one in _uses(db):
        count = counts.get(_key(one)) or {}
        unused = int(count.get("unused") or 0)
        if count.get("given_at") and one["used_at"] > str(count["given_at"]):
            unused = 0                    # used again since it was last carried
        if unused >= LET_GO_AFTER or _private(one):
            continue
        out.append(dict(one, unused=unused))
        if len(out) >= CARRIED_MOST:
            break
    return out


def block(records: Iterable[Dict[str, Any]]) -> str:
    """The records as words for a session's opening, each its number c1, c2, ... - "" for none."""
    lines = []
    for number, one in enumerate(records, start=1):
        day = str(one.get("used_at") or "")[:10]
        lines.append(f"c{number} [{one['id']}] {one.get('type') or 'record'}, used {day}: {described(one)}")
    return (HEAD + "\n".join(lines) + "\n") if lines else ""


def begun(db: Any, conversation: str, records: List[Dict[str, Any]]) -> None:
    """A session begun with these carried into it: their numbers for it kept, and each one's count - one more session
    given and not (yet) used; used since it was last carried, it begins again from none."""
    if db is None or not conversation:
        return
    said = _kept(db, conversation)
    counts = dict(said.get("counts") or {})
    now = _now().isoformat()
    for one in records:
        counts[_key(one)] = {"given_at": now, "unused": int(one.get("unused") or 0) + 1}
    said = {"session": {f"c{number}": {key: one.get(key) for key in ("type", "id", "title", "seen")}
                        for number, one in enumerate(records, start=1)},
            "begun_at": now, "counts": counts}
    _keep(db, conversation, said)


def named(db: Any, conversation: str, refs: Iterable[str]) -> List[Dict[str, Any]]:
    """The carried records an answer's Used line names by their numbers (c2), as numbered in this session."""
    if db is None or not conversation:
        return []
    session = _kept(db, conversation).get("session") or {}
    out, seen = [], set()
    for ref in refs:
        key = str(ref or "").strip().lower()
        one = session.get(key)
        if isinstance(one, dict) and key not in seen:
            seen.add(key)
            out.append(dict(one))
    return out


def as_results(records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The records as a numbered tool's results (common/used_results.py, the tool "carried"): each its kind and id, so
    the turn's own numbers are given them and what it used is kept as any search's."""
    return [{"id": one.get("id"), "kind": one.get("type") or "", "title": one.get("title") or "",
             "text": described(one)} for one in records]


__all__ = ["carried", "block", "begun", "named", "as_results", "described", "CARRIED_MOST", "LET_GO_AFTER",
           "DESCRIBED_CHARS", "HEAD"]
