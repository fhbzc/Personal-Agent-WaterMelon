"""A page of the app in a WINDOW OF ITS OWN - no tabs, no address bar.

Delegate work, started from Explorer, the selection button or the avatar,
used to open the whole page in the user's browser, as a tab among their
others, with the box over it. What was wanted was the box: so it opens as a
window of its own, the size of the box, which closes when the box does.

It is the same page - drawn once, tested once - in a browser's "app" mode
(`--app=URL`): Chrome where it is there, else Edge, which every Windows has, or
Chromium; where none is found, the user's own browser opens it as before.

A PROFILE OF ITS OWN (`profile`, in the application's internal folder):
none of the user's sign-ins, cookies or extensions are in it, and nothing
of it reaches theirs. EDGE WOULD SIGN IT IN BY ITSELF with the account the
computer is signed in to, sync off or not (2026-11-05, measured: one account
without the flag below, none with it), so Chrome comes first and Edge is told not to. It also makes the window a new browser process, the
only way the asked-for size and place are honoured when the user's browser
is already open.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

#: The window's own profile, in the application's internal folder.
PROFILE = "box_window"

#: The box's window: wide enough for the plan beside its labels, tall
#: enough for the plan and the records found under it.
SIZE = (780, 900)


def _windows_candidates() -> List[Path]:
    bases = [base for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                               os.environ.get("LOCALAPPDATA")) if base]
    return [*(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe" for base in bases),
            *(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe" for base in bases)]


def _mac_candidates() -> List[Path]:
    apps = [Path("/Applications"), Path.home() / "Applications"]
    names = [("Google Chrome.app", "Google Chrome"), ("Microsoft Edge.app", "Microsoft Edge"),
             ("Chromium.app", "Chromium")]
    return [base / app / "Contents" / "MacOS" / exe for base in apps for app, exe in names]


def browser() -> Optional[str]:
    """A browser that opens a page as an app window, if there is one."""
    if sys.platform == "win32":
        candidates = _windows_candidates()
    elif sys.platform == "darwin":
        candidates = _mac_candidates()
    else:
        candidates = [Path(found) for found in (
            shutil.which(name) for name in ("google-chrome", "google-chrome-stable",
                                            "chromium", "chromium-browser",
                                            "microsoft-edge")) if found]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def command(program: str, url: str, profile: Path,
            size: Tuple[int, int] = SIZE, position: Optional[Tuple[int, int]] = None) -> List[str]:
    """How the window is asked for. Its size here is a first guess: the page
    sizes the window to the screen and puts it in the middle itself (app.js,
    DELEGATE_SOLO), because only the page measures the screen in the units
    the window is measured in - at 175% scaling, a 1920-pixel screen is 1097
    of them, and a place worked out here would be half off it."""
    width, height = size
    return [program, f"--app={url}", f"--user-data-dir={profile}",
            f"--window-size={width},{height}",
            *([f"--window-position={position[0]},{position[1]}"] if position else []),
            "--no-first-run", "--no-default-browser-check", "--disable-sync",
            "--disable-features=msImplicitSignin"]


def open_window(url: str, profile: Path, size: Tuple[int, int] = SIZE) -> bool:
    """`url` opened in a window of its own; False when no browser here can,
    for the caller to open it as it otherwise would."""
    program = browser()
    if program is None:
        return False
    try:
        Path(profile).mkdir(parents=True, exist_ok=True)
        flags = 0
        if sys.platform == "win32":
            flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
                     | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        subprocess.Popen(command(program, url, Path(profile), size),
                         close_fds=True, creationflags=flags,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        return True
    except Exception:
        log.warning("could not open %s in a window of its own", program, exc_info=True)
        return False


#: THE WHOLE PAGE IN A WINDOW OF ITS OWN (the user, 2026-11-05): the program cannot reach a tab of
#: the user's browser, so each double click was a tab more. This one it can find, and bring back
#: as it was left. Its profile is its own too; its title is the page's, alone, which is how it is
#: told from a tab of the same page ("WaterMelon - Google Chrome").
PAGE_PROFILE = "page_window"
PAGE_SIZE = (1400, 900)
#: On a Mac this is Apple's WebKit instead (ui/mac_panel.py).
PAGE_TITLE = "WaterMelon"
#: The window class of Edge and of Chrome.
BROWSER_WINDOW = "Chrome_WidgetWin_1"
#: THE SIDE PANEL IN WEBVIEW2 (panel_host.py, 2026-11-14): its window a .NET form's, its class named so.
HOSTED_WINDOW = "WindowsForms10.Window"


def _ours(window_class: str) -> bool:
    """A window of the kinds the agent's own titled windows are: the browser's, or the panel host's."""
    return window_class == BROWSER_WINDOW or window_class.startswith(HOSTED_WINDOW)
#: ONE WINDOW, HOWEVER MANY DOUBLE CLICKS (the user, 2026-11-06: two in a row made two): a browser
#: takes seconds to start and the window is known by its title only once the page has loaded, so a
#: second double click found nothing and opened another. Held while one is coming; asked again
#: meanwhile, nothing more is done. How long it is waited for, where it can be seen and where not.
OPENING = threading.Lock()
OPENING_SECONDS, UNSEEN_SECONDS = 15.0, 3.0


def _no_windows_here() -> bool:
    """Under the tests nothing is opened on the screen of whoever runs them."""
    return bool(os.environ.get("PA_NO_DIALOGS"))


def is_the_page(window_class: str, title: str) -> bool:
    return window_class == BROWSER_WINDOW and title == PAGE_TITLE


#: THE WAITING NOTIFICATIONS DOWN THE SIDE OF THE SCREEN (the user, 2026-11-13): a window of its own.
NOTES_PROFILE = "notes_window"
NOTES_SIZE = (460, 900)


#: THE AGENT'S OWN WINDOWS FOUND BY THEIR TITLES, AND KEPT (the user, 2026-12-02: the window's thread stood still one to
#: three seconds now and then - "改"): every window on the screen was looked at to find one of them - some 650, each a
#: call back into Python that waited for the interpreter while another thread was busy (measured: under 2 ms alone, up
#: to 0.6 s beside one busy thread, 2.6 s beside three). Now Windows is asked for the windows of each title (a few
#: calls), and the one found kept - asked again only when it is gone or no longer fits. Its titles are one window's
#: names in two languages: only one of them is ever open.
_FOUND: Dict[Tuple[Optional[frozenset], bool], int] = {}
#: How many windows of one title are looked at, at most (another program's window may share it).
SAME_TITLE_MOST = 16


def _windows_page(titles: Optional[set] = None, hidden: bool = False) -> Optional[int]:
    """The handle of the page's window - or of one of the agent's own titled `titles` - if open (and
    shown, unless `hidden`: one put away by `slide_out_titled` too)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    find = user32.FindWindowExW
    find.restype = wintypes.HWND
    find.argtypes = (wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)

    def fits(handle: Any, its_kind: bool = True) -> bool:
        """Open, shown (unless `hidden`) and titled so - and of the agent's kinds, unless it is the one kept (a
        window's kind never changes): the fewer calls, the fewer waits for the interpreter."""
        if not handle or not user32.IsWindow(handle) or not (hidden or user32.IsWindowVisible(handle)):
            return False
        title = ctypes.create_unicode_buffer(64)
        user32.GetWindowTextW(handle, title, 64)
        if not its_kind:
            return title.value in titles if titles else title.value == PAGE_TITLE
        kind = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(handle, kind, 64)
        return (_ours(kind.value) and title.value in titles) if titles else is_the_page(kind.value, title.value)

    key = (frozenset(titles) if titles else None, bool(hidden))
    kept = _FOUND.get(key)
    if kept and fits(kept, its_kind=False):
        return kept
    for wanted in sorted(titles) if titles else [PAGE_TITLE]:
        after = None
        for _ in range(SAME_TITLE_MOST):
            handle = find(None, after, None, wanted)
            if not handle:
                break
            if fits(handle):
                _FOUND[key] = int(handle)
                return int(handle)
            after = handle
    _FOUND.pop(key, None)
    return None


def box_titled(titles: set) -> Optional[Tuple[int, int, int, int]]:
    """Where one of the agent's own titled windows is on the screen (left, top, right, bottom), if shown - Windows."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    handle = _windows_page(titles)
    if not handle:
        return None
    rect = wintypes.RECT()
    if not ctypes.windll.user32.GetWindowRect(handle, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def bring_back_the_page() -> bool:
    """The page's window to the front, as it was left; False when it is not open."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        handle = _windows_page()
        if handle is None:
            return False
        user32 = ctypes.windll.user32
        if user32.IsIconic(handle):
            user32.ShowWindow(handle, 9)         # SW_RESTORE
        user32.SetForegroundWindow(handle)
        return True
    except Exception:
        log.debug("the page's window could not be brought back", exc_info=True)
    return False


def bring_back_titled(titles: set) -> bool:
    """One of the agent's own windows, titled one of `titles`, to the front; False when none is open."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        handle = _windows_page(set(titles))
        if handle is None:
            return False
        user32 = ctypes.windll.user32
        if user32.IsIconic(handle):
            user32.ShowWindow(handle, 9)         # SW_RESTORE
        user32.SetForegroundWindow(handle)
        return True
    except Exception:
        log.debug("the window could not be brought back", exc_info=True)
    return False


#: SLID IN FROM THE SIDE (the user, 2026-11-13: "现在打开好像太慢了，有没有更natural的方式从侧边
#: 弹出"): a window put away is kept, hidden, and slid back in - no browser started again. So long, BY
#: THE CLOCK (2026-11-16: ten steps of a sleep each took 250 ms, not 160 - a sleep here is never less than
#: the system's 15.6 ms tick; the user: "弹出，关闭，显示都要快"), a step about this often.
SLIDE_SECONDS, SLIDE_STEP_SECONDS = 0.12, 0.008
#: PUT AWAY AT ONCE, not slid out (the user, 2026-11-16: closing must be quick - sliding out was 235 ms).
SLIDE_OUT = False


def _work_area(handle: int) -> Tuple[int, int, int, int]:
    """(left, top, right, bottom) of the work area of the screen `handle` is on."""
    import ctypes
    from ctypes import wintypes

    class _MonitorInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    user32 = ctypes.windll.user32
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    monitor = user32.MonitorFromWindow(handle, 2)          # MONITOR_DEFAULTTONEAREST
    info = _MonitorInfo()
    info.cbSize = ctypes.sizeof(_MonitorInfo)
    user32.GetMonitorInfoW(monitor, ctypes.byref(info))
    work = info.rcWork
    return work.left, work.top, work.right, work.bottom


def eased(elapsed: float, seconds: float = SLIDE_SECONDS) -> float:
    """How far along a slide is, 0 to 1, `elapsed` seconds into it: quick, then easing into place."""
    if seconds <= 0 or elapsed >= seconds:
        return 1.0
    return 1 - (1 - max(0.0, elapsed) / seconds) ** 3


def _slide(handle: int, start: int, end: int, top: int, width: int, height: int,
           seconds: float = SLIDE_SECONDS) -> None:
    """From `start` to `end` in `seconds` by the clock, the last step in place."""
    import ctypes
    user32 = ctypes.windll.user32
    flags = 0x0004 | 0x0010                                # SWP_NOZORDER | SWP_NOACTIVATE
    winmm = getattr(ctypes.windll, "winmm", None)
    fine = False
    try:
        fine = winmm is not None and winmm.timeBeginPeriod(1) == 0   # a sleep of 1 ms is 1 ms, for now
    except Exception:                                      # pragma: no cover - the coarse clock, then
        fine = False
    try:
        began = time.perf_counter()
        while True:
            done = eased(time.perf_counter() - began, seconds)
            user32.SetWindowPos(handle, 0, int(round(start + (end - start) * done)), top, width, height, flags)
            if done >= 1.0:
                return
            time.sleep(SLIDE_STEP_SECONDS)
    finally:
        if fine:
            winmm.timeEndPeriod(1)


def _per_monitor() -> None:
    """This thread in pixels, whatever the screen's scaling - what is measured and set agrees."""
    try:
        import ctypes
        ctypes.windll.user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))   # PER_MONITOR_AWARE_V2
    except Exception:                                    # pragma: no cover - an older Windows
        pass


