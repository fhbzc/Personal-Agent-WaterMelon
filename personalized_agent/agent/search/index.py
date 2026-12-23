"""A LOCAL SEARCH OVER EVERYTHING THE AGENT KEEPS (v4-light, the user, 2026-11-25: "在一个raw event, state, 人名组成的数据库
里，支持keyword based search, 相当于一个local google search ... 在work session的时候获取context用 (chat也有)"; every source -
"全部都列"; for the models only, as a tool - "只给模型当工具用").

ONE INDEX, in a database file of its own (<data>/search/index.db - the application's internal data: the agents' code
can neither read nor write it, it is reached through the tool alone), of what comes in streams: the screen's events,
the states, the chats, WeChat, the Agents Society's letters. THE THINGS, THE CONTACTS AND THE ITEMS ARE NOT COPIED
HERE (the user, 2026-11-28: "为什么不直接查原表呢"): few, and the record itself - read from their own tables at each
search (`live`), so none is a minute late or let go after KEEP_DAYS - nor the calendar's reminders (kind "reminder"; the
user, 2026-12-15: "日历提醒不进索引； 这个可以做进去").

FOUND BY THEIR WORDS IN ANY LANGUAGE (common/keyword_rank.py - the user, 2026-11-28: "中文全部都是要切开再匹配的"): each
document's pieces (Latin words, Chinese in pairs of characters) kept in a full-text table of their own (`grams`), what
was asked cut the same way; a document holding any piece of any keyword is a candidate, and each is SCORED BY THE
MATCH ALONE - how rare each keyword is, how often it is there, how much of it, how many of the keywords - never by
how recent (the user: "你的打分明显应该只管你打出来的matching分是多少吧"; the model asks for a time with since/until).
A state's and a thing's title counts twice.

AND BY ITS FIELDS (the user, 2026-11-25: "可以支持更structured的搜索"; "要支持多种filter"; "允许模型设置or 或者and"):
its KIND (event, state, item, thing, person, chat, wechat, society, link, reminder), WHEN - a STATE by its whole span, from its start
to its end (the user, 2026-11-28: "按照这个时间匹配"), anything else by its moment - the PEOPLE in it (contact ids),
its SOURCE (the application, the site, the chat) and its TAGS ("key:value"). Each filter may name several values, and
the model says how they go together: ANY of them or ALL of them (the words too: any by default - one keyword found is
enough, the more of them the higher).

Each document keeps its own copy of its TEXT - at most TEXT_MOST characters, keys and passwords taken out first: what
it was made from may be let go sooner (the raw events' housekeeping), and it is still found and read here (`read`).
What the user deleted from the record stays found (the user: "不需要，搜索记录就留着").

ONLY THE SCREEN'S RECORDS GO, KEEP_DAYS FROM WHEN THEY WERE MADE (the user, 2026-12-15: "都从记录产生算，统一一个判断";
"被搜到且标为used 就续期（或者被reflection改过），否则就删掉，没有续期"): an event - what the screen, the browser, a coding
assistant gave - is let go KEEP_DAYS after it happened, as its raw row is (data_manage/storage/raw_store.py, the same
days), but for one kept for good: used by a task, or touched by the reflection (common/kept_for_good.py). A search
finding it keeps it no longer (until 2026-12-15 it did: "每次被模型search hit ... 就重新刷新保留时间"). The states, the
chats, WeChat and the Society's letters are kept for good ("另外state 什么的都是永久保存的").

THE SEARCH'S OWN WORDS OF AN ENTITY (overlay.py; the user, 2026-12-14, the search shortening): one the reflection gave a
title, a description, a category or keywords for the search is matched by them - a field written replaces its own,
the rest are its own (`overlay.apply`) - found by them even when none of its own words is asked, and given with them
("searched_as"); its own words are what is shown. A LINK (kind "link"): entities wanted together, its members given
with it ("links").

Filled by the indexer (indexer.py), a minute at a time. Nothing here calls a model.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple, Union

from urllib.parse import urlparse

from ...common import keyword_rank as kr
from ...common.words import words as pieces_of

log = logging.getLogger(__name__)

#: (A calendar reminder, "reminder", since 2026-12-15 - the user: "日历提醒不进索引； 这个可以做进去".)
KINDS = ("event", "state", "item", "thing", "person", "chat", "wechat", "society", "link", "reminder")
#: Read from their own tables at each search, never copied here (the user, 2026-11-28) - a link too (overlay.py), and
#: a calendar reminder (search/live.py `reminder_doc`, 2026-12-15).
LIVE_KINDS = ("item", "thing", "person", "link", "reminder")
INDEXED_KINDS = tuple(one for one in KINDS if one not in LIVE_KINDS)
#: An event is kept this long from when it happened (sixty from 2026-11-25; from its making and thirty, the user,
#: 2026-12-15: "要不统一改成30天删除这样好了").
KEEP_DAYS = 30
#: The kinds let go after KEEP_DAYS; the others are kept for good (the user, 2026-12-15).
EXPIRING_KINDS = ("event",)
TEXT_MOST = 4000
MOST_HITS = 50
#: The candidates scored for one search, at most - those holding the most of its pieces first.
CANDIDATES = 400
#: The words around the match given with each found, in characters.
SNIPPET = 220
#: AROUND THE MATCH, AND ITS CONVERSATION (the user, 2026-12-01: "所有的连续conversation（比如一段text)都要自动附上比如前X个
#: token和后X个token, 然后允许模型expand"; "前后各150字吧，模型可以自己read_found展开"): for the first CONTEXT_MOST found,
#: about this many characters (some 50 tokens) before the match and as many after it - within its text, and for a message, the messages of its own
#: conversation before and after it; more with read_found (`before` / `after`). Tokens to characters: CHARS_PER_TOKEN.
CONTEXT_CHARS, CONTEXT_MOST, CHARS_PER_TOKEN, CONTEXT_MOST_CHARS = 150, 10, 3, 12_000
#: A WeChat chat, a chat with the agent, an Agents Society thread: what its messages share.
CONVERSATIONS = ("wechat", "chat", "society")
#: A title counts this many times over (the user, 2026-11-28: a thing's and a state's).
TITLE_WEIGHT = 2.0
TITLED = ("state", "thing", "link", "reminder")
MODES = ("any", "all")

SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(text, tokenize = 'trigram');
CREATE VIRTUAL TABLE IF NOT EXISTS grams USING fts5(g, tokenize = "unicode61 remove_diacritics 0 tokenchars '_'");
CREATE VIRTUAL TABLE IF NOT EXISTS grams_vocab USING fts5vocab(grams, 'row');
CREATE TABLE IF NOT EXISTS meta (
    doc_id  TEXT PRIMARY KEY,
    row     INTEGER NOT NULL,
    kind    TEXT NOT NULL,
    at      TEXT NOT NULL DEFAULT '',
    hit_at  TEXT NOT NULL DEFAULT '',
    source  TEXT NOT NULL DEFAULT '',
    people  TEXT NOT NULL DEFAULT '',   -- " person_a person_b "
    tags    TEXT NOT NULL DEFAULT ''    -- "|k:v|k:v|"
);
CREATE INDEX IF NOT EXISTS idx_meta_row ON meta(row);
CREATE INDEX IF NOT EXISTS idx_meta_kind ON meta(kind, at);
CREATE INDEX IF NOT EXISTS idx_meta_at ON meta(at);
CREATE TABLE IF NOT EXISTS marks (name TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '');
"""
#: Columns added since the first version: a state's end ("" for anything else) and how many pieces a document has
#: (0 until its pieces are written - `fill_grams`).
COLUMNS = (("ends", "TEXT NOT NULL DEFAULT ''"), ("n", "INTEGER NOT NULL DEFAULT 0"))

