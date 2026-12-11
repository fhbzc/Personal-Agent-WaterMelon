"""MARKING UP THE SCREEN, AS ON A SLIDE (the user, 2026-11-22: "之前的窗口变成点一下之后，整个屏幕可以画图，然后弹出画笔/矩形之类的
工具，可以写字标注，并且标注之后直接和模型说，模型能在读屏幕的时候看到标注的内容（类似于在slide上做批示的感觉）").

The screen as it is, taken and laid over the whole screen; on it a pen, a box, an arrow and words, in a few colours,
undone with Ctrl+Z. Nothing is sent from here (the user, 2026-11-23: "这个drawing 这里不需要send to the agent"):
the agent sees the screen as marked while it is open, and as it was left for a while after (desktop.py `closed`);
what to say is said in the side panel's chat. Esc, or Done, closes it.
"""
from __future__ import annotations

import io
import logging
import math
import tkinter as tk
from typing import Any, Callable, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

COLOURS = ["#e5484d", "#ffd60a", "#2fbf71", "#3e8ef7", "#ffffff"]
TOOLS = [("pen", "✎ Pen"), ("box", "▭ Box"), ("arrow", "➜ Arrow"), ("text", "T Text")]
WIDTH = 4
BAR_BG, BAR_FG, BAR_ON = "#1f1f22", "#e8e8e8", "#3a3a40"
#: The colour the window system shows through (a see-through sheet's clear parts) - one no stroke is drawn in.
CLEAR = "#010203"


