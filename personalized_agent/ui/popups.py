"""THE APPLICATION'S POPUPS - AN ACHIEVEMENT MET AND THE REPORT - ONE POPUP, AT THE TOP RIGHT OF THE SCREEN (the user,
2026-12-03: "弹框从屏幕右上角弹出，永远是在屏幕的右上角（也就是如果sidepanel是expand的，不算sidepanel的位置的右上)";
"注意mac也要兼容"; "现在只有2个弹框，成就和report弹框，都是用的同一个弹框界面（不同背景什么的)"; "这个也要做弹框").

`popup_area`: the part of the screen a popup may stand in - the system's room for windows (above the taskbar, below a
Mac's menu bar, beside its Dock), the side panel's strip left out where it is shown: on Windows the strip it takes is
already left out by the system, and a panel shown without taking one is left out by its window's edge; on a Mac, by the
panel's own strip (mac_panel.side_panel_strip). A popup goes at its top right.

One popup, its look by its kind (LOOKS): it slides in from the right and out again, one at a time - the next after it
goes - and stands while the pointer is over it. A press on it opens what it is of (the Achievements tab; the report in the
main window); its x closes it. A window of the desktop's own (Tk), whether the side panel is open or put away.

- An achievement met (agent/achievements.py `look`): marked seen as it is shown, so the side panel pops none of them.
- The report told (app.py `_side_said_notification`, the notification model's `tell_report`): its title and a line a
  section - what code counted, no model asked; its card in the side panel as before.
All on the desktop's (Tk) thread.
"""

from __future__ import annotations

import logging
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

#: Each kind's look, one card in two colourings (the user, 2026-12-04: "上色什么可以不一样一点"): an achievement slate and
#: gold, as a game's; the report slate blue (the notification plan of 2026-12-03: report blue). `foot`: its lower strip.
LOOKS = {
    "achievement": {"outline": "#4a4f58", "bg": "#2a2e35", "foot": "#1e2127", "ink": "#f2f2f2", "muted": "#a9aeb6",
                    "mark": "#e8b65c", "badge": "#3b3226", "icon": "★"},
    "report": {"outline": "#3a5072", "bg": "#1f2b3d", "foot": "#161f2d", "ink": "#eef3fb", "muted": "#a9b8cf",
               "mark": "#6aa5ff", "badge": "#1f3a63", "icon": "▤"},
}
#: How long each stands, unless the pointer is over it (ms).
SHOWN_MS = {"achievement": 8000, "report": 20000}
#: From the edge of the room for windows, and between two popups (pixels).
EDGE, BETWEEN = 12, 8
#: Its slide in and out: this many steps, this far apart (ms).
SLIDE_STEPS, SLIDE_MS = 10, 16
#: While it stands, its place reckoned again so often (ms) - the side panel come or gone meanwhile.
FOLLOW_MS = 500


# -- where ------------------------------------------------------------------------------------------------------------
def _panel_left_windows(desk: Any) -> Optional[int]:
    """The side panel's left edge as this thread counts, where its window is shown (Windows)."""
    import ctypes
    from ctypes import wintypes
    from ..platform_layer import app_window
    handle = app_window._windows_page(desk._notes_titles())
    user32 = ctypes.windll.user32
    if not handle or not user32.IsWindowVisible(handle) or user32.IsIconic(handle):
        return None
    rect = wintypes.RECT()
    if not user32.GetWindowRect(handle, ctypes.byref(rect)):
        return None
    return int(rect.left)


def _panel_left_mac(desk: Any) -> Optional[int]:
    """The side panel's left edge, from the top left of the main screen, where it is shown (a Mac)."""
    from . import mac_panel
    for title in desk._notes_titles():
        got = mac_panel.side_panel_strip(title)
        if got:
            return int(got[0][0])
    return None


