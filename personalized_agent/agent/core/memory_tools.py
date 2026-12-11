"""THE CHAT'S SEARCHES OF WHAT THE APPLICATION KEEPS (the user, 2026-11-07: retrieval comes back
as TOOLS, each saying what it finds and when to use it - the model decides whether to search).

    search_conversations  THE LOOK-BACK (the user, 2026-11-22): the full text of this conversation and their
                          others, by words and/or a time, and the messages around one found - the exact words a
                          long conversation's summary no longer holds (agent_core `fold`)

(No search of the lessons: the user, 2026-11-22 - the chat keeps its own memory, agent/memory_files.py. No
search of the projects and tasks, nor of the activity: what the user did, their things and contacts are found by the
one search of their record, search_context - agent/search/; the user, 2026-11-28: "我觉得应该收拢search".)

Nothing is given with a message: the old library search was taken out of the chat on
2026-10-06 because what it gave unasked was a quarter duplicates, mechanical lines ("1886 files
edited", "16 pages on www.amazon.com", "firefox.exe - 13:39"), the agent's own heartbeat notes,
and so much of it (~150k characters) that answers failed. So each search here gives one copy of
each thing, leaves the mechanical lines and the agent's own records out, and stops at
`MOST_CHARS`, saying how many more there were.

READ ONLY: every search reads through `ReadOnly`, which refuses any write.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from ...models.base import ToolSpec

log = logging.getLogger(__name__)

#: All one search gives back, in characters; one item at most; and items, unless asked for fewer.
MOST_CHARS, MOST_ITEM, MOST_ITEMS = 6000, 600, 20
#: With no words and no time, the activity of this many hours before now.
LAST_HOURS = 24
#: The rows looked through for one search.
MOST_ROWS = 5000
NAMES = ("search_conversations",)
#: THE LOOK-BACK: the messages holding the words looked through, newest first, at most; found ones given,
#: unless asked for fewer or more (at most MOST_FOUND); a found one's passage, in characters; the messages read
#: before and after one, unless asked (at most MOST_AROUND each way); all those read, in characters.
LOOK_ROWS, FOUND, MOST_FOUND, PASSAGE = 20000, 12, 30, 320
AROUND, MOST_AROUND, AROUND_CHARS = 4, 20, 12000
#: Words the database is asked to look for at most (each LIKE reads every message: over 50,000 messages,
#: 57 MB, one took 0.4 s, twelve 2.8 s - measured 2026-11-22).
MOST_PATTERNS = 12


class ReadOnly:
    """A database that only reads: what these searches are given, so none of them can write."""

    def __init__(self, db: Any) -> None:
        self._db = db

    def query(self, sql: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        if not re.match(r"\s*(select|with)\b", str(sql), re.I):
            raise PermissionError("the chat's searches only read")
        return self._db.query(sql, params)

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> Optional[Dict[str, Any]]:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, *_args: Any, **_kwargs: Any) -> Any:
        raise PermissionError("the chat's searches only read")

    executemany = execute


# -- one copy of each, and no noise ------------------------------------------------------------
#: Counts and nothing else: "1886 files edited", "16 pages on www.amazon.com".
_COUNT = re.compile(r"^\W*\d[\d,.]*\s+[^\W\d]+(\s+[^\W\d]+)?(\s+(on|in|at|from|of)\s+\S+)?\W*$", re.I)
#: An application and a time and nothing else: "firefox.exe - 13:39", "Slack — 09:02".
_APP_TIME = re.compile(r"^\W*(\S+\.(exe|app)\b.*?|[\w.\-]+\s*[-–—|]\s*)\d{1,2}:\d{2}(:\d{2})?\W*$", re.I)
_APP_ALONE = re.compile(r"^\W*\S+\.(exe|app)\W*$", re.I)
#: What the agent wrote of itself: its checks, its scheduled tasks, its heartbeat.
_AGENTS_OWN = re.compile(r"^\W*(the agent\b|scheduled:|heartbeat\b|maintenance\b|"
                         r"the (state |agent )?heartbeat\b)", re.I)


def noise(text: Any) -> bool:
    """A mechanical line: a bare count, an application and a time, or nearly nothing."""
    text = " ".join(str(text or "").split())
    return (len(text) < 3 or bool(_COUNT.match(text)) or bool(_APP_TIME.match(text))
            or bool(_APP_ALONE.match(text)))


def agents_own(text: Any) -> bool:
    return bool(_AGENTS_OWN.match(str(text or "")))


def _clean(text: Any) -> str:
    """Its lines that say something, as one line."""
    lines = [" ".join(one.split()) for one in str(text or "").splitlines()]
    return " ".join(one for one in lines if one and not noise(one))


def _key(text: Any) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", str(text or "").casefold()).split())


def _words(text: Any) -> set:
    from ...heartbeat.lessons.retrieve import words_of
    return words_of(text)


def _score(query: str, asked: set, text: str) -> float:
    """How much of what was asked for this holds: its words, or the words as written."""
    if not query:
        return 1.0
    low = text.casefold()
    whole = 1.0 if query.casefold() in low else 0.0
    if not asked:
        return whole
    return len(asked & _words(text)) / len(asked) + whole


def _limit(args: Dict[str, Any]) -> int:
    try:
        return max(1, min(50, int(args.get("limit") or MOST_ITEMS)))
    except (TypeError, ValueError):
        return MOST_ITEMS


def _header(line: str) -> bool:
    """A heading inside the results ("WHAT THE USER ACTUALLY DID:"), not an item."""
    return bool(line) and not line.startswith(("-", " ")) and line.rstrip().endswith(":")


def _cut(line: str) -> str:
    return line if len(line) <= MOST_ITEM else line[:MOST_ITEM - 1].rstrip() + "…"


def packed(heading: str, lines: Iterable[str], total: int = 0, most: int = MOST_CHARS) -> str:
    """The heading and the lines, each once, each line cut at `MOST_ITEM`, all within `most`; and
    how many more of the `total` found there were."""
    out: List[str] = []
    seen: set = set()
    used, shown, items = len(heading) + 1, 0, 0
    for line in lines:
        if _header(line):
            out.append(line)
            used += len(line) + 1
            continue
        # The same thing kept twice is the same words under another id, date or kind.
        key = _key(re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", line))
        if not key or key in seen:
            continue
        seen.add(key)
        items += 1
        line = "\n".join(_cut(one) for one in line.split("\n"))
        if used + len(line) + 1 > most - 160:
            continue
        out.append(line)
        used += len(line) + 1
        shown += 1
    # A heading with nothing shown under it goes.
    out = [one for n, one in enumerate(out)
           if not _header(one) or (n + 1 < len(out) and not _header(out[n + 1]))]
    if not shown:
        return f"{heading}\nNothing found."
    left = max(total, items) - shown
    tail = (f"\n({left} more not shown: search with other words or a shorter time.)"
            if left > 0 else "")
    return heading + "\n" + "\n".join(out) + tail


def _day(stamp: Any) -> str:
    return str(stamp or "")[:10]


def _local(stamp: Any) -> str:
    """A stored time on the user's clock, with its offset (common/times.py `shown`)."""
    from ...common.times import shown
    return shown(stamp)


