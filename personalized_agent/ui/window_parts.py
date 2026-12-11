"""THE PARTS THE AGENT'S SMALL WINDOWS SHARE - the notification bubbles: their colours, links pressed in their words, where one stands beside the avatar and the part of
the screen it may use, the pointers of the edges they are sized by, their slim scroll bar.

(Kept from the chat bubble beside the avatar, gone 2026-11-23 - the chat is the side panel's now.)
"""

from __future__ import annotations

import itertools
import re
import sys
import threading
import tkinter as tk
import webbrowser
from typing import Any, List, Optional, Tuple

#: Its colours - the quiet notification bubble's.
LOOK = {"outline": "#313133", "bg": "#181819", "ink": "#ffffff", "muted": "#94979d",
        "dot": "#4b91ff", "field": "#313133", "field_line": "#48484b", "you": "#9fc3ff",
        "primary": "#4b91ff",
        "primary_hover": "#6aa5ff", "on_primary": "#ffffff", "select": "#2d4a7a",
        "fast": "#8ab4ff", "slow": "#ff8f85", "link": "#6aa5ff"}

#: A LINK IN A REPLY (a classmate's, 2026-11-05: `[words](address)` as it was written, not to be
#: pressed): as a model writes one, or an address alone. Web pages only; what ends a sentence is
#: not part of an address. WITHOUT ITS https:// (the user, 2026-11-06: a call's
#: "meet.google.com/ruv-..." in a notification): a site's name, of the endings sites have, with a
#: path after it, so that a file's name or a mail address is not taken for one.
LINK = re.compile(r"\[([^\]\n]+)\]\((https?://(?:[^\s()]|\([^\s()]*\))+)\)"
                  r"|(https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+)"
                  r"|(?<![\w@./\-])((?:[a-z0-9\-]+\.)+(?:com|org|net|edu|gov|io|ai|co|us|uk|cn|app|dev)"
                  r"/[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+)", re.IGNORECASE)
#: Each link's own mark, in whatever box it is written.
_LINKS = itertools.count(1)


def links_in(text: str) -> List[Tuple[str, str]]:
    """The text in order, as (words, address): "" where they are not a link."""
    parts: List[Tuple[str, str]] = []
    at = 0
    for found in LINK.finditer(text):
        address = found.group(2) or found.group(3) or found.group(4)
        words = found.group(1) or ""
        left = ""
        if not words:
            bare = address.rstrip(".,;:!?'")
            if bare.endswith(")") and "(" not in bare:
                bare = bare[:-1]
            address, left, words = bare, address[len(bare):], bare
        if found.start() > at:
            parts.append((text[at:found.start()], ""))
        parts.append((words, "https://" + address if found.group(4) else address))
        if left:
            parts.append((left, ""))
        at = found.end()
    if at < len(text):
        parts.append((text[at:], ""))
    return parts


def open_link(said: Any, address: str) -> None:
    """Not at the end of selecting words. Off this thread: a browser can take its time."""
    if not said.tag_ranges("sel"):
        threading.Thread(target=webbrowser.open, args=(address,), daemon=True,
                         name="open-a-link").start()


def write_links(said: Any, at: str, text: str, tags: Tuple[str, ...], ink: str,
                cursor: str = "xterm") -> None:
    """Words at `at` in a Text, what is a link in them pressed to open it. `cursor`: the box's own."""
    said.mark_set("writing", at)
    for words, address in links_in(text):
        if not address:
            said.insert("writing", words, tags)
            continue
        link = f"link{next(_LINKS)}"
        said.tag_configure(link, foreground=ink, underline=True)
        said.tag_bind(link, "<ButtonRelease-1>", lambda _e, one=address: open_link(said, one))
        said.tag_bind(link, "<Enter>", lambda _e: said.configure(cursor="hand2"))
        said.tag_bind(link, "<Leave>", lambda _e: said.configure(cursor=cursor))
        said.insert("writing", words, (*tags, link))
    said.mark_unset("writing")


