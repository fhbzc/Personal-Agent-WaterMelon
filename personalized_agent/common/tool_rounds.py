"""WHICH OF THE MODEL'S REPLIES A TOOL WAS CALLED IN (the user, 2026-12-17: the searches' rounds given to the reflection -
"数据：补上每件事的总次数、轮数、重复和查空次数"). Several tools asked in one reply are ONE ROUND: only another reply costs
another turn of the model.

Two ways a tool is run, each telling it here:
  * IN THE CLIENT'S OWN CALL (Claude Code, models/providers/mcp_bridge.py): each call comes with the id the model gave it
    (`calling`); the client's output says which reply asked for that id (`replied`, claude_code_provider.py) - maybe a
    moment after the tool ran, so it is looked up only when the call is written down (`round_of`);
  * IN A LOOP OF OURS (a model over an API): one pass of the loop is one reply (`in_round`).

Anything else: "" - not known, and said so rather than guessed from the times."""
from __future__ import annotations

import collections
import contextvars
import threading
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

#: The replies of so many calls remembered, the oldest let go.
MOST = 5000
#: A round of a loop of ours, told apart from a client's call id.
_OURS = "round:"

_now: "contextvars.ContextVar[str]" = contextvars.ContextVar("tool_round", default="")
_replies: "collections.OrderedDict[str, str]" = collections.OrderedDict()
_lock = threading.Lock()


@contextmanager
def calling(call_id: Any) -> Iterator[None]:
    """A client's call being run: the id the model gave it ("" for none told)."""
    token = _now.set(str(call_id or ""))
    try:
        yield
    finally:
        _now.reset(token)


@contextmanager
def in_round() -> Iterator[None]:
    """The tools of one reply being run by a loop of ours - a thread of its own takes it with the context copied."""
    token = _now.set(_OURS + uuid.uuid4().hex[:12])
    try:
        yield
    finally:
        _now.reset(token)


def replied(call_id: Any, reply: Any) -> None:
    """The reply (its message's id) a client's call was asked in."""
    if not call_id or not reply:
        return
    with _lock:
        _replies[str(call_id)] = str(reply)
        while len(_replies) > MOST:
            _replies.popitem(last=False)


def now() -> str:
    """What the tool running here is called by: a client's call id, a round of ours, or ""."""
    return _now.get()


def round_of(called: str) -> str:
    """The round of what `now` gave - "" when it is not known."""
    if called.startswith(_OURS):
        return called
    with _lock:
        return _replies.get(called, "")


__all__ = ["calling", "in_round", "replied", "now", "round_of"]
