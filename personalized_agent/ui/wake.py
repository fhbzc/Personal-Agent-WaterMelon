"""THE WINDOW'S THREAD WOKEN WHEN THERE IS SOMETHING FOR IT, NOT LOOKING EVERY 150 MS (the user, 2026-12-11: "电脑上也要考虑耗电问题").

Work for Tk's thread - a notice to show, a call from the tray or the HTTP API - waited in a queue looked at every 150
ms, all day; the windows beside the side panel were put in place by a look every 300 ms. Each look costs nothing, but
the computer woken six or ten times a second never sleeps deeply, which is what wears a battery.

Now whoever has something for it says so (`wake`), from any thread; a thread of this module's own, never Tk's, asks Tk
to do it at once. Tcl is built for threads here, so a Tkinter call from another thread is handed to Tk's own and
waited for there (_tkinter) - only this module's thread ever waits on it, never one with work of its own. Each name
is done once however many times it was said meanwhile, a little after the first (a window dragged says so many
times a second).

Whether it works is found out once, as the main loop runs (`proven`): till then, and if it does not, the loops look
as often as they did - nothing is waited for that never comes.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Dict, Optional, Set

log = logging.getLogger(__name__)

#: A burst said within this long is done once (s).
GATHER_SECONDS = 0.03
#: The first wake, to find out whether a call from another thread reaches Tk, is this long after the start (s).
PROVE_AFTER_SECONDS = 2.0
#: ... and is waited for this long (s).
PROVE_WAIT_SECONDS = 5.0


class Waker:
    def __init__(self, root: Any) -> None:
        self._root = root
        self._doers: Dict[str, Callable[[], None]] = {}
        self._said: Set[str] = set()
        self._lock = threading.Lock()
        self._bell = threading.Event()
        self._ended = False
        #: None till found out; True once a call from another thread reached Tk; False if it did not.
        self.proven: Optional[bool] = None
        self._thread: Optional[threading.Thread] = None

    # -- set up, on Tk's thread -------------------------------------------------------------------------------
    def on(self, name: str, doer: Callable[[], None]) -> None:
        """What is done, on Tk's thread, when `name` is said."""
        self._doers[name] = doer

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="window-waker", daemon=True)
        self._thread.start()

    def end(self) -> None:
        self._ended = True
        self._bell.set()

    @property
    def usable(self) -> bool:
        return self.proven is True and not self._ended

    # -- from any thread -----------------------------------------------------------------------------------------
    def wake(self, name: str) -> None:
        """Something for Tk's thread under `name` - any thread, at once; never waits."""
        with self._lock:
            self._said.add(name)
        self._bell.set()

    # -- the waker's own thread ----------------------------------------------------------------------------------
    def _run(self) -> None:
        time.sleep(PROVE_AFTER_SECONDS)
        self._prove()
        if not self.proven:
            log.info("the window's thread cannot be woken from another: its loops look as often as before")
            return
        while not self._ended:
            self._bell.wait()
            if self._ended:
                return
            time.sleep(GATHER_SECONDS)
            self._bell.clear()
            try:
                self._root.after(0, self._serve)       # handed to Tk's thread, waited for there
            except Exception:                          # the window gone, its loop ended
                log.debug("the window's thread could not be woken", exc_info=True)
                self.proven = False
                return

    def _prove(self) -> None:
        reached = threading.Event()
        try:
            self._root.after(0, reached.set)
        except Exception:
            log.debug("a call from another thread did not reach Tk", exc_info=True)
            self.proven = False
            return
        self.proven = reached.wait(PROVE_WAIT_SECONDS)

    # -- Tk's thread ---------------------------------------------------------------------------------------------
    def _serve(self) -> None:
        with self._lock:
            said, self._said = self._said, set()
        for name in sorted(said):
            doer = self._doers.get(name)
            if doer is None:
                continue
            try:
                doer()
            except Exception:
                log.debug("what was woken for (%s) failed", name, exc_info=True)


class WakingQueue:
    """A queue.Queue whose put also wakes Tk's thread (`waker.wake("queue")`) - the rest as the queue's own."""

    def __init__(self, inner: Any, waker: Waker) -> None:
        self._inner = inner
        self._waker = waker

    def put(self, item: Any, *args: Any, **kwargs: Any) -> None:
        self._inner.put(item, *args, **kwargs)
        self._waker.wake("queue")

    def put_nowait(self, item: Any) -> None:
        self.put(item, block=False)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)