def _close_others(titles: set, keep: int) -> None:
    """The agent's other windows of these titles - one left hidden from before, say - asked to close."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    others: List[int] = []
    call = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def look(handle: int, _extra: int) -> bool:
        kind, title = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(handle, kind, 64)
        user32.GetWindowTextW(handle, title, 64)
        if _ours(kind.value) and title.value in titles and handle != keep:
            others.append(handle)
        return True
    user32.EnumWindows(call(look), 0)
    for handle in others:
        user32.PostMessageW(handle, 0x0010, 0, 0)                       # WM_CLOSE


#: HOW MUCH OF THE SIDE PANEL STAYS ON THE SCREEN PUT AWAY (the user, 2026-11-16: "collapse的时候这个凸起还是在边框外（这样我
#: 可以点击展开)" - "不是一个bar, 你就露出一个button expand就行"): ITS TAB ALONE, as wide and as tall as it, in the middle of
#: the screen's right edge - in the screen's own units at 96 dpi.
PEEK, PEEK_TALL = 24, 64          # the tab's own size (styles.css .side-collapse-tab): the tab alone, a little more of it


def _unpeek(handle: int) -> None:
    """All of it seen again - the tab's region taken off."""
    import ctypes
    try:
        ctypes.windll.user32.SetWindowRgn(ctypes.c_void_p(handle), None, True)
    except Exception:
        log.debug("the side panel's region could not be taken off", exc_info=True)


def _monitor_box(handle: int) -> Tuple[int, int, int, int]:
    """The whole of the screen a window is on - its edges, taskbar and all."""
    import ctypes
    from ctypes import wintypes

    class _Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]
    user32 = ctypes.windll.user32
    user32.MonitorFromWindow.restype = ctypes.c_void_p
    info = _Info()
    info.cbSize = ctypes.sizeof(_Info)
    user32.GetMonitorInfoW(ctypes.c_void_p(user32.MonitorFromWindow(handle, 2)), ctypes.byref(info))
    box = info.rcMonitor
    return box.left, box.top, box.right, box.bottom


def _peeking(handle: int) -> bool:
    """Whether a window shown is put away to its tab at the right edge of its screen (`peek_titled`)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    if not user32.IsWindowVisible(handle) or user32.IsIconic(handle):
        return False
    rect = wintypes.RECT()
    user32.GetWindowRect(handle, ctypes.byref(rect))
    try:
        dpi = int(user32.GetDpiForWindow(handle)) or 96
    except Exception:                                      # pragma: no cover - an older Windows
        dpi = 96
    return rect.left >= _monitor_box(handle)[2] - round(PEEK * dpi / 96) - 2


def peek_titled(titles: set, dock: Any = None) -> bool:
    """THE SIDE PANEL PUT AWAY TO ITS TAB (the user, 2026-11-16): slid out to the right edge of its screen but for its
    left PEEK, which holds the tab that brings it back - above every other window, so it is always there to press.
    `dock`: its strip given back first, the windows moved for it put back. False when none is shown here."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        _per_monitor()
        user32 = ctypes.windll.user32
        handle = _windows_page(set(titles))
        if handle is None:
            return False
        rect = wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(rect))
        try:
            dpi = int(user32.GetDpiForWindow(handle)) or 96
        except Exception:                                  # pragma: no cover - an older Windows
            dpi = 96
        box = _monitor_box(handle)
        right = box[2]
        width, height = rect.right - rect.left, rect.bottom - rect.top
        wide, tall = round(PEEK * dpi / 96), round(PEEK_TALL * dpi / 96)
        # ITS TAB ALONE SEEN AT ONCE, then moved to the edge in one step - the window kept as large as it was (a window
        # region shows the tab's piece of it), never laid out anew; and only then the strip given back and the other
        # windows moved back (the user, 2026-11-16: "collapse和expand的弹出变卡了" - slid whole while every window under
        # it was being fitted again, it went in jerks).
        gdi32 = ctypes.windll.gdi32
        gdi32.CreateRectRgn.restype = ctypes.c_void_p
        region = gdi32.CreateRectRgn(0, height // 2 - tall // 2, wide, height // 2 + tall // 2)
        user32.SetWindowRgn(ctypes.c_void_p(handle), ctypes.c_void_p(region), True)
        user32.SetWindowPos(ctypes.c_void_p(handle), ctypes.c_void_p(-1), right - wide, rect.top, width, height,
                            0x0010)                        # above the others: its tab always there to press
        if dock is not None and getattr(dock, "docked", False):
            dock.undock()                                  # the others back as they were - after
            # ABOVE THEM AGAIN (the user, 2026-11-16: "sidebar消失了，那个bar和button都没有了"): giving the strip back
            # put it among the others, under the window it had made room for.
            user32.SetWindowPos(ctypes.c_void_p(handle), ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        return True
    except Exception:
        log.warning("the window could not be put away to its tab", exc_info=True)
    return False


def show_titled(titles: set, on: bool) -> bool:
    """One of the agent's own windows shown again (not made the one typed into) or hidden - its place kept."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        handle = _windows_page(set(titles), hidden=True)
        if handle is None:
            return False
        ctypes.windll.user32.ShowWindowAsync(ctypes.c_void_p(handle), 4 if on else 0)
        return True
    except Exception:
        return False


def covered_titled(titles: set) -> bool:
    """Whether one of the agent's own windows, titled one of `titles`, is shown but has the window in front over it -
    another program's, its rectangle crossing this one's (the side panel not pinned, a browser pressed on)."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        import os
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        handle = _windows_page(set(titles))
        if handle is None or not user32.IsWindowVisible(handle):
            return False
        front = user32.GetForegroundWindow()
        if not front or int(front) == int(handle):
            return False
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(front, ctypes.byref(pid))
        from . import windows as _windows
        if pid.value in {os.getpid(), *_windows.OTHER_OWN_PROCESSES}:
            return False                                  # the avatar, its tab, a window of the agent's: not over it
        mine, theirs = wintypes.RECT(), wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(mine))
        user32.GetWindowRect(front, ctypes.byref(theirs))
        return theirs.left < mine.right and theirs.right > mine.left and theirs.top < mine.bottom and theirs.bottom > mine.top
    except Exception:
        log.debug("whether the window is covered could not be told", exc_info=True)
        return False


#: How far another window must reach over one of ours, both ways, to be over it - a window's rectangle takes in its
#: shadow, a few pixels round it that hide nothing.
OVER_IT_LEAST = 16


def in_sight_titled(titles: set) -> Optional[str]:
    """WHETHER ONE OF THE AGENT'S OWN WINDOWS, titled one of `titles`, CAN BE SEEN (the user, 2026-12-12: the Work drawer
    behind another program's window, a press on its task shut it - "我要再点击一下"): "" when it can; else why not -
    "not shown", "minimized", or "under <the window over it>": a window of another program above it in the order the
    screen draws them, shown, not hidden by the system, reaching over it. Windows kept on top of all are left out -
    the taskbar, a pinned tool: bringing ours forward would not lift it over them. None where it cannot be told."""
    if _no_windows_here() or sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        from . import windows as _windows
        # Prototypes of their own: what this file's other calls set on the shared user32 is left as it is.
        user32 = ctypes.WinDLL("user32")
        user32.GetWindow.restype = wintypes.HWND
        user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
        user32.GetWindowLongW.restype = ctypes.c_long
        user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
        user32.IsWindowVisible.argtypes = (wintypes.HWND,)
        user32.IsIconic.argtypes = (wintypes.HWND,)
        user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        handle = _windows_page(set(titles), hidden=True)
        if handle is None or not user32.IsWindowVisible(handle):
            return "not shown"
        if user32.IsIconic(handle):
            return "minimized"
        try:
            dwm = ctypes.WinDLL("dwmapi")
        except OSError:
            dwm = None
        mine = wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(mine))
        own = {os.getpid(), *_windows.OTHER_OWN_PROCESSES}
        above = user32.GetWindow(handle, 3)                          # GW_HWNDPREV: the one drawn over it next
        for _ in range(2000):
            if not above:
                return ""
            over = above
            above = user32.GetWindow(over, 3)
            if not user32.IsWindowVisible(over) or user32.IsIconic(over):
                continue
            if user32.GetWindowLongW(over, -20) & 0x8:               # GWL_EXSTYLE, WS_EX_TOPMOST
                continue
            if dwm is not None:
                cloaked = wintypes.DWORD()
                if dwm.DwmGetWindowAttribute(over, 14, ctypes.byref(cloaked), 4) == 0 and cloaked.value:
                    continue                                         # DWMWA_CLOAKED: kept but not drawn
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(over, ctypes.byref(pid))
            if pid.value in own:
                continue
            theirs = wintypes.RECT()
            user32.GetWindowRect(over, ctypes.byref(theirs))
            wide = min(mine.right, theirs.right) - max(mine.left, theirs.left)
            high = min(mine.bottom, theirs.bottom) - max(mine.top, theirs.top)
            if wide > OVER_IT_LEAST and high > OVER_IT_LEAST:
                name = ctypes.create_unicode_buffer(120)
                user32.GetWindowTextW(over, name, 120)
                return f"under {name.value or 'a window'}"
        return ""
    except Exception:
        log.debug("whether the window can be seen could not be told", exc_info=True)
        return None


