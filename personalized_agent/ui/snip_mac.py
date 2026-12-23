"""THE SCREENSHOT ON A MAC, AS ON WINDOWS (the user, 2026-12-21: "Mac截图为什么是选中位置直接截图，windows上不是可以调整什么的
吗" - the Mac's own toolbar came with last time's box already drawn, "和windows也不一样" - "把 Windows 那套截图程序移植到
Mac"): the screen the pointer is on frozen and dimmed; a drag marks a part, which may then be moved or sized by its edges
and corners; ✓ takes it, ✗ or Esc lets it go; the loupe by the pointer as on Windows.

One window, not Windows' layers (snip.py `_Layers` - made of what only Windows has: a colour seen through, a press let
through): the frozen screen drawn dimmed on one canvas, the part marked drawn bright over it. Over the menu bar and the
Dock (an AppKit window level), no icon in the Dock. The drag's sums are snip.py's own (box_of, grip_of, changed, the
loupe's).

THE SCREEN IS READ BY ITS OWN PERMISSION (System Settings > Privacy & Security > Screen Recording): not given, the
system is asked once (its own window) and NOT_ALLOWED is answered - the application then takes the Mac's own screenshot.
A Retina screen's pixels: the frozen screen is shown a point a pixel (as Tk draws), the part taken from the screen's own
pixels, whole.
"""

from __future__ import annotations

import ctypes
import sys
from types import SimpleNamespace
from typing import Tuple

from . import snip as _snip

#: Answered when this application may not see the screen (snip's own: 0 taken, 1 not, 2 cannot be done here).
NOT_ALLOWED = 3
#: Over the menu bar and the Dock: NSScreenSaverWindowLevel.
LEVEL = 1000
#: canJoinAllSpaces | fullScreenAuxiliary: over a full-screen app's own space too.
SPACES = 1 | 256
FONT = "Helvetica Neue"
#: Tk's own pointers on a Mac (its Windows names are not there); a corner has none of its own.
CURSOR = {"n": "resizeupdown", "s": "resizeupdown", "e": "resizeleftright", "w": "resizeleftright",
          "nw": "crosshair", "se": "crosshair", "ne": "crosshair", "sw": "crosshair"}
MOVE_CURSOR, BAR_CURSOR, MARK_CURSOR = "openhand", "pointinghand", "crosshair"


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class _Rect(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double), ("w", ctypes.c_double), ("h", ctypes.c_double)]


def _framework(name: str):
    return ctypes.cdll.LoadLibrary(f"/System/Library/Frameworks/{name}.framework/{name}")


def may_see_screen(ask: bool = True) -> bool:
    """Whether this application may read the screen; not, and `ask`: the system's own ask, shown once."""
    cg = _framework("CoreGraphics")
    cg.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
    if cg.CGPreflightScreenCaptureAccess():
        return True
    if ask:
        cg.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
        cg.CGRequestScreenCaptureAccess()
    return False


def screen_under_the_pointer() -> Tuple[int, int, int, int]:
    """The screen the pointer is on: (left, top, right, bottom) in points, the main screen's top left (0, 0)."""
    cg = _framework("CoreGraphics")
    cf = _framework("CoreFoundation")
    cg.CGEventCreate.restype, cg.CGEventCreate.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
    cg.CGEventGetLocation.restype, cg.CGEventGetLocation.argtypes = _Point, [ctypes.c_void_p]
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    event = cg.CGEventCreate(None)
    at = cg.CGEventGetLocation(event)
    cf.CFRelease(event)
    ids, count = (ctypes.c_uint32 * 16)(), ctypes.c_uint32(0)
    cg.CGGetDisplaysWithPoint.argtypes = [_Point, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
                                          ctypes.POINTER(ctypes.c_uint32)]
    cg.CGGetDisplaysWithPoint(at, 16, ids, ctypes.byref(count))
    cg.CGMainDisplayID.restype = ctypes.c_uint32
    display = ids[0] if count.value else cg.CGMainDisplayID()
    cg.CGDisplayBounds.restype, cg.CGDisplayBounds.argtypes = _Rect, [ctypes.c_uint32]
    bounds = cg.CGDisplayBounds(display)
    left, top = int(round(bounds.x)), int(round(bounds.y))
    return left, top, left + int(round(bounds.w)), top + int(round(bounds.h))