class ScreenMarkup:
    """One sitting of marking the screen up: open with the screen's picture (a PIL image)."""

    def __init__(self, root: tk.Misc, picture: Any, on_send: Callable[[bytes, str], Any],
                 words: Callable[[str], str] = lambda text: text, on_close: Optional[Callable[[], Any]] = None,
                 area: Optional[Tuple[int, int, int, int]] = None, grab: Optional[Callable[[], Any]] = None,
                 live: Optional[bool] = None, bar_at: Optional[Tuple[Optional[int], int]] = None,
                 on_bar_moved: Optional[Callable[[int, int], Any]] = None) -> None:
        """`area`: (x, y, width, height) of the screen it covers, in the window system's units - the screen beside the
        side panel, which is left as it is; none, the whole screen. `picture`: that part of the screen. `grab`: that
        part of the screen taken again now - the picture the marks are drawn on when one is asked for.

        ON THE SCREEN ITSELF (the user, 2026-11-25: "draw on screen你搞错了，为什么你要有个小屏幕出来。你点了之后，我就直接在我的
        屏幕上画，然后你截屏能看到就行了"): where the window system lets a window be see-through (Windows), nothing of the
        screen is copied - a see-through sheet over it takes the strokes, the screen going on under it; the picture the
        agent sees is the screen taken then, the marks drawn on it. Elsewhere, the screen as it was, laid over it."""
        import sys
        from PIL import ImageTk
        self.picture, self.on_send, self.words, self.on_close, self.grab = picture, on_send, words, on_close, grab
        # `bar_at`: where the tools go - (x, y) where they were left, (None, y) beside the button pressed at that height;
        # `on_bar_moved`: told where they are when moved.
        self.bar_at, self.on_bar_moved = bar_at, on_bar_moved
        self.marks: List[Dict[str, Any]] = []
        self.tool, self.colour = "pen", COLOURS[0]
        self._drawing: Optional[Dict[str, Any]] = None
        self.live = (sys.platform == "win32") if live is None else bool(live)
        top = self.top = tk.Toplevel(root)
        top.overrideredirect(True)
        x, y, width, height = area or (0, 0, top.winfo_screenwidth(), top.winfo_screenheight())
        self.scale = picture.width / float(width) if width else 1.0
        self.catcher: Optional[tk.Toplevel] = None
        if self.live:
            # THE PRESSES, ON A SHEET ALL BUT INVISIBLE (a see-through window's clear parts let them pass to what is
            # under it), and THE INK ON A CLEAR ONE above it - its clear parts showing the screen, its strokes pressed
            # on as the sheet is.
            catcher = self.catcher = tk.Toplevel(root)
            catcher.overrideredirect(True)
            catcher.geometry(f"{width}x{height}+{x}+{y}")
            catcher.attributes("-topmost", True)
            catcher.attributes("-alpha", 0.01)
            sheet = tk.Canvas(catcher, width=width, height=height, highlightthickness=0, bd=0, cursor="crosshair",
                              bg="#ffffff")
            sheet.pack(fill="both", expand=True)
            for target in (sheet,):
                target.bind("<ButtonPress-1>", self._down)
                target.bind("<B1-Motion>", self._move)
                target.bind("<ButtonRelease-1>", self._up)
                target.bind("<ButtonPress-3>", lambda _e: self.close())     # a right press: put away
            catcher.bind("<Escape>", lambda _e: self.close())
            catcher.bind("<Control-z>", lambda _e: self.undo())
            top.configure(bg=CLEAR)
        top.geometry(f"{width}x{height}+{x}+{y}")
        top.attributes("-topmost", True)
        if self.live:
            top.attributes("-transparentcolor", CLEAR)
            canvas = self.canvas = tk.Canvas(top, width=width, height=height, highlightthickness=0, bd=0,
                                             cursor="crosshair", bg=CLEAR)
            canvas.pack(fill="both", expand=True)
        else:
            shown = picture.resize((width, height)) if (picture.width, picture.height) != (width, height) else picture
            self._photo = ImageTk.PhotoImage(shown)
            canvas = self.canvas = tk.Canvas(top, width=width, height=height, highlightthickness=0, bd=0,
                                             cursor="crosshair")
            canvas.pack(fill="both", expand=True)
            canvas.create_image(0, 0, image=self._photo, anchor="nw")
            canvas.create_rectangle(1, 1, width - 2, height - 2, outline="#e5484d", width=3)   # a picture, not the screen
        canvas.bind("<ButtonPress-1>", self._down)
        canvas.bind("<B1-Motion>", self._move)
        canvas.bind("<ButtonRelease-1>", self._up)
        # PUT AWAY BY ESC OR A RIGHT PRESS (the user, 2026-11-25: "要按esc或者鼠标右键取消").
        canvas.bind("<ButtonPress-3>", lambda _e: self.close())
        top.bind("<Escape>", lambda _e: self.close())
        top.bind("<Control-z>", lambda _e: self.undo())
        self.bar_window: Optional[tk.Toplevel] = None
        self._bar(width, root, (x, y), height)
        top.lift()
        top.focus_force()
        if self.catcher is not None:              # its keys where the presses are - Esc heard wherever it was drawn
            self.catcher.bind("<Escape>", lambda _e: self.close())
            self.catcher.focus_force()
            self._to_front()
            # NONE OF IT IN A PICTURE OF THE SCREEN (the user, 2026-11-25: "那个draw的panel不会被截屏"): the sheet, the
            # ink and the tools left out of every capture - the screen taken is the screen, the marks drawn on it.
            for window in (self.catcher, self.top, self.bar_window):
                _left_out_of_pictures(window)

    def _to_front(self) -> None:
        """THE INK AND THE TOOLS OVER THE SHEET (the user, 2026-11-25: once drawn, the tools could not be pressed - the
        sheet came over them when pressed): raised again after every press on it."""
        for window in (self.top, self.bar_window):
            if window is None:
                continue
            try:
                window.lift()
            except tk.TclError:
                pass

    # -- the bar of tools and the line to the agent --------------------------------------------------------------------
    def _bar(self, width: int, root: Any = None, at: Tuple[int, int] = (0, 0), height: int = 0) -> None:
        # UPRIGHT, AT THE TOP RIGHT BESIDE THE SIDE PANEL'S BUTTON THAT OPENED IT (the user, 2026-11-22: "这个变成竖直的"):
        # the tools one under another, the colours in a row, then what to tell the agent and Send.
        # ON THE SCREEN ITSELF, A WINDOW OF ITS OWN THAT CAN BE MOVED (the user, 2026-11-25: "你弹出来的那个panel应该可以鼠标
        # 移开的"): dragged by its edge, kept over the ink.
        holder: Any = self.top
        if self.live and root is not None:
            holder = self.bar_window = tk.Toplevel(root)
            holder.overrideredirect(True)
            holder.attributes("-topmost", True)
            holder.configure(bg=BAR_BG)
        bar = tk.Frame(holder, bg=BAR_BG, padx=8, pady=8)
        flat = dict(relief="flat", bg=BAR_BG, fg=BAR_FG, activebackground=BAR_ON, activeforeground=BAR_FG, bd=0,
                    anchor="w", padx=10, pady=4)
        self._tool_buttons: Dict[str, tk.Button] = {}
        for key, label in TOOLS:
            button = tk.Button(bar, text=self.words(label), command=lambda k=key: self._pick(k), **flat)
            button.pack(side="top", fill="x", pady=1)
            self._tool_buttons[key] = button
        dots = tk.Frame(bar, bg=BAR_BG)
        dots.pack(side="top", fill="x", pady=(8, 4))
        self._colour_buttons = []
        for colour in COLOURS:
            dot = tk.Button(dots, text=" ", bg=colour, activebackground=colour, relief="flat", bd=2, width=2,
                            command=lambda c=colour: self._paint(c))
            dot.pack(side="left", padx=2)
            self._colour_buttons.append((colour, dot))
        for label, act in (("Undo", self.undo), ("Clear", self.clear)):
            tk.Button(bar, text=self.words(label), command=act, **flat).pack(side="top", fill="x", pady=1)
        tk.Frame(bar, height=8, bg=BAR_BG).pack(side="top")
        # NOTHING TO SEND FROM HERE (the user, 2026-11-23: "这个drawing 这里不需要send to the agent"): the agent sees the
        # screen as marked while it is open, and as it was left for a while after (desktop.py `closed`) - what to say
        # is said in the side panel's chat. Done closes it.
        self.said = None
        # NO DONE BUTTON (the user, 2026-11-25: "不用那个done 按钮，就现在的退出方法就行"): Esc or a right press puts it away.
        bar.update_idletasks()
        if self.bar_window is not None:
            bar.pack(fill="both", expand=True)
            grip = tk.Label(bar, text="⋮⋮", bg=BAR_BG, fg="#8a8a90", cursor="fleur")
            grip.pack(side="top", fill="x", before=bar.winfo_children()[0])
            self.bar_window.update_idletasks()
            # SET AT ONCE, AND AGAIN ONCE SHOWN (the user, 2026-11-25: "你现在是放在屏幕左上角了"): a place left waiting for
            # the window system's idle turn was lost to the windows shown after it - the tools at (0, 0).
            place = "+{0}+{1}".format(*bar_place(
                at, width, height, self.bar_window.winfo_reqwidth(), self.bar_window.winfo_reqheight(), self.bar_at))
            self.bar_window.geometry(place)
            self.bar_window.update_idletasks()
            self.bar_window.after(80, lambda: self.bar_window.winfo_exists() and self.bar_window.geometry(place))
            held: Dict[str, int] = {}

            def press(event: Any) -> None:
                held.update(x=event.x_root - self.bar_window.winfo_x(), y=event.y_root - self.bar_window.winfo_y())

            def drag(event: Any) -> None:
                if held:
                    self.bar_window.geometry(f"+{event.x_root - held['x']}+{event.y_root - held['y']}")
                    held["moved"] = 1

            def let_go(_event: Any) -> None:
                if held.pop("moved", None) and self.on_bar_moved is not None:   # where it was left, kept
                    try:
                        self.on_bar_moved(self.bar_window.winfo_x(), self.bar_window.winfo_y())
                    except Exception:
                        log.debug("where the tools were left could not be kept", exc_info=True)
            for handle in (grip, bar):
                handle.bind("<ButtonPress-1>", press)
                handle.bind("<B1-Motion>", drag)
                handle.bind("<ButtonRelease-1>", let_go)
            self.bar_window.bind("<Escape>", lambda _e: self.close())
        else:
            bar.place(x=max(0, width - bar.winfo_reqwidth() - 12), y=12)
        self._pick("pen")
        self._paint(self.colour)

    def _pick(self, tool: str) -> None:
        self.tool = tool
        for key, button in self._tool_buttons.items():
            button.configure(bg=BAR_ON if key == tool else BAR_BG)

    def _paint(self, colour: str) -> None:
        self.colour = colour
        for one, dot in self._colour_buttons:
            dot.configure(relief="sunken" if one == colour else "flat")

    # -- drawing ---------------------------------------------------------------------------------------------------
    def _down(self, event: Any) -> None:
        if self.tool == "text":
            self._ask_text(event.x, event.y)
            return
        self._drawing = {"tool": self.tool, "colour": self.colour, "points": [(event.x, event.y)], "ids": []}

    def _move(self, event: Any) -> None:
        mark = self._drawing
        if mark is None:
            return
        points = mark["points"]
        if mark["tool"] == "pen":
            last = points[-1]
            mark["ids"].append(self.canvas.create_line(last[0], last[1], event.x, event.y, fill=mark["colour"],
                                                       width=WIDTH, capstyle="round", smooth=True))
            points.append((event.x, event.y))
            return
        for ident in mark["ids"]:
            self.canvas.delete(ident)
        start = points[0]
        mark["end"] = (event.x, event.y)
        mark["ids"] = self._shape(mark["tool"], start, (event.x, event.y), mark["colour"])

    def _shape(self, tool: str, start: Tuple[int, int], end: Tuple[int, int], colour: str) -> List[int]:
        if tool == "box":
            return [self.canvas.create_rectangle(*start, *end, outline=colour, width=WIDTH)]
        return [self.canvas.create_line(*start, *end, fill=colour, width=WIDTH, arrow="last", arrowshape=(18, 22, 7))]

    def _up(self, _event: Any) -> None:
        if self.catcher is not None:
            self._to_front()                      # the tools over the sheet again
        mark, self._drawing = self._drawing, None
        if mark is None:
            return
        if mark["tool"] != "pen" and not mark.get("end"):
            return
        self.marks.append(mark)

    def _ask_text(self, x: int, y: int) -> None:
        box = tk.Entry(self.top, bg="#ffffff", fg="#111111", relief="flat", width=28)
        box.place(x=x, y=y - 10)
        box.focus_set()

        def done(_event: Any = None) -> None:
            words = box.get().strip()
            box.destroy()
            if words:
                ident = self.canvas.create_text(x, y, text=words, fill=self.colour, anchor="w",
                                                font=("Segoe UI", 18, "bold"))
                self.marks.append({"tool": "text", "colour": self.colour, "points": [(x, y)], "text": words,
                                   "ids": [ident]})
        box.bind("<Return>", done)
        box.bind("<Escape>", lambda _e: box.destroy())
        box.bind("<FocusOut>", done)

    def undo(self) -> None:
        if self.marks:
            for ident in self.marks.pop()["ids"]:
                self.canvas.delete(ident)

    def clear(self) -> None:
        while self.marks:
            self.undo()

    # -- sent ------------------------------------------------------------------------------------------------------
    def rendered(self) -> bytes:
        """The screen's picture with every mark on it, at its own size - a PNG. On the screen itself (`live`): the
        screen as it is NOW, taken again, the marks drawn on it."""
        picture = self.picture
        if self.live and self.grab is not None:
            try:
                picture = self.grab() or picture
            except Exception:
                log.debug("the screen could not be taken again: the marks on the first picture", exc_info=True)
        return render(picture, self.marks, self.scale)

    def send(self) -> None:
        words = self.said.get().strip() if self.said is not None else ""
        if not self.marks and not words:
            self.close()
            return
        try:
            self.on_send(self.rendered(), words)
        except Exception:
            log.warning("the marked-up screen could not be sent", exc_info=True)
        self.close()

    @property
    def open(self) -> bool:
        try:
            return bool(self.top.winfo_exists())
        except tk.TclError:
            return False

    def close(self) -> None:
        for window in (self.top, self.catcher, getattr(self, "bar_window", None)):
            if window is None:
                continue
            try:
                window.destroy()
            except tk.TclError:
                pass
        if self.on_close is not None:
            try:
                self.on_close()
            except Exception:
                log.debug("after marking up the screen", exc_info=True)