#: What looks like a key, a token or a password is never kept (learning/scrub.py does the same for examples).
_SECRET = re.compile(r"(?i)(?:sk-[a-z0-9_\-]{16,}|ghp_[a-z0-9]{20,}|xox[abp]-[a-z0-9\-]{10,}|AKIA[0-9A-Z]{16}"
                     r"|(?:password|passwd|pwd|secret|token|api[_-]?key)\s*[:=]\s*\S+)")


def clean(text: Any) -> str:
    said = " ".join(str(text or "").split())
    return _SECRET.sub("[left out]", said)[:TEXT_MOST]


def clean_lines(text: Any) -> str:
    """As `clean`, its first line kept apart (a state's or a thing's title, counted twice)."""
    head, _, rest = str(text or "").partition("\n")
    head, rest = clean(head), clean(rest)
    return (f"{head}\n{rest}" if rest else head)[:TEXT_MOST]


def _mode(value: Any, default: str) -> str:
    said = str(value or "").strip().lower()
    return said if said in MODES else default


def _many(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(one).strip() for one in value if str(one).strip()]
    return [str(value).strip()] if str(value).strip() else []


def _like(text: str) -> str:
    """A value for LIKE, its own % and _ taken as themselves."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def grams_of(text: Any) -> str:
    """A document's pieces, as the grams table keeps them."""
    return " ".join(pieces_of(str(text or "")))


def as_query(words: str, mode: str = "any") -> str:
    """The pieces of what was asked as an FTS5 query over `grams`: any of them (each quoted)."""
    found = []
    for keyword in kr.keywords(words):
        found += kr.pieces(keyword)
    return " OR ".join('"' + one.replace('"', '""') + '"' for one in dict.fromkeys(found))


def record_of(kind: str, text: str) -> kr.Record:
    """A document as it is scored: a state's or a thing's first line its title, counted twice."""
    if kind in TITLED:
        head, _, rest = str(text or "").partition("\n")
        return kr.Record({"title": head, "body": rest}, {"title": TITLE_WEIGHT})
    return kr.Record({"body": text})


def _scored(row: Dict[str, Any], over: Dict[str, Dict[str, str]]) -> kr.Record:
    """A document as it is scored - with the search's own words of it, when it was given them (overlay.py)."""
    fields = over.get(row["doc_id"]) if over else None
    if not fields:
        return record_of(row["kind"], row["text"])
    from .overlay import apply
    if row["kind"] in TITLED:
        head, _, rest = str(row["text"] or "").partition("\n")
        own: Dict[str, Any] = {"title": head, "body": rest}
    else:
        own = {"body": str(row["text"] or "")}
    return kr.Record(apply(own, fields), {"title": TITLE_WEIGHT})


