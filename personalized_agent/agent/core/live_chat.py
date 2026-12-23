"""THE SIDE PANEL'S CONVERSATION IN ONE LIVE CLAUDE CODE SESSION (the user, 2026-11-22: "这些都可以").

Through Claude Code each call was a new process given the whole conversation as one text: nothing of it came from the
prompt cache from one turn to the next, so the chat's window was cut to a third (agent_core CLI_HISTORY_BUDGET_CHARS).
For the side panel's conversation - and only it, and only while Claude Code is first on the model list - one process
is kept alive instead (models/providers/claude_live.py): it is given the conversation once, then each turn only what is
new, and reads the rest from the cache. Its opening is the smaller window, the summary and the recent turns; going on,
it grows to the full one (2026-12-02: a session was begun again far more often than kept - each its whole window
written anew).

THE STORE IS THE TRUTH, never the process. What is kept here is which of the conversation's messages the process has
been given - by its opening, by a turn, or as its own answer - so that each turn hands it what was said that it has not
heard (a notification told meanwhile, the quick voice's answer to a message its own turn was called off from), and the
memory's notes again only when they changed. A process begun again is given the conversation as the store has it.

TAKEN UP AGAIN, NOT BEGUN AGAIN (the user, 2026-11-29: "这个都可以的"; measured that day - a session begun again after
the application restarted, or after 30 minutes idle, wrote its ~130k-token opening to the cache again, ~$1 a time, while
the hour's cache still held it): what the session heard, and the client's own record of it (`session`: its id, what it
was begun with, how much it holds, when it was last used) are KEPT IN THE DATABASE (kv, `live_chat.<conversation>`), so
that a session ended by the application stopping or by idling is RESUMED by its id - its turns sent as they were, read
from the cache - and given only what it has not heard. Resumed or begun is the client's to say (`on_given(fresh)`).
FOR CLAUDE CODE, CODEX AND ANTIGRAVITY ALIKE (the user, 2026-11-29: "可以，你继续吧"; measured: a conversation sent again
whole to a new process read nothing of it from the cache - Codex keys its cache by the session's id, codex-rs
client.rs `prompt_cache_key` - where the same conversation carried on read 71-99%): whichever is first on the list.
"""

from __future__ import annotations

import json
import logging
import threading
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

#: The clients that keep a conversation of their own and are given it once (each its own way: claude_live.py,
#: codex_provider.py, antigravity_provider.py).
LIVE_PROVIDERS = ("claude_code", "codex", "antigravity")
#: HOW LONG THE CHAT'S SESSION IS KEPT IDLE - carried on, or resumed, within it (the user, 2026-12-17: "claude cli 会话
#: 一直不关，你能不能也一直不关" - "好的" to an hour, as long as the hour's cache that its turns write keeps them; past
#: it, begun again from the opening, cheaper than writing back a whole long conversation). The work's: five minutes.
CHAT_IDLE_SECONDS = 60 * 60.0
#: Where what a conversation's session heard is kept, in the database's kv table.
KEPT = "live_chat.{0}"

#: Said before the conversation so far, in a session's first message.
OPENING = ("[THIS CONVERSATION SO FAR - you are taking it up here. It is given once: from now on each message "
           "brings only what is new.]\n")
EARLIER = "Earlier, summarised (the exact words are kept: `search_conversations` finds them):\n{summary}\n"
SAID = "\nThe messages since, word for word:\n{lines}\n"
NOTES = "\n[YOUR MEMORY AND NOTES:{more}\n]\n"
NEW = "\n[THE NEW MESSAGE:]\n"
#: Said before a message, of what was said that the session has not heard.
SINCE = "[SAID IN THIS CONVERSATION THAT YOU HAVE NOT BEEN GIVEN - before the new message, in order:\n{lines}\n]\n"
STOPPED = ("[YOUR ANSWER TO THE LAST MESSAGE WAS STOPPED before it was shown - the user never saw it; they were "
           "answered by the quick reply below, and nothing you did then was kept.]\n")
