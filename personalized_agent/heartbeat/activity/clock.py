"""THE ACTIVITY SIGNALS' CLOCK - what was left of the Monitor's look when the Monitor was deleted (the user, 2026-11-23:
"monitor删掉" - the judgment system's look each minute does what its Activators did).

Every `monitor_tick_seconds` (10 by default): the activity windows written and the signals read (signals.py) - kept as
`latest`, which the delivery's quiet (a meeting, a presentation), the notification model's "not busy" and the morning
and evening summaries read; the quiet that holds now named (`blocker`, from the delivery - the avatar's bubbles are
held by it); and what looks on the same clock (`after_look` - the subscription's room, once a minute: what a token
pause held resumed once the room is back, models/usage_budget.py `look`; the user, 2026-11-23). Nothing is said from
here and no model is asked.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional

log = logging.getLogger(__name__)


class ActivityClock:
    """The signals read on a clock; the moment kept."""

    def __init__(self, signals: Any, config: Any, quiet: Optional[Callable[[], str]] = None) -> None:
        self.signals = signals
        self.config = config
        #: The quiet that holds now, by its name ("" when none) - the delivery's (personalized_agent/delivery/).
        self.quiet = quiet
        #: The signals at the last look - {} before the first.
        self.latest: Dict[str, Any] = {}
        #: The quiet that held at the last look, by name - read by the avatar's window without the database.
        self.blocker = ""
        #: How many reminders wait behind it, as the avatar's bubbles say (ui/desktop.py).
        self.reminders_waiting = 0
        #: What looks on the same clock, set by the application.
        self.after_look: Optional[Callable[[], Any]] = None
        self.last_error = ""
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="activity", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(5)

    def _every(self) -> float:
        try:
            return max(5.0, float(self.config.get("monitor_tick_seconds", 10) if self.config is not None else 10))
        except (TypeError, ValueError):
            return 10.0

    def _loop(self) -> None:
        while not self._stop.wait(self._every()):
            try:
                self.tick()
            except Exception as exc:                   # the next look tries again
                self.last_error = str(exc)[:200]
                log.warning("the activity signals could not be read", exc_info=True)

    def named_quiet(self) -> str:
        if self.quiet is None:
            return ""
        try:
            return str(self.quiet() or "")
        except Exception:
            log.debug("the quiet could not be read", exc_info=True)
            return ""

    def tick(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        """One look: the windows written, the signals read and kept, the quiet named, the clock's others run."""
        when = now or datetime.now(timezone.utc)
        self.signals.record_if_due(when)
        self.latest = self.signals.snapshot(when)
        self.blocker = self.named_quiet()
        if self.after_look is not None:
            try:
                self.after_look()
            except Exception:
                log.debug("what looks on the activity clock failed", exc_info=True)
        return self.latest


__all__ = ["ActivityClock"]
