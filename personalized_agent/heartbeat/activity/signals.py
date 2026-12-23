"""THE REAL-TIME INPUT (the user, 2026-11-03: "我的listener和其他我说的（比如用户
当前busy status, 什么时候开始工作的等等信息），是一个real-time的input machine。
这个东西作为一个接口提供给模型").

Code alone, no model: what the listener records, turned every few seconds into
named SIGNALS - the time, whether the user is there, how busy, since when they
work today, how long this stretch and since the last break, and the HABITS of
the last weeks - and into EVENTS, the moments something changed (the day
began, back after an absence, a rest).

The windows kept (`activity_windows`, store.py) hold what a window WAS, never
its words. The windows are PR #6's (types, windows, store, state); the absence
written over a time nobody was watching and the window under way are its
service's, taken here. (Each window's project, placed from the old task
grouping, went with it - the user, 2026-12-15: "删掉可以的".)
"""

from __future__ import annotations

import json
import logging
import math
import statistics
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import screen_now
from . import state as state_module
from .store import WindowStore
from .types import AWAY, Window, day_type, time_bucket
from .windows import Carry, _when, build_windows, floor_to, parse_rules

log = logging.getLogger(__name__)

#: The windows are this long; the window under way is read once it has this
#: many minutes in it.
WINDOW_MINUTES = 15
LIVE_LEAST_MIN = 2
#: Never reach back further than what the raw record holds.
BACKFILL_DAYS = 8
#: The events read for the window being lived in.
EVENT_PREFIXES = ("application.", "presence.", "filesystem.", "browser.", "assistant.",
                  "screen.text")
GAP_PREFIXES = ("application.", "presence.", "screen.", "filesystem.", "browser.")
#: A look that finds the last one longer ago than this, with nothing recorded
#: between, writes the gap as an absence (the agent closed, the computer off).
GAP_LEAST_S = 180
ALIVE_KEY = "monitor.alive_at"
#: Nobody at the keyboard or mouse for this long is away (listener_presence_seconds).
AWAY_AFTER_S = 300
#: Away this long and back is the day beginning, when little was worked today.
DAY_GAP_MIN = 240
#: THE USER'S DAY (the user, 2026-11-07: some end after midnight, and asleep the computer may still
#: be on, untouched): from waking to sleep. Their night is the longest time away in a day, the
#: computer on or off; a time away this share of their usual night, at least SLEEP_LEAST_MIN,
#: ends the day - DAY_GAP_MIN while their nights are not known.
SLEEP_SHARE, SLEEP_LEAST_MIN = 0.6, 120
#: ONLY THE ONE MOST LIKE A NIGHT (the user, 2026-11-07: "长离开里最像夜里的那段是"): a long time
#: away is their night only when its middle is near the middle of their nights - within twice how
#: much their nights' middles vary, NIGHT_LEAST_HOURS to NIGHT_MOST_HOURS; a long class or a trip
#: in the day is no night. While their nights are not known: NIGHT_MIDDLE_DEFAULT, give or take
#: NIGHT_HOURS_DEFAULT.
NIGHT_LEAST_HOURS, NIGHT_MOST_HOURS = 3.0, 8.0
NIGHT_MIDDLE_DEFAULT, NIGHT_HOURS_DEFAULT = 3.5, 6.0
#: The evening report is due when this share of their days had ended - before they go, most days.
REPORT_SHARE = 0.25
#: How far back the day's beginning is looked for, and the slack between two windows read as one.
DAY_LOOK_HOURS, GAP_SLACK_MIN = 36, 20
DAY_BEGAN_LEAST_WORK_MIN = 30
#: Back from an absence: said for this long after it.
BACK_FOR_MIN = 10
#: HABITS are read over this many weeks, and asked again at most so often.
HABIT_DAYS = 28
HABIT_EVERY_S = 600
#: How far back what is scattered for this user is read from.
SCATTERED_DAYS = 14
HABIT_LEAST_DAYS = 3

#: The programs running are read at most so often.
RUNNING_EVERY_S = 30
#: A browser's addresses this recent are read for a meeting it may be in.
MEETING_PAGE_HOURS = 3

