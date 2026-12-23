"""TOOL CALLS SIDE BY SIDE - the light, reading ones, and only while the
computer has room (the user, 2026-10-24).

A model often asks for several files, folders or searches in one turn; run
one after another, each waits for the one before. Here the READING TOOLS
(`READ_ONLY`) may run together, at most `MOST_SIDE_BY_SIDE` at once, while
everything else - writing, deleting, running code, waiting for a job,
installing, the web - runs alone, with nothing beside it.

Within the computer's limits, as the work governor (governor.py) keeps
them: while the processors are busy (`BUSY_CPU` or more) or memory is short,
the reading tools go one at a time as well.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager, nullcontext
from typing import Any, Callable, Iterator

from .governor import BUSY_CPU, SHORT_MEMORY, _psutil

#: The tools that only read: run side by side with one another.
READ_ONLY = frozenset({"list_dir", "read_file", "find_files", "find_in_files",
                       "search_context", "read_found", "around",
                       # (open_stage went with the experience retriever, 2026-12-16: "都删掉".)
                       "open_case", "open_reason", "open_person",
                       "how_the_user_writes",
                       # the user's example library, looked in (learning/examples.py, 2026-11-22)
                       "find_examples",
                       # the user's own calendar, read (scheduler/core/agent_calendar.py, 2026-11-23)
                       "calendar_read",
                       # EVERY OTHER LOOK INTO THE USER'S OWN RECORD (the user, 2026-12-16: "如果是local search 也允许一次跑好多个
                       # ... 包括你的work session"): their files, contacts and whom to ask, states, events, items, things,
                       # pages they read, coding sessions, what is installed - each only reads.
                       "find_user_files", "find_people", "read_asking_rules", "find_precedents", "list_items",
                       "read_items", "person_card", "person_history", "read_events", "read_state", "past_events",
                       "read_thing", "read_seen_page", "list_sessions", "read_session", "installed_version"})
#: The tools that only WAIT - on a job, on a moment, on a helper agent: they
#: take no place at all, so that nothing waits behind a wait (a helper's
#: tools, a job's end being looked at).
WAITING = frozenset({"job_status", "wait_for", "stop_job", "delegate",
                     # the user's click waited for (the user, 2026-11-22): the rest of the run goes on meanwhile
                     "request_action_approval", "run_with_my_login"})
#: At most this many at once (4 before; the user, 2026-12-16: as many local searches at once as the chat - 8).
MOST_SIDE_BY_SIDE = 8
#: The computer looked at no more often than this.
LOOK_EVERY = 2.0

_looked = {"at": 0.0, "busy": False}
_look_lock = threading.Lock()


def machine_busy() -> bool:
    """Whether the computer is busy now, as the governor counts busy: its
    processors at `BUSY_CPU` or more, or its memory short."""
    with _look_lock:
        if time.monotonic() - _looked["at"] < LOOK_EVERY:
            return bool(_looked["busy"])
        ps = _psutil()
        busy = False
        if ps is not None:
            try:
                memory = ps.virtual_memory()
                busy = float(ps.cpu_percent(interval=None)) >= BUSY_CPU or (
                    memory.total and memory.available / memory.total < SHORT_MEMORY)
            except Exception:                  # pragma: no cover - not known: not busy
                busy = False
        _looked.update(at=time.monotonic(), busy=bool(busy))
        return bool(busy)


class ToolGate:
    """Reading tools share it, up to `most` at once while the computer has
    room, one while it is busy; any other tool has it alone."""

    def __init__(self, most: int = MOST_SIDE_BY_SIDE,
                 busy: Callable[[], bool] = machine_busy) -> None:
        self.most = max(1, int(most))
        self.busy = busy
        self._cond = threading.Condition()
        self._readers = 0
        self._writer = False

    @contextmanager
    def reading(self) -> Iterator[None]:
        with self._cond:
            while self._writer or self._readers >= (1 if self.busy() else self.most):
                self._cond.wait(0.5)
            self._readers += 1
        try:
            yield
        finally:
            with self._cond:
                self._readers -= 1
                self._cond.notify_all()

    @contextmanager
    def alone(self) -> Iterator[None]:
        with self._cond:
            while self._writer or self._readers:
                self._cond.wait(0.5)
            self._writer = True
        try:
            yield
        finally:
            with self._cond:
                self._writer = False
                self._cond.notify_all()

    def hold(self, name: str) -> Any:
        if name in WAITING:
            return nullcontext()
        return self.reading() if name in READ_ONLY else self.alone()


__all__ = ["READ_ONLY", "WAITING", "MOST_SIDE_BY_SIDE", "ToolGate", "machine_busy"]
