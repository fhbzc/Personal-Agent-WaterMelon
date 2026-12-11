"""THE SCREENS AND WHERE THE AGENT WORKS ON THEM (the user, 2026-11-29: "不同的屏幕size可能不一样，你需要考虑这点吗（特别是，
如果一开始操作屏幕的时候是在大屏幕上，然后用户突然切到小屏幕上了）"; Mac's second screen: "可以的").

- THE LAYOUT (`layout`): every screen - where it is and how big, in the system's own units - and a signature of it all
  (`signature`). Taken with each picture and each list of a window's elements; before a step on the screen it is taken
  again, and a change (a screen plugged in or out, a lid closed, a resolution changed) stops the step: what was seen is
  of another screen now (agent/screen_control.py).
- WHERE THE AGENT WORKS (`area`): on Windows the whole desktop, every screen together - what its pictures (all screens)
  and its clicks (the virtual desktop) both span. On a Mac the screen the window in front is on - its picture and its
  clicks both that screen's - where before it was the main screen alone, and a window on a second screen could be
  neither seen nor reached.
- ONE MEASURE: places are shares of the area (0..1 across, 0..1 down), worked out when they are used from the screens
  as they are then (`share`, `point`). On Windows, read with this thread per-monitor DPI aware (`physical`), so that a
  window's elements, the desktop's size and the pictures (physical pixels) agree on screens scaled differently.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import sys
from typing import Any, Dict, Iterator, List, Optional, Tuple

log = logging.getLogger(__name__)

Box = Tuple[float, float, float, float]          # left, top, width, height


@contextlib.contextmanager
def physical() -> Iterator[None]:
    """On Windows, this thread per-monitor DPI aware for the while: coordinates in physical pixels, as the pictures."""
    if sys.platform != "win32":
        yield
        return
    import ctypes
    user32 = ctypes.windll.user32
    before = None
    try:
        user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        before = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))      # PER_MONITOR_AWARE_V2
    except Exception:
        before = None
    try:
        yield
    finally:
        if before:
            try:
                user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))
            except Exception:
                pass


def _windows_screens() -> List[Box]:
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found: List[Box] = []
    PROC = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                              wintypes.LPARAM)

    def each(_monitor, _dc, rect, _data):
        r = rect.contents
        found.append((float(r.left), float(r.top), float(r.right - r.left), float(r.bottom - r.top)))
        return 1
    with physical():
        user32.EnumDisplayMonitors(None, None, PROC(each), 0)
    return found


def _mac_screens() -> List[Tuple[int, Box]]:
    import Quartz
    error, ids, count = Quartz.CGGetActiveDisplayList(16, None, None)
    out = []
    for one in list(ids or [])[:int(count or 0)]:
        rect = Quartz.CGDisplayBounds(one)
        out.append((int(one), (float(rect.origin.x), float(rect.origin.y), float(rect.size.width),
                               float(rect.size.height))))
    return out


def screens() -> List[Box]:
    """Every screen, in the system's own units (Windows: physical pixels; a Mac: points)."""
    try:
        if sys.platform == "win32":
            return _windows_screens()
        if sys.platform == "darwin":
            return [box for _id, box in _mac_screens()]
    except Exception:
        log.debug("the screens could not be read", exc_info=True)
    return []


def signature(found: Optional[List[Box]] = None) -> str:
    """The layout, in a word: changed when a screen is added or taken away, moved or resized."""
    found = screens() if found is None else found
    return hashlib.sha256(json.dumps(sorted([round(v) for v in one] for one in found)).encode()).hexdigest()[:16]


def _windows_desktop() -> Box:
    import ctypes
    with physical():
        metric = ctypes.windll.user32.GetSystemMetrics
        return (float(metric(76)), float(metric(77)), float(max(1, metric(78))), float(max(1, metric(79))))


def _mac_front_window_box() -> Optional[Tuple[float, float, float, float]]:
    """The front window of the program in front (left, top, right, bottom in points) - the first of its windows on the
    screen, from the front."""
    import os
    import Quartz
    from AppKit import NSWorkspace
    from .screen_picture import mac_windows
    front = NSWorkspace.sharedWorkspace().frontmostApplication()
    infos = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID)
    pid = int(front.processIdentifier()) if front is not None else -1
    for one in infos or []:
        if int(one.get("kCGWindowOwnerPID") or -2) == pid and int(one.get("kCGWindowLayer") or 0) == 0:
            for window in mac_windows([one], os.getpid()):
                return window["box"]
    return None