def bar_place(at: Tuple[int, int], width: int, height: int, wide: int, tall: int,
              bar_at: Optional[Tuple[Optional[int], int]] = None) -> Tuple[int, int]:
    """Where the tools' window goes: where they were left; else at the right edge of what is drawn on - beside the side
    panel - at the height of the button pressed (its middle there), or at the top; kept on the screen drawn on."""
    right = at[0] + max(0, width - wide - 12)
    if bar_at is None:
        return right, at[1] + 12
    x, y = bar_at
    if x is None:
        x, y = right, y - tall // 2
    low = at[1] + max(0, (height or tall) - tall - 4)
    return x, max(at[1] + 4, min(int(y), low))


def _left_out_of_pictures(window: Any) -> None:
    """A window left out of every picture taken of the screen (Windows 10 2004 and later: WDA_EXCLUDEFROMCAPTURE, as the
    side panel's - platform_layer/panel_host.py). Nothing where it cannot be."""
    import sys
    if window is None or sys.platform != "win32":
        return
    try:
        import ctypes
        window.update_idletasks()
        handle = int(window.wm_frame(), 16)
        ctypes.windll.user32.SetWindowDisplayAffinity(ctypes.c_void_p(handle), 0x11)
    except Exception:
        log.debug("a drawing window could not be left out of pictures", exc_info=True)