#: THE SIGNALS, as the model is told of them: name -> (type, what it is).
SIGNALS: Dict[str, Tuple[str, str]] = {
    "hour": ("number", "the local time as hours, 14.5 = 14:30"),
    "weekday": ("number", "0 Monday ... 6 Sunday"),
    "is_weekend": ("bool", "Saturday or Sunday"),
    "date": ("text", "today, YYYY-MM-DD"),
    "present": ("bool", "someone used the keyboard or mouse in the last minutes"),
    "idle_seconds": ("number", "seconds since the keyboard or mouse was last used"),
    "away_minutes": ("number", "how long the user has been away now; 0 when present"),
    "back_after_minutes": ("number", "the absence that ended in the last 10 minutes; 0 if none"),
    "mode": ("text", "working | shallow (browser, messages) | resting | busy (meeting) | away"),
    "depth": ("text", "arriving | focused | scattered | winding_down"),
    "activity": ("text", "the kind of thing in front: coding, reading, writing, meeting, "
                         "communication, browsing, entertainment, other, away"),
    "switch_rate": ("number", "focus changes an hour in the window under way"),
    "application": ("text", "the program in front"),
    "title": ("text", "the title of the window in front"),
    "screen_locked": ("bool", "the lock screen, sign-in screen or screensaver is up"),
    "running": ("text", "the programs running now, by name, separated by commas - use contains"),
    "full_screen": ("bool", "something fills the whole screen: slides, a film, a game "
                            "(Windows only so far)"),
    "presenting": ("bool", "slides are being shown"),
    "in_meeting": ("bool", "in a meeting or a call: its window, a call program using the "
                           "microphone, or a browser using it on a meeting's own address"),
    "microphone_in_use": ("text", "the programs using the microphone now, separated by commas "
                                  "(Windows only so far)"),
    "work_started_today": ("text", "when the first work today was, HH:MM; empty before"),
    "work_started_hour": ("number", "the same, as hours; -1 before any work today"),
    "stretch_minutes": ("number", "minutes worked since the last absence of 30 min or more"),
    "since_break_minutes": ("number", "minutes at the screen since the last break, work or not"),
    "work_minutes": ("number", "minutes of the user's own work since the last break: not resting, "
                               "and not their agent working while their hands are off"),
    "worked_today_minutes": ("number", "minutes worked in the user's day so far - since they "
                                       "woke, not since midnight"),
    "day": ("text", "the user's day, YYYY-MM-DD: the date they woke on - after midnight it is "
                    "still the day before until they have slept"),
    "day_hour": ("number", "hours since the midnight before the user's day began: 25.5 is "
                           "01:30 of a day that has not ended"),
    "day_started_at": ("text", "when the user's day began (they woke), ISO"),
    "sleep_least_minutes": ("number", "how long away is the night, from this user's nights"),
    "evening_report_hour": ("number", "when the evening report is due, by day_hour: about when a "
                                      "quarter of this user's days had ended; -1 unknown"),
    "usual_day_minutes": ("number", "minutes this user usually works in a day like today; "
                                    "-1 unknown"),
    "habit_days": ("number", "days of work the habits below are read from (last 4 weeks)"),
    "usual_start_hour": ("number", "when work usually begins on a day like today; -1 unknown"),
    "usual_stretch_minutes": ("number", "how long the user usually works before a break; "
                                        "-1 unknown"),
    "usual_worked_by_now_minutes": ("number", "minutes usually worked by this time on a "
                                              "day like today; -1 unknown"),
    "usual_work_stretch_minutes": ("number", "how long the user's own work usually runs "
                                             "before a break; -1 unknown"),
    "usual_absence_minutes": ("number", "how long the user is usually away when they step away "
                                        "during a day like today; -1 unknown"),
    "worked_vs_usual_minutes": ("number", "worked today minus the usual by now"),
    "usual_activity_now": ("text", "what the user usually does at this half hour on a day "
                                   "like today; empty unknown"),
    # WHAT THE BROWSER EXTENSION READ LAST (heartbeat/activity/web_records.py; the user, 2026-11-23: "这个信息要作为
    # initial activity input给heartbeat的"): beside the windows and the screens.
    "web_site": ("text", "the site the user last read or wrote on, as their browser extension read it"),
    "web_kind": ("text", "what it was: mail | ai_chat | doc | discussion | page; empty when none lately"),
    "web_title": ("text", "its title: a mail thread's subject, a conversation's or a page's title"),
    "web_minutes_ago": ("number", "minutes since it was read; -1 when nothing was read in the last day"),
}

#: WINDOWS BEING CLOSED (PR #6's): within this many seconds, at least this many fewer than the
#: most there were, and at least this share of them.
CLOSING_WITHIN_SECONDS, CLOSING_LEAST_FEWER, CLOSING_SHARE = 180, 4, 0.4

#: THE EVENTS, each said on the look it happened: name -> what it is.
EVENTS: Dict[str, str] = {
    "day_began": "the first work of the day, after hours away (the computer just opened)",
    "back": "back at the computer after an absence (back_after_minutes says how long)",
    "day_ended": "away for as long as this user's night (sleep_least_minutes): their day is over",
    "leisure": "turned to something to watch or play, after working",
    "text": "new words appeared in a window (for keyword conditions)",
    "closing_up": "many windows closed in a few minutes: tidying up, perhaps to stop for the day",
    # (What the rest of the application said through the Monitor's built-ins went with it, 2026-11-23.)
}


def _aware(text: Any) -> Optional[datetime]:
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _median(values: List[float]) -> float:
    return float(statistics.median(values)) if values else -1.0


def _quantile(values: List[float], share: float) -> float:
    if not values:
        return -1.0
    ordered = sorted(values)
    return float(ordered[min(len(ordered) - 1, int(share * len(ordered)))])