def on_top_titled(titles: set, on: bool) -> bool:
    """One of the agent's own windows above every other, or among them again."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        handle = _windows_page(set(titles))
        if handle is None:
            return False
        ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(handle), ctypes.c_void_p(-1 if on else -2), 0, 0, 0, 0,
                                          0x0001 | 0x0002 | 0x0010)
        return True
    except Exception:
        return False


def kept_on_top(handle: int) -> Optional[Dict[str, Any]]:
    """A WINDOW OF OURS MEANT TO STAND ABOVE EVERY OTHER, PUT BACK THERE WHEN IT WAS PUSHED UNDER (the user, 2026-12-06:
    the side panel's tab, its topmost mark still set, stood under Firefox in full screen, a terminal, Slack and WeChat -
    "两个都做"): another program's ordinary window (shown, not topmost) above it in the z-order means it was pushed
    into the ordinary windows' layer - it is made topmost again (HWND_TOPMOST, not moved, not activated). None when
    it was where it belongs (or cannot be told); else what was found - how many ordinary windows were over it, and the
    window in front: its program's name, its class, whether it filled its screen (never a title)."""
    if _no_windows_here() or sys.platform != "win32" or not handle:
        return None
    try:
        import ctypes
        import os
        from ctypes import wintypes
        from . import windows as _windows
        user32 = ctypes.windll.user32
        user32.GetWindow.restype = wintypes.HWND
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        ours = {os.getpid(), *_windows.OTHER_OWN_PROCESSES}

        def pid_of(window: Any) -> int:
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
            return pid.value

        over, window, steps = 0, user32.GetWindow(wintypes.HWND(handle), 3), 0      # GW_HWNDPREV, upwards
        while window and steps < 2000:
            steps += 1
            if user32.IsWindowVisible(window) and not (user32.GetWindowLongPtrW(window, -20) & 0x8) \
                    and pid_of(window) not in ours:
                over += 1
            window = user32.GetWindow(window, 3)
        if not over:
            return None
        user32.SetWindowPos(ctypes.c_void_p(handle), ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        front = user32.GetForegroundWindow()
        found: Dict[str, Any] = {"over": over, "front": "", "front_class": "", "full_screen": False}
        if front:
            name = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(front, name, 64)
            found["front_class"] = name.value
            try:
                import psutil
                found["front"] = psutil.Process(pid_of(front)).name()
            except Exception:
                pass
            try:
                from .dock import full_screen_now
                found["full_screen"] = bool(full_screen_now())
            except Exception:
                pass
        return found
    except Exception:
        log.debug("whether the window was pushed under the others could not be told", exc_info=True)
        return None


def peeking_titled(titles: set) -> bool:
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        handle = _windows_page(set(titles))
        return handle is not None and _peeking(handle)
    except Exception:
        return False


#: The screen each side panel shown was last seen on - (its whole box, its work area) by its window (`fit_titled`).
_SEEN_ON: dict = {}


def fit_titled(titles: set, dock: Any = None) -> bool:
    """NOT PINNED, AS TALL AS THE SCREEN IT IS ON AFTER THAT SCREEN CHANGED (the user, 2026-11-23: "我现在从大屏幕切到小屏幕，
    再到大屏幕上 ... agent高度没占满"): the agent's window titled one of `titles`, shown, as tall as the work area of the
    screen it is on and at its right edge, as wide as it is - once the screen it is on, or that screen's work area,
    is not the one it was last seen on (another screen, the same one at another size, the taskbar's work area for a
    screen come back given only after the screen itself). Its height is left as it is while its screen stays the
    same. Not when pinned (`dock` holding a strip: the strip's own watch fits it, dock.py), put away to its tab, or
    over the whole screen. Looked at by the side panel's watch (ui/desktop.py `_watch_notes`). Whether it was moved."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    if dock is not None and getattr(dock, "docked", False):
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    handle = _windows_page(set(titles))
    if handle is None or not user32.IsWindowVisible(handle) or user32.IsIconic(handle):
        return False
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    before = None
    try:
        # In the screen's own pixels for now, this thread (Tk's) put back as it was after.
        before = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))     # PER_MONITOR_AWARE_V2
        if _off_every_screen(handle) or _peeking(handle):
            return False                                   # slid in, it is fitted as it comes (slide_in_titled)
        box, work = _monitor_box(handle), _work_area(handle)
        if box[2] <= box[0] or box[3] <= box[1] or work[2] <= work[0] or work[3] <= work[1]:
            return False                                   # no screen told of (off, or changing): looked at again
        last = _SEEN_ON.get(handle)
        _SEEN_ON[handle] = (box, work)
        if last is None or last == (box, work):
            return False
        rect = wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(rect))
        if rect.left <= box[0] and rect.top <= box[1] and rect.right >= box[2] and rect.bottom >= box[3]:
            return False                                   # over the whole screen (fill_screen_titled): left so
        wide = max(1, min(rect.right - rect.left, work[2] - work[0]))
        if (rect.left, rect.top, rect.right, rect.bottom) == (work[2] - wide, work[1], work[2], work[3]):
            return False
        user32.SetWindowPos(handle, 0, work[2] - wide, work[1], wide, work[3] - work[1],
                            0x0004 | 0x0010 | 0x4000)      # SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS
        log.info("the side panel's screen changed (%s, work area %s): fitted to it again", box, work)
        return True
    except Exception:
        log.debug("the side panel could not be fitted to its screen", exc_info=True)
        return False
    finally:
        if before:
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))


def _off_every_screen(handle: int) -> bool:
    """Whether a window stands on no screen at all (one made off them, never brought in)."""
    import ctypes
    ctypes.windll.user32.MonitorFromWindow.restype = ctypes.c_void_p
    return not ctypes.windll.user32.MonitorFromWindow(handle, 0)        # MONITOR_DEFAULTTONULL


#: WHERE A WINDOW OF THE PANEL'S HOST IS MADE HIDDEN, before it is wanted: the main screen's corner, NOT OFF_SCREEN
#: (the user, 2026-12-03, the side panel all black twice: its page drew, but WebView2's own child window it draws into,
#: "Intermediate D3D Window", stood 32000 px right of the panel - the panel made at x=-32000, the place Windows keeps
#: minimised windows at, and brought in after; moved back once by hand, the panel showed at once). Hidden, it is seen
#: nowhere; brought in, it is put in its place first (`slide_in_titled`, the drawer's and the project's own).
HIDDEN_SPOT = (0, 0)
#: The windows `slide_in_titled` has brought in once - one made hidden at HIDDEN_SPOT and never brought in is slid in
#: as one made off every screen was: onto the screen the pointer is on, at its own width.
_BROUGHT_IN: set = set()


def _never_brought_in(handle: int) -> bool:
    """Whether `handle` is a window made hidden at HIDDEN_SPOT and never brought in since."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    if handle in _BROUGHT_IN or user32.IsWindowVisible(handle):
        return False
    rect = wintypes.RECT()
    user32.GetWindowRect(handle, ctypes.byref(rect))
    return (rect.left, rect.top) == HIDDEN_SPOT


#: The class of WebView2's own child window a page is drawn into, shown on the screen through.
WEBVIEW_DRAWN_INTO = "Intermediate D3D Window"
#: Further than this from the window it belongs to (pixels), it is out of its place.
WEBVIEW_DRAWN_SLACK = 2
#: How long a resize is given to put it back before it is put back by hand (seconds).
WEBVIEW_MEND_WAIT = 1.0
#: The windows whose page was resized to put it back, and when.
_WEBVIEW_RESIZED: Dict[int, float] = {}


def _webview_drawn_apart(handle: int) -> List[Tuple[int, int, int, int]]:
    """The children of `handle` WebView2 draws into that stand out of their place: (child, its parent, dx, dy)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found: List[Tuple[int, int, int, int]] = []
    call = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def look(child: int, _extra: int) -> bool:
        kind = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(child, kind, 64)
        if kind.value != WEBVIEW_DRAWN_INTO or not user32.IsWindowVisible(child):
            return True
        parent = user32.GetParent(child)
        mine, theirs = wintypes.RECT(), wintypes.RECT()
        if not parent or not user32.GetWindowRect(child, ctypes.byref(mine)) or \
                not user32.GetWindowRect(parent, ctypes.byref(theirs)):
            return True
        dx, dy = mine.left - theirs.left, mine.top - theirs.top
        if abs(dx) > WEBVIEW_DRAWN_SLACK or abs(dy) > WEBVIEW_DRAWN_SLACK:
            found.append((int(child), int(parent), dx, dy))
        return True
    user32.EnumChildWindows(handle, call(look), 0)
    return found


def mend_webview_drawn(titles: set) -> List[str]:
    """THE PAGE DRAWN WHERE IT IS SEEN (the user, 2026-12-03: "改" - the side panel black, its page drawn into a child
    window 32000 px off): each child WebView2 draws into, of the shown window titled one of `titles`, put back over its
    window - first by resizing the window a pixel and back, for WebView2 to lay itself out again; still out of place
    WEBVIEW_MEND_WAIT later, moved back by hand (as was done once, 2026-12-03, and it showed). What was done, for the
    log."""
    if _no_windows_here() or sys.platform != "win32":
        return []
    done: List[str] = []
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        handle = _windows_page(set(titles))
        if handle is None or not user32.IsWindowVisible(handle) or user32.IsIconic(handle):
            return []
        apart = _webview_drawn_apart(handle)
        for child in list(_WEBVIEW_RESIZED):
            if child not in {one[0] for one in apart}:
                _WEBVIEW_RESIZED.pop(child, None)          # back in its place: forgotten
        for child, _parent, dx, dy in apart:
            resized = _WEBVIEW_RESIZED.get(child)
            if resized is None:
                rect = wintypes.RECT()
                user32.GetWindowRect(handle, ctypes.byref(rect))
                width, height = rect.right - rect.left, rect.bottom - rect.top
                flags = 0x0002 | 0x0004 | 0x0010 | 0x4000      # NOMOVE | NOZORDER | NOACTIVATE | ASYNCWINDOWPOS
                user32.SetWindowPos(ctypes.c_void_p(handle), 0, 0, 0, width + 1, height, flags)
                user32.SetWindowPos(ctypes.c_void_p(handle), 0, 0, 0, width, height, flags)
                _WEBVIEW_RESIZED[child] = time.monotonic()
                done.append(f"{child:#x} {dx:+d},{dy:+d} px out: the window resized a pixel and back")
            elif time.monotonic() - resized >= WEBVIEW_MEND_WAIT:
                user32.SetWindowPos(ctypes.c_void_p(child), 0, 0, 0, 0, 0,
                                    0x0001 | 0x0004 | 0x0010 | 0x4000)  # NOSIZE | NOZORDER | NOACTIVATE | ASYNC
                _WEBVIEW_RESIZED.pop(child, None)
                done.append(f"{child:#x} {dx:+d},{dy:+d} px out still: moved back over its window")
    except Exception:
        log.debug("the page's drawing could not be put in its place", exc_info=True)
    return done


def slide_in_titled(titles: set, width: Optional[int] = None, dock: Any = None, activate: bool = True) -> bool:
    """One of the agent's own windows, titled one of `titles`, slid in from the right edge of its
    screen, as tall as it is - from where `slide_out_titled` put it away, or from off every screen
    where it was made and never brought in (2026-11-13: "1 recommendation 点击open好像打不开了"); one shown
    already, to the front. `width`: as wide as this at the screen's scaling. `dock` (dock.py): the strip
    it goes into taken from the screen first, the other windows moved over for it. False when none is
    open, for the caller to open one."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        _per_monitor()
        user32 = ctypes.windll.user32
        handle = _windows_page(set(titles), hidden=True)
        if handle is None:
            return False
        _close_others(set(titles), handle)       # ONE PANEL: another left from before, closed
        # Made hidden at HIDDEN_SPOT and never brought in: as one made off every screen (2026-12-03).
        off = _off_every_screen(handle) or _never_brought_in(handle)
        _BROUGHT_IN.add(handle)
        peeking = _peeking(handle)               # put away to its tab: slid in from where it is
        if user32.IsWindowVisible(handle) and not user32.IsIconic(handle) and not off and not peeking:
            if activate:
                user32.SetForegroundWindow(handle)
            return True
        if user32.IsIconic(handle):
            user32.ShowWindow(handle, 9)                   # SW_RESTORE
        rect = wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(rect))
        if off or width:
            (left, top, right, bottom), dpi = _cursor_work_area()
            wide = round(width * dpi / 96) if width else rect.right - rect.left
        else:
            left, top, right, bottom = _work_area(handle)
            wide = rect.right - rect.left
        width, height = max(wide, 200), bottom - top
        if dock is not None:
            # SEEN FIRST, AT THE EDGE, the strip taken after (the user, 2026-11-16: "collapse和expand的弹出变卡了"): taking
            # it fits every maximised window again and moves the others - waited for, the panel came after all that.
            box = _monitor_box(handle)
            user32.SetWindowPos(handle, 0, box[2] - width, top, width, height, 0x0004 | 0x0010 | 0x0100)
            if peeking:
                _unpeek(handle)
            user32.ShowWindowAsync(handle, 4)              # SW_SHOWNOACTIVATE
        strip = dock.dock(handle, width) if dock is not None else None
        held = getattr(dock, "strip", None) if dock is not None else None
        if not strip and held and getattr(dock, "docked", False):
            # ITS STRIP HELD, IT GOES THERE (the user, 2026-11-16: "为什么刚刚ctrl + c变成这样了" - the strip not
            # given back to it a moment, it was put by the work area its own strip had narrowed, left of it).
            strip = held
        elif not strip and held and abs(held[0] - right) <= 2:
            right = held[2]                            # over the windows, at the screen's edge, not its strip's
        if strip:
            # INTO THE STRIP TAKEN FOR IT, IN ONE STEP, as the others move over (the user, 2026-11-16: "这个缩放
            # 要快"): slid while every other window was being fitted again, the slide took 260 ms, not 120.
            # Not waited for (SWP_ASYNCWINDOWPOS, ShowWindowAsync): the panel's own process lays itself out at
            # its new size - 170 ms waited for, measured - while this goes on.
            left, top, right, bottom = strip
            user32.SetWindowPos(handle, 0, left, top, right - left, bottom - top, 0x0004 | 0x0010 | 0x4000)
            user32.ShowWindowAsync(handle, 4)              # SW_SHOWNOACTIVATE
            if activate:                                   # a notification's: where the user types stays
                user32.SetForegroundWindow(handle)
            return True
        start = rect.left if peeking else right
        # Among the others again, over them as it opens - above every one only while it is put away to its tab.
        user32.SetWindowPos(ctypes.c_void_p(handle), ctypes.c_void_p(-2), start, top, width, height, 0x0010)
        if peeking:
            _unpeek(handle)                                # all of it, from where its tab was
        user32.ShowWindow(handle, 4)                       # SW_SHOWNOACTIVATE
        _slide(handle, start, right - width, top, width, height)
        if activate:
            user32.SetForegroundWindow(handle)
        return True
    except Exception:
        log.warning("the window could not be slid in", exc_info=True)
    return False


