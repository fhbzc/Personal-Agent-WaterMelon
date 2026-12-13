"""A TURN THAT MAY BE CALLED OFF (the user, 2026-11-22: "快慢两个同时开始").

The quick voice and the full agent begin on a message at the same moment (agent/two_speed.py). When the quick voice
can answer it alone, the full agent's turn is called off - and only then, never once it has done something: a turn
that has called a tool that acts (anything beyond reading) goes to its end, and its answer is the one shown. Nor once
its answer is being kept: called off, nothing of it is kept - no half turn in the conversation.

`TurnControl` is that one decision, made once, under one lock - so a tool starting and the turn being called off can
never both happen. It is also `ModelRequest.cancelled`: the call under way ends when it is called off
(models/providers/claude_live.py stops a live session the way its client allows).

While nothing is decided, what the full agent writes is held, not shown (`hold`); shown (`show`), what was held comes
out at once and the rest as it is written.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Optional


class TurnCancelled(Exception):
    """The turn was called off before it did anything: nothing of it is kept."""


class TurnControl:
    """Whether a turn goes on: called off (`cancel`), or past calling off - it acted (`acting`) or its answer is
    being kept (`settle`). `began`: when the message was sent (time.monotonic), for the time its answer took."""

    def __init__(self, began: Optional[float] = None, shown: bool = True) -> None:
        self.began = time.monotonic() if began is None else float(began)
        self._lock = threading.Lock()
        self.cancelled = False
        #: The first tool that acts it called - "" while it has only read.
        self.acted = ""
        self.settled = False
        #: Called off to be begun again with what the user added (agent/two_speed.py `_stands_still`).
        self.joined = False
        self.shown = bool(shown)
        self._held: Optional[str] = None
        #: Told the words held, once shown (agent_core `_reason` sets it).
        self.on_show: Optional[Callable[[str], None]] = None

    def __call__(self) -> bool:
        """ModelRequest.cancelled: True once called off."""
        return self.cancelled

    def cancel(self) -> bool:
        """Called off - whether it was: never once it acted or its answer is being kept."""
        with self._lock:
            if self.acted or self.settled:
                return False
            self.cancelled = True
            self._held = None
            return True

    def acting(self, name: str) -> bool:
        """A tool that acts is about to run: from now on it cannot be called off. False when it already was - then
        the tool does not run."""
        with self._lock:
            if self.cancelled:
                return False
            self.acted = self.acted or str(name or "a tool")
            return True

    def settle(self) -> bool:
        """Its answer is about to be kept: from now on it cannot be called off. False when it already was."""
        with self._lock:
            if self.cancelled:
                return False
            self.settled = True
            return True

    def hold(self, text: str) -> bool:
        """The words so far, held while nothing is decided - True when held (not to be shown now)."""
        with self._lock:
            if self.shown or self.cancelled:
                return not self.shown
            self._held = text
            return True

    def show(self) -> None:
        """Its answer is the one shown: what it wrote so far comes out now, the rest as it is written."""
        with self._lock:
            if self.shown:
                return
            self.shown = True
            held, self._held = self._held, None
        if held and callable(self.on_show):
            try:
                self.on_show(held)
            except Exception:                          # pragma: no cover - the page asks again
                pass

    def took(self) -> float:
        """Seconds since the message was sent."""
        return round(max(0.0, time.monotonic() - self.began), 1)


__all__ = ["TurnCancelled", "TurnControl"]
