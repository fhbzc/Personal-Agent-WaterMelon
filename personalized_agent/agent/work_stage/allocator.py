"""THE WORK ALLOCATOR - code, no model (the user, 2026-11-22: "work不是要先根据紧急度排名吗，先做紧急的，都发给work allocator
调度，根据当前使用的mem/cpu资源决定开几个work并行").

Given the scheduler's ranking of the projects that have session work, it decides which work sessions go now:

- ITS ORDER: urgent first, then by the scheduler's rank.
- HOW MANY AT ONCE - BY A SHARE OF THE COMPUTER, NO FIXED COUNT (the user, 2026-11-23: "这个要根据电脑资源算个百分比，而不是
  固定cap"): one more begins only while the memory in use on the whole computer PLUS ONE SESSION'S EXPECTED SIZE stays
  under MEMORY_PERCENT of all its memory (each further one adds its size again), and only while the processors -
  averaged over the last minute (CPU_WINDOW_SECONDS) - are busy less than CPU_PERCENT. Both are hidden settings
  (`work_sessions_memory_percent`, `work_sessions_cpu_percent`; 80 and 80). A SESSION'S EXPECTED SIZE is measured from
  the sessions going now - the memory their runs' processes hold, each with all its children (the Claude Code process
  among them) - the latest measure kept; SESSION_GB until one is measured. WITHOUT psutil: one at a time
  (FIXED_SESSIONS), as before. Only a session whose run is going counts: one waiting between its to-dos holds no
  process. The user's own runs going hold their memory and processors too - so they count, as what the computer has
  in use - and, without psutil, against the one at a time.
- WHEN SHORT: a less urgent session going is CLOSED FIRST for a more urgent one waiting - its state written to the
  project's context (sessions.py), to go on from there later.
- THE SUBSCRIPTION'S ROOM (models/usage_budget.py; the user, 2026-11-22): at "save" the small batch waits; at
  "pause" (and "blocked") nothing new begins and only URGENT work already begun goes on - the rest is paused, and
  resumed when the room is back.
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

#: THE SHARES (the user, 2026-11-23): the memory in use with one more session, and the processors over the last minute,
#: under these (percent) - the defaults of the hidden settings.
MEMORY_PERCENT = 80.0
CPU_PERCENT = 80.0
#: The processors are averaged over this long.
CPU_WINDOW_SECONDS = 60.0
#: One session's size before any was measured (GB): a run's own process and its model's.
SESSION_GB = 1.5
#: Without psutil: this many at once, no more.
FIXED_SESSIONS = 1
#: However much room there is, the most it says begin in one look (a guard on the arithmetic, not a cap).
MOST_IN_ONE_LOOK = 64

#: The levels at which nothing new begins and only urgent work already begun goes on.
HOLDING = ("pause", "blocked")


def _psutil() -> Any:
    try:
        import psutil
        return psutil
    except Exception:                             # pragma: no cover - psutil is a requirement
        return None


def _busy_and_all(times: Any) -> Tuple[float, float]:
    """(busy, all) seconds of the processors from psutil's cpu_times - as psutil reckons busy: all but idle (and the
    waits on disk where there are any), a guest's time not counted twice."""
    total = float(sum(times))
    total -= float(getattr(times, "guest", 0.0) or 0.0) + float(getattr(times, "guest_nice", 0.0) or 0.0)
    idle = float(getattr(times, "idle", 0.0) or 0.0) + float(getattr(times, "iowait", 0.0) or 0.0)
    return max(0.0, total - idle), max(0.0, total)


class CpuAverage:
    """THE PROCESSORS OVER THE LAST MINUTE: each reading kept with its time, the busy share between the newest and the
    oldest within CPU_WINDOW_SECONDS. The first reading has nothing before it: a short sample is taken then."""

    def __init__(self, window: float = CPU_WINDOW_SECONDS) -> None:
        self.window = float(window)
        self._seen: deque = deque()
        self._lock = threading.Lock()

    def read(self, ps: Any = None) -> Optional[float]:
        ps = ps or _psutil()
        if ps is None:
            return None
        now = time.monotonic()
        try:
            busy, total = _busy_and_all(ps.cpu_times())
        except Exception:
            return None
        with self._lock:
            self._seen.append((now, busy, total))
            # Kept: the readings within the window, and the last one before it (where the window begins).
            while len(self._seen) > 2 and now - self._seen[1][0] >= self.window:
                self._seen.popleft()
            first = self._seen[0]
        if first[0] == now:
            try:
                return float(ps.cpu_percent(interval=0.5))
            except Exception:
                return None
        spent = total - first[2]
        return round(100.0 * (busy - first[1]) / spent, 1) if spent > 0 else None