def fill_screen_titled(titles: set) -> Optional[Tuple[int, int, int, int]]:
    """THE SIDE PANEL OVER THE WHOLE SCREEN (the user, 2026-11-20: "加一个全屏图标，是可以让整个sidebar最大化，再点一下恢复"):
    the agent's window titled one of `titles` made as large as the screen it is on, taskbar and all - for a game.
    Where it was before ((left, top, right, bottom)), to put it back (`put_titled`); None when none is shown."""
    if _no_windows_here() or sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        _per_monitor()
        user32 = ctypes.windll.user32
        handle = _windows_page(set(titles))
        if handle is None:
            return None
        rect = wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(rect))
        before = (rect.left, rect.top, rect.right, rect.bottom)
        left, top, right, bottom = _monitor_box(handle)
        user32.SetWindowPos(handle, 0, left, top, right - left, bottom - top, 0x0004 | 0x0010 | 0x0040)
        return before
    except Exception:
        log.info("the side panel could not fill the screen", exc_info=True)
        return None


def put_titled(titles: set, box: Tuple[int, int, int, int]) -> bool:
    """The agent's window titled one of `titles` put back where it was (`box`: left, top, right, bottom)."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        _per_monitor()
        handle = _windows_page(set(titles))
        if handle is None:
            return False
        left, top, right, bottom = box
        ctypes.windll.user32.SetWindowPos(handle, 0, left, top, right - left, bottom - top, 0x0004 | 0x0010 | 0x0040)
        return True
    except Exception:
        log.info("the side panel could not be put back", exc_info=True)
        return False


def resize_titled(titles: set, width: int, dock: Any = None) -> bool:
    """THE SIDE PANEL WIDER, OR BACK (2026-11-16: its picture's column opens beside the chat only when there
    is a picture): the agent's window titled one of `titles`, shown, made `width` wide at the screen's
    scaling, its right edge where it is - into a strip taken again at that width when `dock` holds one, the
    windows it now covers moved over. False when none is shown."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        _per_monitor()
        user32 = ctypes.windll.user32
        handle = _windows_page(set(titles))
        if handle is None:
            return False
        rect = wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(rect))
        try:
            dpi = int(user32.GetDpiForWindow(handle)) or 96
        except Exception:                                  # pragma: no cover - an older Windows
            dpi = 96
        # ITS FRAME COUNTED IN (the user, 2026-11-16: "点击sidebar左边框想拖动的时候，他会先跳到右边"): `width` is its
        # page's; a window with a frame round the page - the browser's, where the panel opened there - that much
        # wider, not narrowed by it as the drag begins.
        inside = wintypes.RECT()
        frame = 0
        if user32.GetClientRect(handle, ctypes.byref(inside)):
            frame = max(0, (rect.right - rect.left) - (inside.right - inside.left))
        wide = max(200, round(width * dpi / 96) + frame)
        strip = dock.dock(handle, wide) if dock is not None and getattr(dock, "docked", False) else None
        if strip:
            left, top, right, bottom = strip
        else:
            right, top, bottom = rect.right, rect.top, rect.bottom
            left = right - wide
        user32.SetWindowPos(handle, 0, left, top, right - left, bottom - top, 0x0004 | 0x0010 | 0x0100)   # NOCOPYBITS
        return True
    except Exception:
        log.warning("the side panel could not be made wider or narrower", exc_info=True)
    return False


#: A DRAWER OUT AT THE SIDE PANEL'S LEFT: the panel's width before it went out (screen pixels), by its window.
_DRAWER_FROM: dict = {}
#: The least room a drawer is opened in at the panel's left (at 96 dpi): less, and the page opens it over the chat.
DRAWER_LEAST = 360
#: SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOCOPYBITS | SWP_ASYNCWINDOWPOS: one move, the panel's own process laying itself
#: out at its new size while this goes on (170 ms waited for, measured - slide_in_titled).
_DRAWER_MOVE = 0x0004 | 0x0010 | 0x0100 | 0x4000


def drawer_out_titled(titles: set, width: int) -> bool:
    """A DRAWER OUT TO THE LEFT OF THE SIDE PANEL, OUTSIDE IT (the user, 2026-11-24: "我觉得所有这些弹出来的instruction什么
    的，不要弹在sidebar里，弹在sidebar左边" - "弹在sidebar左边空间更大"): the agent's window titled one of `titles`, shown,
    made `width` (at the screen's scaling) wider leftwards - its right edge, top and bottom where they are, so a pinned
    one is still in its strip (dock.py `_fit` looks at those three only) - over the desktop and the windows left of it.

    ONE MOVE OF THIS WINDOW ALONE, not waited for. Never the strip taken again nor another window moved: that was the
    wait of the old column widened beside the chat (2026-11-23: "每次展开都很卡" - `resize_titled` with a pinned panel took
    its strip again at the new width, so the shell fitted every maximised window to the new work area and the windows
    under it were moved; then all of it again as it closed).

    As far as its screen's left edge at most. False - the page opens the drawer over the chat - when none is shown, it is
    put away to its tab, over the whole screen, or less than DRAWER_LEAST is left of it. Out already: as wide as asked
    from the panel's own width, never wider each time."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        _per_monitor()
        user32 = ctypes.windll.user32
        handle = _windows_page(set(titles))
        if handle is None or not user32.IsWindowVisible(handle) or user32.IsIconic(handle) or _peeking(handle):
            return False
        rect = wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(rect))
        box = _monitor_box(handle)
        if rect.left <= box[0] and rect.right >= box[2]:
            return False                                   # over the whole screen (fill_screen_titled): no room left
        try:
            dpi = int(user32.GetDpiForWindow(handle)) or 96
        except Exception:                                  # pragma: no cover - an older Windows
            dpi = 96
        chat = int(_DRAWER_FROM.get(handle) or (rect.right - rect.left))
        left = max(box[0], rect.right - chat - round(int(width) * dpi / 96))
        if rect.right - chat - left < round(DRAWER_LEAST * dpi / 96):
            return False
        user32.SetWindowPos(handle, 0, left, rect.top, rect.right - left, rect.bottom - rect.top, _DRAWER_MOVE)
        _DRAWER_FROM[handle] = chat
        return True
    except Exception:
        log.warning("the side panel's drawer could not open at its left", exc_info=True)
    return False


def drawer_in_titled(titles: set, wait: bool = False) -> bool:
    """The drawer at the side panel's left shut: the agent's window titled one of `titles` as wide as it was before it
    went out (`drawer_out_titled`), its right edge, top and bottom where they are - at once, one move, nothing else
    touched; `wait`: the move waited for (the panel put away or made full screen right after, by where it is then).
    False when no drawer of it is out."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        _per_monitor()
        user32 = ctypes.windll.user32
        handle = _windows_page(set(titles), hidden=True)
        chat = _DRAWER_FROM.pop(handle, None) if handle is not None else None
        if not chat:
            return False
        rect = wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(rect))
        if rect.right - rect.left <= chat:
            return False                                   # narrowed already (pinned again, its screen changed)
        user32.SetWindowPos(handle, 0, rect.right - chat, rect.top, chat, rect.bottom - rect.top,
                            _DRAWER_MOVE & ~0x4000 if wait else _DRAWER_MOVE)
        return True
    except Exception:
        log.warning("the side panel's drawer could not be shut", exc_info=True)
    return False


#: THE DRAWER'S OWN WINDOW (the user, 2026-11-24: "你这些按钮弹出左边的sidebar, 还是要先闪一下，似乎是把chat先放在左边再放在
#: 右边，能不能有不闪的方法"): the side panel's window made wider from its left showed, for a frame or two, its last
#: picture at the window's new left - the chat there - before WebView2 drew it again at the new width with the chat at
#: the right (a page cannot draw sooner than its window is the new size; resizing from the left is known to do this in
#: WebView2). So the drawer is a window of its own, the same page in its drawer's form (notes.js SIDE_DRAWER_PAGE),
#: made hidden with the panel by the panel's host and only shown and placed here - against the panel's left edge, as
#: tall as it. The panel's own window is never touched: the chat cannot move. FLOATING since 2026-12-09 (the user:
#: "sidebar是一直置顶的，但是sidebar弹出的东西不是" - "你可以把那些弹出框都变成浮动的"): owned by none, never topmost, moved and
#: sized by the user, where it was left the next time; hidden with the panel still.
_DRAWER_APART: dict = {}
#: THE DRAWER WINDOW'S TRAIL (the user, 2026-11-29, the sixth empty drawer: "这个你好好记（上次你和我说你每个都记了，怎么没用）"
#: - the log was written only when the page found itself empty, and that never came): every show, hide and follow of the
#: drawer's own window said in the log AS IT HAPPENS, with who asked; when it was last shown and hidden here, so a change
#: seen by `drawer_window_visible` that none of these made is told as Windows' own (an owned window shown again with its
#: owner).
_DRAWER_LAST = {"shown": 0.0, "hidden": 0.0, "hwnd": None, "found_at": 0.0}
#: HOW TALL THE DRAWER'S WINDOW STANDS (the user, 2026-11-30: "点一下header就是最小化，然后是小屏，最后是现在这样。最小化和
#: 小屏是置顶的（就是header位置保持不变）"; every panel out of the side panel): "full" - the panel's top to its bottom;
#: "small" - a third of it; "bar" - its head alone; both from the panel's top. Against its left edge, as wide as it is.
#: "small_h": the small one's height as the user last dragged it (96 dpi; 0 - a third); "dragging": its edge held - not
#: placed meanwhile (the user, 2026-11-30: "在小窗口延展的时候，可以在下面用鼠标resize, resize的大小保持").
#: "box": where it floats (the user, 2026-12-09: "你可以把那些弹出框都变成浮动的，不一定和侧边栏在一起") - (x, y, width,
#: height whole) on the screen, its top kept in every size; None - not placed yet: at the panel's left (drawer_apart_titled).
#: "which": the drawer in it now - each is as large, and where, as it was itself left (ui/desktop.py `_drawer_turned`; the
#: user, 2026-12-11: "每个打开的大小和位置都是单独保存的").
_DRAWER_SIZE = {"mode": "full", "small_h": 0, "dragging": False, "box": None, "which": ""}
DRAWER_SIZES = ("full", "small", "bar")
#: The small one at least so tall, the bar so tall (pixels at 96 dpi).
#: (its head alone about as tall as its title - the user, 2026-11-30: "完全collapse的时候高度太高了，就留progress这个字的高度差不多就行")
DRAWER_SMALL_LEAST, DRAWER_BAR = 260, 38    # 30 cut its title (2026-11-30: "这个header 稍微高一点")
#: Dragged, the small one never lower than this (96 dpi).
DRAWER_SMALL_FEWEST = 120
#: LOWER THAN THIS IS NO WHOLE HEIGHT (pixels; the user, 2026-12-11: "work panel经常性变成最小化的size"): its head alone,
#: 38, had been kept as its height whole - opened whole it was its head, and pressed, its head again. Never kept, and one
#: kept before this is not used (`_drawer_whole`).
DRAWER_WHOLE_LEAST = 200