def _objc():
    """(a message sender, a class by its name) of the Objective-C runtime - only once Tk has made its NSApplication."""
    objc = ctypes.cdll.LoadLibrary("/usr/lib/libobjc.A.dylib")
    objc.objc_getClass.restype, objc.objc_getClass.argtypes = ctypes.c_void_p, [ctypes.c_char_p]
    objc.sel_registerName.restype, objc.sel_registerName.argtypes = ctypes.c_void_p, [ctypes.c_char_p]
    send = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value

    def msg(receiver, name: bytes, *args, restype=ctypes.c_void_p, argtypes=()):
        call = ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes)(send)
        return call(receiver, objc.sel_registerName(name), *args)
    return msg, objc.objc_getClass


#: Tk's pointer names as AppKit's own (NSCursor's class methods).
NS_CURSOR = {"crosshair": b"crosshairCursor", "openhand": b"openHandCursor", "closedhand": b"closedHandCursor",
             "resizeupdown": b"resizeUpDownCursor", "resizeleftright": b"resizeLeftRightCursor",
             "pointinghand": b"pointingHandCursor"}


def set_pointer(name: str) -> None:
    """THE POINTER SET BY APPKIT ITSELF (the user, 2026-12-21: over ✓ and ✗ "必须要点一下才会换手形" - a borderless window,
    which AppKit does not take as one that may have the keys, is not given the pointers Tk asks for till it is
    pressed): NSCursor's own, set now. Nothing when it cannot be."""
    try:
        msg, cls = _objc()
        cursor = msg(cls(b"NSCursor"), NS_CURSOR.get(name, b"crosshairCursor"))
        msg(cursor, b"set", restype=None)
    except Exception:
        pass


def _over_everything() -> str:
    """This process's windows over the menu bar and the Dock, on every space, no icon in the Dock, and given the keys -
    "" when done, else why not."""
    try:
        msg, cls = _objc()
        app = msg(cls(b"NSApplication"), b"sharedApplication")
        msg(app, b"setActivationPolicy:", 1, restype=ctypes.c_bool, argtypes=(ctypes.c_long,))      # accessory
        windows = msg(app, b"windows")
        for n in range(int(msg(windows, b"count", restype=ctypes.c_ulong) or 0)):
            window = msg(windows, b"objectAtIndex:", n, argtypes=(ctypes.c_ulong,))
            msg(window, b"setLevel:", LEVEL, restype=None, argtypes=(ctypes.c_long,))
            msg(window, b"setCollectionBehavior:", SPACES, restype=None, argtypes=(ctypes.c_ulong,))
        msg(app, b"activateIgnoringOtherApps:", True, restype=None, argtypes=(ctypes.c_bool,))
        return ""
    except Exception as error:                       # shown as a window as Tk has it
        return f"{type(error).__name__}: {error}"


