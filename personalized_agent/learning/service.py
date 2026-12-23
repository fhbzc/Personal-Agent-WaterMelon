"""THE LEARNING, RUN: updates and their clock. (No Learning panel shows it any more, and nothing of it is set - the
user, 2026-11-23: "现在不需要有个explicit的学习面板了。没有需要用户设置的地方"; `status` is kept for the tests and a
look from the debugger's Python, its route gone.)

NOTHING IS READ ANY MORE (the user, 2026-11-24: "我觉得是不是只需要留着example library和learning from my feedback
就行了，reviewer和builder都不需要其它learning的lesson。"): an update, on its 12-hour clock, makes THE EXAMPLE LIBRARY's
step alone (learning/examples.py: its index checked again and its new entries made; the lessons round it once
stood in for was deleted with the lessons engine, 2026-12-21) and is done. The reading it once did - the units of the user's work,
the reasons, what the screen showed (reading.py, reasons.py, activity.py) - was deleted with its code (the user,
2026-12-15: "删掉可以的"); its tables and what it read are kept.

ONE UPDATE AT A TIME. Its cutoff stays what it was when it began, through
a pause, a day's limit or the application closing: it carries on where it
stopped. PAUSE stops it until Continue. THE DAY'S LIMITS - INPUT AND OUTPUT
- are read as their default, none (`learning_daily_input_tokens`,
`learning_daily_output_tokens` are no longer read - 2026-11-23); with one, counted
over every learning call today, this computer's day, input with what is read from
the cache and written to it, it would wait for the next day when either is reached.
Update now starts one with the cutoff now - not while one is open.

THE CLOCK, EVERY 12 HOURS (the user, 2026-11-22: "你之前的learning是个loop吗，每天一次这样？
现在改成每12h一次"): always on (its switch, `learning_auto_on`, is not read - 2026-11-23),
an update starts by itself once the last one to end
- done, or failed - ended `EVERY_HOURS` ago or more (none yet: at once), its
cutoff then. Not while one is open: that one carries on first. (The local
index that was brought up to date at the start of every update is gone -
the user, 2026-11-22: "remove it".)

THE LEARNING LIST IS GONE (the user, 2026-11-22: "现在那个active learning的功能直接取消，
agent不再从user的work directory学习（包括add to collections这个右键框也取消）"): nothing
handed over, added or found by the heartbeat is learned any more; what it
brought before is given to no run (store.held_units).
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .ask import Asker
from .never import NeverList
from .places import Places
from .store import LearningStore, now

log = logging.getLogger(__name__)

#: THE SETTINGS NOTHING SETS ANY MORE (the user, 2026-11-23: no learning panel, "没有需要用户设置的地方"): each read
#: as its default, its key kept (hidden) so an older settings file still loads - `learning_auto_on` (always on),
#: `learning_daily_input_tokens` / `learning_daily_output_tokens` (0: no limit), `learning_reads_per_update` (100).
DAILY_LIMIT_DEFAULT = 0
#: AN UPDATE EVERY 12 HOURS (the user, 2026-11-22: "现在改成每12h一次"): once the last one to
#: end ended this long ago. The times of day it had (`learning_times`) are read no more.
EVERY_HOURS = 12
LOOKS_EVERY = 60
#: (THE READING - the units, the reasons, what the screen showed - off since 2026-11-24 ("我觉得是不是只需要留着example
#: library和learning from my feedback就行了"), deleted with its code, reading.py, reasons.py and activity.py, 2026-12-15:
#: "删掉可以的". An update makes the example library's step alone, `_finish`.)


class Stop(Exception):
    pass


class Learning:
    def __init__(self, db: Any, config: Any, models: Any, data_dir: Any,
                 never: Sequence[Any] = ()) -> None:
        self.db = db
        self.config = config
        self.models = models
        self.data_dir = Path(data_dir)
        self.never = [Path(one) for one in never if one]
        self.store = LearningStore(db)
        self.places = Places(config, self.never)
        #: What the user deleted from the learning (never.py).
        self.never_list = NeverList(config)
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._clock: Optional[threading.Thread] = None
        self._sessions_cache: Optional[List[Any]] = None
        #: THE WORK'S LEARNING AS AN EXAMPLE LIBRARY (learning/examples.py; the user, 2026-11-22, the redesign's
        #: section 12 - set by the application): built at the end of each update.
        self.example_library: Any = None

    # -- settings -------------------------------------------------------------
    # NOTHING OF IT TO SET (the user, 2026-11-23: "现在不需要有个explicit的学习面板了。没有需要用户设置的地方"): the
    # switch, the day's limits and the reads an update are read as their defaults - their keys kept in the settings
    # (common/config/schema.py, hidden), so a settings file from before still loads; what it holds is not read.
    def auto_on(self) -> bool:
        """The switch, gone: always on (`learning_auto_on` is not read)."""
        return True

    def clock_on(self) -> bool:
        """Whether it learns by itself: always now (no switch; the Work learning module's old one read as on)."""
        from ..common.modules import enabled as module_on
        return self.auto_on() and module_on(self.config, "experience")

    def daily_limits(self) -> Dict[str, int]:
        """The day's limits, {"input": n, "output": n} - 0: none. AS THEY WERE (the user, 2026-11-23, the
        panel gone: "还是用之前的上限就行"): read from `learning_daily_input_tokens` / `learning_daily_output_tokens`,
        hidden settings nothing on a page sets now - an older settings file's limits hold."""
        out = {}
        for key, name in (("input", "learning_daily_input_tokens"), ("output", "learning_daily_output_tokens")):
            try:
                out[key] = max(0, int(self.config.get(name, DAILY_LIMIT_DEFAULT) or 0))
            except (TypeError, ValueError):
                out[key] = DAILY_LIMIT_DEFAULT
        return out

    def _ended_at(self) -> Optional[datetime]:
        """When the last update to end - done or failed - ended; None when none has. A failed one
        counts: tried again at once, it would fail again every minute."""
        update = self.store.last_ended()
        if not update:
            return None
        text = str(update.get("finished_at") or update.get("started_at") or update["cutoff"])
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)

    def next_update(self, moment: Optional[datetime] = None) -> Optional[datetime]:
        """When the clock starts the next update: `EVERY_HOURS` after the last one ended - now,
        when that is past or none has ended. None while it does not learn by itself."""
        if not self.clock_on():
            return None
        moment = (moment or datetime.now(timezone.utc)).astimezone(timezone.utc)
        ended = self._ended_at()
        if ended is None:
            return moment
        return max(ended + timedelta(hours=EVERY_HOURS), moment)

    # -- spending -------------------------------------------------------------
    def tokens_today(self) -> int:
        """Today's learning tokens - EVERY KIND, cached reads too, as the
        Overview's Token usage counts them (the user, 2026-10-28): the limit
        is held to this."""
        return sum(self.tokens_today_parts().values())

    def tokens_today_parts(self) -> Dict[str, int]:
        """Today's learning tokens by kind, counted apart: input read fresh,
        input read from the cache, input written to the cache, output."""
        midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0,
                                                       microsecond=0)
        row = self.db.query_one(
            "SELECT COALESCE(SUM(input_tokens), 0) AS fresh, "
            "COALESCE(SUM(cached_input_tokens), 0) AS cached, "
            "COALESCE(SUM(cache_written_tokens), 0) AS written, "
            "COALESCE(SUM(output_tokens), 0) AS output FROM model_calls "
            "WHERE task LIKE 'learning%' AND created_at >= ?",
            (midnight.astimezone(timezone.utc).isoformat(),))
        return {key: int((row or {})[key] or 0) if row else 0
                for key in ("fresh", "cached", "written", "output")}

    def _over_limit(self) -> bool:
        """Either of the day's limits reached - input (with the cache's
        reads and writes) or output."""
        caps = self.daily_limits()
        if not caps["input"] and not caps["output"]:
            return False
        parts = self.tokens_today_parts()
        taken = {"input": parts["fresh"] + parts["cached"] + parts["written"],
                 "output": parts["output"]}
        return any(caps[key] and taken[key] >= caps[key] for key in caps)

    def spending(self, days: int = 30) -> List[Dict[str, Any]]:
        """Each day's learning calls and tokens, by what they were for."""
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        try:
            # Every kind, and each apart (2026-10-28): `tokens` is all of them.
            rows = self.db.query(
                "SELECT substr(created_at, 1, 10) AS day, task, COUNT(*) AS calls, "
                "COALESCE(SUM(input_tokens + output_tokens + COALESCE(cached_input_tokens, 0) "
                "+ COALESCE(cache_written_tokens, 0)), 0) AS tokens, "
                "COALESCE(SUM(input_tokens), 0) AS fresh, "
                "COALESCE(SUM(cached_input_tokens), 0) AS cached, "
                "COALESCE(SUM(cache_written_tokens), 0) AS written, "
                "COALESCE(SUM(output_tokens), 0) AS output, "
                "COALESCE(SUM(estimated_cost), 0) AS cost FROM model_calls "
                "WHERE task LIKE 'learning%' AND created_at >= ? GROUP BY day, task "
                "ORDER BY day", (since,))
        except Exception:
            return []
        return [dict(row) for row in rows]

    # -- the update -----------------------------------------------------------
    def open_update(self) -> Optional[Dict[str, Any]]:
        return self.store.open_update()

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def update_now(self, by: str = "you") -> Dict[str, Any]:
        """The user's button: an update up to now. Refused while one is open. `by` "schedule": one begun by itself - the
        subscription's room come back after its calls were held (the user, 2026-11-23; models/usage_resume.py)."""
        with self._lock:
            if self.store.open_update():
                raise ValueError("an update is already open - pause or wait for it")
            if self._over_limit():
                raise ValueError("today's learning limit is used up")
            update_id = self.store.save_update({"cutoff": now(), "by": by if by in ("you", "schedule") else "you",
                                                "state": "running", "plan": {}})
        self._start(update_id)
        return self.status()

    def pause(self) -> Dict[str, Any]:
        update = self.store.open_update()
        if update and update["state"] in ("running", "waiting"):
            update["state"] = "paused"
            self.store.save_update(update)
        return self.status()

    def resume(self) -> Dict[str, Any]:
        update = self.store.open_update()
        if update and update["state"] == "paused":
            update["state"] = "running"
            self.store.save_update(update)
            self._start(update["id"])
        return self.status()

    def _start(self, update_id: str) -> None:
        with self._lock:
            if self.running():
                return
            self._thread = threading.Thread(target=self._run, args=(update_id,),
                                            name="learning-update", daemon=True)
            self._thread.start()
        update = self.store.update(update_id)
        if update and update.get("by") == "you":
            from ..common.observability.started import while_running
            while_running(("learning",), self.running)

    def _stopped(self, update_id: str) -> bool:
        if self._stop.is_set():
            return True
        update = self.store.update(update_id)
        return not update or update["state"] != "running"

    def _run(self, update_id: str) -> None:
        try:
            self._go(update_id)
        except Stop:
            pass
        except Exception as exc:
            log.warning("a learning update failed", exc_info=True)
            update = self.store.update(update_id)
            if update and update["state"] == "running":
                update["state"] = "failed"
                update["note"] = str(exc)[:400]
                update["finished_at"] = now()
                self.store.save_update(update)

    def _asker(self, update_id: str) -> Asker:
        def stopped() -> bool:
            if self._stopped(update_id):
                return True
            if self._over_limit():
                update = self.store.update(update_id)
                if update and update["state"] == "running":
                    update["state"] = "waiting"
                    update["note"] = "today's learning limit is used up: carries on tomorrow"
                    self.store.save_update(update)
                return True
            return False
        return Asker(self.models, stopped=stopped)

    def _check(self, update_id: str) -> None:
        if self._stopped(update_id):
            raise Stop()

    def _go(self, update_id: str) -> None:
        update = self.store.update(update_id)
        if not update:
            return
        ask = self._asker(update_id)
        # NOTHING READ (the user, 2026-11-24): no plan, no unit, no reasons - the example library's step alone, then
        # done. An update begun by an earlier version, half read, ends the same way.
        plan = dict(update.get("plan") or {})
        plan["reading_off"] = "2026-11-24"
        self._finish(update_id, ask, plan)

    def _finish(self, update_id: str, ask: Any, plan: Dict[str, Any], removed: int = 0) -> None:
        """THE END OF AN UPDATE: the example library's step, then done - all an update does (the user,
        2026-11-24)."""
        # THE WORK'S LEARNING IS THE EXAMPLE LIBRARY (learning/examples.py; the user, 2026-11-22, the redesign's
        # sections 5 and 12: "examples over generalized rules"): its index checked again and its new entries made, at
        # the end of the update, while it is on (`learning_example_library`). (The lessons round once made with it
        # off was deleted with the lessons engine, 2026-12-21.) Once an update; stopped by a pause or the day's limit,
        # it carries on with the update; a failure of it never fails the update.
        library = self.example_library
        if library is not None and library.on():
            if not plan.get("examples_built"):
                update = self.store.update(update_id)
                update["now_reading"] = "the example library"
                update["plan"] = plan
                self.store.save_update(update)
                # As the update's own calls are held: a pause, or the day's limit (then it waits for tomorrow).
                library.stopped = lambda: bool(ask.stopped and ask.stopped())
                try:
                    plan["examples"] = library.update()
                except Exception as exc:
                    log.warning("the example library could not be brought up to date", exc_info=True)
                    plan["examples"] = {"failed": str(exc)[:300]}
                finally:
                    library.stopped = None
                self._check(update_id)
                plan["examples_built"] = True
                update = self.store.update(update_id)
                update["plan"] = plan
                self.store.save_update(update)
        update = self.store.update(update_id)
        update["plan"] = plan
        update["state"] = "done"
        update["now_reading"] = ""
        update["done"] = update.get("total") or update.get("done") or 0
        update["finished_at"] = now()
        if removed:
            update["note"] = f"{removed} secret-like strings were taken out before reading"
        self.store.save_update(update)

    # -- the clock ------------------------------------------------------------
    def look(self, moment: Optional[datetime] = None) -> None:
        moment = (moment or datetime.now().astimezone()).astimezone(timezone.utc)
        update = self.store.open_update()
        # An open update carries on: after a restart, or the next day.
        if update and not self.running():
            if update["state"] == "running" or (update["state"] == "waiting"
                                                and not self._over_limit()):
                update["state"] = "running"
                self.store.save_update(update)
                self._start(update["id"])
        if update or not self.clock_on():
            return
        # EVERY 12 HOURS (the user, 2026-11-22): once the last update ended that long ago.
        due = self.next_update(moment)
        if due is None or moment < due or self._over_limit():
            return
        update_id = self.store.save_update({"cutoff": moment.isoformat(), "by": "schedule",
                                            "state": "running", "plan": {}})
        self._start(update_id)

    def begin(self) -> None:
        if self._clock is not None and self._clock.is_alive():
            return
        self._stop.clear()
        self._clock = threading.Thread(target=self._loop, name="learning-clock", daemon=True)
        self._clock.start()

    def halt(self) -> None:
        self._stop.set()
        # Five seconds for the two together: one after the other they held the way out for ten.
        until = time.monotonic() + 5
        for thread in (self._clock, self._thread):
            if thread is not None:
                thread.join(max(0.0, until - time.monotonic()))

    def _loop(self) -> None:
        while not self._stop.wait(LOOKS_EVERY):
            try:
                self.look()
            except Exception:                  # pragma: no cover - looked at again
                log.warning("the learning clock could not look", exc_info=True)

    # -- the panel ------------------------------------------------------------
    def _examples_view(self) -> Optional[Dict[str, Any]]:
        if self.example_library is None:
            return None
        try:
            return self.example_library.view()
        except Exception:                      # pragma: no cover - the rest of the panel is still shown
            log.warning("the example library could not be shown", exc_info=True)
            return None

    def status(self) -> Dict[str, Any]:
        opened = self.store.open_update()
        update = opened or self.store.last_update()
        # EVERY 12 HOURS, and when next (the user, 2026-11-22) - while one is open, 12 hours after
        # it ends (`after_this`).
        upcoming = None if opened else self.next_update()
        out = {
            "on": self.auto_on(), "every_hours": EVERY_HOURS,
            "next": upcoming.isoformat() if upcoming else "",
            "after_this": bool(opened) and self.clock_on(),
            "daily_limits": self.daily_limits(), "tokens_today": self.tokens_today(),
            "tokens_today_parts": self.tokens_today_parts(),
            "over_limit": self._over_limit(),
            "update": None,
            "counts": self.store.counts(),
            "breakdown": self.store.breakdown(),
            "spending": self.spending(),
            # THE EXAMPLE LIBRARY (learning/examples.py, item 9): its entries, to remove or pin.
            "examples": self._examples_view(),
        }
        if update:
            total = int(update.get("total") or 0)
            done = int(update.get("done") or 0)
            out["update"] = {
                "id": update["id"], "cutoff": update["cutoff"], "by": update["by"],
                "state": update["state"], "now_reading": update.get("now_reading", ""),
                "share": (min(1.0, done / total) if total else (1.0 if update["state"] == "done" else 0.0)),
                "units": len((update.get("plan") or {}).get("units") or []),
                "units_done": sum(1 for one in (update.get("plan") or {}).get("units") or []
                                  if one.get("done_recent")),
                "skipped": update.get("skipped") or [], "note": update.get("note", ""),
                # Units with too little new in them to read yet (2026-11-11: small changes wait).
                "waited": int((update.get("plan") or {}).get("waited") or 0),
                "started_at": update.get("started_at", ""),
                "finished_at": update.get("finished_at", "")}
        return out