def popup_area(desk: Any, widget: Any) -> Tuple[int, int, int, int]:
    """(left, top, right, bottom) a popup may stand in: the room for windows, the side panel shown left out."""
    from .window_parts import work_area
    try:
        screen = (widget.winfo_screenwidth(), widget.winfo_screenheight())
    except Exception:                                    # pragma: no cover - a sketch of one
        screen = (1920, 1080)
    left, top, right, bottom = work_area(widget) or (0, 0, screen[0], screen[1] - 40)
    edge = None
    try:
        if sys.platform == "win32":
            edge = _panel_left_windows(desk)
        elif sys.platform == "darwin" and desk._notes_on_a_mac():
            edge = _panel_left_mac(desk)
    except Exception:
        log.debug("the side panel's edge could not be read for a popup", exc_info=True)
    if edge is not None and left + 200 < edge < right:
        right = edge
    return int(left), int(top), int(right), int(bottom)


def top_right(desk: Any, widget: Any, size: Tuple[int, int], below: int = 0) -> Tuple[int, int]:
    """Where a popup `size` large goes: the top right of `popup_area`, `below` pixels lower (another one above it)."""
    left, top, right, bottom = popup_area(desk, widget)
    width, height = size
    x = max(left + EDGE, right - width - EDGE)
    y = max(top + EDGE, min(top + EDGE + below, bottom - height - EDGE))
    return int(x), int(y)


def above_it(desk: Any) -> int:
    """How far down a popup goes for the one standing at the top right already (the agent's bubble)."""
    bubble = getattr(desk, "_bubble", None)
    try:
        if bubble is not None and bubble.winfo_exists() and bubble.winfo_viewable():
            return int(bubble.winfo_height()) + BETWEEN
    except Exception:
        pass
    return 0


# -- what pops --------------------------------------------------------------------------------------------------------
def _queue(desk: Any) -> List[Dict[str, Any]]:
    return desk.__dict__.setdefault("_popup_queue", [])


def add(desk: Any, item: Dict[str, Any]) -> None:
    """One more to pop - `kind`, `head`, `name`, `lines`, `press` (what a press on it does), `shown` (once shown),
    `key` (never twice in the queue) - shown now if none stands."""
    key = item.get("key")
    standing = getattr(desk, "_popup_item", None)
    if key and (any(one.get("key") == key for one in _queue(desk)) or (standing or {}).get("key") == key):
        return
    _queue(desk).append(item)
    if getattr(desk, "_popup", None) is None:
        _next(desk)


def show_pending(desk: Any) -> None:
    """The achievements met and not yet popped, each queued (agent/achievements.py `pending`)."""
    from ..agent import achievements
    try:
        found = achievements.pending(desk.app.db)
    except Exception:
        log.debug("the achievements to pop could not be read", exc_info=True)
        return
    for one in found:
        ids = [str(each) for each in one.get("ids") or [] if each]
        if not ids:
            continue
        badge: Dict[str, Any] = {}
        if one.get("kind") == "one":
            name = desk._words(str(one.get("name") or ""))
            lines = [desk._words(str(one.get("description") or ""))]
            badge = {"icon": one.get("icon"), "category": one.get("category"), "tier": one.get("tier")}
        else:
            name = desk._fill("{0} achievements unlocked", int(one.get("count") or 0))
            lines = [desk._words("From your time together so far - see them all in the Achievements tab.")]

        def seen(ids: List[str] = ids) -> None:
            try:
                achievements.mark_seen(desk.app.db, ids)
            except Exception:
                log.debug("an achievement's popup could not be marked seen", exc_info=True)
        add(desk, {"kind": "achievement", "key": "achievement:" + ",".join(ids),
                   "name": name, "lines": [one for one in lines if one],
                   "accent": desk._words("See your achievements"), "badge": badge,
                   "press": lambda: _open(desk, "achievements"), "shown": seen})


def _measure(font: Tuple[Any, ...], text: str) -> int:
    """How wide words are in this font, in pixels (a guess where no font can be made)."""
    try:
        import tkinter.font as tkfont
        return int(tkfont.Font(family=font[0], size=font[1],
                               weight="bold" if "bold" in font[2:] else "normal").measure(text))
    except Exception:
        return len(text) * max(6, int(font[1]))


def _linespace(font: Tuple[Any, ...]) -> int:
    """How tall a line of words is in this font, in pixels (a guess where no font can be made)."""
    try:
        import tkinter.font as tkfont
        return int(tkfont.Font(family=font[0], size=font[1],
                               weight="bold" if "bold" in font[2:] else "normal").metrics("linespace"))
    except Exception:
        return round(abs(int(font[1])) * 1.7)