def snippet(text: str, keywords: Sequence[str], side: int = 0) -> str:
    """The words around the first keyword found - or the start of the text; `side`: about so many characters before
    it and after it (else SNIPPET in all)."""
    lowered = str(text or "").casefold()
    at = min((lowered.find(one.casefold()) for one in keywords if lowered.find(one.casefold()) >= 0), default=-1)
    if at < 0:
        for one in keywords:
            for piece in kr.pieces(one):
                found = lowered.find(piece)
                if found >= 0 and (at < 0 or found < at):
                    at = found
    room = SNIPPET if side <= 0 else side * 2
    start = max(0, at - (SNIPPET // 4 if side <= 0 else side)) if at >= 0 else 0
    out = " ".join(str(text or "")[start:start + room].split())
    return ("…" if start else "") + out + ("…" if start + room < len(str(text or "")) else "")


def _moment(value: Any) -> str:
    return str(value or "")


#: A browser's own name at the end of a window's title ("... - bilibili — Mozilla Firefox").
_BROWSER_TAIL = re.compile(r"\s*[\u2014\u2013-]\s*(?:Mozilla Firefox|Google Chrome|Microsoft Edge|Chromium|Brave|Opera|"
                           r"Safari)\s*$", re.I)
_TITLE_PARTS = re.compile(r"\s[\u2014\u2013|-]\s|_")


def where_of(app: Any = "", url: Any = "", titles: Sequence[Any] = (), more: Sequence[Any] = ()) -> str:
    """WHERE IT WAS SEEN (the user, 2026-12-01: "bilibili 能匹配上 bilibili.com"): the application, the site of an
    address, and the site a browser window's title names at its end ("游戏解说_哔哩哔哩_bilibili - Mozilla Firefox":
    哔哩哔哩, bilibili) - what `sources` is matched against. A coding agent shows as its terminal; it is found by words."""
    parts: List[str] = [str(app or "").strip()]
    for one in ([url] if isinstance(url, str) else list(url or [])):
        try:
            host = urlparse(str(one)).netloc.lower() if "://" in str(one) else ""
        except ValueError:                 # an address that is not one ("http://[hidden]/")
            host = ""
        parts.append(host[4:] if host.startswith("www.") else host)
    for title in titles:
        title = str(title or "").strip().strip("'\"").strip()
        if title and _BROWSER_TAIL.search(title):
            segments = [one.strip() for one in _TITLE_PARTS.split(_BROWSER_TAIL.sub("", title)) if one.strip()]
            parts += [one[:40] for one in segments[-2:]]
    parts += [str(one or "").strip() for one in more]
    return " ".join(dict.fromkeys(one for one in parts if one))[:200]


def source_variants(value: str) -> List[str]:
    """A source asked for, as it may be kept: as said, without its spaces ("Windows Terminal": WindowsTerminal.exe),
    without www. and its ending (.com, .exe: "bilibili.com" finds a title naming bilibili)."""
    said = " ".join(str(value or "").split())
    out = [said, said.replace(" ", "")]
    bare = re.sub(r"^(?:https?://)?(?:www\.)?", "", said.casefold())
    bare = re.sub(r"\.(?:exe|com|org|net|cn|io|ai|app)$", "", bare.split("/")[0])
    out.append(bare)
    return [one for one in dict.fromkeys(out) if len(one) >= 2]


def _links_alone() -> List[Dict[str, Any]]:
    """The links as documents, with no other live table read: a search limited to kinds none of which is read live
    still searches the links (`_Filters.passes`)."""
    from . import overlay as _overlay
    from .live import link_doc
    try:
        return [link_doc(one) for one in _overlay.links_now(None)]
    except Exception:
        log.debug("the links could not be read", exc_info=True)
        return []


class _Filters:
    """THE FIELDS ASKED FOR, as SQL over `meta` (m) and as a test of a document in hand (`passes`) - each filter's values
    put together as asked, any or all."""

    def __init__(self, since: str, until: str, kinds: Sequence[str], people: Sequence[str], people_mode: str,
                 sources: Sequence[str], sources_mode: str, tags: Dict[str, Any], tags_mode: str,
                 tag_values_mode: str) -> None:
        # IN UTC, as every moment kept here is (common/times.py): one with no offset is on this computer's clock.
        from ...common.times import utc_text
        self.since = str(utc_text(since, naive_is_local=True) or "") if since else ""
        self.until = str(utc_text(until, naive_is_local=True) or "") if until else ""
        self.kinds = [one for one in kinds if one in KINDS]
        self.people, self.people_mode = list(people), people_mode
        self.sources, self.sources_mode = list(sources), sources_mode
        self.tags = {str(key).strip(): _many(value) for key, value in (tags or {}).items()
                     if str(key).strip() and _many(value)}
        self.tags_mode, self.tag_values_mode = tags_mode, tag_values_mode

    @property
    def any(self) -> bool:
        return bool(self.since or self.until or self.kinds or self.people or self.sources or self.tags)

    def wants(self, kind: str) -> bool:
        return not self.kinds or kind in self.kinds


    def sql(self, words_first: bool = False) -> Tuple[str, List[Any]]:
        """`words_first`: beside a match of the words - the columns written so (`+m.kind`) that no index of `meta` is
        used, the words' own index finding the rows: a search with kinds and a time took 70 seconds (2026-12-01),
        the rows of those kinds read one by one and the words matched against each."""
        clauses, args = [], []
        col = "+m." if words_first else "m."
        # A STATE BY ITS WHOLE SPAN (the user, 2026-11-28): one that ends after `since` and starts before `until`.
        if self.since:
            clauses.append(f"(CASE WHEN {col}ends != '' THEN {col}ends ELSE {col}at END) >= ?")
            args.append(self.since)
        if self.until:
            clauses.append(f"{col}at <= ?")
            args.append(self.until)
        if self.kinds:
            clauses.append(f"{col}kind IN ({','.join('?' * len(self.kinds))})")
            args += self.kinds

        def group(column: str, values: Sequence[str], mode: str, pattern) -> None:
            if not values:
                return
            joiner = " AND " if mode == "all" else " OR "
            clauses.append("(" + joiner.join(f"{column} LIKE ? ESCAPE '\\'" for _ in values) + ")")
            args.extend(pattern(one) for one in values)

        group("m.people", self.people, self.people_mode, lambda one: f"% {_like(one)} %")
        if self.sources:
            joiner = " AND " if self.sources_mode == "all" else " OR "
            each = []
            for one in self.sources:
                ways = source_variants(one) or [one]
                each.append("(" + " OR ".join("m.source LIKE ? ESCAPE '\\'" for _ in ways) + ")")
                args.extend(f"%{_like(way)}%" for way in ways)
            clauses.append("(" + joiner.join(each) + ")")
        tag_clauses = []
        for key, values in self.tags.items():
            joiner = " AND " if self.tag_values_mode == "all" else " OR "
            tag_clauses.append("(" + joiner.join("m.tags LIKE ? ESCAPE '\\'" for _ in values) + ")")
            args.extend(f"%|{_like(key)}:{_like(' '.join(one.split()))}|%" for one in values)
        if tag_clauses:
            clauses.append("(" + (" OR " if self.tags_mode == "any" else " AND ").join(tag_clauses) + ")")
        return " AND ".join(clauses), args

    def passes(self, doc: Dict[str, Any]) -> bool:
        """The same test of a document read from its own table (`live`)."""
        kind = str(doc.get("kind") or "")
        # A LINK IS ALWAYS SEARCHED, whatever the kinds asked - found by its own words alone (the user, 2026-12-16:
        # "连接永远参与搜索" - a search limited to kinds never asked for links, 15 of 28 searches since 12-14).
        if not self.wants(kind) and kind != "link":
            return False
        at = _moment(doc.get("at"))
        if self.since and (_moment(doc.get("ends")) or at) < self.since:
            return False
        if self.until and at > self.until:
            return False

        def group(have: str, values: Sequence[str], mode: str, test) -> bool:
            if not values:
                return True
            hits = [test(have, one) for one in values]
            return all(hits) if mode == "all" else any(hits)

        people = " " + " ".join(str(one) for one in doc.get("people") or []) + " "
        if not group(people, self.people, self.people_mode, lambda have, one: f" {one} " in have):
            return False
        source = str(doc.get("source") or "").casefold()
        if not group(source, self.sources, self.sources_mode,
                     lambda have, one: any(way.casefold() in have for way in source_variants(one) or [one])):
            return False
        if self.tags:
            # (A tag of several values - a link's, its members' put together: any of them.)
            mine = {str(key): [" ".join(str(one).split()) for one in (value if isinstance(value, list) else [value])]
                    for key, value in (doc.get("tags") or {}).items()}
            per_key = []
            for key, values in self.tags.items():
                hits = [" ".join(one.split()) in mine.get(key, []) for one in values]
                per_key.append(all(hits) if self.tag_values_mode == "all" else any(hits))
            if not (any(per_key) if self.tags_mode == "any" else all(per_key)):
                return False
        return True


class SearchIndex:
    """The index: add, forget, search, read, around."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            have = {row[1] for row in self._conn.execute("PRAGMA table_info(meta)").fetchall()}
            for name, kind in COLUMNS:
                if name not in have:
                    self._conn.execute(f"ALTER TABLE meta ADD COLUMN {name} {kind}")
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- its marks (how far each source was read) ------------------------------------------------------------------
    def mark(self, name: str) -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM marks WHERE name = ?", (name,)).fetchone()
        return str(row["value"]) if row else ""

    def set_mark(self, name: str, value: str) -> None:
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO marks (name, value) VALUES (?, ?)", (name, str(value)))
            self._conn.commit()

    # -- written ------------------------------------------------------------------------------------------------------
    def add(self, docs: Iterable[Dict[str, Any]]) -> int:
        """Documents added - one already kept under the same id written again, its last use kept. Never a kind read
        from its own table (LIVE_KINDS)."""
        added = 0
        with self._lock:
            for doc in docs:
                ident = str(doc.get("id") or "")
                kind = str(doc.get("kind") or "")
                text = clean_lines(doc.get("text")) if kind in TITLED else clean(doc.get("text"))
                if not ident or not text or kind not in INDEXED_KINDS:
                    continue
                old = self._conn.execute("SELECT row, hit_at FROM meta WHERE doc_id = ?", (ident,)).fetchone()
                if old:
                    self._conn.execute("DELETE FROM docs WHERE rowid = ?", (old["row"],))
                    self._conn.execute("DELETE FROM grams WHERE rowid = ?", (old["row"],))
                cursor = self._conn.execute("INSERT INTO docs (text) VALUES (?)", (text,))
                grams = grams_of(text)
                self._conn.execute("INSERT INTO grams (rowid, g) VALUES (?, ?)", (cursor.lastrowid, grams))
                people = " ".join(str(one) for one in doc.get("people") or [] if one)
                tags = "".join(f"|{k}:{' '.join(str(v).split())}" for k, v in (doc.get("tags") or {}).items()
                               if str(v or "").strip())
                self._conn.execute(
                    "INSERT OR REPLACE INTO meta (doc_id, row, kind, at, hit_at, source, people, tags, ends, n) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (ident, cursor.lastrowid, kind, str(doc.get("at") or ""), str(old["hit_at"]) if old else "",
                     str(doc.get("source") or "")[:200], f" {people[:400]} " if people else "",
                     f"{tags[:800]}|" if tags else "", str(doc.get("ends") or ""), max(1, len(grams.split()))))
                added += 1
            self._conn.commit()
        return added

    def fill_grams(self, most: int = 10_000) -> int:
        """THE PIECES OF WHAT WAS KEPT BEFORE THEY WERE (2026-11-28): written for at most `most` documents that have
        none yet - the next look goes on."""
        with self._lock:
            rows = self._conn.execute("SELECT m.row, d.text FROM meta m JOIN docs d ON d.rowid = m.row WHERE m.n = 0 "
                                      "LIMIT ?", (int(most),)).fetchall()
            for row in rows:
                grams = grams_of(row["text"])
                self._conn.execute("DELETE FROM grams WHERE rowid = ?", (row["row"],))
                self._conn.execute("INSERT INTO grams (rowid, g) VALUES (?, ?)", (row["row"], grams))
                self._conn.execute("UPDATE meta SET n = ? WHERE row = ?", (max(1, len(grams.split())), row["row"]))
            self._conn.commit()
        return len(rows)

    def forget(self, doc_ids: Iterable[str]) -> int:
        gone = 0
        with self._lock:
            for ident in doc_ids:
                row = self._conn.execute("SELECT row FROM meta WHERE doc_id = ?", (str(ident),)).fetchone()
                if row:
                    self._conn.execute("DELETE FROM docs WHERE rowid = ?", (row["row"],))
                    self._conn.execute("DELETE FROM grams WHERE rowid = ?", (row["row"],))
                    self._conn.execute("DELETE FROM meta WHERE doc_id = ?", (str(ident),))
                    gone += 1
            self._conn.commit()
        return gone

    def forget_kinds(self, kinds: Sequence[str]) -> int:
        """Every document of these kinds let go (the things, contacts and items, read from their own tables now)."""
        with self._lock:
            rows = self._conn.execute(f"SELECT doc_id FROM meta WHERE kind IN ({','.join('?' * len(kinds))})",
                                      tuple(kinds)).fetchall()
        return self.forget(row["doc_id"] for row in rows)

    def forget_older(self, days: float = KEEP_DAYS, kept: Iterable[str] = ()) -> int:
        """AN EVENT KEPT KEEP_DAYS DAYS FROM WHEN IT HAPPENED, then let go - never one of `kept` (kept for good:
        common/kept_for_good.py). Any other kind is kept for good."""
        before = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        spared = set(kept)
        with self._lock:
            rows = self._conn.execute(f"SELECT doc_id FROM meta WHERE kind IN ({','.join('?' * len(EXPIRING_KINDS))}) "
                                      f"AND at != '' AND at < ?", (*EXPIRING_KINDS, before)).fetchall()
        return self.forget(row["doc_id"] for row in rows if row["doc_id"] not in spared)

    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT count(*) FROM meta").fetchone()[0])

    def kept_of(self, doc_ids: Sequence[str]) -> set:
        """Which of these documents are kept (indexer.py: a record read late is added only when it is not)."""
        ids, out = [str(one) for one in doc_ids if one], set()
        with self._lock:
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                out |= {row["doc_id"] for row in self._conn.execute(
                    f"SELECT doc_id FROM meta WHERE doc_id IN ({','.join('?' * len(part))})", part)}
        return out

    def ids_tagged(self, kind: str, tag: str, value: str) -> List[str]:
        """The documents of `kind` whose tag `tag` is `value` (indexer.py: the browser's captures, to let go of those
        whose raw record went)."""
        with self._lock:
            return [row["doc_id"] for row in self._conn.execute(
                "SELECT doc_id FROM meta WHERE kind = ? AND tags LIKE ?", (kind, f"%|{tag}:{value}|%"))]

    # -- read ---------------------------------------------------------------------------------------------------------
    def _corpus(self, wanted: Sequence[str]) -> Tuple[Dict[str, int], int, float]:
        """How many documents hold each piece, how many there are, their mean length in pieces."""
        with self._lock:
            n, mean = self._conn.execute("SELECT count(*), avg(CASE WHEN n > 0 THEN n END) FROM meta").fetchone()
            df: Dict[str, int] = {}
            for start in range(0, len(wanted), 200):
                part = list(wanted[start:start + 200])
                for row in self._conn.execute(f"SELECT term, doc FROM grams_vocab WHERE term IN "
                                              f"({','.join('?' * len(part))})", tuple(part)).fetchall():
                    df[str(row["term"])] = int(row["doc"])
        return df, int(n or 0), float(mean or 0.0)

    def search(self, words: str = "", since: str = "", until: str = "", kinds: Sequence[str] = (),
               people: Union[str, Sequence[str]] = (), source: Union[str, Sequence[str]] = (),
               tags: Optional[Dict[str, Any]] = None, most: int = 20, words_mode: str = "any",
               people_mode: str = "any", sources_mode: str = "any", tags_mode: str = "all",
               tag_values_mode: str = "any", person: str = "",
               live: Optional[Callable[[], List[Dict[str, Any]]]] = None, as_of: str = "") -> List[Dict[str, Any]]:
        """THE BEST MATCHES, by the match alone (common/keyword_rank.py) - each its id, kind, when (a state's end too),
        source, people, tags, the words around the match and its score. With no words, every document the fields ask
        for, the newest first. `live()`: the things, contacts and items, read from their own tables now - scored and
        filtered as the rest. Each filter of several values: "any" or "all" (`*_mode`) - the words any by default (one
        keyword found is enough; `all`: every keyword), people and sources any, the tags' keys all and one key's
        values any. `as_of`: a search as of that moment (code's, never a model's) - no link made after it (a link's
        time is its members' span, which may be long before it was made)."""
        filters = _Filters(since, until, list(kinds or []), _many(people) + _many(person), _mode(people_mode, "any"),
                           _many(source), _mode(sources_mode, "any"), dict(tags or {}), _mode(tags_mode, "all"),
                           _mode(tag_values_mode, "any"))
        keywords = kr.keywords(words)
        limit = max(1, min(MOST_HITS, int(most or 20)))
        if not keywords and not filters.any:
            return []
        where, args = filters.sql()
        indexed = not filters.kinds or any(one in INDEXED_KINDS for one in filters.kinds)
        theirs = [doc for doc in (live() if live is not None and any(filters.wants(one) for one in LIVE_KINDS)
                                  else _links_alone() if filters.kinds else []) if filters.passes(doc)]
        if as_of:
            from ...common.times import utc_text
            cut = str(utc_text(as_of, naive_is_local=True) or "")
            theirs = [doc for doc in theirs if doc.get("kind") != "link"
                      or str(utc_text(doc.get("made_at") or doc.get("at")) or "") <= cut]
        rows: List[Dict[str, Any]] = []
        if not keywords:
            if indexed:
                with self._lock:
                    try:
                        rows = [dict(row) for row in self._conn.execute(
                            "SELECT m.doc_id, m.row, m.kind, m.at, m.ends, m.source, m.people, m.tags, d.text FROM "
                            f"meta m JOIN docs d ON d.rowid = m.row WHERE {where or '1 = 1'} ORDER BY m.at DESC LIMIT ?",
                            (*args, limit * 4)).fetchall()]
                    except sqlite3.OperationalError:
                        rows = []
            chosen = _once_each(sorted(rows + [self._as_row(doc) for doc in theirs],
                                       key=lambda one: str(one["at"] or ""), reverse=True), limit)
            return self._found(chosen, keywords, {})
        query = as_query(words)
        where, args = filters.sql(words_first=True)
        if indexed and query:
            with self._lock:
                try:
                    rows = [dict(row) for row in self._conn.execute(
                        "SELECT m.doc_id, m.row, m.kind, m.at, m.ends, m.source, m.people, m.tags, d.text FROM grams "
                        "JOIN meta m ON m.row = grams.rowid JOIN docs d ON d.rowid = m.row WHERE grams MATCH ?"
                        + (f" AND {where}" if where else "") + " ORDER BY bm25(grams) LIMIT ?",
                        (query, *args, CANDIDATES)).fetchall()]
                except sqlite3.OperationalError:
                    rows = []
        # THE SEARCH'S OWN WORDS (overlay.py): one given them is a candidate whatever its own words - with the fields asked.
        from . import overlay as _overlay
        over = _overlay.by_doc()
        if indexed and over:
            have = {row["doc_id"] for row in rows}
            missing = [one for one in over if one not in have]
            plain_where, plain_args = filters.sql()
            for start in range(0, len(missing), 200):
                part = missing[start:start + 200]
                with self._lock:
                    try:
                        rows += [dict(row) for row in self._conn.execute(
                            "SELECT m.doc_id, m.row, m.kind, m.at, m.ends, m.source, m.people, m.tags, d.text FROM "
                            f"meta m JOIN docs d ON d.rowid = m.row WHERE m.doc_id IN ({','.join('?' * len(part))})"
                            + (f" AND {plain_where}" if plain_where else ""), (*part, *plain_args)).fetchall()]
                    except sqlite3.OperationalError:
                        pass
        rows += [self._as_row(doc) for doc in theirs]
        if not rows:
            return []
        # HOW RARE EACH PIECE IS over everything - what is kept here and what was read from its own table.
        wanted = sorted({one for keyword in keywords for one in kr.pieces(keyword)})
        df, n, mean = self._corpus(wanted)
        # Each scored once (2026-12-15: a thing, a contact, an item was cut into its pieces twice a search - a third of
        # a search's time, measured for the records picked by code, agent/search/related.py).
        scored = [_scored(row, over) for row in rows]
        live_records = [record for row, record in zip(rows, scored) if row.get("live")]
        for record in live_records:
            for one in wanted:
                if record.counts.get(one):
                    df[one] = df.get(one, 0) + 1
        # One kept here and given words of its own: counted once more only for a piece its own words do not hold.
        for row, theirs_now in zip(rows, scored):
            if not row.get("live") and row["doc_id"] in over:
                mine = record_of(row["kind"], row["text"])
                for one in wanted:
                    if theirs_now.counts.get(one) and not mine.counts.get(one):
                        df[one] = df.get(one, 0) + 1
        n += len(theirs)
        mean = mean or (sum(r.length for r in live_records) / len(live_records) if live_records else 1.0)
        ranker = kr.Ranker(words, lambda one: min(df.get(one, 0), n), n, mean)
        ranked = ranker.rank(enumerate(scored), every=_mode(words_mode, "any") == "all")
        # THE SAME, ONCE (the user, 2026-12-01: "exactly一模一样的信息都可以去重 ... 让模型知道是什么时间的"): one text
        # read again and again - a message on the screen at each look - given once, with every time it was seen.
        chosen = _once_each([rows[index] for _score, index in ranked], limit)
        scores = {rows[index]["doc_id"]: round(score, 3) for score, index in ranked}
        return self._found(chosen, keywords, scores, over)

    @staticmethod
    def _as_row(doc: Dict[str, Any]) -> Dict[str, Any]:
        tags = "".join(f"|{k}:{' '.join(str(one).split())}" for k, v in (doc.get("tags") or {}).items()
                       for one in (v if isinstance(v, list) else [v]) if str(one or "").strip())
        return {"doc_id": str(doc.get("id") or ""), "kind": str(doc.get("kind") or ""), "at": str(doc.get("at") or ""),
                "ends": str(doc.get("ends") or ""), "source": str(doc.get("source") or ""),
                "people": " ".join(str(one) for one in doc.get("people") or []), "tags": f"{tags}|" if tags else "",
                "text": str(doc.get("text") or ""), "live": True,
                **({"links": list(doc["links"])} if doc.get("links") else {})}

    def _found(self, chosen: List[Dict[str, Any]], keywords: Sequence[str],
               scores: Dict[str, float], over: Optional[Dict[str, Dict[str, str]]] = None) -> List[Dict[str, Any]]:
        out = []
        for place, row in enumerate(chosen):
            near = place < CONTEXT_MOST
            one = {"id": row["doc_id"], "kind": row["kind"], "at": row["at"], "source": row["source"],
                   "people": str(row["people"] or "").split(), "tags": str(row["tags"] or "").strip("|"),
                   "snippet": snippet(row["text"], keywords, CONTEXT_CHARS if near else 0)}
            if row.get("ends"):
                one["until"] = row["ends"]
            if row.get("also_at"):
                one["also_at"] = row["also_at"]
            if row["doc_id"] in scores:
                one["score"] = scores[row["doc_id"]]
            if over and over.get(row["doc_id"]):
                one["searched_as"] = dict(over[row["doc_id"]])
            if row.get("links"):
                one["links"] = list(row["links"])
            if near and row.get("kind") in CONVERSATIONS and not row.get("live"):
                one.update(self.conversation_of(row, CONTEXT_CHARS, CONTEXT_CHARS))
            out.append(one)
        return out

    # -- a message's own conversation ---------------------------------------------------------------------------------
    @staticmethod
    def _conversation_clause(row: Dict[str, Any]) -> Optional[Tuple[str, str]]:
        """What the messages of its conversation share: a WeChat chat's name, a chat's id, a Society thread."""
        tags = str(row.get("tags") or "")
        if row.get("kind") == "wechat":
            peer = re.search(r"\|with:([^|]*)\|", f"|{tags.strip('|')}|")
            return ("m.tags LIKE ? ESCAPE '\\'", f"%|with:{_like(peer.group(1))}|%") if peer and peer.group(1) else None
        if row.get("kind") == "chat":
            parts = str(row.get("source") or "").split()
            return ("m.source LIKE ? ESCAPE '\\'", f"chat {_like(parts[1])} %") if len(parts) >= 3 else None
        if row.get("kind") == "society":
            thread = re.search(r"\|thread:([^|]*)\|", f"|{tags.strip('|')}|")
            return ("m.tags LIKE ? ESCAPE '\\'", f"%|thread:{_like(thread.group(1))}|%") if thread and thread.group(1) else None
        return None

    def conversation_of(self, row: Dict[str, Any], before: int, after: int) -> Dict[str, Any]:
        """The messages of its own conversation just before it and just after it, about `before` and `after`
        characters of them, in order - each its time, who said it and its words; one said again given once."""
        clause = self._conversation_clause(row)
        if clause is None or row.get("row") is None:
            return {}
        sql, value = clause
        out: Dict[str, Any] = {}
        for side, room, compare, order in (("before", before, "<", "DESC"), ("after", after, ">", "ASC")):
            if room <= 0:
                continue
            with self._lock:
                rows = self._conn.execute(
                    "SELECT m.at, m.tags, m.source, d.text FROM meta m JOIN docs d ON d.rowid = m.row WHERE m.kind = ? "
                    f"AND {sql} AND (m.at {compare} ? OR (m.at = ? AND m.row {compare} ?)) "
                    f"ORDER BY m.at {order}, m.row {order} LIMIT 200",
                    (row["kind"], value, row["at"], row["at"], row["row"])).fetchall()
            lines: List[Dict[str, str]] = []
            used, seen = 0, {" ".join(str(row.get("text") or "").split())}
            more = False
            for one in rows:
                words = " ".join(str(one["text"] or "").split())
                if words in seen:
                    continue
                if used + len(words) > room and lines:
                    more = True
                    break
                seen.add(words)
                used += len(words)
                lines.append({"at": one["at"], "who": _who(row["kind"], one), "text": words[:max(room, 200)]})
            if side == "before":
                lines.reverse()
            if lines:
                out[side] = lines
                if more:
                    out[f"more_{side}"] = True
        return out

    def read(self, doc_id: str, before: int = 0, after: int = 0) -> Optional[Dict[str, Any]]:
        """A document whole, as the search keeps it (at most TEXT_MOST characters). A message:
        with about `before` and `after` tokens of its conversation around it, when asked (EXPANDED - the user,
        2026-12-01)."""
        with self._lock:
            row = self._conn.execute("SELECT m.doc_id, m.row, m.kind, m.at, m.ends, m.source, m.people, m.tags, d.text "
                                     "FROM meta m JOIN docs d ON d.rowid = m.row WHERE m.doc_id = ?",
                                     (str(doc_id),)).fetchone()
        if row is None:
            return None
        out = dict(row)
        if out.get("kind") in CONVERSATIONS and (before or after):
            out.update(self.conversation_of(out, min(CONTEXT_MOST_CHARS, max(0, int(before)) * CHARS_PER_TOKEN),
                                            min(CONTEXT_MOST_CHARS, max(0, int(after)) * CHARS_PER_TOKEN)))
        out.pop("row", None)
        out["people"] = str(out.get("people") or "").split()
        out["tags"] = str(out.get("tags") or "").strip("|")
        if not out.get("ends"):
            out.pop("ends", None)
        return out

    def sources_like(self, asked: Sequence[str], most: int = 6) -> List[str]:
        """THE SOURCES KEPT CLOSEST TO THOSE ASKED FOR (a search with them found nothing): among the most used, those
        sharing the most of their pieces - else the most used."""
        with self._lock:
            rows = self._conn.execute("SELECT source, count(*) AS n FROM meta WHERE source != '' GROUP BY source "
                                      "ORDER BY n DESC LIMIT 400").fetchall()
        wanted = {piece for one in asked for way in source_variants(one) for piece in pieces_of(way)}
        scored = []
        for row in rows:
            have = set(pieces_of(str(row["source"])))
            scored.append((len(wanted & have), int(row["n"]), str(row["source"])))
        close = [one for one in sorted(scored, reverse=True) if one[0] > 0]
        return [one[2] for one in (close or sorted(scored, key=lambda one: -one[1]))[:most]]

    def rewhere(self, make: Callable[[Dict[str, Any]], str], kind: str, most: int = 5000) -> int:
        """Each kept document of `kind` given its source again, `make(row)` (2026-12-01: where it was seen) - at most
        `most` at a time, from where the last left off (the mark `rewhere:<kind>`); how many."""
        mark = f"rewhere:{kind}"
        with self._lock:
            start = int(self.mark(mark) or 0)
            rows = self._conn.execute("SELECT m.row, m.source, m.tags, substr(d.text, 1, 600) AS text FROM meta m JOIN "
                                      "docs d ON d.rowid = m.row WHERE m.kind = ? AND m.row > ? ORDER BY m.row LIMIT ?",
                                      (kind, start, int(most))).fetchall()
            for row in rows:
                self._conn.execute("UPDATE meta SET source = ? WHERE row = ?", (make(dict(row))[:200], row["row"]))
            if rows:
                self._conn.execute("INSERT OR REPLACE INTO marks (name, value) VALUES (?, ?)", (mark, str(rows[-1]["row"])))
            self._conn.commit()
        return len(rows)

    def around(self, doc_id: str, minutes: float = 15, most: int = 30, at: str = "") -> Dict[str, Any]:
        """WHAT ELSE WAS GOING ON THEN: the documents from `minutes` before to `minutes` after a document's time (or
        `at`, for one read from its own table), in order - each its id, kind, when, source and the start of its
        text."""
        when = str(at or "")
        if not when:
            with self._lock:
                row = self._conn.execute("SELECT at FROM meta WHERE doc_id = ?", (str(doc_id),)).fetchone()
            if row is None or not row["at"]:
                return {"error": f"no {doc_id!r} in the search"}
            when = str(row["at"])
        try:
            moment = datetime.fromisoformat(when.replace("Z", "+00:00"))
        except ValueError:
            return {"error": "it has no time"}
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        since = (moment - timedelta(minutes=minutes)).isoformat()
        until = (moment + timedelta(minutes=minutes)).isoformat()
        with self._lock:
            rows = self._conn.execute(
                "SELECT m.doc_id, m.kind, m.at, m.source, substr(d.text, 1, 240) AS start FROM meta m JOIN docs d "
                "ON d.rowid = m.row WHERE m.at >= ? AND m.at <= ? ORDER BY m.at LIMIT ?",
                (since, until, int(most))).fetchall()
        return {"at": when, "around": [dict(one) for one in rows]}


def _who(kind: str, row: Any) -> str:
    """Who said a message: WeChat's sender (self / other), a chat's role, a letter's direction."""
    tags = f"|{str(row['tags'] or '').strip('|')}|"
    key = {"wechat": "sender", "chat": "role", "society": "direction"}.get(kind, "")
    found = re.search(rf"\|{key}:([^|]*)\|", tags) if key else None
    return found.group(1) if found else ""


def _once_each(rows: Sequence[Dict[str, Any]], most: int) -> List[Dict[str, Any]]:
    """THE SAME ONCE: rows of the same kind, source and words (spaces aside) made one - the first (the best, or the
    newest) kept, the times of the others with it (`also_at`, at most ALSO_MOST) - up to `most`."""
    out: List[Dict[str, Any]] = []
    first: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for row in rows:
        key = (str(row.get("kind") or ""), str(row.get("source") or ""), " ".join(str(row.get("text") or "").split()))
        kept = first.get(key)
        if kept is not None:
            if row.get("at") and row.get("at") != kept.get("at") and len(kept.setdefault("also_at", [])) < ALSO_MOST \
                    and row["at"] not in kept["also_at"]:
                kept["also_at"].append(row["at"])
            continue
        if len(out) >= most:
            continue
        row = dict(row)
        first[key] = row
        out.append(row)
    return out


#: The other times one said again is given with, at most.
ALSO_MOST = 10

__all__ = ["SearchIndex", "KINDS", "LIVE_KINDS", "INDEXED_KINDS", "KEEP_DAYS", "MODES", "clean", "as_query",
           "grams_of", "record_of", "snippet", "where_of", "source_variants", "CONVERSATIONS"]
