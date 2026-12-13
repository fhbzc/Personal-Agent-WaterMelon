"""HOW OFTEN TO LOOK, BY WHETHER ANYONE IS THERE AND WHAT THE COMPUTER RUNS ON (the user, 2026-12-11: "电脑上也要考虑耗电问题").

A look done every few hundred ms keeps the processor from its deeper sleep even when each look costs nothing: what
wears a battery is how often the computer is woken, not how long each waking lasts. So the loops of the window's
thread look quickly only while the user is at the computer - a key or the mouse touched a moment ago - more slowly
once they have left it alone, and more slowly still on battery. What the user does not touch cannot move: the
pointer stays where it is, no window is dragged.

Both readings are cheap (the system's own idle clock, its own power state) and kept a little while.
"""

from __future__ import annotations

import sys
import time
from typing import Optional

#: Touched within this long: the user is at the computer now.
ACTIVE_SECONDS = 5.0
#: Left alone this long: the user is away - the slowest looks.
AWAY_SECONDS = 60.0
#: On battery, looks are this many times further apart.
BATTERY_TIMES = 2
#: Whether the computer runs on battery is read again after this long.
BATTERY_KEPT_SECONDS = 60.0

_battery = {"at": -1e9, "on": False}


def seconds_since_input() -> Optional[float]:
    """Since the last key or mouse touched, by the system's own idle clock - None where it cannot be told."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        class _LastInput(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_ulong)]

        info = _LastInput()
        info.cbSize = ctypes.sizeof(_LastInput)
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        if not user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        kernel32.GetTickCount.restype = ctypes.c_ulong
        # Both 32-bit milliseconds since the start: the difference taken round the wrap (every 49.7 days).
        return ((int(kernel32.GetTickCount()) - int(info.dwTime)) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return None


def on_battery() -> bool:
    """Whether the computer runs on its battery now (read at most once a BATTERY_KEPT_SECONDS)."""
    now = time.monotonic()
    if now - _battery["at"] < BATTERY_KEPT_SECONDS:
        return bool(_battery["on"])
    on = False
    try:
        import psutil
        said = psutil.sensors_battery()
        on = said is not None and said.power_plugged is False
    except Exception:
        on = False
    _battery.update(at=now, on=on)
    return on


def every(active_ms: int, idle_ms: int, away_ms: Optional[int] = None) -> int:
    """How long till the next look, in ms: `active_ms` while the user is at the computer, `idle_ms` once they left it
    alone a while, `away_ms` (else `idle_ms`) once they are away; on battery each BATTERY_TIMES as long. Where idleness
    cannot be told, as if they were at it."""
    idle = seconds_since_input()
    if idle is None or idle < ACTIVE_SECONDS:
        wait = active_ms
    elif idle < AWAY_SECONDS:
        wait = idle_ms
    else:
        wait = away_ms if away_ms is not None else idle_ms
    return int(wait * (BATTERY_TIMES if on_battery() else 1))