#: Its turn called off for what the user added to it (agent/chat_queue.py).
STOPPED_JOINED = ("[YOUR ANSWER TO THE LAST MESSAGE WAS STOPPED before it was shown, and nothing you did then was kept: the "
                  "user wrote more that goes with it. What they said is given again below with what they added - answer "
                  "all of it as one.]\n")
NOTES_NOW = "[YOUR MEMORY AND NOTES, AS THEY ARE NOW - in place of what you were given before:{more}\n]\n"


class _State:
    def __init__(self) -> None:
        self.given: set = set()          # the store's messages the process has heard
        self.more = None                 # the notes it was last given
        self.stopped: Any = False        # its last turn was called off ("joined": to be begun again with more)
        self.pending = False             # a message written to it, its answer not yet kept
        self.session: Dict[str, Any] = {}   # the client's record of its session - to resume it by

    def kept(self) -> Dict[str, Any]:
        return {"given": sorted(self.given), "more": self.more, "stopped": self.stopped or self.pending,
                "session": self.session}

    @classmethod
    def from_kept(cls, said: Dict[str, Any]) -> "_State":
        state = cls()
        state.given = {str(one) for one in said.get("given") or []}
        state.more = said.get("more")
        state.stopped = "joined" if said.get("stopped") == "joined" else bool(said.get("stopped"))
        state.session = dict(said.get("session") or {})
        return state