#: The pointer over each edge and corner.
#: AT THE CORNERS, THE SYSTEM'S OWN DIAGONAL POINTER (the user, 2026-11-09: "左下角右下角那个为什么不用和
#: 其他边框拉动大小一样的鼠标"): on Windows the X corner cursors were brackets, unlike any window's.
_NW_SE, _NE_SW = (("size_nw_se", "size_ne_sw") if sys.platform.startswith("win")
                  else ("top_left_corner", "top_right_corner"))
EDGES = {"w": "sb_h_double_arrow", "e": "sb_h_double_arrow", "n": "sb_v_double_arrow",
         "s": "sb_v_double_arrow", "nw": _NW_SE, "ne": _NE_SW,
         "sw": _NE_SW if sys.platform.startswith("win") else "bottom_left_corner",
         "se": _NW_SE if sys.platform.startswith("win") else "bottom_right_corner"}


#: How far from the avatar a bubble stands, and from the screen's edges.
GAP, MARGIN = 8, 10


def beside(avatar: tuple, size: tuple, screen: tuple,
           area: Optional[tuple] = None) -> tuple:
    """WHERE A BUBBLE GOES: beside the avatar (the user, 2026-11-01: "beside
    the logo") - at its left, level with its middle; at its right where the
    left has no room - and on the screen, whatever. `avatar` is (x, y,
    width, height); `size` the bubble's; `screen` the screen's; `area` the
    part of it windows may use (left, top, right, bottom - `work_area`):
    above the taskbar, wherever and however tall it is - else the screen
    less a taskbar's guessed room."""
    ax, ay, aw, ah = avatar
    width, height = size
    sw, sh = screen
    left, top, right, bottom = area or (0, 0, sw, sh - 40)
    x = ax - width - GAP
    if x < left + MARGIN:
        x = ax + aw + GAP                            # no room at its left
    x = max(left + MARGIN, min(x, right - width - MARGIN))
    y = ay + ah // 2 - height // 2
    y = max(top + MARGIN, min(y, bottom - height - MARGIN))
    return int(x), int(y)


def _monitor_work_area(x: int, y: int) -> Optional[tuple]:
    """The part windows may use of the monitor at x, y, or the nearest (Windows)."""
    import ctypes
    from ctypes import wintypes

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    user32 = ctypes.WinDLL("user32")
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
    info = Info()
    info.cbSize = ctypes.sizeof(Info)
    monitor = user32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)    # the nearest
    if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        work = info.rcWork
        if work.right > work.left and work.bottom > work.top:
            return (work.left, work.top, work.right, work.bottom)
    return None