#: A stored time on the user's clock (the chat's summary says when each thing was: agent_core).
local_time = _local


def _moment(written: Any) -> Tuple[Optional[datetime], str]:
    from ...scheduler.core.given import time_given
    moment, _note, error = time_given({"at_local": str(written), "zone": "user"})
    return moment, error


# -- what was said in the conversations: THE LOOK-BACK (the user, 2026-11-22) -------------------------
#: Said around a word: kept off its ends when it is looked for as written.
_EDGES = ".,;:!?\"'()[]{}<>“”‘’。，；：！？、（）《》"
_CJK = re.compile(r"[぀-ヿ一-鿿가-힯]+")


def _looked_for(query: str) -> Tuple[str, List[str], List[str]]:
    """What a message is looked through for: the words whole, each word as written (numbers, ids and
    paths too - what a summary loses), and the pairs of Chinese, Japanese or Korean characters."""
    from ...heartbeat.lessons.retrieve import COMMON_WORDS
    whole = " ".join(query.lower().split())
    pieces = [one for one in dict.fromkeys(one.strip(_EDGES) for one in whole.split()) if one]
    # A letter alone or a word on every line ("the", "was") finds everything: looked for only when it is all.
    pieces = [one for one in pieces if len(one) > 1 and one not in COMMON_WORDS] or pieces
    grams: List[str] = []
    for run in _CJK.findall(whole):
        grams.extend(run[n:n + 2] for n in range(max(1, len(run) - 1)))
    return whole, pieces, list(dict.fromkeys(grams))