def _drawer_rows(top: int, bottom: int, dpi: int) -> Tuple[int, int]:
    """Where the drawer's window stands, top and bottom, beside a panel from `top` to `bottom` - by `_DRAWER_SIZE`."""
    mode = _DRAWER_SIZE.get("mode")
    if mode == "bar":
        return top, min(bottom, top + round(DRAWER_BAR * dpi / 96))
    if mode == "small":
        dragged = int(_DRAWER_SIZE.get("small_h") or 0)
        tall = round(dragged * dpi / 96) if dragged else max((bottom - top) // 3, round(DRAWER_SMALL_LEAST * dpi / 96))
        return top, min(bottom, top + max(round(DRAWER_SMALL_FEWEST * dpi / 96), tall))
    return top, bottom


def _drawer_whole(high: int, top: int, handle: int) -> int:
    """The drawer's height whole: as it was kept - one too low to be it (DRAWER_WHOLE_LEAST): down to the foot of the
    screen's work area from its top."""
    if high >= DRAWER_WHOLE_LEAST:
        return high
    return max(DRAWER_WHOLE_LEAST, _work_area(handle)[3] - top)


def drawer_apart_size_titled(titles: set, drawer_titles: set, mode: str) -> bool:
    """The drawer's window made `mode` tall (DRAWER_SIZES) - placed at once if it is shown. Whether it was placed."""
    if mode not in DRAWER_SIZES:
        return False
    was, _DRAWER_SIZE["mode"] = _DRAWER_SIZE.get("mode"), mode
    if was != mode:
        if drawer_trail_on():
            log.info("drawer window: made %s (was %s) - by %s", mode, was, _callers())
    if not drawer_apart_follow_titled(titles, drawer_titles):
        return False
    try:
        return _drawer_sized(drawer_titles)
    except Exception:
        log.debug("the side panel's drawer could not be sized", exc_info=True)
    return False


def drawer_trail_on() -> bool:
    """WHETHER THE DRAWER'S WINDOW IS WATCHED AND SAID IN THE LOG AT ALL: in a build with the Debugger only (the user,
    2026-12-03: "安装版没有log, 也不会运行代码（不然会卡）")."""
    try:
        from ..build_flags import debugger_available
        return bool(debugger_available())
    except Exception:
        return False


def _callers(skip: int = 2, most: int = 4) -> str:
    """Who called, a few frames up - for the drawer's trail."""
    if not drawer_trail_on():
        return ""
    import traceback
    frames = traceback.extract_stack()[:-skip][-most:]
    return " < ".join(f"{Path(one.filename).name}:{one.lineno} {one.name}" for one in reversed(frames))


def drawer_window_visible(drawer_titles: set) -> Optional[bool]:
    """Whether the drawer's own window is shown now, as Windows says - its handle kept, looked for again at most every
    ten seconds when it is gone; None where there is none (not Windows, not made yet)."""
    if _no_windows_here() or sys.platform != "win32":
        return None
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = _DRAWER_LAST.get("hwnd")
        if not hwnd or not user32.IsWindow(hwnd):
            if time.monotonic() - float(_DRAWER_LAST.get("found_at") or 0.0) < 10.0:
                return None
            _DRAWER_LAST["found_at"] = time.monotonic()
            hwnd = _windows_page(set(drawer_titles), hidden=True)
            _DRAWER_LAST["hwnd"] = hwnd
        if not hwnd:
            return None
        return bool(user32.IsWindowVisible(hwnd))
    except Exception:
        log.debug("the drawer window's state could not be read", exc_info=True)
        return None


def own_windows_shown(drawer_titles: set) -> Optional[List[str]]:
    """EVERY WINDOW OF THE PANEL'S HOST SHOWN ON THE SCREEN NOW (the user, 2026-11-30, a blank box at the panel's left
    again while the drawer's own window was hidden): each "title or class @ x,y wxh", by the process the drawer's
    window belongs to - None where it cannot be told. Read only."""
    if _no_windows_here() or sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        hwnd = _DRAWER_LAST.get("hwnd")
        if not hwnd or not user32.IsWindow(hwnd):
            return None
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        found: List[str] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def each(one: Any, _param: Any) -> bool:
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(one, ctypes.byref(owner))
            if owner.value != pid.value or not user32.IsWindowVisible(one):
                return True
            rect = wintypes.RECT()
            user32.GetWindowRect(one, ctypes.byref(rect))
            if rect.right - rect.left <= 1 or rect.bottom - rect.top <= 1:
                return True
            text = ctypes.create_unicode_buffer(120)
            user32.GetWindowTextW(one, text, 120)
            name = text.value
            if not name:
                user32.GetClassNameW(one, text, 120)
                name = f"[{text.value}]"
            found.append(f"{name[:60]} @ {rect.left},{rect.top} {rect.right - rect.left}x{rect.bottom - rect.top}")
            return True
        user32.EnumWindows(each, 0)
        return sorted(found)
    except Exception:
        log.debug("the host's windows could not be listed", exc_info=True)
        return None


def drawer_window_moved_here(within: float = 1.5) -> str:
    """Whether this program's own code showed or hid the drawer's window in the last `within` seconds: "shown",
    "hidden" or ""."""
    now = time.monotonic()
    if now - float(_DRAWER_LAST["shown"]) < within:
        return "shown"
    if now - float(_DRAWER_LAST["hidden"]) < within:
        return "hidden"
    return ""


def drawer_apart_titled(titles: set, drawer_titles: set, width: int) -> bool:
    """The drawer's own window, titled one of `drawer_titles` (made hidden by the panel's host), shown FLOATING (the
    user, 2026-12-09: "sidebar是一直置顶的，但是sidebar弹出的东西不是" - "你可以把那些弹出框都变成浮动的，不一定和侧边栏在一起"):
    where the user last left it (`_DRAWER_SIZE["box"]`, on a screen still) - else against the left edge of the side
    panel titled one of `titles`, `width` wide at the screen's scaling, from the panel's top to its bottom, no further
    left than the screen's edge. A window among the others, owned by none and never above them all as the panel is:
    any window brought in front covers it; shown, it is brought to their front, never taking the keys. The panel's own
    window and its strip are left as they are. Shown already: brought to the front where it stands (another drawer in
    it). False - the page opens the drawer otherwise - when either window is not there, the panel is not shown or put
    away to its tab, or, never placed, the panel is over the whole screen or less than DRAWER_LEAST is left of it."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        _per_monitor()
        user32 = ctypes.windll.user32
        panel = _windows_page(set(titles))
        if panel is None or not user32.IsWindowVisible(panel) or user32.IsIconic(panel) or _peeking(panel):
            return False
        drawer = _windows_page(set(drawer_titles), hidden=True)
        if drawer is None or drawer == panel:
            return False
        try:
            dpi = int(user32.GetDpiForWindow(panel)) or 96
        except Exception:                                  # pragma: no cover - an older Windows
            dpi = 96
        kept = _DRAWER_SIZE.get("box")
        if kept and len(kept) == 4 and on_a_screen(tuple(kept)):
            left, top, wide, high = (int(one) for one in kept)
            high = _drawer_whole(high, top, panel)
            _DRAWER_SIZE["box"] = (left, top, wide, high)
        else:
            rect = wintypes.RECT()
            user32.GetWindowRect(panel, ctypes.byref(rect))
            box = _monitor_box(panel)
            if rect.left <= box[0] and rect.right >= box[2]:
                return False                               # over the whole screen: no room left of it
            left = max(box[0], rect.left - round(int(width) * dpi / 96))
            if rect.left - left < round(DRAWER_LEAST * dpi / 96):
                return False
            top, wide, high = rect.top, rect.left - left, rect.bottom - rect.top
            _DRAWER_SIZE["box"] = (left, top, wide, high)
        # OWNED BY NONE, NEVER TOPMOST: an owned window stands above its owner - the pinned panel's topmost layer.
        user32.SetWindowLongPtrW(ctypes.c_void_p(drawer), -8, ctypes.c_void_p(0))      # GWLP_HWNDPARENT
        if user32.GetWindowLongW(drawer, -20) & 0x8:                                    # WS_EX_TOPMOST, from before
            user32.SetWindowPos(ctypes.c_void_p(drawer), ctypes.c_void_p(-2), 0, 0, 0, 0,
                                0x0001 | 0x0002 | 0x0010)                                # NOTOPMOST; NOSIZE, NOMOVE
        top, bottom = _drawer_rows(top, top + high, dpi)                   # as tall as its size (2026-11-30)
        user32.SetWindowPos(ctypes.c_void_p(drawer), ctypes.c_void_p(0), left, top,   # HWND_TOP: in front of the others
                            wide, bottom - top, 0x0010)                                 # NOACTIVATE
        # SHOWN BY ShowWindow, NOT BY SetWindowPos's SHOWWINDOW (the user, 2026-11-24: the drawer opened "白色空的"):
        # SWP_SHOWWINDOW sends no WM_SHOWWINDOW, so the host's form (made hidden) never knew it was shown and its
        # WebView2 never drew - white. ShowWindow tells it, as the panel's own window is shown (`slide_in_titled`).
        was = bool(user32.IsWindowVisible(drawer))
        user32.ShowWindow(drawer, 4)                                         # SW_SHOWNOACTIVATE
        _DRAWER_APART[drawer] = panel
        _DRAWER_LAST["shown"], _DRAWER_LAST["hwnd"] = time.monotonic(), drawer
        if drawer_trail_on():
            log.info("drawer window: shown (%s before), %s x %s px at x=%s, y=%s, %s (whole: %s high) - by %s",
                     f"{_DRAWER_SIZE.get('which') or 'no one said'}, " + ("shown" if was else "hidden"), wide, bottom - top, left, top, _DRAWER_SIZE.get("mode"), high,
                     _callers())
        return True
    except Exception:
        log.warning("the side panel's drawer could not be shown", exc_info=True)
    return False


def drawer_let_go(box: Tuple[int, int, int, int], sized: Optional[bool] = None) -> Tuple[int, int, int, int]:
    """WHERE THE USER LEFT THE DRAWER'S WINDOW, moved or sized - (x, y, width, height) on the screen: its place kept as
    whole (`_DRAWER_SIZE["box"]`, as tall as it stands whole) - its height taken only while it is whole; small, its
    height is kept apart (`small_h`); its head alone, never. The place kept.

    `sized`: whether its height was dragged, whole, AS IT WAS WHEN IT WAS PRESSED - not looked up now (2026-12-11): its
    head is pressed to move it and to make it whole, and the press that made it whole again could be done first - its
    head's height was then taken for its height whole. None: by how it stands."""
    x, y, w, h = (int(one) for one in box)
    was = _DRAWER_SIZE.get("box")
    sized = _DRAWER_SIZE.get("mode") == "full" if sized is None else sized
    whole = h if not was or (sized and h >= DRAWER_WHOLE_LEAST) else int(was[3])
    _DRAWER_SIZE["box"] = (x, y, w, whole)
    return _DRAWER_SIZE["box"]


def drawer_apart_hide_titled(drawer_titles: set) -> bool:
    """The drawer's own window hidden at once (its ×, Esc, its rail button again, the panel put away). Whether it was
    shown."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        drawer = _windows_page(set(drawer_titles), hidden=True)
        _DRAWER_APART.pop(drawer, None)
        if drawer is None or not user32.IsWindowVisible(drawer):
            return False
        user32.ShowWindow(drawer, 0)                       # SW_HIDE
        _DRAWER_LAST["hidden"] = time.monotonic()
        if drawer_trail_on():
            log.info("drawer window: hidden - by %s", _callers())
        return True
    except Exception:
        log.warning("the side panel's drawer could not be hidden", exc_info=True)
    return False


def drawer_apart_follow_titled(titles: set, drawer_titles: set) -> bool:
    """WHILE IT IS SHOWN, HIDDEN WHEN THE PANEL IS NOT (put away, to its tab, minimised, closed) - floating, never moved
    here (2026-12-09; it was kept against the panel's left edge before). Whether it is still shown."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        _per_monitor()
        user32 = ctypes.windll.user32
        drawer = _windows_page(set(drawer_titles), hidden=True)
        if drawer is None or not user32.IsWindowVisible(drawer):
            return False
        if _DRAWER_SIZE.get("dragging"):
            return True                                    # its edge held: where the pointer puts it
        panel = _windows_page(set(titles))
        if panel is None or not user32.IsWindowVisible(panel) or user32.IsIconic(panel) or _peeking(panel):
            user32.ShowWindow(drawer, 0)                   # the panel gone: the drawer with it
            _DRAWER_APART.pop(drawer, None)
            _DRAWER_LAST["hidden"] = time.monotonic()
            if drawer_trail_on():
                log.info("drawer window: hidden with the panel (%s) - by %s",
                         "no panel" if panel is None else "panel hidden" if not user32.IsWindowVisible(panel)
                         else "panel minimised" if user32.IsIconic(panel) else "panel put away", _callers())
            return False
        # FLOATING (the user, 2026-12-09: "不一定和侧边栏在一起"): where it stands, the panel moved or sized or not.
        return True
    except Exception:
        log.debug("the side panel's drawer could not be looked at", exc_info=True)
    return False


def _drawer_sized(drawer_titles: set) -> bool:
    """The drawer's window, shown, made as tall as its size (`_DRAWER_SIZE`) where it stands - its top and its left
    kept. Whether it was."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    drawer = _windows_page(set(drawer_titles), hidden=True)
    if drawer is None or not user32.IsWindowVisible(drawer):
        return False
    rect = wintypes.RECT()
    user32.GetWindowRect(drawer, ctypes.byref(rect))
    try:
        dpi = int(user32.GetDpiForWindow(drawer)) or 96
    except Exception:                                      # pragma: no cover - an older Windows
        dpi = 96
    kept = _DRAWER_SIZE.get("box")
    whole = _drawer_whole(int(kept[3]) if kept else rect.bottom - rect.top, rect.top, drawer)
    _DRAWER_SIZE["box"] = (rect.left, rect.top, rect.right - rect.left, whole)
    top, bottom = _drawer_rows(rect.top, rect.top + whole, dpi)
    if (rect.top, rect.bottom) != (top, bottom):
        user32.SetWindowPos(ctypes.c_void_p(drawer), 0, rect.left, top, rect.right - rect.left, bottom - top,
                            0x0004 | 0x0010)               # NOZORDER, NOACTIVATE
    return True


def drawer_is_out_titled(titles: set) -> bool:
    """Whether a drawer is out at the left of the agent's window titled one of `titles`."""
    if not _DRAWER_FROM or _no_windows_here() or sys.platform != "win32":
        return False
    try:
        return _windows_page(set(titles), hidden=True) in _DRAWER_FROM
    except Exception:
        return False


#: How often the pointer is looked at while the side panel's edge is dragged; how long a drag may last at most.
EDGE_STEP_SECONDS, EDGE_LONGEST_SECONDS = 0.012, 120.0


def drag_left_edge_titled(titles: set, narrowest: int, widest: int, let_go: Any) -> bool:
    """THE SIDE PANEL'S LEFT EDGE FOLLOWING THE POINTER while the button that pressed it is held (the user,
    2026-11-16: "还是没法移动sidebar"): the agent's window titled one of `titles` made as wide as from where the
    pointer is to its right edge, `narrowest` to `widest` at the screen's scaling - read here, from where the pointer
    really is: the page's own idea of where it is goes stale once another process moves its window, and the width it
    worked out went back to where it began. Let go, `let_go(width)` with the width in the page's pixels. Not waited
    for. False when none is shown."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    handle = _windows_page(set(titles))
    if handle is None:
        return False

    def follow() -> None:
        _per_monitor()
        rect = wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(rect))
        try:
            dpi = int(user32.GetDpiForWindow(handle)) or 96
        except Exception:                                  # pragma: no cover - an older Windows
            dpi = 96
        right, top, bottom, last = rect.right, rect.top, rect.bottom, rect.left
        least, most = round(narrowest * dpi / 96), round(widest * dpi / 96)
        try:                                               # as wide as its screen at most: never past its left edge
            most = min(most, right - _monitor_box(handle)[0])
        except Exception:                                  # pragma: no cover - its screen not known
            pass
        # The button pressed, as the hand presses it: the right one where the buttons are swapped.
        button = 0x02 if user32.GetSystemMetrics(23) else 0x01
        point = wintypes.POINT()
        # Where on the edge it was pressed, kept: the edge stays under the pointer as it was - not put under it.
        held = point.x - last if user32.GetCursorPos(ctypes.byref(point)) else 0
        end = time.monotonic() + EDGE_LONGEST_SECONDS
        try:
            while time.monotonic() < end and user32.GetAsyncKeyState(button) & 0x8000:
                if user32.GetCursorPos(ctypes.byref(point)):
                    left = min(right - least, max(right - most, point.x - held))
                    if left != last:
                        # ITS OLD PICTURE NOT CARRIED ALONG (the user, 2026-11-16: dragged by its left edge, "他先往左移动
                        # 再回归位置"): Windows moved what was drawn with the window's left edge, then the page drew itself
                        # again where it belongs - SWP_NOCOPYBITS, and it is only drawn where it belongs.
                        user32.SetWindowPos(handle, 0, left, top, right - left, bottom - top,
                                            0x0004 | 0x0010 | 0x0100)
                        last = left
                time.sleep(EDGE_STEP_SECONDS)
        finally:
            try:
                let_go(round((right - last) * 96 / dpi))
            except Exception:
                log.warning("the side panel's width could not be kept", exc_info=True)
    threading.Thread(target=follow, name="side-panel-edge", daemon=True).start()
    return True


def strip_boxes(box: Tuple[int, int, int, int], wide: int) -> dict:
    """Where the strips just outside a window at (x, y, width, height) stand, `wide` pixels across, by side - the top
    and bottom ones reaching over the corners."""
    x, y, w, h = box
    return {"w": (x - wide, y, wide, h), "e": (x + w, y, wide, h),
            "n": (x - wide, y - wide, w + 2 * wide, wide), "s": (x - wide, y + h, w + 2 * wide, wide)}


def place_strips(box: Tuple[int, int, int, int], strips: dict, wide: int) -> None:
    """The strips (side -> handle) set beside a window at `box` at once, without waiting for their own thread
    (SWP_ASYNCWINDOWPOS) - in the same step as the window, so its edge never runs ahead of them."""
    if not strips or sys.platform != "win32":
        return
    import ctypes
    user32 = ctypes.windll.user32
    for side, (x, y, w, h) in strip_boxes(box, wide).items():
        handle = strips.get(side)
        if handle:
            user32.SetWindowPos(ctypes.c_void_p(handle), 0, x, y, w, h, 0x0004 | 0x0010 | 0x4000)


def drag_edges_titled(titles: set, sides: str, least: Tuple[int, int], let_go: Any = None,
                      strips: Optional[dict] = None, outside: int = 0) -> bool:
    """A WINDOW OF THE AGENT'S SIZED BY ITS EDGES, OR MOVED, FOLLOWING THE POINTER while the button that pressed is held
    (the user, 2026-11-26: "这个work panel也要可以鼠标resize" - "resize应该是中轴线左右两边都有一些余量"): `sides` the edges
    that move - any of "n", "s", "e", "w" ("nw", "se"...), or "move" for the whole window - read here, where the
    pointer really is, in the screen's own pixels (the page's idea of it goes stale as its window moves, and its pixels
    are scaled); never smaller than `least` (96 dpi). `strips` (side -> handle), `outside` (96 dpi) wide: the strips
    just outside its edges, moved in the same step as it (the user, 2026-11-26: "窗口外侧的细条 ... 慢一拍才跟上。这个好像
    不行吧"). Let go, `let_go((x, y, width, height))` - `let_go(None)` when it was only pressed, neither moved nor
    sized: nothing to keep. Not waited for. False when no such window is shown."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    handle = _windows_page(set(titles))
    if handle is None:
        return False

    def follow() -> None:
        _per_monitor()
        rect = wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(rect))
        try:
            dpi = int(user32.GetDpiForWindow(handle)) or 96
        except Exception:                                  # pragma: no cover - an older Windows
            dpi = 96
        least_w, least_h = round(least[0] * dpi / 96), round(least[1] * dpi / 96)
        left, top, right, bottom = rect.left, rect.top, rect.right, rect.bottom
        button = 0x02 if user32.GetSystemMetrics(23) else 0x01
        point = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(point)):
            return
        x0, y0 = point.x, point.y
        first = last = (left, top, right - left, bottom - top)
        end = time.monotonic() + EDGE_LONGEST_SECONDS
        try:
            while time.monotonic() < end and user32.GetAsyncKeyState(button) & 0x8000:
                if user32.GetCursorPos(ctypes.byref(point)):
                    box = sized_box((left, top, right, bottom), sides, point.x - x0, point.y - y0, least_w, least_h)
                    if box != last:
                        # Its old picture not carried along (drag_left_edge_titled): SWP_NOCOPYBITS.
                        user32.SetWindowPos(handle, 0, box[0], box[1], box[2], box[3], 0x0004 | 0x0010 | 0x0100)
                        place_strips(box, strips or {}, max(2, round(outside * dpi / 96)))
                        last = box
                time.sleep(EDGE_STEP_SECONDS)
        finally:
            if let_go is not None:
                try:
                    let_go(last if last != first else None)
                except Exception:
                    log.warning("a window's new size could not be kept", exc_info=True)
    threading.Thread(target=follow, name="window-edges", daemon=True).start()
    return True


