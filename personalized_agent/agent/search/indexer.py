"""WHAT GOES INTO THE LOCAL SEARCH, AND WHEN (v4-light, the user, 2026-11-25: every source - "全部都列").

A minute at a time, what is NEW in each place since it was last read - each place its own mark - is added to the
index (index.py), in batches:

  event    the screen's raw events: the text read off a window, a page gone to (its title and address), a file opened
           (its path, the start of what it holds), a coding agent's message, a window brought to the front (its title),
           a page the browser extension read (its title and what it read - `browser.capture`, 2026-12-20)
  state    each of the user's states: its title and detail, its start and its end (never a retired one, nor the
           agent's own)
  (the items, things and contacts are read from their own tables at each search - live.py; 2026-11-28)
  chat     the user's chats with the agent, both sides
  wechat   the WeChat messages read off the screen, with whom
  society  the Agents Society's letters, in and out

The events let go KEEP_DAYS after they happened, but those kept for good (index.py `forget_older`,
common/kept_for_good.py); the rest kept for good - read from the first. Nothing here calls a model.

WHAT IS WRITTEN LATE IS READ TOO (the user, 2026-12-20: "这两个都做" - the trials had put them in by hand): each place is
read from its time mark on, and an event stamped before the mark when it was written - a coding agent's message, a page
of the browser's history, a file opened, read in batches minutes or hours after they happened - was never read. A second
pass (`_late_events`) goes through the raw events IN THE ORDER THEY WERE WRITTEN (SQLite's rowid; agent.db is never
vacuumed, so it only grows - should it ever go back, the pass begins again from the first), BATCH a look, and adds each
one of EVENT_TYPES not kept yet and not older than KEEP_DAYS. Its first time it reads the whole table so: what was
missed before - the late ones and every capture - put in once, in the background, a batch a minute; the ones kept
skipped. A CAPTURE LET GO (the popup's delete, a site's records deleted, a page found private - web_records.forget
deletes its raw event) is let go here too, at most every GONE_EVERY seconds (`_gone_captures`); one KEEP_DAYS old goes
as every event does. A page whose address is private now is never put in (common/privacy_folders.py), as the
extension never reads one.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from ...common import kept_for_good
from .index import EXPIRING_KINDS, KEEP_DAYS, SearchIndex, where_of

log = logging.getLogger(__name__)

LOOK_SECONDS = 60
#: What changed once (`_once`), and its version.
ONCE, ONCE_VERSION = "changed_once", "2026-12-15 kept"
#: A mark before every moment kept: a place read from its first record.
FROM_THE_FIRST = "0"
#: A browser window's title at the start of what was kept of it ("... - Mozilla Firefox ...").
_KEPT_TITLE = re.compile(r"^(.{0,300}?\s[\u2014\u2013-]\s*(?:Mozilla Firefox|Google Chrome|Microsoft Edge|Chromium|"
                         r"Brave|Opera|Safari))", re.I)
_URL = re.compile(r"https?://[^\s\"'<>)]+")
_EXE = re.compile(r"\b[\w.-]+\.exe\b", re.I)
BATCH = 2000
EVENT_TYPES = ("screen.text", "browser.navigation", "filesystem.opened", "assistant.message", "application.focused",
               "browser.capture")
#: The mark of the late pass: the rowid of the last raw event it went through.
LATE_MARK = "event_row"
#: How often the captures whose raw record went are let go of here too.
GONE_EVERY = 600.0
#: STATES TO BE READ AGAIN (the user, 2026-12-23: "记录补上 id 后 ... 让搜索索引重新读这条记录 可以"): ids, in the
#: database's kv, of states already kept whose people were given ids later (agent/states/items.py relink_names).
AGAIN_KEY = "search.states_again"


def read_again(db: Any, state_ids: List[str]) -> None:
    """States to be read again by the index at its next look - added to those waiting."""
    ids = [str(one) for one in state_ids if str(one or "").strip()]
    if not ids:
        return
    row = db.query_one("SELECT value FROM kv WHERE key = ?", (AGAIN_KEY,))
    try:
        waiting = json.loads(row["value"]) if row is not None else []
    except (TypeError, ValueError):
        waiting = []
    waiting = [str(one) for one in waiting if isinstance(one, str)] if isinstance(waiting, list) else []
    waiting += [one for one in ids if one not in waiting]
    db.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
               (AGAIN_KEY, json.dumps(waiting[-5000:])))


def _loads(text: Any) -> Dict[str, Any]:
    try:
        said = json.loads(text or "{}")
    except (TypeError, ValueError):
        return {}
    return said if isinstance(said, dict) else {}


def _since_start(name: str) -> str:
    """Where a place is first read from: an event KEEP_DAYS back (older ones would be let go at once), anything else
    from its first record - kept for good."""
    if name in EXPIRING_KINDS:
        return (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).isoformat()
    return FROM_THE_FIRST


class Indexer:
    """The index kept up with the application's database."""

    def __init__(self, db: Any, index: SearchIndex, private: Optional[Callable[[], bool]] = None) -> None:
        #: `private()`: private mode is on - nothing read while it is (the screen keeps nothing then either).
        self.db, self.index, self.private = db, index, private
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.last: Dict[str, Any] = {}
        self._gone_at = 0.0

    def begin(self) -> None:
        self._stop.clear()
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, name="search-indexer", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(LOOK_SECONDS):
            try:
                self.run()
            except Exception:                                  # pragma: no cover - read again in a minute
                log.warning("the search index could not be kept up", exc_info=True)

    # -- one look -------------------------------------------------------------------------------------------------
    def run(self) -> Dict[str, int]:
        if not self._lock.acquire(blocking=False):
            return {}
        try:
            if callable(self.private) and self.private():
                return {"private": 1}
            out: Dict[str, Any] = {}
            out["changed"] = self._once()
            # THE PIECES OF WHAT WAS KEPT BEFORE THEY WERE (2026-11-28), a part each look.
            out["grams"] = self.index.fill_grams()
            # (The things, contacts and items are read from their own tables at each search - search/live.py; the
            # user, 2026-11-28: "为什么不直接查原表呢".)
            for name, reader in (("event", self._events), ("late", self._late_events), ("gone", self._gone_captures),
                                 ("state", self._states), ("state_again", self._states_again), ("chat", self._chats),
                                 ("wechat", self._wechat), ("society", self._society)):
                try:
                    out[name] = reader()
                except Exception:
                    log.debug("the search could not read %s", name, exc_info=True)
                    out[name] = 0
            try:
                out["let_go"] = self.index.forget_older(kept=kept_for_good.ids(self.db, materials=True))
            except Exception:
                # What is kept for good not read: nothing let go this look.
                log.debug("what is kept for good could not be read", exc_info=True)
                out["let_go"] = 0
            self.last = out
            return out
        finally:
            self._lock.release()

    def _read(self, name: str, sql: str, at_key: str, make: Callable[[Dict[str, Any]], Optional[Dict[str, Any]]]) -> int:
        mark = self.index.mark(name) or _since_start(name)
        try:
            rows = [dict(row) for row in self.db.query(sql, (mark, BATCH))]
        except Exception:
            return 0
        if not rows:
            return 0
        docs = [doc for doc in (make(row) for row in rows) if doc]
        added = self.index.add(docs)
        self.index.set_mark(name, str(rows[-1][at_key] or mark))
        return added

    # -- each place -----------------------------------------------------------------------------------------------
    def _events(self) -> int:
        types = ",".join(f"'{one}'" for one in EVENT_TYPES)
        return self._read("event", f"SELECT id, event_type, timestamp, application, data FROM raw_events WHERE "
                                   f"event_type IN ({types}) AND timestamp > ? ORDER BY timestamp LIMIT ?",
                          "timestamp", event_doc)

    def _late_events(self) -> int:
        """The raw events in the order they were written, from the last one gone through: each not kept yet put in
        (the module's docstring - what is written late)."""
        try:
            mark = int(self.index.mark(LATE_MARK) or 0)
        except ValueError:
            mark = 0
        try:
            top = self.db.query_one("SELECT max(rowid) AS top FROM raw_events")
            top = int((top or {}).get("top") or 0)
        except Exception:
            return 0
        if top < mark:
            mark = 0                                           # it went back: from the first again
        if top <= mark:
            return 0
        types = ",".join(f"'{one}'" for one in EVENT_TYPES)
        try:
            rows = [dict(row) for row in self.db.query(
                f"SELECT rowid AS row, id, event_type, timestamp, application, data FROM raw_events WHERE rowid > ? "
                f"AND event_type IN ({types}) ORDER BY rowid LIMIT ?", (mark, BATCH))]
        except Exception:
            return 0
        if not rows:
            self.index.set_mark(LATE_MARK, str(top))           # none of these kinds since: gone through
            return 0
        oldest = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).isoformat()
        read_to = self.index.mark("event") or ""
        wanted = [row for row in rows if str(row["timestamp"] or "") >= oldest
                  and (not read_to or str(row["timestamp"] or "") <= read_to)]   # later ones: the first pass's
        kept = self.index.kept_of([row["id"] for row in wanted])
        added = self.index.add(doc for doc in (event_doc(row) for row in wanted if row["id"] not in kept) if doc)
        self.index.set_mark(LATE_MARK, str(rows[-1]["row"]))
        return added

    def _gone_captures(self) -> int:
        """The captures kept here whose raw record was let go of (web_records.forget), let go of too."""
        now = time.monotonic()
        if self._gone_at and now - self._gone_at < GONE_EVERY:
            return 0
        self._gone_at = now
        ids = self.index.ids_tagged("event", "event", "browser.capture")
        there = set()
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            try:
                there |= {row["id"] for row in self.db.query(
                    f"SELECT id FROM raw_events WHERE id IN ({','.join('?' * len(part))})", tuple(part))}
            except Exception:
                return 0                                       # not read: nothing let go
        return self.index.forget(one for one in ids if one not in there)

    def _states(self) -> int:
        """THE USER'S STATES, each with its whole span (the user, 2026-11-28: "按照这个时间匹配") - never a retired one,
        nor one of the agent's own work."""
        return self._read("state", f"SELECT {STATE_COLUMNS} FROM states WHERE created_at > ? ORDER BY created_at LIMIT ?",
                          "created_at", state_doc)

    def _states_again(self) -> int:
        """The states waiting to be read again (`read_again`): each the index keeps written again, as it is now -
        one it no longer keeps is not put back."""
        row = self.db.query_one("SELECT value FROM kv WHERE key = ?", (AGAIN_KEY,))
        try:
            waiting = json.loads(row["value"]) if row is not None else []
        except (TypeError, ValueError):
            waiting = []
        waiting = [str(one) for one in waiting if isinstance(one, str)][:BATCH] if isinstance(waiting, list) else []
        if not waiting:
            return 0
        kept = self.index.kept_of(waiting)
        rows = [dict(one) for one in self.db.query(
            f"SELECT {STATE_COLUMNS} FROM states WHERE id IN ({','.join('?' * len(waiting))})", tuple(waiting))
            if one["id"] in kept]
        added = self.index.add(doc for doc in (state_doc(one) for one in rows) if doc)
        # Those gone through let go of; any added meanwhile stay for the next look.
        with self.db.write() as conn:
            now = conn.execute("SELECT value FROM kv WHERE key = ?", (AGAIN_KEY,)).fetchone()
            try:
                left = [one for one in json.loads(now["value"]) if one not in set(waiting)] if now is not None else []
            except (TypeError, ValueError):
                left = []
            conn.execute("UPDATE kv SET value = ? WHERE key = ?", (json.dumps(left), AGAIN_KEY))
        return added

    def _once(self) -> int:
        """WHAT CHANGED IN THE SEARCH ON 2026-11-28, done once: the things, contacts and items let go (read from their
        own tables now); the states read again with their ends, the retired ones and the agent's own let go. Again once
        their moments were all turned to UTC (migrations/m0005_moments_in_utc.py) - "2026-11-28 utc"."""
        if self.index.mark(ONCE) == ONCE_VERSION:
            return 0
        if self.index.mark(ONCE) == "2026-12-01 where":
            # KEPT FOR GOOD, 2026-12-15 (the user: "另外state 什么的都是永久保存的"): the states, chats, WeChat and
            # letters let go by the old rule read again, from the first.
            for name in ("state", "chat", "wechat", "society"):
                self.index.set_mark(name, FROM_THE_FIRST)
            self.index.set_mark(ONCE, ONCE_VERSION)
            return 1
        if self.index.mark(ONCE) == "2026-11-28 utc":
            # WHERE IT WAS SEEN, 2026-12-01: the events kept given their sources again from what was kept of them
            # (a part each look - `rewhere`), the states read again from their own sources.
            if self.index.rewhere(event_where_kept, "event"):
                return 0
            self.index.set_mark("state", "")
            self.index.set_mark(ONCE, "2026-12-01 where")
            return 1
        gone = self.index.forget_kinds(("item", "thing", "person"))
        try:
            gone += self.index.forget(str(row["id"]) for row in self.db.query(
                "SELECT id FROM states WHERE about = 'agent' OR status = 'retired'"))
        except Exception:
            log.debug("the states left out could not be read", exc_info=True)
        self.index.set_mark("state", "")
        self.index.set_mark(ONCE, "2026-12-01 where")
        return gone

    def _chats(self) -> int:
        def make(row: Dict[str, Any]) -> Dict[str, Any]:
            return {"id": row["id"], "kind": "chat", "at": row["created_at"],
                    "source": f"chat {row.get('conversation_id') or ''} {row['role']}",
                    "tags": {"role": row["role"]}, "text": row.get("content") or ""}
        return self._read("chat", "SELECT id, conversation_id, role, content, created_at FROM messages WHERE created_at > ? "
                                  "AND role IN ('user', 'assistant') ORDER BY created_at LIMIT ?", "created_at", make)

    def _wechat(self) -> int:
        from ...data_manage.storage.wechat_store import sender_of
        names: List[Any] = []

        def contacts_named(said_by: str) -> List[str]:
            # WHO SAID IT, AMONG THE CONTACTS (the user, 2026-12-22: matched by their names, other names and what
            # they are called); one not matched is kept by the name read, for the contacts' step to know later.
            if not said_by or said_by.startswith("群成员"):
                return []
            if not names:
                from ..reflection.people import contacts
                try:
                    names.append(contacts(self.db)[1])
                except Exception:
                    names.append({})
            from ..reflection.people import named_in
            return named_in(said_by, names[0])

        def make(row: Dict[str, Any]) -> Dict[str, Any]:
            said_by = (sender_of(row.get("payload")) or "") if row.get("sender_role") == "other" else ""
            people = [row["person_id"]] if row.get("person_id") else []
            people += [one for one in contacts_named(said_by) if one not in people]
            return {"id": row["id"], "kind": "wechat", "at": row["first_seen_at"],
                    "source": f"WeChat {row.get('peer_name') or ''} {said_by or row.get('sender_role') or ''}",
                    "people": people,
                    "tags": {"sender": said_by or row.get("sender_role") or "", "with": row.get("peer_name") or ""},
                    "text": row.get("text") or ""}
        return self._read("wechat", "SELECT m.id, m.text, m.sender_role, m.payload, m.first_seen_at, c.peer_name, "
                                    "c.person_id FROM "
                                    "listener_wechat_messages m LEFT JOIN listener_wechat_conversations c ON c.id = "
                                    "m.conversation_id WHERE m.first_seen_at > ? ORDER BY m.first_seen_at LIMIT ?",
                          "first_seen_at", make)

    def _society(self) -> int:
        def make(row: Dict[str, Any]) -> Dict[str, Any]:
            return {"id": row["id"], "kind": "society", "at": row["created_at"],
                    "source": f"Agents Society {row['direction']} {row.get('peer_name') or ''} thread {row.get('thread') or ''}",
                    "tags": {"direction": row["direction"], "thread": row.get("thread") or ""},
                    "text": f"{row.get('subject') or ''}\n{row.get('text') or ''}"}
        return self._read("society", "SELECT id, direction, peer_name, subject, text, thread, created_at FROM "
                                     "society_messages WHERE created_at > ? ORDER BY created_at LIMIT ?", "created_at", make)