def _like(word: str) -> str:
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _passage(text: str, marks: List[str]) -> str:
    """The part of a message around the first of `marks` in it, on one line."""
    low = text.lower()
    at = next((low.find(one) for one in marks if one and one in low), 0)
    start = max(0, at - PASSAGE // 3)
    piece = " ".join(text[start:start + PASSAGE].split())
    return ("…" if start else "") + piece + ("…" if start + PASSAGE < len(text) else "")


def _titles(db: Any, ids: Iterable[str]) -> Dict[str, str]:
    """Each conversation's title as the chat lists it: its own, or the first thing the user said in it."""
    ids = list(dict.fromkeys(ids))
    if not ids:
        return {}
    rows = db.query(
        "SELECT c.id, COALESCE(NULLIF(c.title, ''), (SELECT substr(content, 1, 80) FROM messages "
        "WHERE conversation_id = c.id AND role = 'user' ORDER BY created_at, rowid LIMIT 1), "
        "'untitled') AS title FROM conversations c WHERE c.id IN (" + ",".join("?" * len(ids)) + ")",
        tuple(ids))
    return {row["id"]: " ".join(str(row.get("title") or "untitled").split())[:80] for row in rows}


def _a_test(row: Dict[str, Any]) -> bool:
    """Said in the chat debugger's runs: tests, never the user's own words."""
    metadata = str(row.get("metadata") or "")
    if "chat_debugger" not in metadata:
        return False
    try:
        return (json.loads(metadata) or {}).get("origin") == "chat_debugger"
    except ValueError:
        return False


def _who(role: Any) -> str:
    return "the user" if role == "user" else "you (the agent)"


def _how_many(value: Any, default: int, most: int, least: int = 0) -> int:
    try:
        return max(least, min(most, int(default if value is None or value == "" else value)))
    except (TypeError, ValueError):
        return default


def search_conversations(db: Any, args: Dict[str, Any]) -> Any:
    """The messages of the user's conversations holding the words (and/or said in the time asked), best
    match first - or, with `around`, the messages said around one. `_here`: the conversation asked from
    (agent_core puts it in), its own told apart."""
    here = str(args.get("_here") or "")
    if str(args.get("around") or "").strip():
        return _around(db, str(args["around"]).strip(), args, here)
    query = str(args.get("query") or "").strip()
    since: Optional[datetime] = None
    until: Optional[datetime] = None
    for key in ("from_local", "until_local"):
        if args.get(key):
            moment, error = _moment(args[key])
            if error or moment is None:
                return {"error": f"{key}: {error or 'could not be read'}"}
            if key == "from_local":
                since = moment
            else:
                until = moment
    if not query and since is None and until is None:
        return {"error": "say the words to look for, a time (from_local / until_local), or both"}
    if since and until and since >= until:
        return {"error": "from_local must be before until_local"}
    this_one = str(args.get("scope") or "all").strip().lower() == "this" and bool(here)
    where = ["role IN ('user', 'assistant')", "content != ''"]
    params: List[Any] = []
    if this_one:
        where.append("conversation_id = ?")
        params.append(here)
    who = str(args.get("who") or "").strip().lower()
    if who in ("user", "agent"):
        where.append("role = ?")
        params.append("user" if who == "user" else "assistant")
    if since is not None:
        where.append("created_at >= ?")
        params.append(since.astimezone(timezone.utc).isoformat())
    if until is not None:
        where.append("created_at <= ?")
        params.append(until.astimezone(timezone.utc).isoformat())
    whole, pieces, grams = _looked_for(query)
    # LOOKED FOR AND RANKED AS EVERY SEARCH BY WORDS (common/keyword_rank.py; the user, 2026-11-28: "这个对所有关键词命中的
    # search都是生效的"): a message holding any piece of the words, scored by the match.
    from ...common.keyword_rank import like_patterns, rank_texts
    patterns = like_patterns(query, most=MOST_PATTERNS * 2) if query else []
    if query and not patterns:
        patterns = [whole]
    if patterns:
        # LIKE: letters of any case (ASCII), and no copy of each message lowered first.
        where.append("(" + " OR ".join(["content LIKE ? ESCAPE '\\'"] * len(patterns)) + ")")
        params.extend(_like(one) for one in patterns)
    rows = db.query("SELECT id, conversation_id, created_at, role, content, metadata FROM messages "
                    f"WHERE {' AND '.join(where)} ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (*params, LOOK_ROWS))
    found: List[Tuple[float, int, Dict[str, Any]]] = []
    kept = [dict(row) for row in rows if not _a_test(row)]
    if query:
        order = {id(row): n for n, row in enumerate(kept)}
        found = [(-score, order[id(row)], row) for score, row in rank_texts(
            query, kept, lambda row: {"text": row.get("content")})]
    else:
        found = [(-1.0, -n, row) for n, row in enumerate(kept)]
    # The best match first, the newest among equals; a time alone, in the order said.
    found.sort(key=lambda one: one[:2])
    limit = _how_many(args.get("limit"), FOUND, MOST_FOUND, 1)
    shown = [one[2] for one in found[:limit]]
    titles = _titles(db, [str(one["conversation_id"]) for one in shown])
    lines = []
    for row in shown:
        cid = str(row["conversation_id"])
        place = f"in \"{titles.get(cid, 'untitled')}\"" + (" - this conversation" if cid == here else "")
        lines.append(f"- [{row['id']}] {_local(row['created_at'])}, {_who(row['role'])}, {place}: "
                     f"{_passage(str(row['content']), [whole, *pieces, *grams])}")
    span = (f" from {_local(since.isoformat())}" if since else "") + \
        (f" until {_local(until.isoformat())}" if until else "")
    scope = "this conversation" if this_one else "the user's conversations with you"
    heading = (f"Messages in {scope}{f' holding {query!r}' if query else ''}{span}, "
               + ("best match first, the newest among equals:" if query else "in the order said:"))
    said = packed(heading, lines, len(found))
    if shown:
        said += ("\n(The messages around one, word for word: search_conversations with "
                 "around=\"<its id>\".)")
    return said


def _around(db: Any, ident: str, args: Dict[str, Any], here: str) -> Any:
    """The messages said just before and after one, in its conversation, in order - each word for
    word up to its share of AROUND_CHARS, the one asked for at least a third of it."""
    row = db.query_one("SELECT rowid AS n, id, conversation_id, created_at, role, content FROM messages "
                       "WHERE id = ?", (ident,))
    if row is None:
        return {"error": f"there is no message {ident!r}: give the id of one search_conversations found"}
    before = _how_many(args.get("before"), AROUND, MOST_AROUND)
    after = _how_many(args.get("after"), AROUND, MOST_AROUND)
    cid, at, n = str(row["conversation_id"]), str(row["created_at"]), row["n"]
    base = ("SELECT rowid AS n, id, conversation_id, created_at, role, content FROM messages WHERE "
            "conversation_id = ? AND role IN ('user', 'assistant') AND content != '' AND ")
    earlier = db.query(base + "(created_at < ? OR (created_at = ? AND rowid < ?)) "
                       "ORDER BY created_at DESC, rowid DESC LIMIT ?", (cid, at, at, n, before + 1))
    later = db.query(base + "(created_at > ? OR (created_at = ? AND rowid > ?)) "
                     "ORDER BY created_at, rowid LIMIT ?", (cid, at, at, n, after + 1))
    more_before, more_after = len(earlier) > before, len(later) > after
    earlier, later = list(reversed(earlier[:before])), later[:after]
    said = [*earlier, row, *later]
    each = max(300, AROUND_CHARS // len(said))
    title = _titles(db, [cid]).get(cid, "untitled")
    out = [f"Messages around [{ident}] in \"{title}\"{' - this conversation' if cid == here else ''}, "
           "in the order said:"]
    if more_before:
        out.append(f"(More before these: around=\"{earlier[0]['id']}\" reads on.)")
    for one in said:
        text = str(one.get("content") or "")
        most = max(each, AROUND_CHARS // 3) if one["id"] == ident else each
        if len(text) > most:
            text = text[:most].rstrip() + f" [... {len(text) - most} more characters]"
        mark = " - the one asked for" if one["id"] == ident else ""
        out.append(f"[{one['id']}] {_local(one['created_at'])}, {_who(one['role'])}{mark}:\n{text}")
    if more_after:
        out.append(f"(More after these: around=\"{later[-1]['id']}\" reads on.)")
    return "\n\n".join(out)


# -- the tools ---------------------------------------------------------------------------------------
def _schema(properties: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "object", "properties": properties, "required": [],
            "additionalProperties": False}


_QUERY = {"type": "string", "description": "words to look for, in any language; leave out for "
                                           "the latest"}
_LIMIT = {"type": "integer", "description": f"how many at most (default {MOST_ITEMS})"}

#: Each says what it finds and when it is worth a call.
SPECS = [
    ToolSpec("search_conversations",
             "Search what was said in the user's conversations with you - the full text of this one "
             "and of all their others, word for word - by words, by a stretch of time on their clock, "
             "or both: each message found with its conversation's title, when it was said, who said "
             "it and a passage around the words. Use it when an exact word, number, name, path or "
             "decision said before matters - above all one from the part of this conversation you "
             "were given only summarised - or something said in another conversation. Then read the "
             "messages around one found with `around` (its id).",
             _schema({"query": {"type": "string",
                                "description": "words to look for, as they were said, in any language; "
                                               "leave out to list a stretch of time"},
                      "from_local": {"type": "string",
                                     "description": "on the user's clock: YYYY-MM-DD HH:MM"},
                      "until_local": {"type": "string",
                                      "description": "on the user's clock: YYYY-MM-DD HH:MM"},
                      "scope": {"type": "string", "enum": ["all", "this"],
                                "description": "all the user's conversations (default), or this one only"},
                      "who": {"type": "string", "enum": ["user", "agent"],
                              "description": "only what the user said, or only what you said"},
                      "around": {"type": "string",
                                 "description": "a message id from a search: the messages said around "
                                                "it, in order, instead of a search"},
                      "before": {"type": "integer",
                                 "description": f"with around: how many before it (default {AROUND}, "
                                                f"at most {MOST_AROUND})"},
                      "after": {"type": "integer",
                                "description": f"with around: how many after it (default {AROUND}, "
                                               f"at most {MOST_AROUND})"},
                      "limit": {"type": "integer",
                                "description": f"how many found at most (default {FOUND}, at most "
                                               f"{MOST_FOUND})"}}), read_only=True),
]


def add_tools(registry: Any, db: Any) -> None:
    """The look-back, each reading `db` and nothing else (no lessons: 2026-11-22) - the look-back
    among them, so the chat has it wherever it has the others."""
    reading = ReadOnly(db)

    def guarded(search: Callable[[Dict[str, Any]], Any]) -> Callable[[Dict[str, Any]], Any]:
        def run(args: Dict[str, Any]) -> Any:
            try:
                return search(args or {})
            except Exception as exc:
                log.info("a chat search failed", exc_info=True)
                return {"error": f"the search could not be made: {type(exc).__name__}: {exc}"[:300]}
        return run

    handlers = {
        "search_conversations": lambda args: search_conversations(reading, args),
    }
    for spec in SPECS:
        if not registry.has(spec.name):
            registry.add(spec, guarded(handlers[spec.name]))


__all__ = ["add_tools", "SPECS", "NAMES", "ReadOnly", "noise", "packed", "MOST_CHARS",
           "search_conversations", "local_time"]