def sized_box(rect: Tuple[int, int, int, int], sides: str, dx: int, dy: int, least_w: int,
              least_h: int) -> Tuple[int, int, int, int]:
    """Where a window (left, top, right, bottom) comes to when `sides` are moved by (dx, dy): (x, y, width, height) -
    never narrower than `least_w` nor lower than `least_h`; "move" moves it whole."""
    left, top, right, bottom = rect
    if sides == "move":
        return left + dx, top + dy, right - left, bottom - top
    if "w" in sides:
        left = min(left + dx, right - least_w)
    if "e" in sides:
        right = max(right + dx, left + least_w)
    if "n" in sides:
        top = min(top + dy, bottom - least_h)
    if "s" in sides:
        bottom = max(bottom + dy, top + least_h)
    return left, top, right - left, bottom - top


def outside_strip_titled(titles: set, strip: int, outside: int, side: str, handle: Optional[int] = None) -> bool:
    """THE EDGE TAKEN ON BOTH SIDES OF ITS LINE, FOR ANY SIDE (as `edge_strip_titled` for the panel's left): the window
    `strip` set just outside `side` ("n", "s", "e", "w") of the agent's window titled one of `titles`, `outside` pixels
    (96 dpi) across - "n" and "s" reaching over the corners - straight above the window in the order of windows.
    False when that window is not shown: the strip is then hidden by its owner. `handle`: the window, looked up once
    already (each look goes through every window)."""
    if _no_windows_here() or sys.platform != "win32" or not strip:
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    handle = handle if handle is not None else _windows_page(set(titles))
    if handle is None or not user32.IsWindowVisible(handle) or user32.IsIconic(handle):
        return False
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    before = None
    try:
        before = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))     # PER_MONITOR_AWARE_V2, for now
        rect = wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(rect))
        try:
            dpi = int(user32.GetDpiForWindow(handle)) or 96
        except Exception:                                  # pragma: no cover - an older Windows
            dpi = 96
        wide = max(2, round(outside * dpi / 96))
        box = strip_boxes((rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top), wide)[side]
        user32.GetWindow.restype = wintypes.HWND
        above = user32.GetWindow(handle, 3)                # GW_HWNDPREV: what is just over the window
        if above == strip:
            after = None
        elif above:
            after = above
        else:
            topmost = user32.GetWindowLongW(handle, -20) & 0x8                  # WS_EX_TOPMOST
            after = wintypes.HWND(-1) if topmost else wintypes.HWND(0)
        flags = 0x0010 | (0x0004 if after is None else 0)  # SWP_NOACTIVATE, SWP_NOZORDER when it is in place
        user32.SetWindowPos(wintypes.HWND(strip), after, box[0], box[1], box[2], box[3], flags)
        return True
    finally:
        if before:
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))


