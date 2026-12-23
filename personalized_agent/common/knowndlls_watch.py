"""WHO CLOSES \\KnownDlls (the user, 2026-12-22: "加"). The application went down three times that day inside Windows' own
text input (TextInputFramework.dll, exception 0x675) - each time an hour or so after the process's handle to the
\\KnownDlls directory had been closed, 14 to 29 seconds after the start, by something in the process: with it gone,
every DLL loaded later fails, and the text input, loading one, ends the process. A watcher outside the process saw
when (to 50 ms), not who.

So: at the start the handle is found among the process's own (its type "Directory", its name "\\KnownDlls"), and looked
at every FAST_SECONDS for the first FAST_FOR_SECONDS, then every SLOW_SECONDS; the moment it is gone, or is another
object at that value, where every thread of the process is (their whole stacks), with the last moments noted
(common/last_moments.py), is written to its own file in the logs - FILE_NAME with the time - and said in the log. Windows only.

KEPT FROM BEING CLOSED (the user, 2026-12-23: "好"): found to be Python's own _wmi module - its query's thread, left
running after a timeout, closed it (personalized_agent/__init__.py keeps `platform` from using it). In case anything else
does the same, the handle is marked HANDLE_FLAG_PROTECT_FROM_CLOSE when found: a close of it then fails and it stays."""
from __future__ import annotations

import logging
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

FAST_SECONDS, FAST_FOR_SECONDS, SLOW_SECONDS = 0.02, 180.0, 5.0
#: Handle values looked through at the start for it (a fresh process holds it low: 0x50 or 0x54).
LOOK_UP_TO = 0x1000
#: SetHandleInformation's flag that makes CloseHandle / NtClose of the handle fail.
PROTECT_FROM_CLOSE = 0x2
FILE_NAME = "knowndlls-gone"
NAME = "\\KnownDlls"

_going = threading.Event()


def _query(handle: int, what: int) -> str:
    """The handle's type (`what` 2) or name (1) by NtQueryObject - "" when it is not a handle now."""
    import ctypes
    from ctypes import wintypes
    buf = ctypes.create_string_buffer(1024)
    got = wintypes.ULONG()
    try:
        status = ctypes.windll.ntdll.NtQueryObject(wintypes.HANDLE(handle), what, buf, 1024, ctypes.byref(got))
    except Exception:
        return ""
    if status != 0:
        return ""
    length = ctypes.c_ushort.from_buffer(buf, 0).value
    pointer = ctypes.c_void_p.from_buffer(buf, 8).value
    return ctypes.wstring_at(pointer, length // 2) if pointer and length else ""


def _is_it(handle: int) -> bool:
    """The value still \\KnownDlls: a directory of that name (only a directory's name is asked - a pipe's may hang)."""
    return _query(handle, 2) == "Directory" and _query(handle, 1) == NAME


def find() -> int:
    """The process's handle to \\KnownDlls - 0 when none is found."""
    for handle in range(4, LOOK_UP_TO, 4):
        if _query(handle, 2) == "Directory" and _query(handle, 1) == NAME:
            return handle
    return 0


def protect(handle: int) -> bool:
    """Mark the handle so that no close of it succeeds - True when it is so marked."""
    import ctypes
    from ctypes import wintypes
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.SetHandleInformation.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD]
        kernel32.SetHandleInformation.restype = wintypes.BOOL
        if kernel32.SetHandleInformation(wintypes.HANDLE(handle), PROTECT_FROM_CLOSE, PROTECT_FROM_CLOSE):
            return True
        log.info("the \\KnownDlls handle could not be kept from being closed (error %s)", ctypes.get_last_error())
    except Exception:
        log.debug("the \\KnownDlls handle could not be kept from being closed", exc_info=True)
    return False


def _every_thread() -> str:
    names = {one.ident: one.name for one in threading.enumerate()}
    mine = threading.get_ident()
    out = []
    for ident, frame in sys._current_frames().items():
        if ident == mine:
            continue
        out.append(f"Thread {names.get(ident, '?')} (0x{ident:08x}):\n" + "".join(traceback.format_stack(frame)))
    return "\n".join(out)


def _gone(folder: Path, handle: int, started: float) -> None:
    now = time.time()
    when = time.strftime("%H:%M:%S", time.localtime(now)) + f".{int(now * 1000) % 1000:03d}"
    threads = _every_thread()                            # first: where they are now, before anything else runs
    try:
        from . import last_moments
        moments = last_moments.text_now()
    except Exception:
        moments = ""
    path = folder / f"{FILE_NAME}-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}.txt"
    try:
        path.write_text(f"\\KnownDlls (handle 0x{handle:x}) found gone at {when}, {now - started:.1f} s after the "
                        f"start; its type now {_query(handle, 2) or 'none'!r}\n\n--- every thread then ---\n{threads}\n"
                        f"\n--- the last moments ---\n{moments}\n", encoding="utf-8")
    except Exception:
        log.debug("the threads could not be written down", exc_info=True)
    log.warning("the process's handle to \\KnownDlls (0x%x) is gone, %.1f s after the start - where every thread "
                "was is in %s", handle, now - started, path)


def _watch(folder: Path, started: float) -> None:
    handle = find()
    if not handle:
        log.info("the process's handle to \\KnownDlls was not found - not watched")
        return
    kept = protect(handle)
    log.info("the process's handle to \\KnownDlls is 0x%x - watched%s", handle,
             ", kept from being closed" if kept else "")
    while not _going.is_set():
        if not _is_it(handle):
            _gone(folder, handle, started)
            return
        _going.wait(FAST_SECONDS if time.time() - started < FAST_FOR_SECONDS else SLOW_SECONDS)


def start(folder: Path, started: Optional[float] = None) -> None:
    """Watched from a thread of its own (Windows only); never in the way of starting."""
    if sys.platform != "win32":
        return
    try:
        threading.Thread(target=_watch, args=(Path(folder), started or time.time()), name="knowndlls-watch",
                         daemon=True).start()
    except Exception:
        log.debug("the \\KnownDlls watch could not start", exc_info=True)


def stop() -> None:
    _going.set()


__all__ = ["start", "stop", "find", "protect", "FAST_SECONDS", "FAST_FOR_SECONDS", "SLOW_SECONDS", "FILE_NAME"]
