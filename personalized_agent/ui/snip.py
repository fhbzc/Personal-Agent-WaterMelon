"""A PART OF THE SCREEN, CUT OUT BY THE USER FOR THE SMALL SCREEN (side-board.js; the user, 2026-11-17: "我主屏幕很多矩形框，
能不能我点一个快捷键，我能把某个矩形框的内容拖到image里面").

Its shortcut pressed (Settings > Shortcuts), the screen the pointer is on is frozen as it is, dimmed, over all of it;
a drag marks the part - clear inside its blue edge - and let go, that part is kept, a PNG at `out`. Esc, or a press
without a drag, keeps nothing. In a process of its own: in the screen's own pixels (the application's Tk is not), its
window over every other, gone when done. What is cut out is what the user sees - nothing of it is read here.
"""

from __future__ import annotations

import ctypes
import sys
from types import SimpleNamespace
from pathlib import Path
from typing import List, Optional, Tuple

#: The packaged application's flag that makes it this (__main__.py); with ALL, over every screen at once (a screenshot).
FLAG = "--snip"
ALL = "--all"
#: KEPT WAITING, READY (the user, 2026-11-30: "弹出来的那个框好像有点卡"): started ahead, each line on its stdin one cut -
#: "<out>\t<all or ->" - answered "done <0|1|2>".
SERVE = "--serve"
#: A drag smaller than this, either way, is a press: nothing cut.
LEAST = 6
#: How often the clear part follows the pointer, at most (ms).
FOLLOW_MS = 16
#: Its words at the top: shown so long, then faded over FADE_MS in FADE_STEPS to the dimmed screen's grey (2026-11-30;
#: the user, 2026-12-01: "drag over what to take 1.5秒之后就可以消失了").
SAID_MS, FADE_MS, FADE_STEPS, FADE_TO = 1500, 500, 10, 70


def command(out: Path, whole: bool = False) -> List[str]:
    """How it is started: this module by its name, or the packaged application with its flag - `whole`: over every
    screen at once (the screenshot's, `ALL`)."""
    more = [ALL] if whole else []
    if getattr(sys, "frozen", False):
        return [sys.executable, FLAG, str(out), *more]
    return [sys.executable, "-m", "personalized_agent.ui.snip", str(out), *more]


def _every_screen() -> Tuple[int, int, int, int]:
    """THE WHOLE DESKTOP - every screen together (the virtual screen), in its own pixels."""
    user32 = ctypes.windll.user32
    left, top = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)     # SM_X/YVIRTUALSCREEN
    return (left, top, left + user32.GetSystemMetrics(78), top + user32.GetSystemMetrics(79))


#: THE LOUPE BY THE POINTER (the user, 2026-12-06: "截图的时候，也要和微信一样，截图鼠标位置显示位置坐标和rgb颜色"): the
#: pixels round it LOUPE_CELLS across and down, each LOUPE_ZOOM wide, the pixel under it framed; under them where it is
#: on the screen and its colour; LOUPE_GAP from the pointer, below and right of it unless there is no room there.
LOUPE_CELLS, LOUPE_ZOOM, LOUPE_TEXT, LOUPE_GAP = (15, 11), 8, 44, 20
LOUPE_W, LOUPE_H = LOUPE_CELLS[0] * LOUPE_ZOOM, LOUPE_CELLS[1] * LOUPE_ZOOM


def loupe_crop(x: int, y: int, cells: Tuple[int, int] = LOUPE_CELLS) -> Tuple[int, int, int, int]:
    """The pixels the loupe shows round (x, y): (x, y) in the middle one."""
    half_w, half_h = cells[0] // 2, cells[1] // 2
    return x - half_w, y - half_h, x + half_w + 1, y + half_h + 1


def loupe_place(x: int, y: int, size: Tuple[int, int], room: Tuple[int, int] = (LOUPE_W, LOUPE_H + LOUPE_TEXT),
                gap: int = LOUPE_GAP) -> Tuple[int, int]:
    """Where the loupe's top left corner goes for the pointer at (x, y) in a picture of `size`: below and right of it,
    left of it where there is no room on its right, above where there is none below - on the picture always."""
    left = x + gap if x + gap + room[0] <= size[0] else x - gap - room[0]
    top = y + gap if y + gap + room[1] <= size[1] else y - gap - room[1]
    return max(0, min(left, size[0] - room[0])), max(0, min(top, size[1] - room[1]))


def loupe_words(x: int, y: int, colour: Tuple[int, ...]) -> Tuple[str, str, str]:
    """What the loupe says: where the pixel is on the screen, its colour as RGB, and that colour as the fill's hex."""
    r, g, b = (int(one) for one in tuple(colour)[:3])
    return f"POS: ({x}, {y})", f"RGB: ({r}, {g}, {b})", f"#{r:02x}{g:02x}{b:02x}"


def box_of(start: Tuple[int, int], end: Tuple[int, int], size: Tuple[int, int]) -> Optional[Tuple[int, int, int, int]]:
    """The part marked from `start` to `end`, kept within the screen (`size`) - None when it is a press, not a drag."""
    left, right = sorted((max(0, min(size[0], start[0])), max(0, min(size[0], end[0]))))
    top, bottom = sorted((max(0, min(size[1], start[1])), max(0, min(size[1], end[1]))))
    if right - left < LEAST or bottom - top < LEAST:
        return None
    return (left, top, right, bottom)


def shifted(box: Tuple[int, int, int, int], by: Tuple[int, int], size: Tuple[int, int]) -> Tuple[int, int, int, int]:
    """THE PART MARKED, MOVED (the user, 2026-12-02: "像微信截图一样，能够移动这个框"): `by` (dx, dy), its size kept, never
    past the screen's edge (`size`)."""
    width, height = box[2] - box[0], box[3] - box[1]
    left = max(0, min(size[0] - width, box[0] + by[0]))
    top = max(0, min(size[1] - height, box[1] + by[1]))
    return (left, top, left + width, top + height)


def inside(box: Optional[Tuple[int, int, int, int]], x: int, y: int) -> bool:
    return bool(box) and box[0] <= x <= box[2] and box[1] <= y <= box[3]


#: How near its edge a press takes the edge (the user, 2026-12-02: its edges and corners dragged, as WeChat's - "加").
GRIP = 8
#: The pointer over each edge and corner (Windows' own).
GRIP_CURSOR = {"n": "size_ns", "s": "size_ns", "e": "size_we", "w": "size_we",
               "nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw"}