CPU = CpuAverage()


def resources() -> Dict[str, Any]:
    """The computer now: {"known": psutil could tell, "total_gb", "used_gb" (all memory in use), "free_gb", "cpu" (busy
    percent over the last minute), "cores"}."""
    ps = _psutil()
    cores = os.cpu_count() or 1
    if ps is None:
        return {"known": False, "total_gb": 0.0, "used_gb": 0.0, "free_gb": 0.0, "cpu": None, "cores": cores}
    try:
        memory = ps.virtual_memory()
        total, free = memory.total / 2 ** 30, memory.available / 2 ** 30
        return {"known": True, "total_gb": total, "used_gb": max(0.0, total - free), "free_gb": free,
                "cpu": CPU.read(ps), "cores": cores}
    except Exception:                             # pragma: no cover - read as unknown
        return {"known": False, "total_gb": 0.0, "used_gb": 0.0, "free_gb": 0.0, "cpu": None, "cores": cores}


def session_size_gb(pids: Sequence[int]) -> Optional[float]:
    """ONE SESSION'S SIZE, MEASURED: the memory each going session's run holds - its process and every child of it - on
    average, in GB; None when none could be measured (no psutil, no process, a run in the application's own process)."""
    ps = _psutil()
    if ps is None:
        return None
    sizes: List[float] = []
    for pid in pids:
        if not pid:
            continue
        try:
            parent = ps.Process(int(pid))
            held = 0
            for one in [parent, *parent.children(recursive=True)]:
                try:
                    held += int(one.memory_info().rss)
                except Exception:              # gone, or not ours to read
                    continue
        except Exception:
            continue
        if held > 0:
            sizes.append(held / 2 ** 30)
    return round(sum(sizes) / len(sizes), 3) if sizes else None


def room(seen: Dict[str, Any], going_sessions: int = 0, others_going: int = 0, session_gb: float = SESSION_GB,
         memory_percent: float = MEMORY_PERCENT, cpu_percent: float = CPU_PERCENT) -> Dict[str, Any]:
    """HOW MANY MORE WORK SESSIONS MAY BEGIN NOW, from what the computer has: {"more", "why", "busy"}. Each more one
    needs `session_gb` of memory with the memory in use staying under `memory_percent` of all of it; none while the
    processors are at `cpu_percent` or more."""
    going = max(0, int(going_sessions or 0))
    others = max(0, int(others_going or 0))
    if not seen.get("known"):
        more = max(0, FIXED_SESSIONS - going - others)
        return {"more": more, "busy": False,
                "why": f"the computer could not be read: {FIXED_SESSIONS} run at a time"}
    total = float(seen.get("total_gb") or 0.0)
    used = float(seen.get("used_gb") if seen.get("used_gb") is not None else max(0.0, total - float(
        seen.get("free_gb") or 0.0)))
    size = max(0.05, float(session_gb or SESSION_GB))
    limit = total * float(memory_percent) / 100.0
    why = (f"{used:.1f} of {total:.1f} GB in use (under {float(memory_percent):.0f}% with each session's "
           f"{size:.1f} GB), {going} session(s)" + (f" and {others} other run(s)" if others else "") + " going")
    cpu = seen.get("cpu")
    if cpu is not None and float(cpu) >= float(cpu_percent):
        return {"more": 0, "busy": True,
                "why": f"the processors are busy ({float(cpu):.0f}% over the last minute, "
                       f"{float(cpu_percent):.0f}% the most): {why}"}
    more = 0
    while more < MOST_IN_ONE_LOOK and used + (more + 1) * size < limit:
        more += 1
    return {"more": more, "busy": False, "why": why}


def _order(one: Dict[str, Any]) -> tuple:
    return (0 if one.get("urgent") else 1, int(one.get("rank") or 10 ** 6))