def edge_strip_titled(titles: set, strip: int, outside: int) -> bool:
    """THE EDGE TAKEN ON BOTH SIDES OF ITS LINE (the user, 2026-11-20: "我把鼠标放在白色线的中间，就应该变成缩放的形状"): the
    window `strip` (a handle) set just left of the side panel's left edge, `outside` pixels wide at 96 dpi and as tall
    as it, straight above it in the order of windows - so it covers no other window the panel is under. Measured and
    set in the screen's own pixels, this thread put back as it was after. False when the panel is not shown (put
    away, to its tab, or none): the strip is then hidden by its owner."""
    if _no_windows_here() or sys.platform != "win32" or not strip:
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    handle = _windows_page(set(titles))
    if handle is None or not user32.IsWindowVisible(handle) or user32.IsIconic(handle) or _peeking(handle):
        return False
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    before = None
    try:
        before = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))     # PER_MONITOR_AWARE_V2, for now
        rect = wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(rect))
        try:
            dpi = int(user32.GetDpiForWindow(handle)) or 96
        except Exception:                                  # pragma: no cover - an older Windows
            dpi = 96
        wide = max(2, round(outside * dpi / 96))
        if rect.left - wide < _monitor_box(handle)[0] - 1:
            return False                                   # at its screen's left edge: nothing outside it to take
        user32.GetWindow.restype = wintypes.HWND
        above = user32.GetWindow(handle, 3)                # GW_HWNDPREV: what is just over the panel
        if above == strip:
            after = None                                   # already right over it
        elif above:
            after = above
        else:
            topmost = user32.GetWindowLongW(handle, -20) & 0x8                  # WS_EX_TOPMOST
            after = wintypes.HWND(-1) if topmost else wintypes.HWND(0)
        flags = 0x0010 | (0x0004 if after is None else 0)  # SWP_NOACTIVATE, SWP_NOZORDER when it is in place
        user32.SetWindowPos(wintypes.HWND(strip), after, rect.left - wide, rect.top, wide, rect.bottom - rect.top, flags)
        return True
    finally:
        if before:
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))


def dock_titled(titles: set, width: int, dock: Any) -> bool:
    """THE SIDE PANEL PINNED WHILE IT IS SHOWN (2026-11-16): the agent's window titled one of `titles` put into a
    strip `width` wide (at the screen's scaling) taken for it now, the other windows moved over. False when none is
    shown, or no strip could be taken."""
    if _no_windows_here() or sys.platform != "win32" or dock is None:
        return False
    try:
        import ctypes
        _per_monitor()
        user32 = ctypes.windll.user32
        handle = _windows_page(set(titles))
        if handle is None:
            return False
        try:
            dpi = int(user32.GetDpiForWindow(handle)) or 96
        except Exception:                                  # pragma: no cover - an older Windows
            dpi = 96
        strip = dock.dock(handle, max(200, round(width * dpi / 96)))
        if not strip:
            return False
        left, top, right, bottom = strip
        user32.SetWindowPos(handle, 0, left, top, right - left, bottom - top, 0x0004 | 0x0010 | 0x4000)
        return True
    except Exception:
        log.warning("the side panel could not be pinned", exc_info=True)
    return False


def slide_out_titled(titles: set, dock: Any = None) -> bool:
    """One of the agent's own windows, titled one of `titles`, slid out to the right edge and put
    away - kept, hidden, for `slide_in_titled`; `dock`: its strip of the screen given back after, the
    windows moved for it put back. False when none is shown here."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        handle = _windows_page(set(titles))
        if handle is None:
            return False
        if SLIDE_OUT:
            rect = wintypes.RECT()
            user32.GetWindowRect(handle, ctypes.byref(rect))
            _left, _top, right, _bottom = _work_area(handle)
            width, height = rect.right - rect.left, rect.bottom - rect.top
            _slide(handle, rect.left, max(right, rect.left), rect.top, width, height)
        user32.ShowWindow(handle, 0)                       # SW_HIDE - at once
        if dock is not None:
            dock.undock()                                  # then the others back as they were
        return True
    except Exception:
        log.warning("the window could not be slid out", exc_info=True)
    return False


def _windows_of(pid: int) -> List[int]:
    """The browser windows - framed, not its small hidden ones - of the process `pid`, shown or not."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found: List[int] = []
    call = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def look(handle: int, _extra: int) -> bool:
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value == pid:
            kind = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(handle, kind, 64)
            style = user32.GetWindowLongW(handle, -16)                 # GWL_STYLE
            if kind.value == BROWSER_WINDOW and style & 0x00C00000:   # WS_CAPTION
                found.append(handle)
        return True
    user32.EnumWindows(call(look), 0)
    return found


#: Where the side window is made: off every screen - Chrome keeps it there (measured 2026-11-13: at
#: -32768), so nothing of it is seen until it is slid in.
OFF_SCREEN = (-32000, 0)
#: A browser on a new profile can take this long before its window is titled (measured 2026-11-13: over
#: 15 s): waited for, to be slid in - pressed again after, it is slid in still (`slide_in_titled`).
SIDE_OPENING_SECONDS = 45.0


def _cursor_work_area() -> Tuple[Tuple[int, int, int, int], int]:
    """The work area of the screen the pointer is on - where the avatar was just pressed - and its
    dots per inch, in pixels (this thread made per-monitor aware first)."""
    import ctypes
    from ctypes import wintypes

    class _MonitorInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    user32 = ctypes.windll.user32
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    monitor = user32.MonitorFromPoint(point, 2)              # MONITOR_DEFAULTTONEAREST
    info = _MonitorInfo()
    info.cbSize = ctypes.sizeof(_MonitorInfo)
    user32.GetMonitorInfoW(monitor, ctypes.byref(info))
    dpi_x, dpi_y = wintypes.UINT(96), wintypes.UINT(96)
    try:
        ctypes.windll.shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
    except Exception:                                        # pragma: no cover - an older Windows
        pass
    work = info.rcWork
    return (work.left, work.top, work.right, work.bottom), int(dpi_x.value or 96)


def open_side_window(url: str, profile: Path, size: Tuple[int, int], titles: Optional[set] = None) -> bool:
    """`url` in a window of its own DOWN THE RIGHT SIDE, slid in - made off every screen and only then
    put there (the user, 2026-11-13: "你现在windows上要先在左边跳一下，才会在右边": the browser drew it
    where it likes, and the page moved it only once it had loaded). `size[0]` wide at the screen's
    scaling, as tall as its work area. False where none can be opened here."""
    if sys.platform != "win32" or _no_windows_here():
        return open_window(url, profile, size)
    program = browser()
    if program is None:
        return False
    try:
        import ctypes
        Path(profile).mkdir(parents=True, exist_ok=True)
        started = subprocess.Popen(
            command(program, url, Path(profile), size, OFF_SCREEN), close_fds=True,
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        log.warning("could not open %s in a window of its own", program, exc_info=True)
        return False

    place_side_window(size, titles, started.pid)
    return True


def place_side_window(size: Tuple[int, int], titles: Optional[set], pid: int = 0, dock: Any = None,
                      activate: bool = True) -> None:
    """The side window, once it is there off every screen - the process's own (`pid`), or one by its title
    - put at the right edge as tall as the work area and slid in; `dock`: into the strip taken for it, the
    other windows moved over (dock.py); `activate` False: the keys left where the user types. In its own thread."""
    import ctypes

    def place() -> None:
        try:
            placing()
        except Exception:                                     # said: the window would stay off every screen
            log.warning("the side window could not be put on the screen", exc_info=True)

    def placing() -> None:
        user32 = ctypes.windll.user32
        try:                                                  # in pixels, whatever the scaling
            user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))   # PER_MONITOR_AWARE_V2
        except Exception:                                     # pragma: no cover - an older Windows
            pass
        (left, top, right, bottom), dpi = _cursor_work_area()
        width, height = round(size[0] * dpi / 96), bottom - top
        end = time.monotonic() + SIDE_OPENING_SECONDS
        while time.monotonic() < end:
            # ITS OWN, OR - HANDED TO THE BROWSER ALREADY RUNNING ON THAT PROFILE, OR OPENED BY THE PANEL'S HOST -
            # ONE BY ITS TITLE STILL OFF EVERY SCREEN (2026-11-13: the window made off the screens and never
            # brought in).
            found = list(_windows_of(pid)) if pid else []
            titled = _windows_page(set(titles), hidden=False) if titles else None
            if titled is not None and _off_every_screen(titled) and titled not in found:
                found.append(titled)
            for handle in found:
                if not user32.IsWindowVisible(handle):
                    continue
                strip = dock.dock(handle, width) if dock is not None else None
                if strip:                                     # in one step, as the others move over
                    _left, top, right, bottom = strip
                    user32.SetWindowPos(handle, 0, _left, top, right - _left, bottom - top, 0x0004 | 0x0010)
                else:
                    user32.SetWindowPos(handle, 0, right, top, width, height, 0x0004 | 0x0010)
                    _slide(handle, right, right - width, top, width, height)
                if activate:
                    user32.SetForegroundWindow(handle)
                return
            time.sleep(0.005)
    threading.Thread(target=place, name="side-window", daemon=True).start()


def open_hosted_side_window(host: object, url: str, size: Tuple[int, int], title: str,
                            titles: Optional[set] = None, dock: Any = None, activate: bool = True) -> bool:
    """THE SIDE PANEL IN WEBVIEW2 (panel_host.py): opened by the host off every screen, then slid in as the
    browser's was (`dock`: into its strip of the screen). False when the host cannot - for the browser's
    way."""
    if sys.platform != "win32" or _no_windows_here() or host is None:
        return False
    try:
        if not host.open(url, title, size[0], size[1], OFF_SCREEN[0], OFF_SCREEN[1]):  # type: ignore[attr-defined]
            return False
    except Exception:
        log.info("the side panel's host could not open it", exc_info=True)
        return False
    place_side_window(size, titles or {title}, dock=dock, **({} if activate else {"activate": False}))
    return True


def close_titled(titles: set) -> int:
    """Each of the agent's own windows titled one of `titles` - shown or put away - asked to close."""
    if _no_windows_here() or sys.platform != "win32":
        return 0
    closed = 0
    try:
        import ctypes
        user32 = ctypes.windll.user32
        for _ in range(3):
            handle = _windows_page(set(titles), hidden=True)
            if handle is None:
                break
            user32.PostMessageW(handle, 0x0010, 0, 0)     # WM_CLOSE
            closed += 1
            end = time.monotonic() + 2.0
            while time.monotonic() < end and _windows_page(set(titles), hidden=True) == handle:
                time.sleep(0.05)
    except Exception:
        log.debug("the window could not be closed", exc_info=True)
    return closed


def rect_titled(titles: set) -> Optional[Tuple[int, int, int, int]]:
    """Where one of the agent's own windows titled one of `titles` is, shown or hidden: (x, y, width, height) in the
    screen's pixels - None when there is none."""
    if _no_windows_here() or sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        _per_monitor()
        handle = _windows_page(set(titles), hidden=True)
        if handle is None:
            return None
        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(handle, ctypes.byref(rect))
        return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
    except Exception:
        return None


def work_area_titled(titles: set) -> Optional[Tuple[int, int, int, int]]:
    """(left, top, right, bottom) of the work area of the screen one of the agent's windows titled `titles` is on (the
    taskbar left out) - None when there is no such window."""
    if _no_windows_here() or sys.platform != "win32":
        return None
    try:
        _per_monitor()
        handle = _windows_page(set(titles), hidden=True)
        return None if handle is None else _work_area(handle)
    except Exception:
        return None