def _fitted(text: str, font: Tuple[Any, ...], wide: int, most: int) -> str:
    """WORDS IN AT MOST `most` LINES OF `wide` PIXELS, the rest an ellipsis - broken at a space where there is one
    (English), else where the line is full (Chinese)."""
    try:
        import tkinter.font as tkfont
        measure = tkfont.Font(family=font[0], size=font[1],
                              weight="bold" if "bold" in font[2:] else "normal").measure
    except Exception:
        def measure(words: str) -> int:
            return len(words) * max(6, int(font[1]))
    text = " ".join(str(text or "").split())
    if measure(text) <= wide:
        return text
    lines: List[str] = []
    line = ""
    for at, one in enumerate(text):
        if not line or measure(line + one) <= wide:
            line += one
            continue
        cut = line.rfind(" ")
        if one != " " and cut > 0:
            lines.append(line[:cut])
            line = line[cut + 1:] + one
        else:
            lines.append(line.rstrip())
            line = one.lstrip()
        if len(lines) == most:
            line = ""
            rest = text[at:]
            break
    else:
        rest = ""
    if line:
        lines.append(line)
    if len(lines) <= most and not rest:
        return "\n".join(lines)
    lines = lines[:most]
    last = lines[-1]
    while last and measure(last + "…") > wide:
        last = last[:-1]
    lines[-1] = last.rstrip(" ,，、") + "…"
    return "\n".join(lines)


def _system_says_it(desk: Any) -> bool:
    """Whether the system's own notifications pop what is told now: they can here, and the side panel is put away."""
    notices = getattr(desk, "system_notices", None)
    if notices is None or not getattr(notices, "ready", False):
        return False
    try:
        from .desktop import DesktopAgent
        return DesktopAgent._side_panel_here(desk) and not DesktopAgent._side_panel_shown(desk)
    except Exception:
        log.debug("whether the side panel is shown could not be read", exc_info=True)
        return False


def show_report(desk: Any, said: Dict[str, Any]) -> None:
    """The report told: "Your report is ready" as an achievement's name, what is in it under it (a line a section, as
    code counted them), a press opening it in the main window."""
    issue = str(said.get("issue") or "")
    title = str(said.get("title") or "").strip()
    if not title:
        return
    # THE SIDE PANEL PUT AWAY: the system's own notification says it (desktop.py `_pop_by_the_system`; the user,
    # 2026-12-18) - this one only beside a panel that is shown.
    if _system_says_it(desk):
        return
    counted = ", ".join(str(one) for one in said.get("lines") or [] if one)
    add(desk, {"kind": "report", "key": f"report:{issue or title}",
               "name": desk._words("Your report is ready"), "lines": [counted] if counted else [],
               "accent": desk._words("Click to open it"),
               "press": lambda: _open(desk, "overview", f"dailyreport={issue}" if issue else "")})


def _open(desk: Any, tab: str, place: str = "") -> None:
    opener = getattr(desk.app, "open_page_at", None)
    if callable(opener):
        opener(tab, place) if place else opener(tab)


def _next(desk: Any) -> None:
    queue = _queue(desk)
    desk._popup_item = None
    if not queue:
        return
    item = queue.pop(0)
    try:
        _show(desk, item)
    except Exception:
        log.warning("a popup could not be shown", exc_info=True)
        desk._popup, desk._popup_item = None, None
        return
    shown = item.get("shown")
    if callable(shown):
        shown()


def _slide(desk: Any, pop: Any, start: int, end: int, y: int, then: Optional[Callable[[], None]] = None,
           step: int = 0) -> None:
    """From x `start` to `end` - eased - then `then`."""
    try:
        if not pop.winfo_exists():
            return
        part = min(1.0, (step + 1) / SLIDE_STEPS)
        eased = 1 - (1 - part) ** 3
        pop.geometry(f"+{int(start + (end - start) * eased)}+{y}")
        try:
            pop.attributes("-alpha", eased if end < start else 1 - eased * 0.9)
        except Exception:
            pass
    except Exception:
        return
    if part < 1.0:
        desk.root.after(SLIDE_MS, lambda: _slide(desk, pop, start, end, y, then, step + 1))
    elif then is not None:
        then()