def away_runs(windows: List[Window]) -> List[Tuple[datetime, datetime, bool]]:
    """Every time no one was at the computer, oldest first: away windows run together, and the
    time no window covers (the agent closed, the computer off or asleep). Each (start, end, closed):
    closed when the user came back after it; the last may still be going on."""
    runs: List[Tuple[datetime, datetime, bool]] = []
    start: Optional[datetime] = None
    last_end: Optional[datetime] = None
    for w in sorted(windows, key=lambda one: one.start):
        begin, end = w.start, w.start + timedelta(minutes=w.minutes)
        if last_end is not None and begin > last_end + timedelta(minutes=GAP_SLACK_MIN):
            start = start or last_end
        if w.main == AWAY:
            start = start or begin
        elif start is not None:
            runs.append((start, begin, True))
            start = None
        last_end = end if last_end is None else max(last_end, end)
    if start is not None and last_end is not None:
        runs.append((start, last_end, False))
    return runs


def _minutes(run: Tuple[datetime, datetime, bool]) -> float:
    return (run[1] - run[0]).total_seconds() / 60.0


def _middle_hour(run: Tuple[datetime, datetime, bool]) -> float:
    middle = (run[0] + (run[1] - run[0]) / 2).astimezone()
    return middle.hour + middle.minute / 60.0


def _hours_apart(one: float, other: float) -> float:
    """How far two hours of the day are, round the clock: 23:00 and 01:00 are two apart."""
    apart = abs(one - other) % 24
    return min(apart, 24 - apart)


def _round_the_clock(hours: List[float]) -> Tuple[float, float]:
    """The middle of hours of the day, round the clock, and how much they vary (in hours)."""
    import math
    angles = [hour / 24.0 * 2 * math.pi for hour in hours]
    s, c = sum(math.sin(a) for a in angles), sum(math.cos(a) for a in angles)
    middle = (math.atan2(s, c) / (2 * math.pi) * 24.0) % 24
    length = min(1.0, math.hypot(s, c) / max(1, len(angles)))
    spread = math.sqrt(-2 * math.log(length)) / (2 * math.pi) * 24.0 if length > 0 else 12.0
    return middle, spread


def nights_of(runs: List[Tuple[datetime, datetime, bool]], least: float, middle: float,
              within: float) -> List[Tuple[datetime, datetime, bool]]:
    """The times away that are nights: long enough, their middle near the nights' middle; of two
    a day apart or less, the one nearer it."""
    found: List[Tuple[datetime, datetime, bool]] = []
    for run in runs:
        if _minutes(run) < least or _hours_apart(_middle_hour(run), middle) > within:
            continue
        if found and (run[0] - found[-1][1]).total_seconds() < 12 * 3600:
            if _hours_apart(_middle_hour(run), middle) < _hours_apart(
                    _middle_hour(found[-1]), middle):
                found[-1] = run
            continue
        found.append(run)
    return found


