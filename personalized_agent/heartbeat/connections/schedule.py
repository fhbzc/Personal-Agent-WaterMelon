"""WHEN THE CONTACTS ARE LOOKED UP BY THEMSELVES: at the times of day the user
chose (`connections_times` - several may be given), in this computer's time
zone, while Connections is on. None at first: then only when the user asks
(Connections' own button). Its own clock, apart from the heartbeats.

The contacts' round (round.py) was made with each issue of the Newspaper; the
Newspaper taken out (the user, 2026-11-22), it keeps the Newspaper's times as
its own - carried over once (`carry_over`).

Looked at once a minute. A round is due when the latest of those times has
passed and no round ran since. Times missed while the computer was off make
ONE round when it is back - not one for each. A time whose round failed is
not tried again every minute: the next time is waited for, or the button.

The times themselves (`parse_times`, `latest_time`, `next_time`) are read by
the other clocks too: the report's, the learning's.
"""

from __future__ import annotations

import logging
import re
import threading
from datetime import datetime, timedelta
from typing import Any, List, Optional

log = logging.getLogger(__name__)

TIMES = "connections_times"
DEFAULT_TIMES = "08:00"           # once a day (the user, 2026-11-22: "可以的")
#: When the last round ran, in the connections' own little state (store.meta).
LAST_ROUND = "round_at"
#: The Newspaper's times and its switch, read once to be carried over.
OLD_TIMES, OLD_ON = "recommend_times", "recommend_auto_on"
CARRIED = "connections_times_carried"
#: How often the clock looks.
LOOKS_EVERY = 60


def parse_times(text: Any) -> List[str]:
    """The times of day in a setting: "08:00, 18:30" - each HH:MM, in order,
    once; what is not a time left out."""
    out = set()
    for hours, minutes in re.findall(r"(\d{1,2})[:.h](\d{2})", str(text or "")):
        if int(hours) < 24 and int(minutes) < 60:
            out.add(f"{int(hours):02d}:{int(minutes):02d}")
    return sorted(out)


def latest_time(times: List[str], now: datetime) -> Optional[datetime]:
    """The latest of the times that has passed, today or yesterday - in the
    local time zone of `now`."""
    if not times:
        return None
    passed = []
    for day in (0, 1):
        base = (now - timedelta(days=day)).replace(second=0, microsecond=0)
        for one in times:
            hours, minutes = (int(part) for part in one.split(":"))
            at = base.replace(hour=hours, minute=minutes)
            if at <= now:
                passed.append(at)
    return max(passed) if passed else None


def next_time(times: List[str], now: datetime) -> Optional[datetime]:
    upcoming = []
    for day in (0, 1):
        base = (now + timedelta(days=day)).replace(second=0, microsecond=0)
        for one in times:
            hours, minutes = (int(part) for part in one.split(":"))
            at = base.replace(hour=hours, minute=minutes)
            if at > now:
                upcoming.append(at)
    return min(upcoming) if upcoming else None


def _when(text: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")) if text else None
    except ValueError:
        return None


class ConnectionsClock:
    """Starts the contacts' round when one is due (module docstring)."""

    def __init__(self, config: Any, round_: Any, store: Any) -> None:
        self.config = config
        self.round = round_
        self.store = store
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        #: The time whose round was started - not started twice.
        self._started_for: Optional[datetime] = None

    def times(self) -> List[str]:
        """The times of day - none at all when the user set none: then no
        round by itself, only with the button."""
        return parse_times(self.config.get(TIMES, DEFAULT_TIMES))

    def due(self, now: Optional[datetime] = None) -> bool:
        from ...common.modules import enabled as module_on
        if not module_on(self.config, "connections"):
            return False
        now = now or datetime.now().astimezone()
        latest = latest_time(self.times(), now)
        if latest is None or latest == self._started_for:
            return False
        made = _when(self.store.meta(LAST_ROUND))
        if made is not None and made.tzinfo is None:
            made = made.astimezone()
        return made is None or made < latest

    def look(self, now: Optional[datetime] = None) -> bool:
        """One look: a round started when one is due."""
        now = now or datetime.now().astimezone()
        if self.round.running() or not self.due(now):
            return False
        self._started_for = latest_time(self.times(), now)
        return bool(self.round.start(going=lambda: not self._stop.is_set()))

    def status(self) -> dict:
        now = datetime.now().astimezone()
        upcoming = next_time(self.times(), now)
        return {"times": self.times(), "time_zone": now.strftime("%Z (UTC%z)"),
                "next": upcoming.isoformat() if upcoming else ""}

    # -- the loop ------------------------------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="connections-clock", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(5)

    def _loop(self) -> None:
        # A minute after start-up first: not while the window appears.
        while not self._stop.wait(LOOKS_EVERY):
            try:
                self.look()
            except Exception:                      # pragma: no cover - looked at again
                log.warning("the connections clock could not look", exc_info=True)


def carry_over(config: Any, store: Any) -> None:
    """ONCE, WHEN THE NEWSPAPER WENT (the user, 2026-11-22: the contacts looked up
    at the old Newspaper time, on a clock of their own): the Newspaper's times
    become the contacts', where it made issues by itself - with its switch off
    it made none, and none are carried. The last issue counts as the last round,
    so the day's is not made twice."""
    if config.get(CARRIED):
        return
    # The old keys stay in the settings file (no setting reads them now) - read here, once.
    held = config.all()
    # Once a day by default (08:00, the setting's default); the Newspaper's own times where it made issues by itself.
    if held.get(OLD_ON) and parse_times(held.get(OLD_TIMES)):
        config.set(TIMES, ", ".join(parse_times(held.get(OLD_TIMES))), internal=True)
    try:
        if not store.meta(LAST_ROUND):
            row = store.db.query_one("SELECT MAX(at) AS at FROM connection_briefings")
            if row is not None and row["at"]:
                store.meta(LAST_ROUND, str(row["at"]))
    except Exception:                              # no issue was ever made: none to count
        log.debug("no last issue to count as the last round", exc_info=True)
    config.set(CARRIED, True, internal=True)


__all__ = ["ConnectionsClock", "parse_times", "latest_time", "next_time", "carry_over", "TIMES",
           "DEFAULT_TIMES", "LAST_ROUND"]