def on_a_screen(box: Tuple[int, int, int, int]) -> bool:
    """Whether a window at (x, y, width, height) would be on one of the screens - its top part at least."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        x, y, w, _h = (int(one) for one in box)
        rect = wintypes.RECT(x, y, x + w, y + 40)
        return bool(ctypes.windll.user32.MonitorFromRect(ctypes.byref(rect), 0))     # MONITOR_DEFAULTTONULL
    except Exception:
        return False


def show_titled_at(titles: set, owner_titles: set, box: Tuple[int, int, int, int]) -> bool:
    """A window of the agent's own titled one of `titles` (made hidden by the panel's host) shown at `box` - (x, y,
    width, height) in the screen's pixels - owned by the panel's window titled one of `owner_titles` (above it, as it
    is), never taking the keys. No `owner_titles`: a window of its own among the others, never over them all (the chat's
    window - the user, 2026-12-06: "这个chat panel弹开之后，不能正常操作其它屏幕"), brought to their front. Whether it
    was."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        _per_monitor()
        user32 = ctypes.windll.user32
        handle = _windows_page(set(titles), hidden=True)
        if handle is None:
            return False
        owner = _windows_page(set(owner_titles), hidden=True) if owner_titles else None
        topmost = False
        after = 0                                                                            # HWND_TOP
        if owner is not None and owner != handle:
            user32.SetWindowLongPtrW(ctypes.c_void_p(handle), -8, ctypes.c_void_p(owner))     # GWLP_HWNDPARENT
            topmost = bool(user32.GetWindowLongW(owner, -20) & 0x8)                          # WS_EX_TOPMOST
            after = -1 if topmost else 0
        elif not owner_titles:
            user32.SetWindowLongPtrW(ctypes.c_void_p(handle), -8, ctypes.c_void_p(0))        # owned by none
            # NEVER TOPMOST, YET IN FRONT OF THE OTHERS: HWND_NOTOPMOST does nothing to a window not topmost already -
            # one shown, covered since, was left under (2026-12-09); its topmost mark taken off, then HWND_TOP.
            if user32.GetWindowLongW(handle, -20) & 0x8:                                    # WS_EX_TOPMOST
                user32.SetWindowPos(ctypes.c_void_p(handle), ctypes.c_void_p(-2), 0, 0, 0, 0,
                                    0x0001 | 0x0002 | 0x0010)                                # NOSIZE, NOMOVE, NOACTIVATE
            after = 0                                                                        # HWND_TOP
            # ON THE TASKBAR, AND IN ALT+TAB (the user, 2026-12-06: "任务栏有自己的图标"): an application's window, not
            # the tool window the panel's host makes every window of its (panel_host.off_the_taskbar).
            style = user32.GetWindowLongW(handle, -20)                                       # GWL_EXSTYLE
            wanted = (style | 0x00040000) & ~0x00000080                                      # APPWINDOW, not TOOLWINDOW
            if wanted != style:
                user32.SetWindowLongW(handle, -20, wanted)
                if user32.IsWindowVisible(handle):
                    user32.ShowWindow(handle, 0)              # SW_HIDE: the taskbar reads it again when it shows
        x, y, w, h = (int(one) for one in box)
        user32.SetWindowPos(ctypes.c_void_p(handle), ctypes.c_void_p(after), x, y, w, h, 0x0010)
        # ShowWindow, not SetWindowPos's SHOWWINDOW: the host's form is told it is shown, so its page draws
        # (drawer_apart_titled, 2026-11-24 - "白色空的").
        user32.ShowWindow(handle, 4)                                       # SW_SHOWNOACTIVATE
        return True
    except Exception:
        log.warning("a window of the agent's could not be shown where it was asked", exc_info=True)
    return False


def move_titled(titles: set, x: int, y: int, width: Optional[int] = None, height: Optional[int] = None) -> bool:
    """A window of the agent's own titled one of `titles` moved to (x, y) on the screen, in its pixels - and made
    width x height when they are given; its place among the windows and the keys left as they are. Whether it was."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        _per_monitor()
        handle = _windows_page(set(titles), hidden=True)
        if handle is None:
            return False
        sized = width is not None and height is not None
        ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(handle), 0, int(x), int(y),
                                          int(width) if sized else 0, int(height) if sized else 0,
                                          (0 if sized else 0x0001) | 0x0004 | 0x0010)     # (NOSIZE,) NOZORDER, NOACTIVATE
        return True
    except Exception:
        return False


def dpi_titled(titles: set) -> int:
    """The scaling of the screen a window of the agent's is on, as dots an inch (96: none)."""
    if _no_windows_here() or sys.platform != "win32":
        return 96
    try:
        import ctypes
        handle = _windows_page(set(titles), hidden=True)
        return int(ctypes.windll.user32.GetDpiForWindow(handle)) or 96 if handle is not None else 96
    except Exception:
        return 96


def shown_titled(titles: set) -> bool:
    """Whether one of the agent's own windows titled one of `titles` is shown (not put away - to its tab neither)."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        handle = _windows_page(set(titles))
        return handle is not None and not ctypes.windll.user32.IsIconic(handle) and not _peeking(handle)
    except Exception:
        return False


def close_the_page() -> int:
    """THE PAGE'S WINDOW CLOSED WITH THE AGENT (the user, 2026-11-09: "agent关闭之后，自动把overview
    panel也关了"): every window of it - the app window titled the page's own name alone, never a tab
    of the user's browser - asked to close as its own close button would. How many."""
    if _no_windows_here() or sys.platform != "win32":
        return 0
    closed = 0
    try:
        import ctypes
        user32 = ctypes.windll.user32
        for _ in range(5):                       # one at a time: each found, then the next
            handle = _windows_page()
            if handle is None:
                break
            user32.PostMessageW(handle, 0x0010, 0, 0)   # WM_CLOSE
            closed += 1
            end = time.monotonic() + 2.0
            while time.monotonic() < end and _windows_page() == handle:
                time.sleep(0.05)
    except Exception:
        log.debug("the page's window could not be closed", exc_info=True)
    return closed


def wait_for_the_page() -> None:
    """Until the window just asked for is there, or it is not coming."""
    if _no_windows_here():
        return
    seen = sys.platform == "win32"
    end = time.monotonic() + (OPENING_SECONDS if seen else UNSEEN_SECONDS)
    while time.monotonic() < end:
        try:
            if seen and _windows_page() is not None:
                return
        except Exception:
            log.debug("the page's window could not be looked for", exc_info=True)
            return
        time.sleep(0.2)


def open_the_page(url: str, profile: Path) -> bool:
    """`url` in the page's window; False where no browser here can make one."""
    if _no_windows_here():
        return False
    program = browser()
    if program is None:
        return False
    try:
        Path(profile).mkdir(parents=True, exist_ok=True)
        flags = 0
        if sys.platform == "win32":
            flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
                     | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        # MAXIMIZED (the user, 2026-12-15: "打开的时候默认全屏" - "我说的就是最大化"; then "好像是先打开，然后变得最大化的"):
        # the place the browser kept for it from the last time said maximized first - it opens as that says, over
        # the flag - then asked of the browser, and made so once the window is there (`maximize_the_page`). The size
        # it is first shown at, before it is maximized, the room's own too - kept or asked here: nothing to see grow.
        room = _room_in_dips()
        kept_maximized(Path(profile), room)
        size, position = PAGE_SIZE, None
        if room and room[2] - room[0] > 200 and room[3] - room[1] > 200:
            size, position = (room[2] - room[0], room[3] - room[1]), (room[0], room[1])
        subprocess.Popen(command(program, url, Path(profile), size, position) + ["--start-maximized"], close_fds=True,
                         creationflags=flags, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        log.warning("could not open the page in a window of its own", exc_info=True)
        return False


def _room_in_dips() -> Optional[Tuple[int, int, int, int]]:
    """The room for windows of the screen the pointer is on (`_cursor_work_area`), in the browser's own units - its
    pixels at 96 dots per inch: what it keeps a window's place in. None where it cannot be told."""
    if sys.platform != "win32":
        return None
    import ctypes
    user32 = ctypes.windll.user32
    before = None
    try:
        user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        before = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))     # PER_MONITOR_AWARE_V2
        (left, top, right, bottom), dpi = _cursor_work_area()
    except Exception:
        log.debug("the room for windows could not be told", exc_info=True)
        return None
    finally:
        if before:
            try:
                user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))
            except Exception:
                pass
    scale = 96.0 / max(1, dpi)
    return tuple(int(round(one * scale)) for one in (left, top, right, bottom))


def kept_maximized(profile: Path, room: Optional[Tuple[int, int, int, int]] = None) -> bool:
    """THE PAGE'S PROFILE'S KEPT PLACE SAID MAXIMIZED, AND AS LARGE AS THE ROOM (Chrome's and Edge's "Preferences":
    browser.app_window_placement, one an app address, and browser.window_placement). The browser shows the window at
    its kept size first and maximizes it after (the user, 2026-12-15: "好像是先打开，然后变得最大化的" - 1940 pixels wide
    on a room of 1448, then maximized 141 ms later): with that size the room's own (`room`, in the browser's units -
    `_room_in_dips` when not given), what comes first is already where it ends, its frame aside. Its own profile alone,
    while no window of it is open (the browser writes the file as it goes). Whether anything was changed."""
    path = Path(profile) / "Default" / "Preferences"
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    browser_part = kept.get("browser") if isinstance(kept, dict) else None
    if not isinstance(browser_part, dict):
        return False
    room = room or _room_in_dips()
    wanted: Dict[str, Any] = {"maximized": True}
    if room and room[2] - room[0] > 200 and room[3] - room[1] > 200:
        wanted.update(left=room[0], top=room[1], right=room[2], bottom=room[3], work_area_left=room[0],
                      work_area_top=room[1], work_area_right=room[2], work_area_bottom=room[3])
    changed = []

    def said(place: Any, depth: int = 0) -> None:
        if not isinstance(place, dict) or depth > 6:
            return
        if "maximized" in place and "left" in place:
            if any(place.get(key) != value for key, value in wanted.items()):
                place.update(wanted)
                changed.append(1)
            return
        for name, inner in place.items():
            if name != "DevToolsApp":
                said(inner, depth + 1)
    said(browser_part.get("app_window_placement"))
    said({"one": browser_part.get("window_placement")})
    if not changed:
        return False
    try:
        from ..common.atomic import replace_atomically
        made = path.with_name(path.name + ".agent-new")
        made.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
        replace_atomically(made, path)
        return True
    except Exception:
        log.debug("the page's kept place could not be said maximized", exc_info=True)
        return False


def maximize_the_page() -> bool:
    """THE PAGE'S WINDOW JUST OPENED, MAXIMIZED - Windows: it fills the room for windows, which the side panel's own
    strip is not part of while it is pinned (it holds that strip as the screen's edge), so nothing of it is under
    the panel. Only as it is opened - brought back, it stays as the user left it. Whether it was."""
    if _no_windows_here() or sys.platform != "win32":
        return False
    try:
        import ctypes
        handle = _windows_page()
        if handle is None:
            return False
        ctypes.windll.user32.ShowWindow(handle, 3)    # SW_MAXIMIZE
        return True
    except Exception:
        log.debug("the page's window could not be maximized", exc_info=True)
        return False


#: A PANEL OF THE AGENT'S OWN (the user, 2026-11-02): where the process that
#: opens the box has one - on a Mac, the desktop's (ui/mac_panel.py, made on
#: its main thread) - `opener(url, size)` opens it and says True.
_native_opener: Optional[Callable[[str, Tuple[int, int]], bool]] = None


def set_native_opener(opener: Optional[Callable[[str, Tuple[int, int]], bool]]) -> None:
    global _native_opener
    _native_opener = opener


def open_page(url: str, profile: Path, size: Tuple[int, int] = SIZE) -> None:
    """In a window of its own where one can be opened - a panel of the
    agent's own on a Mac, a browser's app window on Windows - else in the
    browser."""
    opener = _native_opener
    if opener is not None:
        try:
            if opener(url, size):
                return
        except Exception:
            log.warning("no panel of its own for %s", url, exc_info=True)
    if not open_window(url, profile, size):
        import webbrowser
        webbrowser.open(url)


__all__ = ["browser", "command", "open_window", "open_page", "set_native_opener", "SIZE",
           "PROFILE", "close_the_page", "maximize_the_page"]