def grip_of(box: Optional[Tuple[int, int, int, int]], x: int, y: int) -> str:
    """WHICH EDGE OR CORNER OF THE PART MARKED IS AT (x, y) - "n", "se", ... - "" for none: within GRIP of it."""
    if not box:
        return ""
    left, top, right, bottom = box
    along = left - GRIP <= x <= right + GRIP
    across = top - GRIP <= y <= bottom + GRIP
    if not (along and across):
        return ""
    row = "n" if abs(y - top) <= GRIP else "s" if abs(y - bottom) <= GRIP else ""
    side = "w" if abs(x - left) <= GRIP else "e" if abs(x - right) <= GRIP else ""
    return row + side


def changed(box: Tuple[int, int, int, int], grip: str, by: Tuple[int, int],
            size: Tuple[int, int]) -> Tuple[int, int, int, int]:
    """THE PART MARKED, ITS EDGE OR CORNER (`grip`) DRAGGED `by` - the other edges kept, never smaller than LEAST nor past
    the screen; no grip: the whole of it moved (`shifted`)."""
    if not grip:
        return shifted(box, by, size)
    left, top, right, bottom = box
    if "w" in grip:
        left = max(0, min(right - LEAST, left + by[0]))
    if "e" in grip:
        right = min(size[0], max(left + LEAST, right + by[0]))
    if "n" in grip:
        top = max(0, min(bottom - LEAST, top + by[1]))
    if "s" in grip:
        bottom = min(size[1], max(top + LEAST, bottom + by[1]))
    return (left, top, right, bottom)


def _screen_under_the_pointer() -> Tuple[int, int, int, int]:
    from ctypes import wintypes

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]
    user32 = ctypes.windll.user32
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    user32.MonitorFromPoint.restype = ctypes.c_void_p
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    info = MonitorInfo()
    info.cbSize = ctypes.sizeof(MonitorInfo)
    user32.GetMonitorInfoW(ctypes.c_void_p(user32.MonitorFromPoint(point, 2)), ctypes.byref(info))
    rect = info.rcMonitor
    return (rect.left, rect.top, rect.right, rect.bottom)


def folder() -> Optional[str]:
    """WHERE IT IS STARTED: the folder that holds the package, as "-m" finds it only there (the user, 2026-12-02:
    "又出现截图打不开的问题了" - the application started from elsewhere, its helper said "No module named
    'personalized_agent'" and ended at once, every press); the packaged application's own is fine wherever it is."""
    return None if getattr(sys, "frozen", False) else str(Path(__file__).resolve().parents[2])


def serve_command() -> List[str]:
    """The cut-out kept waiting (`serve`): this module by its name, or the packaged application with its flags."""
    if getattr(sys, "frozen", False):
        return [sys.executable, FLAG, SERVE]
    return [sys.executable, "-m", "personalized_agent.ui.snip", SERVE]


#: KEPT WARM (the user, 2026-12-01: "我点下快捷键到弹出那个截图的黑屏之间有点卡" - "做"; the first press after an hour
#: took 887 ms to show, the next ones 200-300): waiting, every WARM_SECONDS a rehearsal - a pixel grabbed, its hidden
#: windows and Tk woken - so little of it is out of memory by the press. How often an ask is looked for (ms): every
#: LISTEN_MS till Tk is found to be woken by the line read (`serve`), every LISTEN_WOKEN_MS after - it had looked a
#: hundred times a second all day (the user, 2026-12-11: "电脑上也要考虑耗电问题").
WARM_SECONDS, LISTEN_MS, LISTEN_WOKEN_MS = 60, 10, 5000


def _said_to_the_log(what: str, trace: bool = False) -> None:
    """A LINE FOR THE APPLICATION'S logs/snip.log (this process's errors go there - the user, 2026-12-02: "把小程序的报错写进
    日志"): when, which process, what; with `trace`, the error being handled. A hard crash, by faulthandler, too."""
    try:
        import faulthandler
        import os
        import time
        import traceback
        if sys.stderr is None:
            return
        if not faulthandler.is_enabled():
            faulthandler.enable(sys.stderr)
        sys.stderr.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} snip pid {os.getpid()}: {what}\n")
        if trace:
            traceback.print_exc(file=sys.stderr)
        sys.stderr.flush()
    except Exception:
        pass


def serve() -> int:
    """READY BEFORE THE KEYS ARE PRESSED: Python, Tk and Pillow loaded once, THE SCREENSHOT'S WINDOWS MADE ONCE
    (`_Layers`) and kept warm; each line read, one cut made - its answer said back - till stdin closes. A line is
    "<out>\t<all or ->\t<when the keys were pressed, epoch seconds>" (the last may be missing)."""
    _aware()
    import json
    import queue
    import threading
    import time
    import tkinter as tk
    _said_to_the_log("helper started")
    from PIL import ImageEnhance, ImageGrab, ImageTk  # noqa: F401  (loaded now, not at the press)
    # TK MADE ONCE, KEPT HIDDEN (the user, 2026-11-30: "你截图打开还是有点卡" - a new Tk each time was its slowest part):
    # each cut a window of its own in it.
    host = tk.Tk()
    host.withdraw()
    layers = _Layers(host)
    # READ APART, ANSWERED ON TK'S THREAD - so Tk is not asleep in a read while it waits
    asked: "queue.Queue" = queue.Queue()
    kept = {"warm": time.monotonic(), "woken": False}

    def woken() -> None:
        kept["woken"] = True
        take()

    def wake() -> None:
        # TK WOKEN BY THE LINE READ (Tcl is built for threads: a call from here is done on Tk's own thread) - so it need
        # not look for one a hundred times a second. Never woken, it looks as before.
        try:
            host.after(0, woken)
        except Exception:
            pass

    def read() -> None:
        for line in sys.stdin:
            asked.put(line)
            wake()
        asked.put(None)
        wake()
    threading.Thread(target=read, name="asked", daemon=True).start()

    def answer(line: str) -> None:
        out, kind, pressed = (line.rstrip("\n").split("\t") + ["", "", ""])[:3]
        if not out:
            return
        try:
            pressed_at = float(pressed or 0)
        except ValueError:
            pressed_at = 0.0
        TIMES.clear()
        try:
            said = snip(out, whole=kind == "all", host=host, layers=layers, pressed=pressed_at)
        except Exception:
            _said_to_the_log("a cut failed", trace=True)
            said = 2
        # WHERE ITS TIME WENT (ms from the press when it was said, else from the ask): for the application's log
        sys.stdout.write(f"done {said} {json.dumps(TIMES)}\n")
        sys.stdout.flush()

    def take() -> bool:
        """Each line waiting answered, on Tk's thread. False once the input closed (the helper ends)."""
        while True:
            try:
                line = asked.get_nowait()
            except queue.Empty:
                return True
            if line is None:
                _said_to_the_log("helper ending: the application closed its input")
                host.quit()
                return False
            answer(line)
            kept["warm"] = time.monotonic()

    def listen() -> None:
        if not take():
            return
        if time.monotonic() - kept["warm"] >= WARM_SECONDS:
            kept["warm"] = time.monotonic()
            layers.warm()
        host.after(LISTEN_WOKEN_MS if kept["woken"] else LISTEN_MS, listen)
    host.after(LISTEN_MS, listen)
    # Woken once at the start: whether a line read wakes Tk is found out before the first press.
    threading.Timer(1.0, wake).start()
    host.mainloop()
    return 0