def _close(desk: Any, pop: Any) -> None:
    if getattr(desk, "_popup", None) is not pop or getattr(pop, "_closing", False):
        return
    pop._closing = True

    def gone() -> None:
        if getattr(desk, "_popup", None) is pop:
            desk._popup = None
        try:
            pop.destroy()
        except Exception:
            pass
        desk.root.after(300, lambda: _next(desk))
    try:
        x, y = pop.winfo_x(), pop.winfo_y()
        _slide(desk, pop, x, x + pop.winfo_width() + EDGE, y, gone)
    except Exception:
        gone()


def _pressed(desk: Any, pop: Any, item: Dict[str, Any]) -> None:
    _close(desk, pop)
    press = item.get("press")
    if callable(press):
        try:
            press()
        except Exception:
            log.info("what a popup opens could not be opened", exc_info=True)


def _show(desk: Any, item: Dict[str, Any]) -> None:
    import tkinter as tk
    from . import sizes
    from .on_top import on_release, stay_on_top
    kind = item.get("kind") if item.get("kind") in LOOKS else "report"
    look = LOOKS[kind]
    family, points = desk._popup_font()[:2]
    # AS SMALL AS A STEAM ACHIEVEMENT'S (the user, 2026-12-05: "这个report 弹出框还是太大了，不是说steam style吗"): the title
    # at the size a notification's words are - the popups' own zoom taken, which it was not - and what it is and its link
    # a size under them.
    zoom = getattr(desk, "_bubble_zoom", None)
    base = sizes.zoomed(points, zoom() if callable(zoom) else 0)
    lines_points = max(sizes.SMALLEST_WORDS, base - 2)

    pop = tk.Toplevel(desk.root)
    pop.overrideredirect(True)
    pop.attributes("-topmost", True)
    try:
        pop.attributes("-alpha", 0.0)
    except Exception:
        pass
    pop.configure(bg=look["outline"])
    # AS A STEAM ACHIEVEMENT'S CARD (the user, 2026-12-04, a Steam achievement's picture: "我要的是类似这个的弹窗，achievement
    # 和report都是一样的形式（上色什么可以不一样一点）"; 2026-12-05: "steam style是一个图片，差不多要占30%左右的总面积，然后
    # title, 然后描述+链接"): the picture on the left as tall as the card - about 30% of it - then its name in bold, what it
    # is (two lines at most, the rest an ellipsis) and the link in the kind's colour; the x at the top right. No strip.
    title_font = (family, base, "bold")
    link_font = (family, lines_points, "underline")
    # as tall as its words at most: the name, two lines of what it is, the link, and the room around them
    side = max(56, 2 * 8 + _linespace(title_font) + 3 * _linespace((family, lines_points)) + 2 + 3)
    width = max(200, round(side / 0.3))
    card = tk.Frame(pop, bg=look["bg"])
    card.pack(fill="both", expand=True, padx=1, pady=1)
    # the picture: the badge's own medal (ui/popup_picture.py), its plain square left only where none can be drawn
    badge = tk.Canvas(card, width=side, height=side, bg=look["badge"], highlightthickness=0, bd=0)
    try:
        from PIL import ImageTk
        from .popup_picture import picture
        drawn = dict(item.get("badge") or {})
        photo = ImageTk.PhotoImage(picture(kind, side, str(drawn.get("icon") or ""), str(drawn.get("category") or ""),
                                           int(drawn.get("tier") or 0)), master=pop)
        badge.create_image(0, 0, image=photo, anchor="nw")
        badge.photo = photo                                        # kept, or Tk lets go of it
    except Exception:
        log.debug("a popup's picture could not be drawn", exc_info=True)
        badge.create_text(side // 2, side // 2 + 1, text=look["icon"], fill=look["mark"],
                          font=(family, -max(16, side // 2), "bold"))
    badge.grid(row=0, column=0, sticky="nw")
    text = tk.Frame(card, bg=look["bg"], padx=10, pady=8)
    text.grid(row=0, column=1, sticky="nsew")
    card.grid_columnconfigure(1, weight=1)
    close_font = (family, max(sizes.SMALLEST_WORDS, base))
    close = tk.Label(card, text="×", bg=look["bg"], fg=look["muted"], font=close_font, cursor="hand2")
    close.grid(row=0, column=2, sticky="ne", padx=(0, 6), pady=(2, 0))
    words_wide = width - 2 - side - 2 * 10 - _measure(close_font, "×") - 6
    tk.Label(text, text=_fitted(str(item.get("name") or ""), title_font, words_wide, 1), bg=look["bg"],
             fg=look["ink"], font=title_font, anchor="w", justify="left").pack(fill="x")
    said = " ".join(" ".join(str(one).split()) for one in (item.get("lines") or []) if str(one).strip())
    if said:
        tk.Label(text, text=_fitted(said, (family, lines_points), words_wide, 2), bg=look["bg"], fg=look["muted"],
                 font=(family, lines_points), anchor="w", justify="left").pack(fill="x", pady=(2, 0))
    accent = str(item.get("accent") or item.get("head") or "")
    if accent:
        tk.Label(text, text=_fitted(accent, link_font, words_wide, 1), bg=look["bg"], fg=look["mark"],
                 font=link_font, anchor="w").pack(fill="x", pady=(3, 0))
    parts = [card, badge, text, *text.winfo_children()]
    for part in parts:
        if part is not close:
            try:
                part.configure(cursor="hand2")
            except Exception:
                pass
    pop.configure(width=width)
    pop.update_idletasks()
    size = (max(width, pop.winfo_reqwidth()), pop.winfo_reqheight())
    x, y = top_right(desk, pop, size, above_it(desk))
    start = x + size[0] + EDGE                           # off to its right, slid in from there
    pop.geometry(f"{size[0]}x{size[1]}+{start}+{y}")
    if sys.platform.startswith("win"):
        try:
            import ctypes
            handle = ctypes.windll.user32.GetParent(pop.winfo_id()) or pop.winfo_id()
            prefer = ctypes.c_int(2)                     # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 33, ctypes.byref(prefer), ctypes.sizeof(prefer))
        except Exception:                                # pragma: no cover - square, then
            pass
    desk._popup, desk._popup_item = pop, item
    on_release(close, lambda: _close(desk, pop))
    for part in parts:
        if part is not close:
            on_release(part, lambda: _pressed(desk, pop, item))
    # STANDS WHILE THE POINTER IS OVER IT; else goes after a while.
    state = {"over": False}
    pop.bind("<Enter>", lambda _e: state.update(over=True))
    pop.bind("<Leave>", lambda _e: state.update(over=False))

    def later() -> None:
        if getattr(desk, "_popup", None) is not pop:
            return
        if state["over"]:
            desk.root.after(1500, later)
            return
        _close(desk, pop)
    stay_on_top(pop)                                     # on a Mac, after it is laid out
    from ..common.last_moments import note
    note(f"a pop-up shown ({kind}) at {x},{y}")
    _slide(desk, pop, start, x, y, lambda: (desk.root.after(SHOWN_MS.get(kind, 8000), later),
                                            _follow(desk, pop, size)))


def _follow(desk: Any, pop: Any, size: Tuple[int, int]) -> None:
    """WHERE IT STANDS KEPT AT THE TOP RIGHT WHILE IT STANDS (the user, 2026-12-16: "我程序刚启动，还没有expand完成你就弹出
    了，然后弹出在错误的地方"): its place was reckoned once, as it came - the side panel still coming in at the start, it
    stood where the panel then took. Reckoned again every FOLLOW_MS: the panel come or gone, it moves there."""
    if getattr(desk, "_popup", None) is not pop or getattr(pop, "_closing", False):
        return
    try:
        if not pop.winfo_exists():
            return
        x, y = top_right(desk, pop, size, above_it(desk))
        if abs(pop.winfo_x() - x) > 2 or abs(pop.winfo_y() - y) > 2:
            from ..common.last_moments import note
            note(f"a pop-up moved from {pop.winfo_x()},{pop.winfo_y()} to {x},{y}")
            pop.geometry(f"+{x}+{y}")
    except Exception:
        log.debug("a popup's place could not be kept", exc_info=True)
        return
    desk.root.after(FOLLOW_MS, lambda: _follow(desk, pop, size))


__all__ = ["popup_area", "top_right", "above_it", "add", "show_pending", "show_report", "LOOKS", "SHOWN_MS"]
