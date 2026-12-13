"""TOLD BY WINDOWS WHEN THE SIDE PANEL'S WINDOWS MOVE, NOT LOOKED AT EVERY 300 MS (the user, 2026-12-11: "电脑上也要考虑耗电问题").

What the window's thread kept beside the panel - the strip outside its edge, the strips round the drawer's, the chat's
and the project's windows, the tab - was put in place by a look every 300 ms, all day. Now Windows says when one of
those windows is shown, hidden, moved or sized (they are all the panel host's, one process: panel_host.py), and when
another window comes to the front (what may cover them); the looks follow at once, and a slow look remains for what
Windows says nothing of (a screen taken away, another scale).

Out of context, on a thread of its own with its own message loop, as such hooks need: nothing is put into any other
program, and no key or pointer is seen - only that a window of the host's changed, or which one came in front. The
hook's own call only says so (`told`); never anything of Tk's, which must not be called from here.
"""

from __future__ import annotations

import logging
import sys
import threading
from typing import Any, Callable, Dict, Optional

log = logging.getLogger(__name__)

EVENT_SYSTEM_FOREGROUND = 0x0003
EVENT_SYSTEM_MOVESIZEEND = 0x000B
EVENT_SYSTEM_MINIMIZEEND = 0x0017
EVENT_OBJECT_SHOW = 0x8002
EVENT_OBJECT_HIDE = 0x8003
EVENT_OBJECT_LOCATIONCHANGE = 0x800B
OBJID_WINDOW = 0
WINEVENT_OUTOFCONTEXT = 0x0000
_QUIT = 0x0012
_GA_ROOT = 2


def whole_window(event: int, handle: int, object_id: int, root_of: Callable[[int], int]) -> bool:
    """Whether an event is of a whole top-level window - not of a control inside it (WebView2 has many), its caret
    or the pointer over it. The foreground's is always of one."""
    if event == EVENT_SYSTEM_FOREGROUND:
        return True
    if not handle or object_id != OBJID_WINDOW:
        return False
    try:
        return int(root_of(handle) or 0) == int(handle)
    except Exception:
        return False


def watch(told: Callable[[], None], process: Optional[int]) -> Optional[Callable[[], None]]:
    """`told()` - from the hook's own thread - each time another window comes in front, and each time a top-level
    window of `process` (the panel host's) is shown, hidden, moved or sized. A function that stops it; None where it
    cannot be (not Windows, the hook refused)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    ready = threading.Event()
    state: Dict[str, Any] = {}

    def run() -> None:
        user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        callback_type = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
                                           wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
        user32.SetWinEventHook.restype = wintypes.HANDLE
        user32.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, callback_type,
                                           wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
        user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT,
                                        wintypes.UINT]

        def root_of(handle: int) -> int:
            return int(user32.GetAncestor(handle, _GA_ROOT) or 0)

        def heard(_hook: Any, event: int, handle: Any, object_id: int, _child: int, _thread: int, _at: int) -> None:
            try:
                if whole_window(int(event), int(handle or 0), int(object_id), root_of):
                    told()
            except Exception:
                log.debug("what was heard of a window could not be passed on", exc_info=True)

        callback = callback_type(heard)
        hooks = [user32.SetWinEventHook(EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, None, callback, 0, 0,
                                        WINEVENT_OUTOFCONTEXT)]
        if process:
            for first, last in ((EVENT_OBJECT_SHOW, EVENT_OBJECT_HIDE), (EVENT_OBJECT_LOCATIONCHANGE,
                                                                         EVENT_OBJECT_LOCATIONCHANGE),
                                (EVENT_SYSTEM_MOVESIZEEND, EVENT_SYSTEM_MOVESIZEEND),
                                (EVENT_SYSTEM_MINIMIZEEND, EVENT_SYSTEM_MINIMIZEEND)):
                hooks.append(user32.SetWinEventHook(first, last, None, callback, int(process), 0,
                                                    WINEVENT_OUTOFCONTEXT))
        message = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)        # its queue, to be told to end
        state.update(thread=kernel32.GetCurrentThreadId(), hooked=all(bool(one) for one in hooks))
        ready.set()
        if state["hooked"]:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                pass
        for one in hooks:
            if one:
                user32.UnhookWinEvent(one)
        state["callback"] = callback                                        # kept alive till the hooks are gone

    thread = threading.Thread(target=run, name="window-events", daemon=True)
    thread.start()
    if not ready.wait(5) or not state.get("hooked"):
        return None

    def stop() -> None:
        user32 = ctypes.WinDLL("user32")
        user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.PostThreadMessageW(state["thread"], _QUIT, 0, 0)
        thread.join(2)
    return stop