#: Each step of the last cut, in ms from its start - "grabbed", "drawn" (its picture ready), "shown"; the screenshot also
#: "frozen" (the screen as it was slipped under its dimming). A SCREENSHOT FROM THE KEYS PRESSED (2026-12-01): every
#: step from the press, and "received" - the press to the ask read here.
TIMES: dict = {}

#: THE SCREENSHOT IN LAYERS (the user, 2026-12-01: "为什么微信截图这么丝滑" - "python版的调整"): the dimming a window of
#: black at MASK_ALPHA over the screen, shown at once - no picture made first; the part marked a hole in it (pixels of
#: HOLE, which Windows leaves out); the screen as it was frozen slipped under it as soon as Tk has it (the ~100 ms a
#: whole screen takes); ✓ and ✗ and the words at the top in small windows of their own, not dimmed.
MASK_ALPHA, HOLE = 0.45, "#010203"
#: THE LID OVER THE PART MARKED (2026-12-02): unseen, yet pressed - Windows lets a press through a window only where it
#: shows nothing at all.
LID_ALPHA = 0.01


def _pressed_through(window) -> None:
    """A WINDOW EVERY PRESS GOES THROUGH, never taking the keys (the user, 2026-12-01: the words at the top of the
    screenshot, pressed, took it out of the screenshot): Windows' click-through (WS_EX_TRANSPARENT) and never made the
    active one (WS_EX_NOACTIVATE) on a layered window."""
    try:
        user32 = ctypes.windll.user32
        window.update_idletasks()
        hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
        style = user32.GetWindowLongW(hwnd, -20)                               # GWL_EXSTYLE
        user32.SetWindowLongW(hwnd, -20, style | 0x80000 | 0x20 | 0x08000000)  # LAYERED, TRANSPARENT, NOACTIVATE
    except Exception:
        pass                                                                   # pressed, as before


def _in_front_now() -> int:
    """The window that has the keys now (Windows) - 0 for none or where it cannot be read."""
    try:
        return int(ctypes.windll.user32.GetForegroundWindow() or 0)
    except Exception:
        return 0


def _give_back(handle: int) -> str:
    """THE KEYS BACK WHERE THEY WERE (the user, 2026-12-12: a screenshot taken in the side panel's drawer, and the keys went
    to the terminal behind it - "那就按照你说的来吧"): the window that had them before the shot made the one in front again -
    asked while this helper's own window still has them, so that Windows lets it; were it left to Windows, the next
    window down that is no tool window would take them, the side panel and its drawers passed over. Not one of this
    process's own, not one gone, hidden or minimised meanwhile. What became of it, said."""
    if not handle:
        return "none was in front"
    try:
        import os
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        if not user32.IsWindow(handle) or not user32.IsWindowVisible(handle) or user32.IsIconic(handle):
            return "gone or put away meanwhile"
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(ctypes.c_void_p(handle), ctypes.byref(pid))
        if pid.value == os.getpid():
            return "it was this helper's own"
        return "given back" if user32.SetForegroundWindow(ctypes.c_void_p(handle)) else "Windows refused"
    except Exception:
        return "could not be asked"


def _never_active(window) -> None:
    """A WINDOW PRESSED, NEVER MADE THE ACTIVE ONE - AND SO NEVER BROUGHT TO THE FRONT (the user, 2026-12-02: "我开始移动之后，
    旁边就不变灰了" - the screen as it was, pressed through the dimming's hole, came over the dimming): WS_EX_NOACTIVATE."""
    try:
        user32 = ctypes.windll.user32
        window.update_idletasks()
        hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
        style = user32.GetWindowLongW(hwnd, -20)                               # GWL_EXSTYLE
        user32.SetWindowLongW(hwnd, -20, style | 0x08000000)                   # NOACTIVATE
    except Exception:
        pass                                                                   # kept in order by `in_order` alone


def _screenshot_layered(out: str, host=None, layers=None, pressed: float = 0.0) -> int:
    """The screenshot (`snip` with `whole`): the part marked, kept at `out` by its tick - 0 when one was, 1 when not. Its
    windows those made once (`layers`, the helper's - `serve`), else made for this one."""
    if layers is not None:
        return layers.run(out, pressed)
    import tkinter as tk
    root = tk.Tk() if host is None else host
    if host is None:
        root.withdraw()
    try:
        return _Layers(root).run(out, pressed)
    finally:
        if host is None:
            root.destroy()