def event_doc(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A raw event as the index keeps it - its text, where it was seen, its tags. A capture of a page whose address is
    private now: none."""
    data = _loads(row.get("data"))
    kind = row["event_type"]
    url = str(data.get("url") or "")
    if kind == "screen.text":
        text = f"{data.get('window_title') or ''}\n{data.get('text') or ''}"
    elif kind == "browser.navigation":
        text = f"{data.get('title') or ''} {data.get('url') or ''}"
    elif kind == "filesystem.opened":
        text = f"{data.get('path') or ''}\n{str(data.get('content') or '')[:2000]}"
    elif kind == "assistant.message":
        text = f"{data.get('project') or ''}: {data.get('text') or ''}"
    elif kind == "browser.capture":
        try:
            from ...common.privacy_folders import address_is_private
            if url and address_is_private(url):
                return None
        except Exception:
            log.debug("whether a page is private could not be told", exc_info=True)
        text = f"{data.get('title') or data.get('window_title') or ''}\n{data.get('content') or ''}"
    else:
        text = str(data.get("window_title") or "")
    # WHERE IT WAS SEEN (the user, 2026-12-01): the application, the site, the site its title names.
    where = where_of(row.get("application") or data.get("browser") or "", url,
                     [data.get("window_title"), data.get("title")])
    return {"id": row["id"], "kind": "event", "at": row["timestamp"],
            "source": f"{kind} {where}".strip(),
            "tags": {"event": kind, "app": row.get("application") or data.get("browser") or "",
                     "site": url.split("/")[2] if "://" in url else ""}, "text": text}


STATE_COLUMNS = "id, title, detail, starts_at, ends_at, status, created_at, about, metadata"


def state_doc(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A state as the index keeps it - never a retired one, nor one of the agent's own work."""
    if row.get("about") == "agent" or row.get("status") == "retired":
        return None
    meta = _loads(row.get("metadata"))
    people = [one.get("id") for one in meta.get("people") or [] if isinstance(one, dict) and one.get("id")]
    return {"id": row["id"], "kind": "state", "at": row["starts_at"] or row["created_at"],
            "ends": row.get("ends_at") or "", "source": f"the screen {state_where(meta)}".strip(),
            "people": people, "tags": {"state_kind": meta.get("kind") or "",
                                       "from": (meta.get("written_by") or {}).get("step") or "screen"},
            "text": f"{row['title']}\n{row.get('detail') or ''}" + _feeling_of(meta)}


def state_where(meta: Dict[str, Any]) -> str:
    """Where a state was seen, from its sources: the sites of their addresses, the applications they name, the
    site a browser window's title names."""
    said = [str(one) for one in meta.get("sources") or []]
    text = " ".join(said)
    return where_of("", _URL.findall(text), said, more=list(dict.fromkeys(one.lower() for one in _EXE.findall(text))))


def _feeling_of(meta: Dict[str, Any]) -> str:
    """HOW THE USER FELT, AS THE STATE STEP SAID (heartbeat.py, "emotion"; the user, 2026-12-20): searched with the
    state, so a search, the chat and what is built from the states find it. Its words as the step wrote them."""
    said = meta.get("emotion")
    if not isinstance(said, dict) or not str(said.get("feeling") or "").strip():
        return ""
    how = ", ".join(str(said.get(key)) for key in ("strength", "tone", "trend") if str(said.get(key) or "").strip())
    quotes = "; ".join(str(one.get("quote")) for one in said.get("evidence") or []
                       if isinstance(one, dict) and str(one.get("quote") or "").strip())
    return (f"\nFeeling: {said['feeling']}" + (f" ({how})" if how else "")
            + (f", about {said['about']}" if str(said.get("about") or "").strip() else "")
            + (f". In their words: {quotes}" if quotes else ""))


def event_where_kept(row: Dict[str, Any]) -> str:
    """An event kept before 2026-12-01, given where it was seen from what was kept of it: its kind and application
    (its tags), its site, the title its text begins with."""
    tags = {key: value for key, _, value in (one.partition(":") for one in str(row.get("tags") or "").split("|") if one)}
    text = str(row.get("text") or "")
    title = _KEPT_TITLE.match(text)
    url = tags.get("site") and f"https://{tags['site']}/" or (_URL.search(text).group(0) if _URL.search(text) else "")
    return f"{tags.get('event') or ''} {where_of(tags.get('app') or '', url, [title.group(1)] if title else [])}".strip()


__all__ = ["Indexer", "EVENT_TYPES", "event_doc", "state_where", "event_where_kept"]