def snip(out: str) -> int:
    """The part marked, kept at `out` by its tick: 0 when one was, 1 when not, 2 where it cannot be done, NOT_ALLOWED
    when the screen may not be read."""
    if sys.platform != "darwin" or not out:
        return 2
    import os
    import subprocess
    import tempfile
    import time
    import tkinter as tk

    from PIL import Image, ImageEnhance, ImageTk
    times = _snip.TIMES
    times.clear()
    began = time.perf_counter()

    def mark(name: str) -> None:
        times[name] = round((time.perf_counter() - began) * 1000)

    if not may_see_screen():
        return NOT_ALLOWED
    left, top, right, bottom = screen_under_the_pointer()
    size = width, height = right - left, bottom - top
    held = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    held.close()
    try:
        subprocess.run(["screencapture", "-x", "-R", f"{left},{top},{width},{height}", "-t", "png", held.name],
                       timeout=30, check=False)
        shot = Image.open(held.name)
        shot.load()
        shot = shot.convert("RGB")
    finally:
        try:
            os.unlink(held.name)
        except OSError:
            pass
    mark("grabbed")
    scale = shot.width / float(width)                # the screen's pixels to a point: 2 on a Retina screen
    whole = round(scale)
    if (whole, whole) != (1, 1) and abs(scale - whole) < 0.01 and shot.size == (width * whole, height * whole):
        seen = shot.reduce(whole)
    elif shot.size != size:
        seen = shot.resize(size, Image.BILINEAR)
    else:
        seen = shot

    root = tk.Tk()
    root.withdraw()
    root.overrideredirect(True)
    root.configure(bg="#000000")
    root.geometry(f"{width}x{height}+{left}+{top}")
    canvas = tk.Canvas(root, width=width, height=height, highlightthickness=0, bd=0, bg="#000000",
                       cursor=MARK_CURSOR)
    canvas.pack()
    dimmed = ImageTk.PhotoImage(ImageEnhance.Brightness(seen).enhance(0.55), master=root)
    bright = ImageTk.PhotoImage(seen, master=root)
    mark("drawn")
    canvas.create_image(0, 0, image=dimmed, anchor="nw")
    clear = canvas.create_image(0, 0, anchor="nw")
    edge = canvas.create_rectangle(0, 0, 0, 0, outline="#4b91ff", width=2, state="hidden")
    grips = [canvas.create_rectangle(0, 0, 0, 0, fill="#4b91ff", outline="#ffffff", state="hidden",
                                     tags=("snip-grip",)) for _ in range(8)]
    said = canvas.create_text(width // 2, 44, fill="#ffffff", font=(FONT, 15, "bold"),
                              text="Drag over what to take, then press the tick - Esc to cancel")
    # THE LOUPE (snip.py loupe_*): its ground first, so moving its tag moves it by the ground's corner
    lens_w, lens_h = _snip.LOUPE_W, _snip.LOUPE_H + _snip.LOUPE_TEXT
    canvas.create_rectangle(0, 0, lens_w, lens_h, fill="#202020", outline="", tags=("snip-lens",))
    lens_image = canvas.create_image(0, 0, anchor="nw", tags=("snip-lens",))
    zoom, cells = _snip.LOUPE_ZOOM, _snip.LOUPE_CELLS
    mid_x, mid_y = (cells[0] // 2) * zoom, (cells[1] // 2) * zoom
    canvas.create_line(0, mid_y + zoom // 2, lens_w, mid_y + zoom // 2, fill="#4b91ff", tags=("snip-lens",))
    canvas.create_line(mid_x + zoom // 2, 0, mid_x + zoom // 2, _snip.LOUPE_H, fill="#4b91ff", tags=("snip-lens",))
    canvas.create_rectangle(mid_x, mid_y, mid_x + zoom, mid_y + zoom, outline="#ffffff", tags=("snip-lens",))
    canvas.create_rectangle(0, 0, lens_w - 1, _snip.LOUPE_H - 1, outline="#ffffff", tags=("snip-lens",))
    lens_pos = canvas.create_text(8, _snip.LOUPE_H + 5, anchor="nw", fill="#ffffff", font=(FONT, 11), text="",
                                  tags=("snip-lens",))
    lens_rgb = canvas.create_text(8, _snip.LOUPE_H + 24, anchor="nw", fill="#ffffff", font=(FONT, 11), text="",
                                  tags=("snip-lens",))
    lens_swatch = canvas.create_rectangle(lens_w - 22, _snip.LOUPE_H + 26, lens_w - 8, _snip.LOUPE_H + 38,
                                          outline="#ffffff", tags=("snip-lens",))
    canvas.itemconfigure("snip-lens", state="hidden")
    state = {"start": None, "box": None, "chosen": None, "moving": None, "then": None, "kept": False,
             "later": None, "photo": None, "lens": None, "cursor": MARK_CURSOR, "at": (0, 0)}
    # ✓ AND ✗, WIDGETS OF THEIR OWN, EACH ITS OWN HAND (the user, 2026-12-21: "鼠标放到√叉的位置，没有变成手形" - drawn on
    # the canvas, the canvas's pointer changed as the pointer moved over them did not show on a Mac): Tk gives a widget's
    # pointer as the pointer comes into it. Pressed there, never the canvas's press.
    pad = tk.Frame(root, bg="#000000", bd=0, highlightthickness=0)
    for n, (sign, colour, asked) in enumerate((("✗", "#d0453a", "close"), ("✓", "#2f9e5b", "take"))):
        rim = tk.Frame(pad, bg=colour, bd=0, highlightthickness=0, cursor=BAR_CURSOR)
        rim.grid(row=0, column=n, padx=(0, 6) if n == 0 else 0)
        face = tk.Label(rim, text=sign, fg=colour, bg="#ffffff", font=(FONT, 17, "bold"), width=2, bd=0,
                        cursor=BAR_CURSOR)
        face.pack(padx=2, pady=2, ipady=1)
        for one in (rim, face):
            one.bind("<ButtonPress-1>", lambda _event, asked=asked: state.update(then=asked))
            one.bind("<ButtonRelease-1>", lambda _event: then())
            one.bind("<Enter>", lambda _event: (lens_hide(), set_pointer(BAR_CURSOR)))
            one.bind("<Motion>", lambda _event: set_pointer(BAR_CURSOR))
            one.bind("<Leave>", lambda _event: (state.update(cursor=""), set_pointer(MARK_CURSOR)))
    bar: list = []

    def pointer(want: str) -> None:
        if state["cursor"] != want:
            state["cursor"] = want
            try:
                canvas.configure(cursor=want)
            except tk.TclError:
                canvas.configure(cursor=MARK_CURSOR)
            set_pointer(want)

    def fade(step: int = 0) -> None:
        try:
            if step >= _snip.FADE_STEPS:
                canvas.delete(said)
                return
            grey = int(255 - (255 - _snip.FADE_TO) * (step + 1) / _snip.FADE_STEPS)
            canvas.itemconfigure(said, fill=f"#{grey:02x}{grey:02x}{grey:02x}")
            root.after(_snip.FADE_MS // _snip.FADE_STEPS, fade, step + 1)
        except Exception:
            pass                                     # gone meanwhile

    def bright_of(box):
        part = tk.PhotoImage(master=root, width=box[2] - box[0], height=box[3] - box[1])
        part.tk.call(str(part), "copy", str(bright), "-from", box[0], box[1], box[2], box[3], "-to", 0, 0)
        return part

    def place(box) -> None:
        """The part marked bright, its edge and its handles - None: none of them."""
        if box is None:
            canvas.itemconfigure(clear, image="")
            canvas.itemconfigure(edge, state="hidden")
            canvas.itemconfigure("snip-grip", state="hidden")
            return
        state["photo"] = bright_of(box)
        canvas.itemconfigure(clear, image=state["photo"])
        canvas.coords(clear, box[0], box[1])
        canvas.coords(edge, *box)
        canvas.itemconfigure(edge, state="normal")
        x1, y1, x2, y2 = box
        across, down = (x1 + 3, (x1 + x2) // 2, x2 - 3), (y1 + 3, (y1 + y2) // 2, y2 - 3)
        spots = [(x, y) for y in down for x in across if (x, y) != (across[1], down[1])]
        for item, (x, y) in zip(grips, spots):
            canvas.coords(item, x - 3, y - 3, x + 3, y + 3)
        canvas.itemconfigure("snip-grip", state="normal")
        canvas.tag_raise(edge)
        canvas.tag_raise("snip-grip")
        canvas.tag_raise("snip-bar")
        canvas.tag_raise("snip-lens")

    def place_soon(box) -> None:
        state["box"] = box
        if state["later"] is None:
            state["later"] = root.after(_snip.FOLLOW_MS, place_now)

    def place_now() -> None:
        state["later"] = None
        place(state["box"])

    def lens_show(x: int, y: int) -> None:
        try:
            x, y = max(0, min(int(x), width - 1)), max(0, min(int(y), height - 1))
            px, py = min(int(x * scale), shot.width - 1), min(int(y * scale), shot.height - 1)
            part = shot.crop(_snip.loupe_crop(px, py)).resize((_snip.LOUPE_W, _snip.LOUPE_H), Image.NEAREST)
            state["lens"] = ImageTk.PhotoImage(part, master=root)
            canvas.itemconfigure(lens_image, image=state["lens"])
            where, rgb, fill = _snip.loupe_words(int(left * scale) + px, int(top * scale) + py,
                                                 shot.getpixel((px, py)))
            canvas.itemconfigure(lens_pos, text=where)
            canvas.itemconfigure(lens_rgb, text=rgb)
            canvas.itemconfigure(lens_swatch, fill=fill)
            canvas.moveto("snip-lens", *_snip.loupe_place(x, y, size))
            canvas.itemconfigure("snip-lens", state="normal")
            canvas.tag_raise("snip-lens")
        except Exception:
            lens_hide()

    def lens_hide() -> None:
        canvas.itemconfigure("snip-lens", state="hidden")

    def bar_hide() -> None:
        for item in bar:
            canvas.delete(item)
        bar.clear()

    def bar_show(box) -> None:
        bar_hide()
        pad.update_idletasks()
        w, h = pad.winfo_reqwidth(), pad.winfo_reqheight()
        x2 = min(width - 4, max(box[2], 4 + w))
        y1 = box[3] + 8 if box[3] + 8 + h < height else max(4, box[1] - 8 - h)
        bar.append(canvas.create_window(x2 - w, y1, window=pad, anchor="nw", tags=("snip-bar",)))

    def take() -> None:
        box = state["chosen"]
        if not box:
            return
        x1, y1, x2, y2 = box
        shot.crop((int(x1 * scale), int(y1 * scale), int(x2 * scale), int(y2 * scale))).save(out, "PNG")
        state["kept"] = True
        root.destroy()

    def then() -> bool:
        """What a press asked, done now it is let go (never as it is pressed - snip.py)."""
        asked, state["then"] = state["then"], None
        if asked == "take":
            take()
        elif asked == "close":
            root.destroy()
        return bool(asked)

    def hover(event) -> None:
        if state["moving"]:
            grip = state["moving"][1]
        else:
            grip = _snip.grip_of(state["chosen"], event.x, event.y) if state["chosen"] else ""
            if not grip and not _snip.inside(state["chosen"], event.x, event.y):
                grip = None
        if grip is None or (grip and state["moving"]):
            lens_show(event.x, event.y)
        else:
            lens_hide()
        pointer(MARK_CURSOR if grip is None else CURSOR.get(grip, MOVE_CURSOR) if grip else MOVE_CURSOR)

    def pressed(event) -> None:
        grip = _snip.grip_of(state["chosen"], event.x, event.y)
        if grip or _snip.inside(state["chosen"], event.x, event.y):
            state["moving"] = (state["chosen"], grip, event.x, event.y)       # moved, or sized by that edge
            state["start"] = None
            if not grip:
                pointer("closedhand")
            return
        state["moving"] = None
        state["start"] = (event.x, event.y)

    def moved(event) -> None:
        if state["moving"]:
            box, grip, x, y = state["moving"]
            bar_hide()                               # ✓ and ✗ back where it stops
            place_soon(_snip.changed(box, grip, (event.x - x, event.y - y), size))
            if grip:
                lens_show(event.x, event.y)
            return
        if state["start"] is None:
            return
        lens_show(event.x, event.y)
        box = _snip.box_of(state["start"], (event.x, event.y), size)
        if box is None:
            return
        if state["chosen"] is not None:              # a new drag: the part before let go only now
            state["chosen"] = None
            bar_hide()
        place_soon(box)

    def let_go(event) -> None:
        if then():
            return
        if state["moving"]:
            box, grip, x, y = state["moving"]
            state["moving"] = None
            box = _snip.changed(box, grip, (event.x - x, event.y - y), size)
        elif state["start"] is not None:
            box = _snip.box_of(state["start"], (event.x, event.y), size)
            state["start"] = None
            if box is None:
                return                               # a press: mark again, or Esc
        else:
            return
        if state["later"] is not None:
            root.after_cancel(state["later"])
            state["later"] = None
        state["box"] = state["chosen"] = box         # taken only by its tick
        place(box)
        bar_show(box)
        hover(event)

    def double(event) -> None:
        box = state["chosen"]
        if box and _snip.inside(box, event.x, event.y) and not _snip.grip_of(box, event.x, event.y):
            state["then"] = "take"                   # taken as it is let go
        else:
            pressed(event)

    canvas.bind("<Motion>", hover)
    canvas.bind("<ButtonPress-1>", pressed)
    canvas.bind("<B1-Motion>", moved)
    canvas.bind("<ButtonRelease-1>", let_go)
    canvas.bind("<Double-Button-1>", double)
    root.bind("<Return>", lambda _event: take())
    root.bind("<KP_Enter>", lambda _event: take())
    root.bind("<Escape>", lambda _event: root.destroy())
    for button in (2, 3):                            # a Mac's right press is Tk's 2
        root.bind(f"<ButtonPress-{button}>", lambda _event: state.update(then="close"))
        root.bind(f"<ButtonRelease-{button}>", lambda _event: then())

    # THE POINTER FOLLOWED BY ITSELF (the user, 2026-12-21: the loupe's "rgb, pos不会跟着鼠标动", ✓ and ✗ a hand only
    # once pressed): AppKit sends a borderless window no moves of the pointer till it is pressed - so where the pointer
    # is is read every FOLLOW_MS while the window is open, and the loupe, the pointer over ✓ and ✗ and over the part
    # marked follow it from that. Gone with the window.
    def follow() -> None:
        try:
            x, y = root.winfo_pointerxy()
        except Exception:
            return                                   # the window gone
        x, y = x - left, y - top
        if (x, y) != state["at"]:
            state["at"] = (x, y)
            spot = canvas.bbox("snip-bar") if bar else None
            if spot and spot[0] <= x <= spot[2] and spot[1] <= y <= spot[3]:
                lens_hide()
                if state["cursor"] != BAR_CURSOR:
                    state["cursor"] = BAR_CURSOR
                    set_pointer(BAR_CURSOR)
            elif state["start"] is None and not state["moving"]:
                hover(SimpleNamespace(x=x, y=y))
        root.after(_snip.FOLLOW_MS, follow)

    def to_the_front() -> None:
        root.deiconify()
        root.update_idletasks()
        why = _over_everything()
        if why:
            _snip._said_to_the_log(f"a Mac screenshot: not over everything - {why}")
        root.geometry(f"{width}x{height}+{left}+{top}")       # where AppKit may have moved it, put back
        root.lift()
        root.focus_force()
        canvas.focus_set()
        mark("shown")
        try:
            x, y = root.winfo_pointerxy()
            lens_show(x - left, y - top)
        except Exception:
            pass
        root.after(_snip.SAID_MS, fade)
        root.after(_snip.FOLLOW_MS, follow)

    root.update_idletasks()
    root.after(1, to_the_front)
    root.mainloop()
    _snip._said_to_the_log(f"a Mac screenshot: {'taken' if state['kept'] else 'not taken'} - {width}x{height} points, "
                           f"{scale:g} pixels a point, ms {times}")
    return 0 if state["kept"] else 1
