"""A WORK SESSION'S TURNS IN ONE LIVE CLAUDE CODE PROCESS (the user, 2026-11-22, the redesign's section 30: each work
project a persistent window like the main chat's - "这些都可以").

The main chat's live session (models/providers/claude_live.py, agent/core/live_chat.py) reused for a run of a work
session (agent/work_stage/): where Claude Code answers first, the work agent's turns of the run go to ONE process
kept alive - each turn writes only what the process has not heard (the run's "go on", a monitor's reminder, a call
made without it), the rest is read from the prompt cache; and the process holds every tool step it took, not only
the words of them the run keeps.

THE RUN'S MESSAGES ARE THE TRUTH, the process only a copy (as the chat's store is): what is kept here is which of
them the process has heard. A process begun now - the first turn, or begun again after it ended, failed, changed,
or passed its window - is given the conversation so far as its opening. When the run starts its conversation again
(a handover note past the run's cap, its context grown too long: runner `_alone_turns`), the process is ended and
another begun from the new start: "past ~250k tokens fold + restart".

Only the work agent's own turns with tools go here (a provider other than Claude Code ignores it); a call with no
tools (a pause's or a handover's last word) goes as it always did - and the process is told of it with the next turn.

ONE SESSION A WORK, AS A CLAUDE CLI SESSION (the user, 2026-11-30: "每个work就是一个claude cli session (也支持别的codex
session之类的), 不管是后台开始的work还是chat的work"): a run beginning its conversation again, and a run of the same work
after it - an answer, a word, a restart - go on in THE SAME session: never ended for them; what each brings is said
into it as what it has not heard. Its record - Claude Code's session id, Codex's thread - kept by the work's key
(`LiveStore`, the database), so a run in a process of its own, or after the application restarted, RESUMES it by its
id within the hour the cache keeps; past that, or past its window, the provider begins it again from the run's
messages (its brief, its notebook, the last steps it took).
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

#: What the process may hold before it is begun again from the run's messages, in characters (~250k tokens -
#: the run's own cap hands over before it: runner CALL_MOST_CONTEXT_TOKENS).
WINDOW_CHARS = 1_000_000

OPENING = ("[THIS WORK SO FAR - you are taking it up here. It is given once: from now on each message brings only "
           "what is new.]\n")
SAID = "{lines}\n\n[THE NEW MESSAGE:]\n"
SINCE = ("[SAID IN THIS WORK THAT YOU HAVE NOT BEEN GIVEN - before the new message, in order:\n{lines}\n]\n")


def _said(message: Dict[str, Any]) -> str:
    from ...models.vision import text_of
    who = "You" if message.get("role") == "assistant" else "User"
    return f"{who}: {text_of(message.get('content'))}"


class LiveTurns:
    """One run's live process: its key, and which of the run's messages it has heard."""

    def __init__(self, key: str, models: Any = None, store: Any = None) -> None:
        self.base = str(key or "")
        self.models = models
        #: Where the session's record is kept by its work (`LiveStore`) - to resume it by.
        self.store = store
        self._lock = threading.Lock()
        self._heard: set = set()
        self._start: Optional[int] = None        # the run's conversation it holds: its first message
        self._generation = 0

    @property
    def key(self) -> str:
        return f"{self.base}:{self._generation}"

    def request(self, messages: List[Dict[str, Any]], system: str) -> Optional[Dict[str, Any]]:
        """`ModelRequest.live` for the work agent's next turn on `messages` (its last is the new message) - None
        when there is nothing to send."""
        if not self.base or not messages or messages[-1].get("role") != "user":
            return None
        with self._lock:
            first = id(messages[0])
            if self._start is not None and first != self._start:
                # THE RUN BEGAN ITS CONVERSATION AGAIN (a handover note, a new round): THE SAME SESSION goes on (the user,
                # 2026-11-30) - what the new start brings said into it as unheard; past its window the provider begins
                # it again from that start.
                self._heard = set()
            self._start = first
            earlier, new = messages[:-1], messages[-1]
            unheard = [one for one in earlier if id(one) not in self._heard]
            covers = {id(one) for one in messages}
        opening = (OPENING + SAID.format(lines="\n\n".join(_said(one) for one in earlier))) if earlier else ""
        since = SINCE.format(lines="\n\n".join(_said(one) for one in unheard)) if unheard else ""
        news = {id(one) for one in unheard} | {id(new)}

        def given(fresh: bool) -> None:
            with self._lock:
                if fresh:
                    self._heard = set(covers)
                else:
                    self._heard |= news
        out = {"key": self.key, "system": system, "opening": opening, "opening_pictures": [], "since": since,
               "message": new.get("content"), "window": WINDOW_CHARS, "on_given": given}
        # ITS RECORD, TO RESUME IT BY - kept by its work, told after each turn.
        if self.store is not None:
            try:
                kept = self.store.get(self.base)
            except Exception:
                kept = None
            if isinstance(kept, dict):
                out["resume"] = kept
            out["on_session"] = lambda record, _base=self.base: self._keep(_base, record)
        return out

    def _keep(self, base: str, record: Any) -> None:
        try:
            self.store.put(base, record if isinstance(record, dict) else None)
        except Exception:
            log.debug("a work's session record could not be kept", exc_info=True)

    def has_heard(self) -> bool:
        """Whether its process has heard this run's conversation - what is said next needs no telling of it."""
        with self._lock:
            return bool(self._heard)

    def answered(self, message: Dict[str, Any]) -> None:
        """Its own answer, kept in the run's messages: the process said it, so it has heard it."""
        with self._lock:
            self._heard.add(id(message))

    def _end_process(self, why: str) -> None:
        pool = self._pool()
        if pool is not None:
            try:
                pool.close(self.key, why)
            except Exception:                           # pragma: no cover - it idles out all the same
                log.debug("a work run's live process could not be ended", exc_info=True)

    def _pool(self) -> Any:
        try:
            provider = self.models.provider("claude_code") if self.models is not None else None
        except Exception:
            provider = None
        return getattr(provider, "_live_sessions", None)

    def close(self, why: str = "the run ended") -> None:
        """The run's session ended: its process with it."""
        with self._lock:
            self._end_process(why)


class LiveStore:
    """A WORK'S SESSION RECORD, BY ITS KEY (the database's kv): Claude Code's session id or Codex's thread, what it was
    begun with, how much it holds, when last used - None when it ended for good."""

    PREFIX = "work_live:"

    def __init__(self, db: Any) -> None:
        self.db = db

    def get(self, base: str) -> Optional[Dict[str, Any]]:
        import json
        row = self.db.query_one("SELECT value FROM kv WHERE key = ?", (self.PREFIX + str(base),))
        try:
            found = json.loads((row or {}).get("value") or "null")
        except ValueError:
            return None
        return found if isinstance(found, dict) else None

    def put(self, base: str, record: Optional[Dict[str, Any]]) -> None:
        import json
        if record is None:
            self.db.execute("DELETE FROM kv WHERE key = ?", (self.PREFIX + str(base),))
            return
        self.db.execute("INSERT OR REPLACE INTO kv (key, value) VALUES (?, ?)",
                        (self.PREFIX + str(base), json.dumps(record, ensure_ascii=False, default=str)))


__all__ = ["LiveTurns", "LiveStore", "WINDOW_CHARS"]