class LiveChat:
    """What the agent keeps of each conversation's live session (`ModelRequest.live`)."""

    def __init__(self, agent: Any) -> None:
        self.agent = agent
        self._lock = threading.Lock()
        self._states: Dict[str, _State] = {}

    # -- whether ------------------------------------------------------------------------------------------
    def _first(self) -> str:
        """The provider that answers the chat first: the primary model chosen for it, else the list's first."""
        models = getattr(self.agent, "models", None)
        try:
            resolved = models.resolve("primary")
            if getattr(resolved, "is_override", False):
                return str(resolved.provider_id)
            chain = models.chain("primary") if hasattr(models, "chain") else []
            return str(getattr(chain[0], "provider_id", "") or "") if chain else str(resolved.provider_id)
        except Exception:
            return ""

    def applies(self, conversation_id: Optional[str]) -> bool:
        """Whether this conversation is answered in a live session: the side panel's, with Claude Code first on the
        model list (`chat_live_session` off: never)."""
        config = getattr(self.agent, "config", None)
        if not conversation_id or config is None or not bool(config.get("chat_live_session", True)):
            return False
        side = str(config.get("side_conversation_id", "") or "")
        return bool(side) and conversation_id == side and self._first() in LIVE_PROVIDERS

    @staticmethod
    def key(conversation_id: str) -> str:
        return f"chat:{conversation_id}"

    def _db(self) -> Any:
        return getattr(getattr(self.agent, "conversations", None), "db", None)

    def _state(self, conversation_id: str) -> _State:
        """What its session heard - in memory, else as the database kept it (an application started again)."""
        with self._lock:
            state = self._states.get(conversation_id)
        if state is not None:
            return state
        state = _State()
        db = self._db()
        if db is not None:
            try:
                row = db.query_one("SELECT value FROM kv WHERE key = ?", (KEPT.format(conversation_id),))
                if row is not None:
                    state = _State.from_kept(json.loads(row["value"] or "{}"))
            except Exception:
                log.debug("what the live session heard could not be read back", exc_info=True)
        with self._lock:
            return self._states.setdefault(conversation_id, state)

    def _keep(self, conversation_id: str) -> None:
        db = self._db()
        if db is None:
            return
        with self._lock:
            state = self._states.get(conversation_id)
            said = json.dumps(state.kept(), ensure_ascii=False) if state is not None else None
        try:
            if said is None:
                db.execute("DELETE FROM kv WHERE key = ?", (KEPT.format(conversation_id),))
            else:
                db.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = "
                           "excluded.value", (KEPT.format(conversation_id), said))
        except Exception:
            log.debug("what the live session heard could not be kept", exc_info=True)

    # -- what it is given --------------------------------------------------------------------------------
    def request(self, conversation_id: str, earlier: List[Dict[str, Any]], history: List[Dict[str, Any]],
                summary: str, more: str, system: str, ids: List[str], window: int) -> Dict[str, Any]:
        """`ModelRequest.live` for this turn (but its message): the opening for a session begun now - the summary and
        the turns given word for word, the notes - and, for one going on, what it has not heard. `earlier`: the
        stored messages before this one; `history`, `summary`: what `_past` made of them; `ids`: this turn's own."""
        from .agent_core import said_turns
        from ..chat_pictures import told
        from .memory_tools import local_time
        from ...models.vision import pictures_in, text_of
        state = self._state(conversation_id)
        turns = said_turns(earlier)
        lines = "\n\n".join(f"{'User' if one.get('role') == 'user' else 'You'}: {text_of(one.get('content'))}"
                            for one in history)
        opening = (OPENING + (EARLIER.format(summary=summary.strip()) if summary else "")
                   + (SAID.format(lines=lines) if lines else "")
                   + (NOTES.format(more=more) if more else "") + NEW)
        with self._lock:
            unseen = [one for one in turns if str(one.get("id")) not in state.given]
            stopped, notes_changed = state.stopped, (more or "") != (state.more or "")
        since = ""
        if stopped:
            since += STOPPED_JOINED if stopped == "joined" else STOPPED
        if unseen:
            since += SINCE.format(lines="\n".join(
                f"{'User' if one.get('role') == 'user' else 'You'} ({local_time(one.get('created_at'))}): "
                f"{told(one)}" for one in unseen))
        if notes_changed and more:
            since += NOTES_NOW.format(more=more)
        covers = [str(one.get("id")) for one in turns]
        news = [str(one.get("id")) for one in unseen]
        own = [str(one) for one in ids or [] if one]

        def given(fresh: bool) -> None:
            # Told once the message is written: what the process has now heard.
            with self._lock:
                if fresh:
                    state.given = set(covers) | set(own)
                else:
                    state.given |= set(news) | set(own)
                state.more, state.stopped, state.pending = more or "", False, True
            self._keep(conversation_id)

        def session(record: Optional[Dict[str, Any]]) -> None:
            # The client's record of its session, to resume it by (None: none to resume).
            with self._lock:
                state.session = dict(record or {})
            self._keep(conversation_id)
        with self._lock:
            resume = dict(state.session) if state.session else None
        return {"key": self.key(conversation_id), "system": system, "opening": opening,
                "opening_pictures": pictures_in(history), "since": since, "window": int(window),
                "on_given": given, "resume": resume, "on_session": session, "idle": CHAT_IDLE_SECONDS}

    def answered(self, conversation_id: str, message_id: str) -> None:
        """Its answer kept in the store: the process said it, so it has heard it."""
        if message_id:
            state = self._state(conversation_id)
            with self._lock:
                state.given.add(str(message_id))
                state.pending = False
            self._keep(conversation_id)

    def called_off(self, conversation_id: str, joined: bool = False) -> None:
        """Its turn was called off: when the process had the message (it may have answered it, unseen), it is told so
        with the next one - `joined`: called off for what the user added, both given again."""
        state = self._state(conversation_id)
        with self._lock:
            if state.pending:
                state.stopped = state.stopped or ("joined" if joined else True)
            state.pending = False
        self._keep(conversation_id)

    def forget(self, conversation_id: Optional[str] = None) -> None:
        with self._lock:
            if conversation_id is None:
                gone, self._states = list(self._states), {}
            else:
                gone = [conversation_id] if self._states.pop(conversation_id, None) is not None else []
        for one in gone:
            self._keep(one)

    def session(self, conversation_id: str) -> Dict[str, Any]:
        """How its process stands (claude_live `LivePool.held`) - {"alive": False} with none."""
        provider = None
        try:
            provider = self.agent.models.provider(self._first() or "claude_code")
        except Exception:
            provider = None
        pool = getattr(provider, "_live_sessions", None)
        return pool.held(self.key(conversation_id)) if pool is not None else {"alive": False}


__all__ = ["LiveChat"]