class Allocator:
    """Which sessions go now - from the ranking, the computer and the subscription's room. `limits()`: (memory percent,
    processor percent) - the hidden settings; `sizes()`: the process ids of the sessions' runs going now, to measure
    one session's size by."""

    def __init__(self, resources_now: Callable[[], Dict[str, Any]] = resources,
                 level: Optional[Callable[[], str]] = None,
                 limits: Optional[Callable[[], Tuple[float, float]]] = None,
                 sizes: Optional[Callable[[], Sequence[int]]] = None,
                 measure: Callable[[Sequence[int]], Optional[float]] = session_size_gb) -> None:
        self.resources_now = resources_now
        self.level = level or (lambda: "normal")
        self.limits = limits or (lambda: (MEMORY_PERCENT, CPU_PERCENT))
        self.sizes = sizes
        self.measure = measure
        #: One session's expected size - SESSION_GB until one going was measured; the latest measure kept.
        self.session_gb = SESSION_GB
        self.measured = False

    def expected_gb(self) -> float:
        """One session's size: measured from the sessions going now, else the latest measure, else SESSION_GB."""
        if self.sizes is not None:
            try:
                found = self.measure(list(self.sizes() or []))
            except Exception:
                found = None
            if found:
                self.session_gb, self.measured = float(found), True
        return self.session_gb

    def _limits(self) -> Tuple[float, float]:
        try:
            memory, cpu = self.limits()
            return float(memory or MEMORY_PERCENT), float(cpu or CPU_PERCENT)
        except Exception:
            return MEMORY_PERCENT, CPU_PERCENT

    def small_waits(self, level: Optional[str] = None) -> str:
        """Why the small batch waits now ("" when it goes): from "save" on (the user, 2026-11-22)."""
        level = level or self.level()
        if level in ("save", *HOLDING):
            return f"the subscription's room is at \"{level}\": the small batch waits"
        return ""

    def plan(self, wanted: Sequence[Dict[str, Any]], going: Sequence[Dict[str, Any]],
             others_going: int = 0, paused: Sequence[str] = ()) -> Dict[str, Any]:
        """`wanted`: the projects with session work waiting to begin - {"project", "urgent", "rank"} each, from
        the scheduler; `going`: the sessions whose run is going now (the same); `paused`: those paused for the
        room before. {"start": [projects, in order], "close": [projects closed to make way for a more urgent one],
        "pause": [...], "resume": [...], "waiting": [{"project", "why"}], "more", "level", "why", "resources",
        "session_gb", "measured", "limits"}."""
        level = self.level()
        seen = self.resources_now()
        going = sorted(going, key=_order)
        going_ids = {one["project"] for one in going}
        ranked = sorted([one for one in wanted if one["project"] not in going_ids], key=_order)
        memory_percent, cpu_percent = self._limits()
        out: Dict[str, Any] = {"start": [], "close": [], "pause": [], "resume": [], "waiting": [],
                               "level": level, "more": 0, "why": "", "resources": seen,
                               "limits": {"memory_percent": memory_percent, "cpu_percent": cpu_percent}}
        if level in HOLDING:
            # ONLY URGENT WORK ALREADY BEGUN GOES ON; nothing new begins - BUT WHAT THE USER STARTED FROM THE CHAT, always
            # first (the user, 2026-11-23: "通过chat启动的事情，都算前台"; 2026-12-01: "chat 开始的会话一直是最高优先级"): never
            # paused, and begun as the computer has room for it.
            out["pause"] = [one["project"] for one in going
                            if not one.get("urgent") and not one.get("chat") and one["project"] not in paused]
            out["waiting"] = [{"project": one["project"],
                               "why": f"the subscription's room is at \"{level}\": nothing new begins"}
                              for one in ranked if not one.get("chat")]
            asked = [one for one in ranked if one.get("chat")]
            if asked:
                space = room(seen, len(going), others_going, self.expected_gb(), memory_percent, cpu_percent)
                out["start"] = [one["project"] for one in asked[:space["more"]]]
                out["waiting"] += [{"project": one["project"], "why": space["why"] or "no room on the computer"}
                                   for one in asked[space["more"]:]]
            out["why"] = f"the subscription's room is at \"{level}\""
            return out
        out["resume"] = [one for one in paused if one in going_ids]
        size = self.expected_gb()
        out["session_gb"], out["measured"] = size, self.measured
        space = room(seen, len(going), others_going, size, memory_percent, cpu_percent)
        out["more"], out["why"] = space["more"], space["why"]
        out["start"] = [one["project"] for one in ranked[:space["more"]]]
        # SHORT: the least urgent going makes way for a more urgent one waiting - closed first, its state kept;
        # the one waiting begins once its room is there (the next look).
        closing: List[Dict[str, Any]] = []
        for better in ranked[space["more"]:]:
            worse = [one for one in going if one not in closing and _order(one) > _order(better)]
            if worse:
                closing.append(worse[-1])
                out["close"].append(worse[-1]["project"])
                out["waiting"].append({"project": better["project"],
                                       "why": f"making room: {worse[-1]['project']} is closed for it"})
            else:
                out["waiting"].append({"project": better["project"],
                                       "why": "no room on the computer now: " + space["why"]})
        return out


__all__ = ["Allocator", "CpuAverage", "resources", "room", "session_size_gb", "MEMORY_PERCENT", "CPU_PERCENT",
           "CPU_WINDOW_SECONDS", "SESSION_GB", "FIXED_SESSIONS", "HOLDING"]