class _Layers:
    """THE SCREENSHOT'S WINDOWS, MADE ONCE AND KEPT HIDDEN (the user, 2026-12-01: "我点下快捷键到弹出那个截图的黑屏之间有点
    卡" - "做": four windows, two of them the whole screen, were made at every press - 50 to 800 ms): the dimming, the
    screen as it was under it, ✓ and ✗, the words at the top. A press only grabs the screen, sizes them and shows them;
    done, they are hidden again and the picture let go."""

    def __init__(self, host) -> None:
        import tkinter as tk
        self.host = host
        self.windows: list = []
        self.state: dict = {}
        self.press = 0
        self.shot = None
        self.size = (1, 1)
        self.left = self.top = 0
        self.out = ""
        self.began = 0.0
        self.finished = tk.IntVar(host, 0)
        window = self._window
        # THE DIMMING: black, a hole where the part is marked
        self.mask = mask = window(MASK_ALPHA, HOLE)
        self.veil = veil = tk.Canvas(mask, width=1, height=1, highlightthickness=0, bd=0, bg="#000000",
                                     cursor="crosshair")
        veil.pack()
        self.hole = veil.create_rectangle(0, 0, 0, 0, fill=HOLE, outline="", state="hidden")
        # THE SCREEN AS IT WAS, under it once Tk has it - till then the screen itself shows through
        self.under = under = window()
        self.ground = ground = tk.Canvas(under, width=1, height=1, highlightthickness=0, bd=0, cursor="crosshair")
        ground.pack()
        self.picture_item = ground.create_image(0, 0, anchor="nw")
        self.edge = ground.create_rectangle(0, 0, 0, 0, outline="#4b91ff", width=2, state="hidden")
        # ITS EDGES' AND CORNERS' HANDLES, just inside it (never dimmed): what may be dragged
        self.grips = [ground.create_rectangle(0, 0, 0, 0, fill="#4b91ff", outline="#ffffff", state="hidden",
                                              tags=("snip-grip",)) for _ in range(8)]
        self.picture = None
        # THE PART MARKED, A LID OF ITS OWN OVER IT (the user, 2026-12-02: "我拖拉的时候屏幕的暗色会闪" - pressed through the
        # hole, the screen as it was was pressed, brought over the dimming by Windows and put back under it): all but
        # unseen (LID_ALPHA), a little larger than the part (GRIP) - every press on it, to move the part or size it, its own.
        self.lid = lid = window(LID_ALPHA)
        self.lid_canvas = tk.Canvas(lid, width=1, height=1, highlightthickness=0, bd=0, bg="#000000", cursor="fleur")
        self.lid_canvas.pack()
        self.lid_at = (0, 0)
        # ✓ AND ✗, a window of their own (never dimmed)
        self.bar_w, self.bar_h, self.bar_gap = width, height, gap = 40, 30, 6
        self.bar = bar = window()
        # A HAND OVER ✓ AND ✗ (the user, 2026-12-01: "能变成手的形状吗（而不是箭头）") - buttons to press
        self.pad = pad = tk.Canvas(bar, width=2 * width + gap, height=height, highlightthickness=0, bd=0,
                                   bg="#000000", cursor="hand2")
        pad.pack()
        for n, (said, colour, tag) in enumerate((("✗", "#d0453a", "snip-no"), ("✓", "#2f9e5b", "snip-yes"))):
            x = n * (width + gap)
            pad.create_rectangle(x, 0, x + width - 1, height - 1, fill="#ffffff", outline=colour, width=2, tags=(tag,))
            pad.create_text(x + width // 2, height // 2, text=said, fill=colour, font=("Segoe UI", 15, "bold"),
                            tags=(tag,))
        # THE WORDS AT THE TOP of the screen the pointer is on, a few seconds, then fading (2026-11-30)
        self.hint = hint = window(0.99)              # layered: made to let every press through to the screen under it
        self.words = tk.Label(hint, text="Drag over what to take, then press the tick - Esc to cancel", fg="#ffffff",
                              bg="#202020", font=("Segoe UI", 13, "bold"), padx=14, pady=6)
        self.words.pack()
        # THE LOUPE (loupe_place; the user, 2026-12-06: "和微信一样，截图鼠标位置显示位置坐标和rgb颜色"): layered too, every
        # press through it; never dimmed.
        self.loupe = window(0.99)
        self.lens = lens = tk.Canvas(self.loupe, width=LOUPE_W, height=LOUPE_H + LOUPE_TEXT, highlightthickness=0, bd=0,
                                     bg="#202020")
        lens.pack()
        self.lens_image = lens.create_image(0, 0, anchor="nw")
        middle_x, middle_y = (LOUPE_CELLS[0] // 2) * LOUPE_ZOOM, (LOUPE_CELLS[1] // 2) * LOUPE_ZOOM
        lens.create_line(0, middle_y + LOUPE_ZOOM // 2, LOUPE_W, middle_y + LOUPE_ZOOM // 2, fill="#4b91ff")
        lens.create_line(middle_x + LOUPE_ZOOM // 2, 0, middle_x + LOUPE_ZOOM // 2, LOUPE_H, fill="#4b91ff")
        lens.create_rectangle(middle_x, middle_y, middle_x + LOUPE_ZOOM, middle_y + LOUPE_ZOOM, outline="#ffffff")
        lens.create_rectangle(0, 0, LOUPE_W - 1, LOUPE_H - 1, outline="#ffffff")
        self.lens_pos = lens.create_text(8, LOUPE_H + 5, anchor="nw", fill="#ffffff", font=("Segoe UI", 9), text="")
        self.lens_rgb = lens.create_text(8, LOUPE_H + 24, anchor="nw", fill="#ffffff", font=("Segoe UI", 9), text="")
        self.lens_swatch = lens.create_rectangle(LOUPE_W - 22, LOUPE_H + 26, LOUPE_W - 8, LOUPE_H + 38, outline="#ffffff")
        self.lens_picture = None
        state = self.state
        then, take, finish = self.then, self.take, self.finish
        for canvas in (veil, ground):
            canvas.bind("<Motion>", self.hover)
            canvas.bind("<ButtonPress-1>", self.pressed)
            canvas.bind("<B1-Motion>", self.moved)
            canvas.bind("<ButtonRelease-1>", self.let_go)
            canvas.bind("<Double-Button-1>", self.double)
        # ON THE LID: as on the screen, where it is on the screen (it does not move while pressed)
        def on_screen(handler):
            return lambda event: handler(SimpleNamespace(x=event.x + self.lid_at[0], y=event.y + self.lid_at[1],
                                                         widget=event.widget))
        for name, handler in (("<Motion>", self.hover), ("<ButtonPress-1>", self.pressed), ("<B1-Motion>", self.moved),
                              ("<ButtonRelease-1>", self.let_go), ("<Double-Button-1>", self.double)):
            self.lid_canvas.bind(name, on_screen(handler))
        pad.bind("<ButtonPress-1>", self.on_bar)
        pad.bind("<Enter>", lambda _event: self.lens_hide())
        pad.bind("<ButtonRelease-1>", lambda _event: then())
        for one in self.windows:
            one.bind("<Return>", lambda _event: take())
            one.bind("<Escape>", lambda _event: finish())
            # A RIGHT PRESS: AS Esc - done as it is let go, so nothing under these windows ever hears it (no menu)
            one.bind("<ButtonPress-3>", lambda _event: state.update(then="close"))
            one.bind("<ButtonRelease-3>", lambda _event: then())
        host.update_idletasks()

    def _window(self, alpha: float = 1.0, key: str = ""):
        import tkinter as tk
        one = tk.Toplevel(self.host)
        one.withdraw()
        one.overrideredirect(True)
        one.attributes("-topmost", True)
        if alpha < 1.0:
            one.attributes("-alpha", alpha)
        if key:
            one.attributes("-transparentcolor", key)
        self.windows.append(one)
        return one

    def _mark(self, name: str) -> None:
        import time
        TIMES[name] = round((time.perf_counter() - self.began) * 1000)

    def warm(self) -> None:
        """A REHEARSAL, nothing shown (`serve`, every WARM_SECONDS): a pixel grabbed, the windows and Tk woken."""
        try:
            from PIL import ImageGrab
            ImageGrab.grab(bbox=(0, 0, 1, 1))
            for one in self.windows:
                one.winfo_geometry()
            self.host.update_idletasks()
        except Exception:
            pass

    # -- one press --------------------------------------------------------------------------------------------------
    def run(self, out: str, pressed: float = 0.0) -> int:
        import time
        from PIL import ImageGrab
        # FROM THE KEYS PRESSED, when it was said (the application's `_screenshot_by_shortcut`)
        since = max(0.0, time.time() - pressed) if pressed else 0.0
        self.began = time.perf_counter() - since
        if pressed:
            self._mark("received")
        left, top, right, bottom = _every_screen()
        self.shot = ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
        self._mark("grabbed")
        self.out, self.left, self.top = out, left, top
        self.size = size = self.shot.size
        self.press += 1
        self.was_in_front = _in_front_now()          # given the keys back when it is done (`finish`)
        self.state.clear()
        self.state.update(start=None, box=None, chosen=None, kept=False, then=None, frozen=False, done=False,
                          moving=None, cursor="crosshair")
        # THE CROSS AGAIN (the user, 2026-12-02: "有的时候我按下快捷键了，鼠标自动是resize的那个箭头"): the windows are kept
        # from one shot to the next, and the pointer last set over the part's edge stayed on them till it moved off one.
        for canvas in (self.veil, self.ground, self.lid_canvas):
            canvas.configure(cursor="crosshair")
        # SIZED TO THE SCREENS AS THEY ARE NOW (one plugged in or out since)
        self.mask.geometry(f"{size[0]}x{size[1]}+{left}+{top}")
        self.veil.configure(width=size[0], height=size[1])
        self.veil.itemconfigure(self.hole, state="hidden")
        self.under.geometry(f"{size[0]}x{size[1]}+{left}+{top}")
        self.ground.configure(width=size[0], height=size[1])
        self.ground.itemconfigure(self.edge, state="hidden")
        self.bar.withdraw()
        self.lid.withdraw()
        self.loupe.withdraw()
        sl, st, sr, _sb = _screen_under_the_pointer()
        self.words.configure(fg="#ffffff")
        self.hint.update_idletasks()
        self.hint.geometry(f"+{(sl + sr) // 2 - self.hint.winfo_reqwidth() // 2}+{st + 18}")
        self.finished.set(0)
        self.mask.update_idletasks()
        self.mask.after(1, self.to_the_front, self.press)
        self.host.wait_variable(self.finished)
        self.finish()
        return 0 if self.state.get("kept") else 1

    def to_the_front(self, press: int) -> None:
        if press != self.press or self.state.get("done"):
            return
        mask, hint = self.mask, self.hint
        mask.deiconify()
        mask.lift()
        hint.deiconify()
        hint.lift()
        _pressed_through(hint)
        mask.focus_force()
        try:                                         # the loupe at once, where the pointer is
            x, y = mask.winfo_pointerxy()
            self.lens_show(x - self.left, y - self.top)
        except Exception:
            pass
        self._mark("shown")
        mask.after(SAID_MS, self.fade, press)
        mask.after(1, self.freeze, press)

    def freeze(self, press: int) -> None:
        """The screen as it was, slipped under the dimming - the marked part shown from it from now on."""
        if press != self.press or self.state.get("done"):
            return
        from PIL import ImageTk
        try:
            self.picture = ImageTk.PhotoImage(self.shot, master=self.under)
            self._mark("drawn")
            self.ground.itemconfigure(self.picture_item, image=self.picture)
            self.ground.tag_raise(self.edge)
            self.ground.tag_raise("snip-grip")
            self.under.deiconify()
            _never_active(self.under)
            self.in_order()
            self.state["frozen"] = True
            self.place(self.state["box"])
            self.mask.focus_force()
            self._mark("frozen")
        except Exception:
            self.finish()                            # never a hole onto the live screen: given up

    def fade(self, press: int, step: int = 0) -> None:
        if press != self.press or self.state.get("done"):
            return
        try:
            if step >= FADE_STEPS:
                self.hint.withdraw()
                return
            grey = int(255 - (255 - FADE_TO) * (step + 1) / FADE_STEPS)
            self.words.configure(fg=f"#{grey:02x}{grey:02x}{grey:02x}")
            self.hint.after(FADE_MS // FADE_STEPS, self.fade, press, step + 1)
        except Exception:
            pass                                     # gone meanwhile

    def finish(self) -> None:
        """Done: every window hidden again - kept for the next press - and the picture let go."""
        if self.state.get("done"):
            return
        self.state["done"] = True
        # The keys back first, while the shot's window has them - hidden first, Windows would choose.
        said = _give_back(getattr(self, "was_in_front", 0))
        if said != "given back":
            _said_to_the_log(f"the keys not given back to the window in front before: {said}")
        for one in reversed(self.windows):
            try:
                one.withdraw()
            except Exception:
                pass
        try:
            self.ground.itemconfigure(self.picture_item, image="")
            self.lens.itemconfigure(self.lens_image, image="")
        except Exception:
            pass
        self.picture = self.shot = self.lens_picture = None
        self.finished.set(1)

    def take(self) -> None:
        box = self.state.get("chosen")
        if not box or self.shot is None:
            return
        self.shot.crop(box).save(self.out, "PNG")
        self.state["kept"] = True
        self.finish()

    def then(self) -> bool:
        """What a press asked, done now it is let go (never as it is pressed - 2026-11-30)."""
        asked, self.state["then"] = self.state.get("then"), None
        if asked == "take":
            self.take()
        elif asked == "close":
            self.finish()
        return bool(asked)

    def place(self, box) -> None:
        """The marked part: the hole in the dimming, its edge on the screen under it - moved, nothing redrawn."""
        veil, ground = self.veil, self.ground
        if box is None:
            veil.itemconfigure(self.hole, state="hidden")
            ground.itemconfigure(self.edge, state="hidden")
            ground.itemconfigure("snip-grip", state="hidden")
            return
        if self.state["frozen"]:                             # never a hole onto the live screen
            veil.coords(self.hole, *box)
            veil.itemconfigure(self.hole, state="normal")
        ground.coords(self.edge, *box)
        ground.itemconfigure(self.edge, state="normal")
        left, top, right, bottom = box
        across, down = (left + 3, (left + right) // 2, right - 3), (top + 3, (top + bottom) // 2, bottom - 3)
        spots = [(x, y) for y in down for x in across if (x, y) != (across[1], down[1])]
        for item, (x, y) in zip(self.grips, spots):
            ground.coords(item, x - 3, y - 3, x + 3, y + 3)
        ground.itemconfigure("snip-grip", state="normal")

    def bar_show(self, box) -> None:
        width, height, gap, size = self.bar_w, self.bar_h, self.bar_gap, self.size
        x2 = min(size[0] - 4, max(box[2], 4 + 2 * width + gap))
        y1 = box[3] + 8 if box[3] + 8 + height < size[1] else max(4, box[1] - 8 - height)
        self.bar.geometry(f"{2 * width + gap}x{height}+{self.left + x2 - 2 * width - gap}+{self.top + y1}")
        self.bar.deiconify()
        self.bar.lift()

    def lid_show(self, box) -> None:
        """The lid over the part marked, GRIP wider each way - its edges and corners pressed on it too."""
        size = self.size
        left, top = max(0, box[0] - GRIP), max(0, box[1] - GRIP)
        right, bottom = min(size[0], box[2] + GRIP), min(size[1], box[3] + GRIP)
        self.lid_at = (left, top)
        self.lid_canvas.configure(width=right - left, height=bottom - top)
        self.lid.geometry(f"{right - left}x{bottom - top}+{self.left + left}+{self.top + top}")
        self.lid.deiconify()
        _never_active(self.lid)
        self.lid.lift()

    def in_order(self) -> None:
        """The dimming over the screen as it was, the lid, ✓ and ✗ and the words over it - after a press through the
        hole (the screen as it was, pressed, may be brought to the front by Windows). The screen as it was is never
        lifted - for a moment over the dimming, the whole screen bright (the user, 2026-12-02: "暗色会闪")."""
        try:
            self.mask.lift()
            if self.lid.winfo_viewable():
                self.lid.lift()
            if self.bar.winfo_viewable():
                self.bar.lift()
            if self.hint.winfo_viewable():
                self.hint.lift()
            if self.loupe.winfo_viewable():
                self.loupe.lift()
        except Exception:
            pass                                             # gone meanwhile

    def lens_show(self, x: int, y: int) -> None:
        """The loupe by the pointer at (x, y) of the picture: the pixels round it larger, where it is, its colour."""
        shot = self.shot
        if shot is None or self.state.get("done"):
            return
        try:
            from PIL import Image, ImageTk
            width, height = self.size
            x, y = max(0, min(int(x), width - 1)), max(0, min(int(y), height - 1))
            part = shot.crop(loupe_crop(x, y)).resize((LOUPE_W, LOUPE_H), Image.NEAREST)
            self.lens_picture = ImageTk.PhotoImage(part, master=self.loupe)
            self.lens.itemconfigure(self.lens_image, image=self.lens_picture)
            colour = shot.getpixel((x, y))
            where, rgb, fill = loupe_words(self.left + x, self.top + y,
                                           colour if isinstance(colour, tuple) else (colour,) * 3)
            self.lens.itemconfigure(self.lens_pos, text=where)
            self.lens.itemconfigure(self.lens_rgb, text=rgb)
            self.lens.itemconfigure(self.lens_swatch, fill=fill)
            at_x, at_y = loupe_place(x, y, self.size)
            self.loupe.geometry(f"+{self.left + at_x}+{self.top + at_y}")
            if not self.loupe.winfo_viewable():
                self.loupe.deiconify()
                _pressed_through(self.loupe)
            self.loupe.lift()
        except Exception:
            self.lens_hide()

    def lens_hide(self) -> None:
        try:
            self.loupe.withdraw()
        except Exception:
            pass                                             # gone meanwhile

    def hover(self, event) -> None:
        """OVER THE PART MARKED, THE POINTER TO MOVE IT; elsewhere the cross to mark again."""
        state = self.state
        if state.get("moving"):
            grip = state["moving"][1]
        else:
            grip = grip_of(state.get("chosen"), event.x, event.y) if state.get("chosen") else ""
            if not grip and not inside(state.get("chosen"), event.x, event.y):
                grip = None
        want = "crosshair" if grip is None else GRIP_CURSOR.get(grip, "fleur")
        # THE LOUPE WHERE A PART IS TO BE MARKED, OR AN EDGE OF IT DRAGGED - not over the part itself, to be moved
        if grip is None or (grip and state.get("moving")):
            self.lens_show(event.x, event.y)
        else:
            self.lens_hide()
        if state.get("cursor") != want:
            state["cursor"] = want
            for canvas in (self.veil, self.ground, self.lid_canvas):
                canvas.configure(cursor=want)

    def pressed(self, event) -> None:
        state = self.state
        if event.widget is self.ground and state.get("frozen"):
            # PRESSED THROUGH THE HOLE (the user, 2026-12-02: "开始移动之后，旁边就不变灰了"): the dimming over it again, now
            # and once Windows is done with the press; the keys still the dimming's.
            self.in_order()
            self.mask.after(1, self.in_order)
            self.mask.focus_force()
        # PRESSED INSIDE THE PART MARKED: IT IS MOVED (the user, 2026-12-02: "像微信截图一样，能够移动这个框") - from where it
        # is, by how far the pointer goes; elsewhere, a new part marked as before.
        # ON ITS EDGE OR CORNER: THAT IS DRAGGED, the rest kept (the user, 2026-12-02: "加").
        grip = grip_of(state.get("chosen"), event.x, event.y)
        if grip or inside(state.get("chosen"), event.x, event.y):
            state["moving"] = (state["chosen"], grip, event.x, event.y)
            state["start"] = None
            return
        state["moving"] = None
        state["start"] = (event.x, event.y)

    def moved(self, event) -> None:
        state = self.state
        if state.get("moving"):
            box, grip, x, y = state["moving"]
            if self.bar.winfo_viewable():
                self.bar.withdraw()                          # ✓ and ✗ back where it stops
            state["box"] = changed(box, grip, (event.x - x, event.y - y), self.size)
            self.place(state["box"])
            if grip:
                self.lens_show(event.x, event.y)             # an edge or a corner put exactly
            return
        if state.get("start") is None:
            return
        self.lens_show(event.x, event.y)
        box = box_of(state["start"], (event.x, event.y), self.size)
        if box is None:
            return
        # A NEW DRAG: the part marked before let go only now - a press, or the first of a double press, keeps it
        if state["chosen"] is not None:
            state["chosen"] = None
            self.bar.withdraw()
            self.lid.withdraw()
        state["box"] = box
        self.place(box)

    def let_go(self, event) -> None:
        state = self.state
        if self.then():
            return
        self.lens_hide()                                     # back as the pointer moves where it belongs
        if state.get("moving"):
            box, grip, x, y = state["moving"]
            state["moving"] = None
            box = changed(box, grip, (event.x - x, event.y - y), self.size)
            state["box"] = state["chosen"] = box             # still taken only by its tick
            self.place(box)
            self.lid_show(box)
            self.bar_show(box)
            return
        if state.get("start") is None:
            return
        box = box_of(state["start"], (event.x, event.y), self.size)
        state["start"] = None
        if box is None:
            return                                           # a press: mark again, or Esc
        state["box"] = state["chosen"] = box                 # taken only by its tick
        self.place(box)
        self.lid_show(box)
        self.bar_show(box)

    def double(self, event) -> None:
        box = self.state.get("chosen")
        if box and box[0] <= event.x <= box[2] and box[1] <= event.y <= box[3]:
            self.state["then"] = "take"                      # taken as it is let go
        else:
            self.pressed(event)

    def on_bar(self, event) -> None:
        pad = self.pad
        tags = {tag for item in pad.find_overlapping(event.x, event.y, event.x, event.y) for tag in pad.gettags(item)}
        self.state["then"] = "take" if "snip-yes" in tags else "close" if "snip-no" in tags else None


def _aware() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)          # per monitor: the screen's own pixels
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def snip(out: str, whole: bool = False, host=None, layers=None, pressed: float = 0.0) -> int:
    """The part cut out, kept at `out`: 0 when one was, 1 when not, 2 where it cannot be done. `whole`: over every screen
    at once, a drag across them (the screenshot - the user, 2026-11-30: "内置一个截图快捷键，默认是ctrl + alt + A ... 拖动矩形
    选择要截屏哪里，对全屏幕有效（参考wechat的截屏)") - in layers (`_screenshot_layered`, 2026-12-01)."""
    if sys.platform == "darwin" and out:
        # A MAC'S OWN WINDOW, AS THIS (snip_mac.py; the user, 2026-12-21) - the screenshot only
        from . import snip_mac
        return snip_mac.snip(out) if whole else 2
    if not sys.platform.startswith("win") or not out:
        return 2
    _aware()
    if whole:
        return _screenshot_layered(out, host, layers, pressed)
    import time
    import tkinter as tk

    from PIL import ImageEnhance, ImageGrab, ImageTk
    began = time.perf_counter()
    mark = lambda name: TIMES.__setitem__(name, round((time.perf_counter() - began) * 1000))  # noqa: E731
    left, top, right, bottom = _every_screen() if whole else _screen_under_the_pointer()
    shot = ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
    mark("grabbed")
    size = shot.size
    # IN THE TK KEPT READY, A WINDOW OF ITS OWN (serve); alone, a Tk of its own
    root = tk.Toplevel(host) if host is not None else tk.Tk()
    root.withdraw()                                  # SHOWN ONLY WHEN WHOLE - no blank frame first (2026-11-30)
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.geometry(f"{size[0]}x{size[1]}+{left}+{top}")
    canvas = tk.Canvas(root, width=size[0], height=size[1], highlightthickness=0, bd=0, cursor="crosshair")
    canvas.pack()
    dimmed = ImageTk.PhotoImage(ImageEnhance.Brightness(shot).enhance(0.55), master=root)
    mark("drawn")
    canvas.create_image(0, 0, image=dimmed, anchor="nw")
    clear = canvas.create_image(0, 0, anchor="nw")
    edge = canvas.create_rectangle(0, 0, 0, 0, outline="#4b91ff", width=2, state="hidden")
    if whole:
        # THE WORDS ON THE SCREEN THE POINTER IS ON - never split across two
        sl, st, sr, _sb = _screen_under_the_pointer()
        say_x, say_y = (sl + sr) // 2 - left, st - top + 34
        words = "Drag over what to take, then press the tick - Esc to cancel"
    else:
        say_x, say_y = size[0] // 2, 34
        words = "Drag over the part to put in the small screen - Esc to cancel"
    said = canvas.create_text(say_x, say_y, fill="#ffffff", font=("Segoe UI", 15, "bold"), text=words)

    # SHOWN A FEW SECONDS, THEN FADING AWAY (the user, 2026-11-30: "最顶上的instruction 显示个几秒钟慢慢消失"): white to
    # the dimmed screen's grey in FADE_STEPS, then gone.
    def fade(step: int = 0) -> None:
        try:
            if step >= FADE_STEPS:
                canvas.delete(said)
                return
            grey = int(255 - (255 - FADE_TO) * (step + 1) / FADE_STEPS)
            canvas.itemconfigure(said, fill=f"#{grey:02x}{grey:02x}{grey:02x}")
            root.after(FADE_MS // FADE_STEPS, fade, step + 1)
        except Exception:
            pass                                     # the window gone meanwhile
    root.after(SAID_MS, fade)
    state = {"start": None, "box": None, "photo": None, "kept": False, "later": None, "chosen": None, "then": None,
             "bright": None}

    # THE MARKED PART BRIGHT, AT ANY SIZE AT ONCE (the user, 2026-12-01: "截图面积大了就弹出那个√叉的速度会慢"): the
    # whole screen made a picture Tk holds ONCE, just after the window is shown; each box marked then copied out of it
    # by Tk itself - not cut and turned over again each time, its time growing with the part (a whole screen's ~100 ms).
    def make_bright() -> None:
        try:
            state["bright"] = ImageTk.PhotoImage(shot, master=root)
            mark("bright")
        except Exception:
            state["bright"] = None                   # cut and turned over, as before

    def bright_of(box):
        bright = state["bright"]
        if bright is None:
            return ImageTk.PhotoImage(shot.crop(box), master=root)
        part = tk.PhotoImage(master=root, width=box[2] - box[0], height=box[3] - box[1])
        part.tk.call(str(part), "copy", str(bright), "-from", box[0], box[1], box[2], box[3], "-to", 0, 0)
        return part
    # THE SCREENSHOT'S TICK (the user, 2026-11-30: "我截图之后，要弹出一个按钮，我点打勾才算"): a box marked, two buttons by
    # it - ✓ takes it, ✗ lets it go; a drag elsewhere marks again; Enter or a double press in the box is ✓.
    bar = []

    def bar_hide() -> None:
        for item in bar:
            canvas.delete(item)
        bar.clear()
        canvas.configure(cursor="crosshair")         # its buttons gone from under the pointer

    def bar_show(box) -> None:
        bar_hide()
        width, height, gap = 40, 30, 6
        x2 = min(size[0] - 4, max(box[2], 4 + 2 * width + gap))
        y1 = box[3] + 8 if box[3] + 8 + height < size[1] else max(4, box[1] - 8 - height)
        for n, (mark, colour, tag) in enumerate((("✗", "#d0453a", "snip-no"), ("✓", "#2f9e5b", "snip-yes"))):
            x = x2 - (2 - n) * width - (1 - n) * gap
            bar.append(canvas.create_rectangle(x, y1, x + width, y1 + height, fill="#ffffff", outline=colour,
                                               width=2, tags=(tag, "snip-bar")))
            bar.append(canvas.create_text(x + width // 2, y1 + height // 2, text=mark, fill=colour,
                                          font=("Segoe UI", 15, "bold"), tags=(tag, "snip-bar")))

    def take() -> None:
        box = state["chosen"]
        if not box:
            return
        shot.crop(box).save(out, "PNG")
        state["kept"] = True
        root.destroy()

    def on_bar(event) -> bool:
        """✓ or ✗ pressed - DONE AS IT IS LET GO, never as it is pressed (the user, 2026-11-30: a right press closed it,
        and its letting go opened the menu of what was under it): the press and its letting go both this window's."""
        hit = canvas.find_overlapping(event.x, event.y, event.x, event.y)
        tags = {tag for item in hit for tag in canvas.gettags(item)}
        if "snip-yes" in tags:
            state["then"] = "take"
            return True
        if "snip-no" in tags:
            state["then"] = "close"
            return True
        return False

    def then() -> bool:
        """What a press asked, done now it is let go - True when there was one."""
        asked, state["then"] = state.get("then"), None
        if asked == "take":
            take()
        elif asked == "close":
            root.destroy()
        return bool(asked)

    def show() -> None:
        state["later"] = None
        box = state["box"]
        if not box:
            canvas.itemconfigure(edge, state="hidden")
            canvas.itemconfigure(clear, image="")
            return
        state["photo"] = bright_of(box)
        canvas.itemconfigure(clear, image=state["photo"])
        canvas.coords(clear, box[0], box[1])
        canvas.coords(edge, *box)
        canvas.itemconfigure(edge, state="normal")
        canvas.tag_raise(edge)
        canvas.tag_raise("snip-bar")                 # ✓ and ✗ above all

    def pressed(event) -> None:
        if whole and bar and on_bar(event):
            return
        state["start"] = (event.x, event.y)
        state["box"] = None
        if whole:
            bar_hide()
            state["chosen"] = None

    def moved(event) -> None:
        if state["start"] is None:
            return
        state["box"] = box_of(state["start"], (event.x, event.y), size)
        if state["later"] is None:
            state["later"] = root.after(FOLLOW_MS, show)

    def let_go(event) -> None:
        if then():
            return
        if state["start"] is None:
            return
        box = box_of(state["start"], (event.x, event.y), size)
        state["start"] = None
        if box is None:
            return                                           # a press: mark again, or Esc
        if whole:
            state["box"] = state["chosen"] = box             # the screenshot: taken only by its tick
            # ✓ AND ✗ FIRST, the part made bright just after (the user, 2026-12-01)
            if state["later"] is not None:
                root.after_cancel(state["later"])
            canvas.coords(edge, *box)
            canvas.itemconfigure(edge, state="normal")
            canvas.tag_raise(edge)
            bar_show(box)
            state["later"] = root.after(1, show)
            return
        shot.crop(box).save(out, "PNG")
        state["kept"] = True
        root.destroy()

    def double(event) -> None:
        box = state["chosen"]
        if whole and box and box[0] <= event.x <= box[2] and box[1] <= event.y <= box[3]:
            state["then"] = "take"                           # taken as it is let go
        elif whole and bar and on_bar(event):
            return
        else:
            pressed(event)

    canvas.bind("<ButtonPress-1>", pressed)
    canvas.bind("<B1-Motion>", moved)
    canvas.bind("<ButtonRelease-1>", let_go)
    canvas.bind("<Double-Button-1>", double)
    # OVER ✓ AND ✗, THE POINTER AS IT ALWAYS IS (the user, 2026-11-30: "点 √，叉的鼠标要变成正常的") - the cross for marking
    canvas.tag_bind("snip-bar", "<Enter>", lambda _event: canvas.configure(cursor="arrow"))
    canvas.tag_bind("snip-bar", "<Leave>", lambda _event: canvas.configure(cursor="crosshair"))
    root.bind("<Return>", lambda _event: take() if whole else None)
    root.bind("<Escape>", lambda _event: root.destroy())
    # A RIGHT PRESS: AS Esc - done as it is let go, so nothing under this window ever hears it (no menu of its own)
    root.bind("<ButtonPress-3>", lambda _event: state.update(then="close"))
    root.bind("<ButtonRelease-3>", lambda _event: then())

    def to_the_front() -> None:
        root.deiconify()
        root.lift()
        root.focus_force()
        mark("shown")
        root.after(1, make_bright)                   # once shown, while the first drag begins
    root.update_idletasks()                          # drawn while hidden, then shown whole
    root.after(1, to_the_front)
    if host is not None:
        host.wait_window(root)                       # its window closed: the Tk stays, for the next
    else:
        root.mainloop()
    return 0 if state["kept"] else 1


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == SERVE:
        sys.exit(serve())
    _said_to_the_log("a window of its own for one press")
    sys.exit(snip(sys.argv[1] if len(sys.argv) > 1 else "", whole=ALL in sys.argv[2:]))