def work_area(widget: Any, at: Optional[tuple] = None) -> Optional[tuple]:
    """The part of the screen windows may use - (left, top, right, bottom),
    the taskbar's room left out - where the system says it (Windows; on a
    Mac the menu bar's and the Dock's, 2026-11-02); None elsewhere, and
    `beside` guesses. `at`: a point on the monitor meant, or a box (x, y, width, height):
    the avatar on a second screen (the user, 2026-11-04: "万一屏幕大小不一样"), what stands
    beside it goes by that one, on Windows; the main one asked for, it was pulled across."""
    if sys.platform == "darwin":
        try:
            import AppKit
            screen = AppKit.NSScreen.screens()[0]
            whole, seen = screen.frame(), screen.visibleFrame()
            # The system counts from the bottom; Tk from the top.
            top = int(whole.size.height - (seen.origin.y + seen.size.height))
            bottom = int(whole.size.height - seen.origin.y)
            left, right = int(seen.origin.x), int(seen.origin.x + seen.size.width)
            if right > left and bottom > top:
                return (left, top, right, bottom)
        except Exception:                                # pragma: no cover - guessed then
            pass
        return None
    if not sys.platform.startswith("win"):
        return None
    try:
        if at:
            found = _monitor_work_area(at[0] + (at[2] // 2 if len(at) == 4 else 0),
                                       at[1] + (at[3] // 2 if len(at) == 4 else 0))
            if found:
                return found
        import ctypes
        from ctypes import wintypes
        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
            if rect.right > rect.left and rect.bottom > rect.top:
                return (rect.left, rect.top, rect.right, rect.bottom)
    except Exception:                                    # pragma: no cover - guessed then
        pass
    return None


class ScrollBar:
    """A slim bar in the bubble's own colours (a system scrollbar is grey on
    Windows, whatever the card): a thumb that says how much of what was said
    is in view and where, dragged or clicked on - drawn only while what was
    said does not all fit. Its place is always kept: a bar packed and taken
    away as the text scrolls changes the text's width, which scrolls it
    again - round and round (measured: the bubble hung).

    `wide` is the strip that takes the mouse and `thumb` what is drawn, at its right: what is drawn
    can be narrower than what can be pressed (the user, 2026-11-06: a notification's could not be
    hit, 8 pixels between two margins that take nothing)."""

    WIDE = 8

    def __init__(self, parent: Any, wide: int = WIDE, thumb: int = WIDE, bg: str = "",
                 ink: str = "", hot: str = "") -> None:
        self.wide, self.thumb = wide, thumb
        self.ink = ink or LOOK["outline"]
        self.hot = hot or self.ink
        self._over = False
        # height: a Canvas asks for seven centimetres of its own unless told, and that is what took
        # the room of the box to write in.
        self.canvas = tk.Canvas(parent, width=wide, height=1, bg=bg or LOOK["bg"], highlightthickness=0,
                                bd=0, cursor="arrow")
        self.view = (0.0, 1.0)
        self.text: Any = None
        self._grabbed: Optional[tuple] = None
        self.canvas.bind("<Configure>", lambda _e: self._draw())
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", lambda _e: setattr(self, "_grabbed", None))
        self.canvas.bind("<Enter>", lambda _e: self._hover(True))
        self.canvas.bind("<Leave>", lambda _e: self._hover(False))

    def _hover(self, over: bool) -> None:
        self._over = over
        self._draw()

    def scrolls(self, text: Any) -> None:
        self.text = text
        self.canvas.pack(side="right", fill="y", padx=(max(0, 6 - (self.wide - self.thumb)), 0))

    def shown(self, first: Any, last: Any) -> None:
        """The text's yscrollcommand: where the view is."""
        self.view = (float(first), float(last))
        self._draw()

    @property
    def wanted(self) -> bool:
        """Whether what was said does not all fit."""
        return self.view[0] > 0.0 or self.view[1] < 1.0

    def _thumb(self) -> tuple:
        high = max(1, self.canvas.winfo_height())
        top, bottom = self.view[0] * high, self.view[1] * high
        if bottom - top < 24:                    # never too small to take hold of
            middle = (top + bottom) / 2
            top, bottom = max(0, middle - 12), min(high, middle + 12)
        return top, bottom, high

    def _draw(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        if not self.wanted:
            return
        top, bottom, _high = self._thumb()
        end, at = self.thumb / 2, self.wide - self.thumb / 2
        canvas.create_line(at, top + end, at, bottom - end, width=self.thumb - 2, capstyle="round",
                           fill=self.hot if self._over else self.ink)

    def _press(self, event: Any) -> None:
        if not self.wanted:
            return
        top, bottom, high = self._thumb()
        if top <= event.y <= bottom:
            self._grabbed = (event.y, self.view[0])
        elif self.text is not None:              # beside the thumb: a page that way
            self.text.yview_scroll(-1 if event.y < top else 1, "pages")

    def _drag(self, event: Any) -> None:
        if self._grabbed is None or self.text is None:
            return
        high = max(1, self.canvas.winfo_height())
        start_y, start_first = self._grabbed
        self.text.yview_moveto(max(0.0, start_first + (event.y - start_y) / high))


__all__ = ["LOOK", "LINK", "links_in", "open_link", "write_links", "EDGES",
           "beside", "work_area", "ScrollBar"]
