"""WHAT GOES INTO THE LOCAL SEARCH, AND WHEN (v4-light, the user, 2026-11-25: every source - "全部都列").

A minute at a time, what is NEW in each place since it was last read - each place its own mark - is added to the
index (index.py), in batches:

  event    the screen's raw events: the text read off a window, a page gone to (its title and address), a file opened
           (its path, the start of what it holds), a coding agent's message, a window brought to the front (its title)
  state    each of the user's states: its title and detail, its start and its end (never a retired one, nor the
           agent's own)
  (the items, things and contacts are read from their own tables at each search - live.py; 2026-11-28)
  chat     the user's chats with the agent, both sides
  wechat   the WeChat messages read off the screen, with whom
  society  the Agents Society's letters, in and out

Old ones let go after KEEP_DAYS from their last use (index.py). Nothing here calls a model.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from .index import KEEP_DAYS, SearchIndex, where_of

log = logging.getLogger(__name__)

LOOK_SECONDS = 60
#: What changed once (`_once`), and its version.
ONCE, ONCE_VERSION = "changed_once", "2026-12-01 where"
#: A browser window's title at the start of what was kept of it ("... - Mozilla Firefox ...").
_KEPT_TITLE = re.compile(r"^(.{0,300}?\s[\u2014\u2013-]\s*(?:Mozilla Firefox|Google Chrome|Microsoft Edge|Chromium|"
                         r"Brave|Opera|Safari))", re.I)
_URL = re.compile(r"https?://[^\s\"'<>)]+")
_EXE = re.compile(r"\b[\w.-]+\.exe\b", re.I)
BATCH = 2000
EVENT_TYPES = ("screen.text", "browser.navigation", "filesystem.opened", "assistant.message", "application.focused")


def _loads(text: Any) -> Dict[str, Any]:
    try:
        said = json.loads(text or "{}")
    except (TypeError, ValueError):
        return {}
    return said if isinstance(said, dict) else {}


def _since_start() -> str:
    return (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).isoformat()


class Indexer:
    """The index kept up with the application's database."""

    def __init__(self, db: Any, index: SearchIndex, private: Optional[Callable[[], bool]] = None) -> None:
        #: `private()`: private mode is on - nothing read while it is (the screen keeps nothing then either).
        self.db, self.index, self.private = db, index, private
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.last: Dict[str, Any] = {}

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
            for name, reader in (("event", self._events), ("state", self._states), ("chat", self._chats),
                                 ("wechat", self._wechat), ("society", self._society)):
                try:
                    out[name] = reader()
                except Exception:
                    log.debug("the search could not read %s", name, exc_info=True)
                    out[name] = 0
            out["let_go"] = self.index.forget_older()
            self.last = out
            return out
        finally:
            self._lock.release()

    def _read(self, name: str, sql: str, at_key: str, make: Callable[[Dict[str, Any]], Optional[Dict[str, Any]]]) -> int:
        mark = self.index.mark(name) or _since_start()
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
        def make(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            data = _loads(row.get("data"))
            kind = row["event_type"]
            if kind == "screen.text":
                text = f"{data.get('window_title') or ''}\n{data.get('text') or ''}"
            elif kind == "browser.navigation":
                text = f"{data.get('title') or ''} {data.get('url') or ''}"
            elif kind == "filesystem.opened":
                text = f"{data.get('path') or ''}\n{str(data.get('content') or '')[:2000]}"
            elif kind == "assistant.message":
                text = f"{data.get('project') or ''}: {data.get('text') or ''}"
            else:
                text = str(data.get("window_title") or "")
            url = str(data.get("url") or "")
            # WHERE IT WAS SEEN (the user, 2026-12-01): the application, the site, the site its title names.
            where = where_of(row.get("application") or data.get("browser") or "", url,
                             [data.get("window_title"), data.get("title")])
            return {"id": row["id"], "kind": "event", "at": row["timestamp"],
                    "source": f"{kind} {where}".strip(),
                    "tags": {"event": kind, "app": row.get("application") or data.get("browser") or "",
                             "site": url.split("/")[2] if "://" in url else ""}, "text": text}
        types = ",".join(f"'{one}'" for one in EVENT_TYPES)
        return self._read("event", f"SELECT id, event_type, timestamp, application, data FROM raw_events WHERE "
                                   f"event_type IN ({types}) AND timestamp > ? ORDER BY timestamp LIMIT ?",
                          "timestamp", make)

    def _states(self) -> int:
        """THE USER'S STATES, each with its whole span (the user, 2026-11-28: "按照这个时间匹配") - never a retired one,
        nor one of the agent's own work."""
        def make(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            if row.get("about") == "agent" or row.get("status") == "retired":
                return None
            meta = _loads(row.get("metadata"))
            people = [one.get("id") for one in meta.get("people") or [] if isinstance(one, dict) and one.get("id")]
            return {"id": row["id"], "kind": "state", "at": row["starts_at"] or row["created_at"],
                    "ends": row.get("ends_at") or "", "source": f"the screen {state_where(meta)}".strip(),
                    "people": people, "tags": {"state_kind": meta.get("kind") or "",
                                               "from": (meta.get("written_by") or {}).get("step") or "screen"},
                    "text": f"{row['title']}\n{row.get('detail') or ''}"}
        return self._read("state", "SELECT id, title, detail, starts_at, ends_at, status, created_at, about, metadata "
                                   "FROM states WHERE created_at > ? ORDER BY created_at LIMIT ?", "created_at", make)

    def _once(self) -> int:
        """WHAT CHANGED IN THE SEARCH ON 2026-11-28, done once: the things, contacts and items let go (read from their
        own tables now); the states read again with their ends, the retired ones and the agent's own let go. Again once
        their moments were all turned to UTC (migrations/m0005_moments_in_utc.py) - "2026-11-28 utc"."""
        if self.index.mark(ONCE) == ONCE_VERSION:
            return 0
        if self.index.mark(ONCE) == "2026-11-28 utc":
            # WHERE IT WAS SEEN, 2026-12-01: the events kept given their sources again from what was kept of them
            # (a part each look - `rewhere`), the states read again from their own sources.
            if self.index.rewhere(event_where_kept, "event"):
                return 0
            self.index.set_mark("state", "")
            self.index.set_mark(ONCE, ONCE_VERSION)
            return 1
        gone = self.index.forget_kinds(("item", "thing", "person"))
        try:
            gone += self.index.forget(str(row["id"]) for row in self.db.query(
                "SELECT id FROM states WHERE about = 'agent' OR status = 'retired'"))
        except Exception:
            log.debug("the states left out could not be read", exc_info=True)
        self.index.set_mark("state", "")
        self.index.set_mark(ONCE, ONCE_VERSION)
        return gone

    def _chats(self) -> int:
        def make(row: Dict[str, Any]) -> Dict[str, Any]:
            return {"id": row["id"], "kind": "chat", "at": row["created_at"],
                    "source": f"chat {row.get('conversation_id') or ''} {row['role']}",
                    "tags": {"role": row["role"]}, "text": row.get("content") or ""}
        return self._read("chat", "SELECT id, conversation_id, role, content, created_at FROM messages WHERE created_at > ? "
                                  "AND role IN ('user', 'assistant') ORDER BY created_at LIMIT ?", "created_at", make)

    def _wechat(self) -> int:
        def make(row: Dict[str, Any]) -> Dict[str, Any]:
            return {"id": row["id"], "kind": "wechat", "at": row["first_seen_at"],
                    "source": f"WeChat {row.get('peer_name') or ''} {row.get('sender_role') or ''}",
                    "people": [row["person_id"]] if row.get("person_id") else [],
                    "tags": {"sender": row.get("sender_role") or "", "with": row.get("peer_name") or ""},
                    "text": row.get("text") or ""}
        return self._read("wechat", "SELECT m.id, m.text, m.sender_role, m.first_seen_at, c.peer_name, c.person_id FROM "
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


def state_where(meta: Dict[str, Any]) -> str:
    """Where a state was seen, from its sources: the sites of their addresses, the applications they name, the
    site a browser window's title names."""
    said = [str(one) for one in meta.get("sources") or []]
    text = " ".join(said)
    return where_of("", _URL.findall(text), said, more=list(dict.fromkeys(one.lower() for one in _EXE.findall(text))))


def event_where_kept(row: Dict[str, Any]) -> str:
    """An event kept before 2026-12-01, given where it was seen from what was kept of it: its kind and application
    (its tags), its site, the title its text begins with."""
    tags = {key: value for key, _, value in (one.partition(":") for one in str(row.get("tags") or "").split("|") if one)}
    text = str(row.get("text") or "")
    title = _KEPT_TITLE.match(text)
    url = tags.get("site") and f"https://{tags['site']}/" or (_URL.search(text).group(0) if _URL.search(text) else "")
    return f"{tags.get('event') or ''} {where_of(tags.get('app') or '', url, [title.group(1)] if title else [])}".strip()


__all__ = ["Indexer", "EVENT_TYPES", "state_where", "event_where_kept"]