def area(mac_display: Optional[int] = None) -> Dict[str, Any]:
    """WHERE THE AGENT WORKS NOW: {"box": (left, top, width, height), "display": a Mac's display id or None, "signature"}.
    Windows: the whole desktop. A Mac: the screen `mac_display` names, else the one the window in front is on, else the
    main screen."""
    found = screens()
    if sys.platform == "win32":
        try:
            return {"box": _windows_desktop(), "display": None, "signature": signature(found)}
        except Exception:
            log.debug("the desktop's size could not be read", exc_info=True)
    if sys.platform == "darwin":
        try:
            listed = _mac_screens()
            chosen = next(((ident, box) for ident, box in listed if ident == mac_display), None)
            if chosen is None:
                window = _mac_front_window_box()
                if window:
                    middle = ((window[0] + window[2]) / 2, (window[1] + window[3]) / 2)
                    chosen = next(((ident, box) for ident, box in listed
                                   if box[0] <= middle[0] < box[0] + box[2] and box[1] <= middle[1] < box[1] + box[3]),
                                  None)
            if chosen is None:
                import Quartz
                main = int(Quartz.CGMainDisplayID())
                chosen = next(((ident, box) for ident, box in listed if ident == main), listed[0] if listed else None)
            if chosen is not None:
                return {"box": chosen[1], "display": chosen[0], "signature": signature([b for _i, b in listed])}
        except Exception:
            log.debug("the screen to work on could not be found", exc_info=True)
    return {"box": (0.0, 0.0, 1.0, 1.0), "display": None, "signature": signature(found)}


def mac_screen_of(title: str) -> Optional[Dict[str, Any]]:
    """THE MAC SCREEN THE USER'S WINDOW IS ON - the one of that title, else their front one (this application's own left
    out), as the chat's picture finds it (macos.py user_screen_image): {"box", "display", "main"}; None off a Mac or when
    it cannot be told."""
    if sys.platform != "darwin":
        return None
    try:
        import os
        import Quartz
        from .screen_picture import mac_windows, the_window_meant
        infos = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID)
        meant = the_window_meant(mac_windows(infos, os.getpid()), title)
        listed = _mac_screens()
        main = int(Quartz.CGMainDisplayID())
        if meant is None or not listed:
            return None
        box = meant["box"]
        middle = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        for ident, screen in listed:
            if screen[0] <= middle[0] < screen[0] + screen[2] and screen[1] <= middle[1] < screen[1] + screen[3]:
                return {"box": screen, "display": ident, "main": ident == main}
    except Exception:
        log.debug("the user's screen could not be told", exc_info=True)
    return None


def windows_screen_of(handle: int) -> Optional[Dict[str, Any]]:
    """THE WINDOWS SCREEN A WINDOW IS ON (the user, 2026-11-29: the screen marked up on every screen - "你也改吧"):
    {"here": (left, top, width, height) in the CALLING THREAD's own units - where a window of its own is put (Tk's) -,
    "pixels": (left, top, right, bottom) in physical pixels - what is pictured -, "primary"}; None off Windows or when
    it cannot be told."""
    if sys.platform != "win32" or not handle:
        return None
    import ctypes
    from ctypes import wintypes

    class INFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]
    user32 = ctypes.windll.user32
    user32.MonitorFromWindow.restype = ctypes.c_void_p

    def info() -> Optional[INFO]:
        monitor = user32.MonitorFromWindow(wintypes.HWND(int(handle)), 2)        # MONITOR_DEFAULTTONEAREST
        if not monitor:
            return None
        said = INFO()
        said.cbSize = ctypes.sizeof(INFO)
        return said if user32.GetMonitorInfoW(ctypes.c_void_p(monitor), ctypes.byref(said)) else None
    try:
        here = info()
        with physical():
            pixels = info()
    except Exception:
        log.debug("a window's screen could not be told", exc_info=True)
        return None
    if here is None or pixels is None:
        return None
    r, p = here.rcMonitor, pixels.rcMonitor
    return {"here": (int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top)),
            "pixels": (int(p.left), int(p.top), int(p.right), int(p.bottom)), "primary": bool(here.dwFlags & 1)}


def share(x: float, y: float, box: Box) -> Tuple[float, float]:
    """A point (the system's units) as shares of the area - clamped to it."""
    left, top, wide, high = box
    return (min(1.0, max(0.0, (x - left) / max(1.0, wide))), min(1.0, max(0.0, (y - top) / max(1.0, high))))


def point(fx: float, fy: float, box: Box) -> Tuple[float, float]:
    """Shares of the area as a point in the system's units."""
    left, top, wide, high = box
    return left + min(1.0, max(0.0, fx)) * wide, top + min(1.0, max(0.0, fy)) * high


def picture_of(where: Dict[str, Any]) -> Optional[Any]:
    """THE AREA, PICTURED: Windows - every screen (Pillow, physical pixels); a Mac - that screen alone (its display's
    own image, Retina pixels). None when it cannot be."""
    try:
        if sys.platform == "win32":
            from PIL import ImageGrab
            return ImageGrab.grab(all_screens=True)
        if sys.platform == "darwin" and where.get("display") is not None:
            import Quartz
            from PIL import Image
            image = Quartz.CGDisplayCreateImage(int(where["display"]))
            if image is None:
                return None
            wide, high = Quartz.CGImageGetWidth(image), Quartz.CGImageGetHeight(image)
            row = Quartz.CGImageGetBytesPerRow(image)
            data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(image))
            return Image.frombuffer("RGBA", (wide, high), bytes(data), "raw", "BGRA", row, 1).convert("RGB")
        from PIL import ImageGrab
        return ImageGrab.grab()
    except Exception:
        log.info("the screen could not be pictured", exc_info=True)
        return None


__all__ = ["area", "screens", "signature", "share", "point", "picture_of", "physical"]