class Signals:
    """The real-time input: windows kept, the window under way, the signals
    and the events of each look."""

    def __init__(self, db: Any, config: Any, states: Any = None,
                 idle: Optional[Callable[[], Optional[float]]] = None) -> None:
        self.db = db
        self.config = config
        self.states = states
        self.idle = idle or (lambda: None)
        from ...platform_layer import get_platform
        self.platform = getattr(get_platform(), "activity", None)
        self.programs = screen_now.running_programs
        self._running: List[str] = []
        self._running_due = 0.0
        self.store = WindowStore(db)
        self._lock = threading.RLock()
        self._previous: Dict[str, Any] = {}
        self._away_since: Optional[datetime] = None
        self._back: Optional[Tuple[datetime, float]] = None
        self._habits: Tuple[float, str, Dict[str, Any]] = (0.0, "", {})
        self._scattered: Tuple[float, Optional[float]] = (0.0, None)
        self._born = datetime.now(timezone.utc)
        self._window_counts: List[Tuple[float, int]] = []
        self._watched_at: Optional[datetime] = None
        self.last_error = ""

    # -- the record ---------------------------------------------------------------------
    def _events(self, start: datetime, end: datetime,
                prefixes: Tuple[str, ...] = EVENT_PREFIXES) -> List[Dict[str, Any]]:
        """The events of the stretch, with the focus still open at its start and
        the last word on presence before it."""
        like = " OR ".join("event_type LIKE ?" for _ in prefixes)
        low = start.astimezone(timezone.utc).isoformat()
        high = end.astimezone(timezone.utc).isoformat()
        rows = self.db.query(
            f"SELECT event_type, timestamp, application, data FROM raw_events "
            f"WHERE ({like}) AND timestamp >= ? AND timestamp < ? ORDER BY timestamp",
            (*[p + "%" for p in prefixes], low, high))
        # EACH PAIR ON ITS OWN. Presence was one kind here: hands_off is stamped later than the
        # away it comes with, so it was the last word, the absence under way was not seen,
        # and days away read as days at the screen (the user, 2026-11-05: 11530 minutes).
        for kinds, opened in ((("application.focus%",), "application.focused"),
                              (("presence.away", "presence.back"), "presence.away"),
                              (("presence.hands_off", "presence.hands_on"), "presence.hands_off")):
            which = " OR ".join("event_type LIKE ?" for _ in kinds)
            before = self.db.query_one(
                "SELECT event_type, timestamp, application, data FROM raw_events "
                f"WHERE ({which}) AND timestamp < ? ORDER BY timestamp DESC LIMIT 1",
                (*kinds, low))
            if before and before["event_type"] == opened:
                rows.insert(0, before)
        out = []
        for row in rows:
            row = dict(row)
            try:
                row["data"] = json.loads(row["data"] or "{}")
            except ValueError:
                row["data"] = {}
            out.append(row)
        return out

    def _watched_from(self, until: datetime) -> datetime:
        """Since when the user's absences have been recorded: before it no break could be
        seen, so no stretch can be told. `until` where they never have been. The monitor's
        own gaps do not count: they say the agent was not looking, not that it can tell."""
        if self._watched_at is None:
            row = self.db.query_one(
                "SELECT MIN(timestamp) AS t FROM raw_events WHERE event_type IN "
                "('presence.away', 'presence.back') AND source != 'monitor'")
            self._watched_at = _aware(row["t"]) if row and row["t"] else None
        return self._watched_at or until

    def _kv(self, key: str) -> str:
        row = self.db.query_one("SELECT value FROM kv WHERE key = ?", (key,))
        return str(row["value"]) if row and row["value"] is not None else ""

    def _set_kv(self, key: str, value: str) -> None:
        self.db.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO "
                        "UPDATE SET value = excluded.value", (key, value))

    def _recorded(self, sql_order: str, op: str, moment: datetime,
                  until: Optional[datetime] = None) -> Optional[datetime]:
        like = " OR ".join("event_type LIKE ?" for _ in GAP_PREFIXES)
        params: List[Any] = [p + "%" for p in GAP_PREFIXES]
        sql = (f"SELECT {sql_order}(timestamp) AS t FROM raw_events WHERE ({like}) "
               f"AND timestamp {op} ? AND source != 'monitor'")
        params.append(moment.astimezone(timezone.utc).isoformat())
        if until is not None:
            sql += " AND timestamp < ?"
            params.append(until.astimezone(timezone.utc).isoformat())
        row = self.db.query_one(sql, tuple(params))
        return _aware(row["t"]) if row and row["t"] else None

    def _write_absence(self, start: datetime, end: datetime, why: str) -> None:
        from ...common.events.models import ListenerEvent
        from ...data_manage.storage.raw_store import RawStore
        data = {"idle_seconds": round((end - start).total_seconds(), 1), "why": why}
        RawStore(self.db).add_events([
            ListenerEvent(event_type="presence.away", source="monitor", timestamp=start,
                          data=data),
            ListenerEvent(event_type="presence.back", source="monitor", timestamp=end,
                          data=data)])

    def mark_gap(self, now: datetime) -> Optional[Tuple[datetime, datetime]]:
        """NOT WATCHING IS NOT WORKING (PR #6): the time since the last look,
        with nothing recorded, written as an absence - the agent closed, the
        computer off or asleep - so that a window left in front overnight is
        not a night of work."""
        when = now.astimezone(timezone.utc)
        last = _aware(self._kv(ALIVE_KEY)) if self._kv(ALIVE_KEY) else None
        born, self._born = self._born, None
        if born is not None:
            before = self._recorded("MAX", "<", born - timedelta(seconds=5))
            if before is not None and (last is None or before < last):
                last = before
        written = None
        if last is not None and (when - last).total_seconds() > GAP_LEAST_S:
            again = self._recorded("MIN", ">", last + timedelta(seconds=5), when) or when
            if (again - last).total_seconds() > GAP_LEAST_S:
                self._write_absence(last, again, "nobody was watching: the agent was not "
                                                 "running or the computer was off or asleep")
                written = (last, again)
                self.store.delete_between(floor_to(last.astimezone(), WINDOW_MINUTES),
                                          when.astimezone() + timedelta(days=1))
        self._set_kv(ALIVE_KEY, when.isoformat())
        return written

    def record_if_due(self, now: Optional[datetime] = None) -> int:
        """The windows ended since the last one, written."""
        with self._lock:
            when = now or datetime.now(timezone.utc)
            try:
                self.mark_gap(when)
                added = self._record(when)
                day = when.astimezone().date().isoformat()
                if self._kv("monitor.pruned") != day:
                    # The record of the user's time kept as long as they said.
                    self.store.prune(int(self.config.get("monitor_windows_keep_days", 180)
                                         if self.config else 180))
                    self._set_kv("monitor.pruned", day)
                return added
            except Exception as exc:
                self.last_error = str(exc)[:200]
                log.warning("the windows could not be recorded", exc_info=True)
                return 0

    def _record(self, now: datetime) -> int:
        local = now.astimezone()
        boundary = floor_to(local, WINDOW_MINUTES)
        tail = self.store.last(12)
        if tail:
            start = tail[-1].start + timedelta(minutes=WINDOW_MINUTES)
        else:
            first = self.db.query_one("SELECT MIN(timestamp) AS t FROM raw_events "
                                      "WHERE event_type LIKE 'application.%'")
            if not first or not first["t"]:
                return 0
            start = floor_to(_aware(first["t"]).astimezone(), WINDOW_MINUTES)
        start = max(start, boundary - timedelta(days=BACKFILL_DAYS))
        if start >= boundary:
            return 0
        watched = self._watched_from(boundary)
        windows = build_windows(start, boundary, WINDOW_MINUTES, self._events(start, boundary),
                                Carry.after(tail).within(watched, start), self._rules(),
                                self._state_lookup(), busy=self._agent_at_work(start),
                                watched_from=watched)
        return self.store.add(windows)

    def _agent_at_work(self, since: datetime) -> List[Tuple[datetime, datetime]]:
        """When the agent's models were at work for the user: its chat and its
        runs. The background rounds are the agent's own business."""
        try:
            rows = self.db.query(
                "SELECT created_at, latency_ms FROM model_calls WHERE created_at >= ? "
                "AND task NOT LIKE 'heartbeat%' AND task NOT LIKE 'monitor%'",
                ((since - timedelta(hours=1)).astimezone(timezone.utc).isoformat(),))
        except Exception:
            log.debug("the model calls could not be read", exc_info=True)
            return []
        out = []
        for row in rows:
            ended = _when(row["created_at"])
            if ended is not None:
                out.append((ended - timedelta(milliseconds=float(row["latency_ms"] or 0)), ended))
        return out

    def _rules(self) -> Dict[str, Tuple[str, ...]]:
        return parse_rules(self.config.get("monitor_label_rules", "") if self.config else "")

    def _state_lookup(self) -> Optional[Callable[[datetime], Tuple[Optional[str], str]]]:
        if self.states is None:
            return None

        def lookup(moment: datetime) -> Tuple[Optional[str], str]:
            try:
                found = self.states.covering(moment, limit=1)
            except Exception:
                return None, ""
            return (found[0].id, found[0].title) if found else (None, "")
        return lookup

    # -- the window under way -----------------------------------------------------------
    def live_window(self, now: datetime) -> Optional[Window]:
        """The window under way, built as a stored one is, cut where it has got to."""
        local = now.astimezone()
        boundary = floor_to(local, WINDOW_MINUTES)
        elapsed = (local - boundary).total_seconds() / 60.0
        tail = self.store.last(12)
        if elapsed < LIVE_LEAST_MIN:
            return tail[-1] if tail and local - tail[-1].start <= timedelta(
                minutes=2 * WINDOW_MINUTES) else None
        cut = max(1, int(math.ceil(elapsed)))
        events = self._events(boundary, local)
        # To the end of what is built, not to now: that end is up to a minute past it, and that
        # minute would count as watched where absences never were.
        watched = self._watched_from(boundary + timedelta(minutes=cut))
        built = build_windows(boundary, boundary + timedelta(minutes=cut), cut, events,
                              Carry.after(tail).within(watched, boundary), self._rules(), None,
                              busy=self._agent_at_work(boundary), watched_from=watched)
        if not built:
            return None
        return built[0]

    # -- habits ---------------------------------------------------------------------------
    def scattered_at(self, now: datetime) -> float:
        """How many focus changes an hour is scattered for this user, from their own weeks. The
        line was written and never used: a fixed 12, past which 65 in 100 windows of real work were
        (measured 2026-11-06), said nothing."""
        held_at, line = self._scattered
        if line is None or time.monotonic() - held_at >= HABIT_EVERY_S:
            line = state_module.scattered_line(self.store.since(now - timedelta(days=SCATTERED_DAYS)))
            self._scattered = (time.monotonic(), line)
        return line

    def habits(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        """WEEKS OF HABITS (the user, 2026-11-03): over the last four weeks, on
        days like today - when work begins, how long a stretch runs before a
        break, how much is usually done by now, what this half hour usually is."""
        local = (now or datetime.now(timezone.utc)).astimezone()
        key = f"{local.date()}:{time_bucket(local)}"
        held_at, held_key, held = self._habits
        if held_key == key and time.monotonic() - held_at < HABIT_EVERY_S:
            return held
        since = (local - timedelta(days=HABIT_DAYS)).replace(hour=0, minute=0, second=0,
                                                             microsecond=0)
        today = local.replace(hour=0, minute=0, second=0, microsecond=0)
        kind = day_type(local.weekday())
        days: Dict[Any, List[Window]] = {}
        for w in self.store.between(since, today):
            days.setdefault(w.start.date(), []).append(w)
        alike = {day: ws for day, ws in days.items()
                 if day_type(ws[0].start.weekday()) == kind
                 and any(w.main != AWAY for w in ws)}
        starts, by_now, stretches, at_this = [], [], [], {}
        work_stretches: List[float] = []
        absences: List[float] = []
        clock = local.hour * 60 + local.minute
        for ws in alike.values():
            work = [w for w in ws if w.main != AWAY]
            first = work[0].start
            starts.append(first.hour + first.minute / 60.0)
            by_now.append(sum(w.minutes * (1 - w.idle_share) for w in work
                              if w.start.hour * 60 + w.start.minute < clock))
            for one, nxt in zip(ws, ws[1:]):
                if one.main != AWAY and nxt.since_break_min < one.since_break_min:
                    stretches.append(one.since_break_min)
                if one.main != AWAY and 0 < one.own_work_min and nxt.own_work_min < one.own_work_min:
                    work_stretches.append(one.own_work_min)
            # The times they stepped away within the day: between its first and last work.
            at_work = [index for index, w in enumerate(ws) if w.main != AWAY]
            away = 0.0
            for w in ws[at_work[0]:at_work[-1] + 1]:
                if w.main == AWAY:
                    away += w.minutes
                elif away:
                    absences.append(away)
                    away = 0.0
            for w in work:
                if w.bucket == time_bucket(local):
                    at_this[w.main] = at_this.get(w.main, 0) + 1
        enough = len(alike) >= HABIT_LEAST_DAYS
        nights = self._nights(since, local)
        usual_now = ""
        if enough and at_this:
            label, count = max(at_this.items(), key=lambda kv: kv[1])
            usual_now = label if count >= max(2, len(alike) // 3) else ""
        out = {"habit_days": len(alike),
               "usual_start_hour": round(_median(starts), 2) if enough else -1.0,
               "usual_stretch_minutes": round(_median(stretches), 0) if enough and stretches
               else -1.0,
               "usual_worked_by_now_minutes": round(_median(by_now), 0) if enough else -1.0,
               "usual_work_stretch_minutes": round(_median(work_stretches), 0)
               if enough and work_stretches else -1.0,
               "usual_absence_minutes": round(_median(absences), 0) if enough and absences
               else -1.0,
               "usual_activity_now": usual_now,
               **nights}
        self._habits = (time.monotonic(), key, out)
        return out

    def _nights(self, since: datetime, local: datetime) -> Dict[str, float]:
        """THE USER'S NIGHTS AND DAYS (the user, 2026-11-07), over the same weeks: how long away is
        their night, and - of whole days like today, waking to sleep - when they ended (by the
        midnight before they woke: 25.5 is 01:30 the next morning) and how much was worked."""
        windows = self.store.between(since, local)
        runs = away_runs(windows)
        longest: Dict[Any, float] = {}
        longest_runs: Dict[Any, Tuple[datetime, datetime, bool]] = {}
        for run in runs:
            if run[2]:
                day = run[1].astimezone().date()
                if _minutes(run) > longest.get(day, 0.0):
                    longest[day], longest_runs[day] = _minutes(run), run
        known = len(longest) >= HABIT_LEAST_DAYS
        least = (max(SLEEP_LEAST_MIN, SLEEP_SHARE * _median(list(longest.values())))
                 if known else float(DAY_GAP_MIN))
        middles = [_middle_hour(run) for day, run in longest_runs.items()]
        if known:
            middle, spread = _round_the_clock(middles)
            within = min(NIGHT_MOST_HOURS, max(NIGHT_LEAST_HOURS, 2 * spread))
        else:
            middle, within = NIGHT_MIDDLE_DEFAULT, NIGHT_HOURS_DEFAULT
        nights = nights_of([run for run in runs if run[2]], least, middle, within)
        kind = day_type(local.weekday())
        ends, worked = [], []
        for woke, slept in zip(nights, nights[1:]):
            begin, end = woke[1], slept[0]
            work = [w for w in windows if begin <= w.start < end and w.main != AWAY]
            if not work:
                continue
            awake = begin.astimezone()
            if day_type(awake.weekday()) != kind:
                continue
            midnight = awake.replace(hour=0, minute=0, second=0, microsecond=0)
            last = work[-1].start + timedelta(minutes=work[-1].minutes)
            ends.append((last.astimezone() - midnight).total_seconds() / 3600.0)
            worked.append(sum(w.minutes * (1 - w.idle_share) for w in work))
        enough = len(ends) >= HABIT_LEAST_DAYS
        return {"sleep_least_minutes": round(least, 0),
                "night_middle_hour": round(middle, 2), "night_within_hours": round(within, 2),
                "evening_report_hour": round(_quantile(ends, REPORT_SHARE), 2) if enough else -1.0,
                "usual_day_minutes": round(_median(worked), 0) if enough else -1.0}

    def day_began(self, now: datetime, present: bool,
                  live: Optional[Window] = None) -> datetime:
        """When the user's day began: the end of their last night - a time away as long as
        sleep_least_minutes - they came back from. Asleep, it is still the day before; with no
        night in the last DAY_LOOK_HOURS, midnight."""
        local = now.astimezone()
        habits = self.habits(now)
        least = float(habits.get("sleep_least_minutes") or DAY_GAP_MIN)
        middle = float(habits.get("night_middle_hour", NIGHT_MIDDLE_DEFAULT))
        within = float(habits.get("night_within_hours", NIGHT_HOURS_DEFAULT))
        windows = self.store.since(local - timedelta(hours=DAY_LOOK_HOURS))
        if live is not None:
            windows = windows + [live]
        runs = [run for run in away_runs(windows) if run[2] or present]
        began = None
        for _start, end, _closed in nights_of(runs, least, middle, within):
            began = end
        return began.astimezone() if began is not None else local.replace(
            hour=0, minute=0, second=0, microsecond=0)

    # -- the look -------------------------------------------------------------------------
    def snapshot(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        """THE SIGNALS NOW, and the EVENTS since the last look ("events")."""
        with self._lock:
            when = now or datetime.now(timezone.utc)
            local = when.astimezone()
            live = self.live_window(when)
            mode_state = (state_module.infer_state(live, self.scattered_at(when))
                          if live is not None else None)
            try:
                idle = self.idle()
            except Exception:
                idle = None
            idle = float(idle) if idle is not None else 0.0
            away_after = float(self.config.get("listener_presence_seconds", AWAY_AFTER_S)
                               if self.config else AWAY_AFTER_S)
            front = self._front(local)
            # A key pressed at the lock screen wakes it: nobody is back yet. The
            # model was asked about two such returns, and rightly said nothing.
            from ...data_manage.storage.raw_store import _away as a_locked_screen
            locked = a_locked_screen(front.get("application", ""))
            present = idle < away_after and not locked
            if not present and self._away_since is None:
                self._away_since = when - timedelta(seconds=idle)
            back_after = 0.0
            if present and self._away_since is not None:
                self._back = (when, (when - self._away_since).total_seconds() / 60.0)
                self._away_since = None
            if self._back is not None:
                if (when - self._back[0]).total_seconds() <= BACK_FOR_MIN * 60:
                    back_after = self._back[1]
                else:
                    self._back = None
            # THE USER'S DAY, FROM WAKING (the user, 2026-11-07), not from midnight.
            began = self.day_began(when, present, live)
            day_midnight = began.replace(hour=0, minute=0, second=0, microsecond=0)
            today = [w for w in self.store.since(began) if w.main != AWAY]
            if live is not None and live.main != AWAY and (not today or live.start > today[-1].start):
                today = today + [live]
            first = today[0].start if today else None
            worked = sum(w.minutes * (1 - w.idle_share) for w in today)
            habits = self.habits(when)
            usual_by_now = habits["usual_worked_by_now_minutes"]
            said: Dict[str, Any] = {
                "hour": round(local.hour + local.minute / 60.0, 2),
                "weekday": local.weekday(), "is_weekend": local.weekday() >= 5,
                "date": local.date().isoformat(),
                "day": began.date().isoformat(),
                "day_hour": round((local - day_midnight).total_seconds() / 3600.0, 2),
                "day_started_at": began.isoformat(),
                "sleep_least_minutes": habits.get("sleep_least_minutes", float(DAY_GAP_MIN)),
                "evening_report_hour": habits.get("evening_report_hour", -1.0),
                "usual_day_minutes": habits.get("usual_day_minutes", -1.0),
                "present": present, "idle_seconds": round(idle, 0),
                "away_minutes": round((when - self._away_since).total_seconds() / 60.0, 1)
                if self._away_since is not None else 0.0,
                "back_after_minutes": round(back_after, 1),
                "mode": mode_state.mode if mode_state else state_module.GONE,
                "depth": mode_state.depth if mode_state else "",
                "activity": live.main if live is not None else AWAY,
                "switch_rate": round(live.switch_rate, 1) if live is not None else 0.0,
                "application": front.get("application", ""),
                "title": front.get("title", ""),
                "screen_locked": locked, **self._on_now(front, local),
                "work_started_today": first.strftime("%H:%M") if first else "",
                "work_started_hour": round(first.hour + first.minute / 60.0, 2) if first else -1.0,
                "stretch_minutes": round(live.session_elapsed_min, 0) if live is not None else 0.0,
                "since_break_minutes": round(live.since_break_min, 0) if live is not None else 0.0,
                "work_minutes": round(live.own_work_min, 0) if live is not None else 0.0,
                "worked_today_minutes": round(worked, 0),
                "habit_days": habits["habit_days"],
                "usual_start_hour": habits["usual_start_hour"],
                "usual_stretch_minutes": habits["usual_stretch_minutes"],
                "usual_work_stretch_minutes": habits.get("usual_work_stretch_minutes", -1.0),
                "usual_absence_minutes": habits.get("usual_absence_minutes", -1.0),
                "usual_worked_by_now_minutes": usual_by_now,
                "worked_vs_usual_minutes": round(worked - usual_by_now, 0) if usual_by_now >= 0
                else 0.0,
                "usual_activity_now": habits["usual_activity_now"],
                **self._web_now(when),
                "at": when.isoformat(),
            }
            said["events"] = self._events_of(said)
            self._previous = said
            return said

    def _pages_lately(self, local: datetime) -> List[str]:
        """The addresses a browser was on lately, the newest first."""
        since = (local - timedelta(hours=MEETING_PAGE_HOURS)).astimezone(timezone.utc).isoformat()
        out = []
        for row in self.db.query("SELECT data FROM raw_events WHERE event_type = "
                                 "'browser.navigation' AND timestamp >= ? "
                                 "ORDER BY timestamp DESC LIMIT 40", (since,)):
            try:
                out.append(str(json.loads(row["data"] or "{}").get("url") or ""))
            except ValueError:
                continue
        return out

    def _web_now(self, when: datetime) -> Dict[str, Any]:
        """What the browser extension read last, within the day (web_records.py)."""
        from . import web_records
        last = web_records.recent(self.db, since=when - timedelta(days=1), most=1)
        if not last:
            return {"web_site": "", "web_kind": "", "web_title": "", "web_minutes_ago": -1.0}
        one = last[0]
        at = _aware(one.get("last_at"))
        return {"web_site": str(one.get("site") or ""), "web_kind": str(one.get("kind") or ""),
                "web_title": str(one.get("title") or "")[:200],
                "web_minutes_ago": round(max(0.0, (when - at).total_seconds() / 60.0), 1) if at else -1.0}

    def _on_now(self, front: Dict[str, str], local: datetime) -> Dict[str, Any]:
        """What is running and what holds the screen (screen_now.py)."""
        if time.monotonic() >= self._running_due:
            self._running = self.programs()
            self._running_due = time.monotonic() + RUNNING_EVERY_S
        held, microphone = "", []
        try:
            held = self.platform.what_holds_the_screen()
            microphone = self.platform.microphone_users()
        except Exception:
            log.debug("the system could not say what holds the screen", exc_info=True)
        application, title = front.get("application", ""), front.get("title", "")
        return {"running": ", ".join(self._running), "full_screen": bool(held),
                "presenting": screen_now.presenting(application, title, held),
                "in_meeting": screen_now.in_meeting(
                    application, title, self._running, microphone,
                    self._pages_lately(local) if microphone else ()),
                "microphone_in_use": ", ".join(microphone)}

    def _front(self, local: datetime) -> Dict[str, str]:
        row = self.db.query_one(
            "SELECT application, data FROM raw_events WHERE event_type = 'application.focused' "
            "AND timestamp <= ? ORDER BY timestamp DESC LIMIT 1",
            (local.astimezone(timezone.utc).isoformat(),))
        if not row:
            return {}
        try:
            data = json.loads(row["data"] or "{}")
        except ValueError:
            data = {}
        return {"application": str(row["application"] or ""),
                "title": str(data.get("window_title") or "")[:200]}

    def _events_of(self, now: Dict[str, Any]) -> List[str]:
        """What changed since the last look - each said once."""
        before = self._previous
        out: List[str] = []
        if not before:
            return out
        if now["present"] and now["back_after_minutes"] > 0 and not before.get(
                "back_after_minutes"):
            out.append("back")
        day = now.get("day") or now["date"]
        night = float(now.get("sleep_least_minutes") or DAY_GAP_MIN)
        if (now["present"] and now["worked_today_minutes"] <= DAY_BEGAN_LEAST_WORK_MIN
                and now["mode"] != state_module.GONE and self._kv("monitor.day_began") != day
                and (now["back_after_minutes"] >= night or self._first_look_today(day))):
            self._set_kv("monitor.day_began", day)
            out.append("day_began")
        if (not now["present"] and float(now.get("away_minutes") or 0) >= night
                and self._night_hours_now(now)
                and self._kv("monitor.day_ended") != day):
            self._set_kv("monitor.day_ended", day)
            out.append("day_ended")
        if (now["activity"] == "entertainment" and before.get("activity") != "entertainment"
                and before.get("mode") in (state_module.WORKING, state_module.SHALLOW)):
            out.append("leisure")
        if self._closing_up():
            out.append("closing_up")
        return out

    def _closing_up(self) -> bool:
        """Many windows closed in the last few minutes, said once for them."""
        try:
            count = self.platform.count_windows()
        except Exception:                                # no platform, or it cannot say
            count = None
        if count is None:
            return False
        moment = time.monotonic()
        seen = [one for one in self._window_counts if moment - one[0] <= CLOSING_WITHIN_SECONDS]
        seen.append((moment, count))
        most = max(one[1] for one in seen)
        closed = most - count
        closing = closed >= CLOSING_LEAST_FEWER and closed >= CLOSING_SHARE * most
        self._window_counts = [seen[-1]] if closing else seen
        return closing

    def _night_hours_now(self, now: Dict[str, Any]) -> bool:
        """Whether this time away could be their night: its middle so far near their nights'."""
        try:
            at = datetime.fromisoformat(str(now.get("at") or "")).astimezone()
        except ValueError:
            at = datetime.now(timezone.utc).astimezone()
        away = float(now.get("away_minutes") or 0)
        middle_now = at - timedelta(minutes=away / 2)
        hour = middle_now.hour + middle_now.minute / 60.0
        habits = self._habits[2] if isinstance(self._habits, tuple) and len(self._habits) > 2 \
            and self._habits[2] else {}
        middle = float(habits.get("night_middle_hour", NIGHT_MIDDLE_DEFAULT))
        within = float(habits.get("night_within_hours", NIGHT_HOURS_DEFAULT))
        return _hours_apart(hour, middle) <= within

    def _first_look_today(self, day: str) -> bool:
        """The application started today and nothing was worked before it."""
        return not self._kv("monitor.day_began") or self._kv("monitor.day_began") < day


__all__ = ["Signals", "SIGNALS", "EVENTS", "WINDOW_MINUTES"]
