"""THE LAST MOMENTS BEFORE A CRASH, KEPT (the user, 2026-12-16: "为什么刚刚闪退了" - "可以，你加吧"). The application went
down twice that day inside Windows' own text input (TextInputFramework.dll, exception 0x675), each a few seconds after
the notification area's hidden icons were opened - and nothing said what it was doing: on Windows faulthandler writes
only for an exception with the error bit (0x8...), which 0x675 has not, so crash.txt (__main__._record_crashes) held
its first line alone.

So: what happened on the window's side lately - the tray's clicks and its menu opened, a window of ours taking or
losing focus, a pop-up shown or moved, screen control waiting on the screen - noted here in memory (`note`, cheap, any
thread); and every WRITE_EVERY_SECONDS, from a thread of its own, the file last_moments.txt in the logs written again
whole: those notes and where every thread of the process is (its innermost frames - file, line, function - no source
read). A crash leaves it as it was at most WRITE_EVERY_SECONDS before; the next start keeps it with the crash's file.
Only read, never acted on."""
from __future__ import annotations

import collections
import logging
import os
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger(__name__)

#: So many notes kept, the oldest let go; the file written again this often; so many frames of each thread in it.
EVENTS_MOST, WRITE_EVERY_SECONDS, FRAMES_MOST = 40, 2.0, 10
FILE_NAME = "last_moments.txt"

_events: "collections.deque" = collections.deque(maxlen=EVENTS_MOST)
_path: Optional[Path] = None
_going = threading.Event()


def note(what: str) -> None:
    """Something on the window's side, noted with when and on which thread - in memory only."""
    try:
        now = time.time()
        _events.append(f"{time.strftime('%H:%M:%S', time.localtime(now))}.{int(now * 1000) % 1000:03d} "
                       f"[{threading.current_thread().name}] {' '.join(str(what).split())[:300]}")
    except Exception:
        pass


def _frames(frame: Any) -> str:
    stack = traceback.StackSummary.extract(traceback.walk_stack(frame), limit=FRAMES_MOST, lookup_lines=False)
    return " < ".join(f"{os.path.basename(one.filename)}:{one.lineno} {one.name}" for one in stack)


def text_now() -> str:
    """What the file holds: when, the notes (oldest first), and where each thread is (innermost frame first)."""
    names = {one.ident: one.name for one in threading.enumerate()}
    lines = [f"process {os.getpid()}, written {time.strftime('%Y-%m-%d %H:%M:%S')}", "", "Lately (oldest first):"]
    lines += [f"  {one}" for one in list(_events)] or ["  (nothing)"]
    lines += ["", "Each thread, where it was:"]
    for ident, frame in sys._current_frames().items():
        lines.append(f"  {names.get(ident, ident)}: {_frames(frame)}")
    return "\n".join(lines) + "\n"


def write_now() -> None:
    """The file written again whole - into a file beside it first, so a crash half way leaves the last one whole."""
    if _path is None:
        return
    try:
        part = _path.with_name(_path.name + ".part")
        part.write_text(text_now(), encoding="utf-8")
        os.replace(part, _path)
    except Exception:
        log.debug("the last moments could not be written", exc_info=True)


def _keep_writing() -> None:
    while _going.is_set():
        write_now()
        time.sleep(WRITE_EVERY_SECONDS)


def start(folder: Any) -> None:
    """Written into `folder` (the logs) from now on, every WRITE_EVERY_SECONDS."""
    global _path
    _path = Path(folder) / FILE_NAME
    if _going.is_set():
        return
    _going.set()
    threading.Thread(target=_keep_writing, name="last-moments", daemon=True).start()


def stop() -> None:
    _going.clear()


def left_by_the_last_run(folder: Any) -> str:
    """What the last run wrote last ("" for nothing) - read before this run writes its own."""
    try:
        return (Path(folder) / FILE_NAME).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