def render(picture: Any, marks: List[Dict[str, Any]], scale: float = 1.0) -> bytes:
    """The marks drawn on the picture (each point scaled from the screen to the picture's pixels)."""
    from PIL import ImageDraw, ImageFont
    image = picture.convert("RGB").copy()
    draw = ImageDraw.Draw(image)
    width = max(2, int(round(WIDTH * scale)))
    at = lambda point: (point[0] * scale, point[1] * scale)  # noqa: E731
    font = None
    for name in ("msyhbd.ttc", "msyh.ttc", "arialbd.ttf", "Arial Bold.ttf", "PingFang.ttc", "DejaVuSans-Bold.ttf"):
        try:
            font = ImageFont.truetype(name, max(14, int(24 * scale)))
            break
        except OSError:
            continue
    for mark in marks:
        colour, points = mark["colour"], [at(one) for one in mark["points"]]
        if mark["tool"] == "pen" and len(points) > 1:
            draw.line(points, fill=colour, width=width, joint="curve")
        elif mark["tool"] == "box" and mark.get("end"):
            (x0, y0), (x1, y1) = points[0], at(mark["end"])
            draw.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], outline=colour, width=width)
        elif mark["tool"] == "arrow" and mark.get("end"):
            start, end = points[0], at(mark["end"])
            draw.line([start, end], fill=colour, width=width)
            angle = math.atan2(end[1] - start[1], end[0] - start[0])
            size = 20 * scale
            head = [end, (end[0] - size * math.cos(angle - 0.4), end[1] - size * math.sin(angle - 0.4)),
                    (end[0] - size * math.cos(angle + 0.4), end[1] - size * math.sin(angle + 0.4))]
            draw.polygon(head, fill=colour)
        elif mark["tool"] == "text" and mark.get("text"):
            draw.text((points[0][0], points[0][1] - 12 * scale), mark["text"], fill=colour, font=font)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def marks_said(marks: List[Dict[str, Any]]) -> str:
    """What was marked, in words for the model: its words written, and how many boxes, arrows and strokes."""
    texts = [str(one.get("text")) for one in marks if one.get("tool") == "text" and one.get("text")]
    counts = {kind: sum(1 for one in marks if one.get("tool") == kind) for kind in ("box", "arrow", "pen")}
    parts = [f"{n} {kind}{'es' if kind == 'box' and n > 1 else 's' if n > 1 else ''}" for kind, n in counts.items() if n]
    return "; ".join(filter(None, [", ".join(parts), ("written on it: " + " | ".join(texts)) if texts else ""]))


__all__ = ["ScreenMarkup", "render", "marks_said"]
