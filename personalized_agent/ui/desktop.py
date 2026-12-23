"""Desktop agent window (sections 5-7).

A frameless always-on-top character window:

* single click  -> conversation interface (section 7.1)
* double click  -> Overview interface (section 7.2)
* right click   -> States menu: Settings, Graph, Debugger (section 7.3)
* the agent may raise something itself when it is worth saying (section 7.4).
  It does so in a bubble beside the character, in a warmer colour than an
  ordinary one, and never by opening a window over what the user is doing.
  The user can switch the whole thing off in Settings.

Bubbles arrive one at a time and stay until they are answered. Each carries
the buttons of the question it belongs to, or a single acknowledgement when
there is no question behind it.

Tk must own the main thread, so all backend work happens in worker threads and
comes back through a queue drained by the Tk event loop.
"""

from __future__ import annotations

import collections
import json
import logging
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
import urllib.parse
import webbrowser
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..common import chooser, interface_words
from . import sizes
from .on_top import on_release

log = logging.getLogger(__name__)

try:
    from PIL import Image, ImageTk

    PIL_AVAILABLE = True
except Exception:  # pragma: no cover - optional dependency
    PIL_AVAILABLE = False

#: The tallest a notification's picture is drawn in the bubble, in pixels.
BUBBLE_PICTURE_HEIGHT = 220


#: An ordinary bubble: something happened, and the user may read it or not.
#:
#: ``accent`` is the surface a primary button sits on, and ``on_accent`` the
#: colour its text is written in. They are named separately from ``edge``
#: because the quiet bubble deliberately has no visible edge - its edge *is*
#: its background - and a button drawn as "edge behind, background in front"
#: therefore wrote its label in its own background colour. The OK on a passive
#: notice is always the primary button, so it was always the invisible one.
QUIET_BUBBLE = {"bg": "#181819", "fg": "#ffffff", "edge": "#313133",
                "accent": "#313133", "on_accent": "#ffffff"}

#: The agent raising something of its own accord (section 7.4). Warmer, with a
#: visible edge, and it borrows the amber already used for the notification
#: state so the character and the bubble are saying the same thing.
#:
#: This is deliberately the *only* difference between the two. Emphasis is a
#: colour and a few extra seconds - never a window that takes focus, because
#: the agent cannot know that what it has to say is worth the user's place in
#: whatever they were reading.
EMPHATIC_BUBBLE = {"bg": "#2b2519", "fg": "#f4e6cf", "edge": "#eba55a",
                   "accent": "#eba55a", "on_accent": "#2b2519"}

#: HOW A BUBBLE LOOKS (the user, 2026-11-01: "nicer, today's look"): a dark
#: card with a thin outline, rounded where Windows rounds windows; a line at
#: its top saying what it is, and how many wait behind it; its title in bold
#: over its words; its buttons flat and rounded - the one to press filled -
#: and "a bad one" a quiet link. The agent's own word keeps its warm amber.
BUBBLE_LOOK = {
    False: {"outline": "#313133", "bg": "#181819", "ink": "#ffffff", "muted": "#94979d",
            "dot": "#4b91ff", "button": "#313133", "button_hover": "#3d3d40",
            "primary": "#4b91ff", "primary_hover": "#6aa5ff", "on_primary": "#ffffff"},
    True: {"outline": "#eba55a", "bg": "#2a2418", "ink": "#f6ead6", "muted": "#c9b391",
           "dot": "#eba55a", "button": "#3a3122", "button_hover": "#4a3f2c",
           "primary": "#eba55a", "primary_hover": "#f3b874", "on_primary": "#2a2418"},
}

#: EACH KIND IN ITS OWN COLOUR, on the line of what waits and on its bubble's dot (the user,
#: 2026-11-07: "推荐用黄色，总结用绿色"): a notification blue, a summary green, a recommendation
#: yellow - a clear yellow, not the amber of a notification said loud.
#: How large the picture that went with a side panel message is kept, its longer side in pixels.
SIDE_PICTURE_SIDE = 1280
WAITING_INK = {"notifications": "#6aa5ff", "summaries": "#5fd1b3", "recommendations": "#f2d14b",
               "headsup": "#ff9a5c", "agentchat": "#b89cff"}  # as the side panel's (styles.css)
SUMMARY_DOT = WAITING_INK["summaries"]

#: WHAT THE MODEL RECOMMENDS LOOKS ITS OWN (the user, 2026-11-04): no notification.
RECOMMENDED_LOOK = {"outline": "#2f6f62", "bg": "#14302b", "ink": "#e6f3ef", "muted": "#9cc4b9",
                    "dot": "#5fd1b3", "button": "#1f4640", "button_hover": "#2a5a52",
                    "primary": "#2e9e83", "primary_hover": "#3bb697", "on_primary": "#ffffff"}

#: A word, or one character of a language written without spaces.
_WRAPS_AT = re.compile(r"[\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef]|[^\s\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef]+\s*|\s+")


def lines_of(text: str, measure: Any, wide: int) -> int:
    """How many lines words wrap to, `wide` pixels across."""
    lines = 0
    for paragraph in str(text).split("\n"):
        lines += 1
        used = 0
        for piece in _WRAPS_AT.findall(paragraph):
            size = measure(piece.rstrip()) if piece.strip() else 0
            if used and used + size > wide:
                lines += 1
                used = 0
            if size > wide:                  # one word wider than the line
                lines += size // max(1, wide)
                size %= max(1, wide)
            used += measure(piece) if used + size <= wide and piece.strip() else size
    return max(1, lines)


#: There is no timeout, and that is the point. A bubble stays until it is
#: answered. One that erased itself after a few seconds was a notification the
#: user had to happen to be looking at - and when it carried a question, the
#: question went with it.


#: How long after the window appears it is watched for not answering.
WATCHED_AT_START_SECONDS = 90


def _watch_the_window_at_start(ui: Any) -> None:
    """WHETHER THE AGENT'S WINDOW ANSWERS while the agent starts - asked of
    Windows the way it asks before showing the busy cursor over a window -
    and, when it does not, what its thread and the busy ones were doing,
    in the log. For the first minute and a half only; Windows only."""
    if sys.platform != "win32":
        return
    import ctypes
    import traceback
    from ctypes import wintypes

    try:
        hwnd = int(ui.agent_window.wm_frame(), 16)
    except Exception:                               # pragma: no cover
        return
    window_thread = threading.get_ident()
    user32 = ctypes.windll.user32
    user32.SendMessageTimeoutW.argtypes = (
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
        wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t))

    def where(frame: Any) -> str:
        from .stall_watch import stack_of
        stack = stack_of(frame)                     # no source lines read (stall_watch.stack_of)
        ours = [one for one in stack if "personalized_agent" in one.filename]
        shown = (ours[-3:] if ours else []) + [stack[-1]]
        return " > ".join(f"{one.filename.rsplit(chr(92), 1)[-1].rsplit('/', 1)[-1]}"
                          f":{one.lineno} {one.name}" for one in shown)

    def watch() -> None:
        began = time.monotonic()
        told = 0
        while time.monotonic() - began < WATCHED_AT_START_SECONDS and told < 12:
            out = ctypes.c_size_t()
            asked = time.monotonic()
            answered = user32.SendMessageTimeoutW(hwnd, 0, 0, 0, 0x2, 1000,
                                                  ctypes.byref(out))
            took = time.monotonic() - asked
            if not answered or took > 0.5:
                told += 1
                frames = sys._current_frames()
                busy = []
                for one in threading.enumerate():
                    frame = frames.get(one.ident)
                    if frame is None or one.ident in (window_thread,
                                                      threading.get_ident()):
                        continue
                    from .stall_watch import stack_of
                    last = stack_of(frame)[-1].name
                    if last in ("wait", "sleep", "select", "_wait_for_tstate_lock",
                                "read_directory_changes", "accept", "get"):
                        continue
                    busy.append(f"{one.name}: {where(frame)}")
                log.info("the agent window did not answer for %.1fs, %.0fs after "
                         "it appeared. Its thread: %s. Busy: %s", took,
                         asked - began,
                         where(frames[window_thread]) if window_thread in frames
                         else "?", " | ".join(busy[:8]) or "nothing")
            time.sleep(0.25)

    threading.Thread(target=watch, name="window-watch", daemon=True).start()


#: How much of the screen a notification's words take before they scroll.
WORDS_SHARE_OF_SCREEN = 0.45
#: The bar beside them: the strip that takes the mouse and the thumb drawn in it, as on sizes.REFERENCE.
BAR_WIDE, BAR_THUMB = 16, 8
#: How far two fingers open or close for one step of zoom.
PINCH_STEP = 0.12


def zoom_popups(desk: Any, step: int) -> None:
    """ONE ZOOM FOR EVERY WINDOW OF THE AGENT'S (the user, 2026-11-05: "不要每个panel独立，而是和Muse一样的
    缩放逻辑"): what one is zoomed to, all are - and the next to open. A hidden setting."""
    step = sizes.within_zoom(step)
    if step == sizes.popup_zoom(desk.config):
        return
    try:
        desk.config.set("popup_zoom", step, internal=True)
    except Exception:                        # pragma: no cover - the windows still follow
        log.debug("the windows' zoom could not be kept", exc_info=True)
    told = [getattr(desk, "_redraw_bubble", None), getattr(desk, "_redraw_waiting", None)]
    for one in told:
        try:
            if one is not None:
                one()
        except Exception:                    # one window's trouble is not the others'
            log.debug("a window could not be zoomed", exc_info=True)


def window_writes(desk: Any) -> Any:
    """The window's writes, handed over (later_writes.py) - made the first time they are asked for."""
    later = getattr(desk, "_later", None)
    if later is None:
        from .later_writes import LaterWrites
        later = LaterWrites(lambda key, value: DesktopAgent._write_kv(desk, key, value))
        desk._later = later
    return later


class DesktopAgent:
    def __init__(self, application: Any) -> None:
        self.app = application
        # The agent speaks in the bubble beside it: the page, told so through
        # /api/status, does not say the same thing a second time.
        application.speaks_in_bubble = True
        # An update is installed once this program has quit: its own Quit,
        # on the window's thread.
        updater = getattr(application, "updater", None)
        if updater is not None:
            updater.quit = lambda: self.on_main_thread(self.quit)
        self.config = application.config
        self.queue: "queue.Queue[Any]" = queue.Queue()
        # THE WINDOW NEVER WAITS FOR THE DATABASE, AND WHEN IT STANDS STILL IT IS SAID (the user, 2026-11-16:
        # the chat bubble slow to type in and to send): later_writes.py, stall_watch.py.
        from .stall_watch import StallWatch
        window_writes(self)
        self._stalls = StallWatch()
        #: Whether the avatar is hidden: ALWAYS NOW - IT IS NEVER SHOWN, ON EVERY PLATFORM (the user, 2026-11-23:
        #: "之后avatar一直都是hide, 不会显示了"; asked whether only on a Mac: everywhere). Its window is made and
        #: never put on the screen (`_never_shown`); Main panel and Quit are the tray's / the menu bar's.
        self.character_hidden = True
        #: The conversation this agent window is having (section 7.1).
        self._conversation_id: Optional[str] = None
        #: Bubbles waiting their turn, and the one on screen. One at a time:
        #: overlapping bubbles are unreadable, and a user who cannot tell how
        #: many arrived cannot tell what they missed.
        self._bubble_queue: "collections.deque" = collections.deque()
        self._bubble: Optional[tk.Toplevel] = None
        self._bubble_count: Optional[tk.Label] = None
        #: What the bubble on screen is saying, so that the same interruption
        #: raised again merges into it rather than queueing behind it.
        self._showing: Optional[Dict[str, Any]] = None
        #: Reminders held by a blocker, opened by hand; the line saying they wait.
        self._bubbles_opened = False
        self._waiting_line: Optional[tk.Toplevel] = None

        # The character is a borderless, always-on-top window - but it must not
        # be the application's root. A root with no border and no manager frame
        # is not a window the system ever activates, and on Windows nothing
        # owned by it can take the keyboard: the conversation window opens and
        # then cannot be typed into (section 7.1). So the root stays a normal,
        # hidden window, and the character is a child of it.
        self.root = tk.Tk()
        # On a Mac the system's own pointers, not X's old bitmaps (ui/mac_cursors.py, 2026-11-21).
        from .mac_cursors import use_the_macs_pointers
        use_the_macs_pointers()
        # What Python lets go of cleaned up by Tk's thread in its own time - never from within a window
        # procedure, where a Tkinter call aborts Python (2026-11-17, ui/tk_finalizers.py).
        from . import tk_finalizers
        tk_finalizers.install(self.root)
        # WOKEN WHEN THERE IS SOMETHING FOR IT (ui/wake.py; the user, 2026-12-11: "电脑上也要考虑耗电问题"): what is put in its
        # queue wakes Tk's thread at once - no longer looked for every 150 ms - and so does Windows' word that one of the
        # side panel's windows moved (`_windows_changed`).
        from .wake import Waker, WakingQueue
        self._waker = Waker(self.root)
        self.queue = WakingQueue(self.queue, self._waker)
        self._waker.on("queue", lambda: DesktopAgent._drain_now(self))
        self._waker.on("windows", lambda: DesktopAgent._windows_changed(self))
        self.root.title(self.app.avatar_name())
        self.root.withdraw()
        if sys.platform == "darwin":
            self._be_in_the_dock()

        self.agent_window = tk.Toplevel(self.root)
        # NEVER ON THE SCREEN (the user, 2026-11-23): withdrawn before it is ever mapped - not shown at the start and
        # hidden a moment later, as it was - on a Mac too (withdrawn, not made clear and moved off: nothing brings it
        # back now, so the Mac's trouble showing a withdrawn window again no longer matters).
        self.agent_window.withdraw()
        self.agent_window.title(self.app.avatar_name())
        self.agent_window.overrideredirect(True)
        self.agent_window.attributes("-topmost", True)
        # (Nothing drawn in it, nor its pointer, clicks and drags bound - it is never shown.)
        self.agent_window.protocol("WM_DELETE_WINDOW", self.quit)

        self._load_character()                  # its face still the tray's and the taskbar's (`_wear_on_taskbar`)
        self._own_panel_for_the_box()
        self.app.bus.subscribe("notification.created", self._on_notification)
        # READ ANYWHERE - the page, the report, a button: the line beside the avatar drawn again now.
        self.app.bus.subscribe("notification.read", lambda _topic, _said: self.queue.put(("waiting", None)))
        self.app.bus.subscribe("agent.proactive_message", self._on_proactive)
        # The side panel's × puts it away through the desktop (api/routes.py), off this thread.
        self.app.hide_notes_panel = self.hide_notes_panel
        # Its picture's column opened or put away: the panel wider or back (api/routes.py, off this thread).
        self.app.widen_notes_panel = self.widen_notes_panel
        # A rail's drawer out to its left or shut (2026-11-24: "弹在sidebar左边").
        self.app.drawer_notes_panel = lambda width, wait=False: DesktopAgent.drawer_notes_panel(self, width, wait)
        # ... in a window of its own, so nothing flashes (2026-11-24: "能不能有不闪的方法").
        self.app.drawer_apart_notes_panel = lambda width, size="full", which="": \
            DesktopAgent.drawer_apart_notes_panel(self, width, size, which)
        self.app.drawer_size_notes_panel = lambda size, which="": DesktopAgent.drawer_size_notes_panel(
            self, size, which)
        # ITS OWN WINDOW STILL BEING MADE (a start just now): the page waits for it - never the panel widened meanwhile
        self.app.drawer_being_made = lambda: bool(getattr(self, "_drawer_asked", False))
        # WHETHER THE DRAWER'S OWN WINDOW IS SHOWN, AS WINDOWS SAYS (the user, 2026-11-27: hidden by SW_HIDE, its page was
        # still told "visible" and took itself for shown and empty every 3 s, all day).
        self.app.drawer_window_shown = lambda: DesktopAgent.drawer_window_shown(self)
        # A card's project in a window of its own, moved anywhere (2026-11-26: "那个panel允许拖到左边屏幕上").
        self.app.project_pop = lambda show, top=0: DesktopAgent.project_pop(self, show, top)
        self.app.project_pop_move = lambda x=None, y=None, w=None, h=None: DesktopAgent.project_pop_move(self, x, y, w, h)
        # A chat in a window of its own, a conversation of its own (2026-12-06: "一个新的、分开的对话").
        self.app.chat_pop = lambda show: DesktopAgent.chat_pop(self, show)
        self.app.chat_pop_max = lambda: DesktopAgent.chat_pop_max(self)
        self.app.chat_pop_toggle = lambda: DesktopAgent.chat_pop_toggle(self)
        self.app.chat_pop_fold = lambda head=0, view=0: DesktopAgent.chat_pop_fold(self, head, view)
        # Its windows sized by their edges, or moved, following the real pointer (2026-11-26: "这个work panel也要可以鼠标
        # resize" - "包括你刚刚那个project detail panel也要有").
        self.app.window_drag = lambda which, sides: DesktopAgent.window_drag(self, which, sides)
        # A task's button pressed while its drawer stands open: brought to the front when out of sight (2026-12-12).
        self.app.drawer_front = lambda: DesktopAgent.drawer_front(self)
        self.app.size_notes_panel = self.size_notes_panel
        self.app.pin_notes_panel = self.pin_notes_panel
        self.app.full_notes_panel = self.full_notes_panel
        self.app.grab_notes_panel = lambda wide=False: DesktopAgent.grab_notes_panel(self, wide)
        self.app.toggle_notes_panel = lambda: DesktopAgent.toggle_notes_panel(self)
        # WHAT IS IN FRONT OF THE USER, WITH A MESSAGE FROM THE SIDE PANEL as with one from the bubble before it
        # (api/routes.py chat_turn): the window behind the panel - the panel is never in the picture.
        self.app.front_for_chat = lambda told=None: DesktopAgent._front_for_chat(self, told)
        # A NOTIFICATION'S "GO TO IT": the app's window, at the report (api/routes.py, off this thread).
        self.app.open_report_window = self.open_report_window
        # A PLACE OF THE PAGE in the app's one window (the side panel's Report, an instruction's place).
        self.app.open_page_at = lambda tab, place="": DesktopAgent.open_page_at(self, tab, place)
        # A LINK PRESSED IN THE SIDE PANEL, opened by the panel's own process - in front, so the browser comes to the
        # front too (panel_host.browse_from_here). False: the application opens it, as before.
        self.app.browse_in_front = lambda url: bool(getattr(self, "panel_host", None) is not None
                                                    and self.panel_host.browse(url))
        # THE AVATAR IN THE WORLD, NOT ON THE SCREEN, while the Play view is open (api/web/play.js).
        # The side panel brought in while the agent has the screen (agent/screen_control.py) - quietly: the keys stay
        # where the agent is typing.
        self.app.side_panel_in = lambda: self.queue.put(("call", lambda: DesktopAgent.open_notifications(self, quietly=True)))
        # ITS KEYS FOR THE AGENT'S QUESTION while it has the screen (agent/screen_control.py ask; 2026-11-29): Enter answers.
        self.app.side_panel_keys = lambda: self._off_this_thread(
            lambda: DesktopAgent._keys_to_the_side_chat(self), "side-panel-keys")
        self.app.side_panel_hold = lambda on: self.queue.put(("call", lambda: DesktopAgent._hold_side_panel(self, on)))
        # Where the side panel is, and whether it is in front - never the agent's to touch.
        self.app.side_panel_box = lambda: DesktopAgent._side_panel_box(self)
        # AN ACHIEVEMENT MET AND THE REPORT POP AT THE TOP RIGHT OF THE SCREEN, ONE POPUP (ui/popups.py; the user,
        # 2026-12-03) - the desktop's own window, not the side panel's; achievements waiting from before a little after
        # the start.
        from . import popups
        self.app.show_achievements = lambda: self.queue.put(("call", lambda: popups.show_pending(self)))
        self.app.show_report_popup = lambda said: self.queue.put(("call", lambda: popups.show_report(self, said)))
        self.root.after(6000, lambda: popups.show_pending(self))
        # THE SYSTEM'S OWN NOTIFICATIONS WHILE THE SIDE PANEL IS PUT AWAY (platform_layer/system_notice.py; the user,
        # 2026-12-18): pressed, the panel opened at the card (app.open_note) - a Mac's told here, Windows' by its link.
        self.app.side_panel_open = lambda: self.queue.put(("call", lambda: DesktopAgent.open_notifications(self)))
        self.system_notices = None
        if not os.environ.get("PA_NO_DIALOGS"):
            from ..platform_layer.system_notice import SystemNotices
            self.system_notices = SystemNotices(lambda ident: self.app.open_note(ident),
                                                data_root=str(getattr(self.app, "root", "") or ""))
        self.app.side_panel_front = lambda: DesktopAgent._side_panel_front(self)
        self.app.avatar_in_play = lambda on: self.queue.put(("call", lambda: DesktopAgent.avatar_in_play(self, on)))
        self.app.bus.subscribe("character.changed", self._on_character_changed)
        self.app.bus.subscribe("work.handed_opened", self._on_handed_opened)
        self.root.after(120, self._drain_queue)
        # The avatar never shown (2026-11-23), never drawn. WHERE THE POINTER GOES, which its drawing kept for the
        # picture sent with a message (windows.pointer_elsewhere): kept on its own.
        self.root.after(self.POINTER_EVERY_MS, self._follow_the_pointer)
        self.root.after(self.BLOCKERS_EVERY_MS, self._watch_the_blockers)
        self._start_shortcuts_and_panels()
        # The folder and application dialogs open on this thread, the one
        # that owns the windows (common/chooser.py).
        chooser.dialogs_on(self.root, lambda fn: self.queue.put(("call", fn)))
        _watch_the_window_at_start(self)
        # And its icon beside the clock, while it runs.
        from .tray import Tray
        self.tray = Tray(self)
        self.tray.start()

    # -- window placement ---------------------------------------------------
    def _be_in_the_dock(self) -> None:
        """On a Mac: an icon in the Dock, and a click on it - or opening the
        application again - opens the Overview. Not left to the menu-bar
        icon alone: with many icons there, a Mac with a notch hides the ones
        that do not fit, and the agent had no way in that could be seen."""
        try:
            self.root.createcommand("::tk::mac::ReopenApplication", self._dock_pressed)
        except Exception:      # pragma: no cover - asked of a Mac's Tk
            log.info("no Dock reopen on this Tk", exc_info=True)
        # THE SYSTEM'S OWN QUIT - under the Dock's menu, in the application's menu, Command-Q - THE APP'S NORMAL QUIT
        # (the user, 2026-11-23: the menus Main panel and Quit only): the agent stopped as from the tray, not Tk's
        # plain exit.
        try:
            self.root.createcommand("::tk::mac::Quit", lambda *_args: self.queue.put(("call", self.quit)))
        except Exception:      # pragma: no cover - asked of a Mac's Tk
            log.info("no Quit of the system's on this Tk", exc_info=True)
        try:
            from AppKit import NSApplication, NSApplicationActivationPolicyRegular
            NSApplication.sharedApplication().setActivationPolicy_(
                NSApplicationActivationPolicyRegular)
        except Exception:      # pragma: no cover - asked of a Mac
            log.info("no Dock icon on this Mac", exc_info=True)
        self._dock_menu()
        self._pinch_zooms()

    def _pinch_zooms(self) -> None:
        """TWO FINGERS ON A MAC'S TRACKPAD zoom every window, as Command + and - do (the user,
        2026-11-05). Tk has no such event: the system's is listened to, in this program only."""
        try:
            import AppKit
            pinched = {"by": 0.0}

            def heard(event: Any) -> Any:
                pinched["by"] += float(event.magnification())
                if abs(pinched["by"]) >= PINCH_STEP:
                    step = 1 if pinched["by"] > 0 else -1
                    pinched["by"] = 0.0
                    self.queue.put(("call", lambda: zoom_popups(
                        self, sizes.popup_zoom(self.config) + step)))
                return event
            self._pinch_watch = AppKit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(
                AppKit.NSEventMaskMagnify, heard)
        except Exception:      # pragma: no cover - asked of a Mac
            log.info("no pinch to zoom here", exc_info=True)

    def _dock_menu(self) -> None:
        """What a right click on it offers: MAIN PANEL ONLY, and under it the system's own Quit - the app's normal quit
        (`::tk::mac::Quit`, `_be_in_the_dock`) (the user, 2026-11-23: "右键只有退出按钮和Main panel 按钮(进入那个
        overview), 其它都取消" - the avatar's menu, now the tray's, the menu bar's and the Dock's). Done on the window's
        thread."""
        if sys.platform != "darwin":
            return
        from . import macos_dock
        macos_dock.show([(self._words("Main panel"),
                          lambda: self.queue.put(("call", self.open_main_panel)))])

    def _dock_pressed(self, *_args: Any) -> None:
        """THE DOCK'S ICON PRESSED, OR THE APPLICATION OPENED AGAIN: as the tray's icon - the side panel in, or the
        main panel where there is none (`open_from_the_tray`). NO LONGER THE AVATAR BROUGHT BACK (once the way back
        for a hidden one - a classmate's Mac, 2026-11-05; it showed it again at every press, which is why the Mac's
        "hide" did not hold - the user, 2026-11-23: "之后avatar一直都是hide")."""
        self.open_from_the_tray()

    def open_main_panel(self) -> None:
        """THE MAIN PANEL - the app's window, at the Overview - as the avatar's menu's Overview opened it (the user,
        2026-11-23: "Main panel 按钮(进入那个overview)")."""
        self.open_url("/#overview")

    def open_from_the_tray(self) -> None:
        """THE TRAY'S ICON PRESSED (the Dock's on a Mac): the side panel in, or brought back - the chat, as a press on
        the avatar opened it; where there is no side panel (some Linux, a Mac without its own panels), the main panel
        (the user, 2026-11-23). On the window's thread (Tray._later)."""
        if DesktopAgent._side_panel_here(self):
            self.open_side_chat()
        else:
            self.open_main_panel()

    # -- character ----------------------------------------------------------
    def _own_panel_for_the_box(self) -> None:
        """ON A MAC, THE DELEGATE WORK BOX IN A PANEL OF THE AGENT'S OWN (the
        user, 2026-11-02; ui/mac_panel.py) - made on this, the main, thread
        (through the queue: asked from the API's thread too), and opened in
        the browser should it fail."""
        if sys.platform != "darwin":
            return
        try:
            from ..platform_layer import app_window
            from .mac_panel import available, open_panel
            if not available():
                return

            def opener(url: str, size: tuple) -> bool:
                def made() -> None:
                    if not open_panel(url, size):
                        import webbrowser
                        webbrowser.open(url)
                self.queue.put(("call", made))
                return True
            app_window.set_native_opener(opener)
        except Exception:                          # pragma: no cover - the browser, then
            log.debug("no panel of its own for the box", exc_info=True)

    def _load_character(self) -> None:
        """The character's face on the taskbar and the windows' title bars - the avatar itself never drawn."""
        name = str(self.config.get("character", "watermelon"))
        package = self.app.characters.get(name) or self.app.characters.get("watermelon")
        if not package or not PIL_AVAILABLE:
            return
        self._wear_on_taskbar(str(package.get("name") or name))

    def _wear_on_taskbar(self, name: str) -> None:
        """The avatar's face as the icon of every window of the agent - on
        the taskbar and in each title bar - cut to the figure, so it is as
        large as other programs' icons."""
        try:
            from .tray import icon_image
            faces = [ImageTk.PhotoImage(icon_image(self.app.characters, name, size))
                     for size in (256, 64, 32, 16)]
            self.root.iconphoto(True, *faces)
            self._taskbar_faces = faces            # kept, or Tk forgets them
        except Exception:                          # pragma: no cover - cosmetic
            log.debug("could not set the window icon", exc_info=True)

    # -- interaction --------------------------------------------------------
    def _start_shortcuts_and_panels(self) -> None:
        """The shortcuts and the panels, at the start - and two fingers on a touch screen. NO DELEGATE WORK
        BESIDE SELECTED TEXT ANY MORE (once ui/selection.py; the user, 2026-11-23: "全部在chat里说就行", then
        "Remove them all"): work is started in the chat."""
        self._start_shortcuts()
        # Two fingers on a touch screen: handed on, as it is heard within the system's message.
        from . import on_top
        on_top.PINCH[:] = [lambda step: self.queue.put(("call", lambda: zoom_popups(
            self, sizes.popup_zoom(self.config) + step)))]

    def _beside_box(self) -> tuple:
        """What a window opened beside the avatar keeps clear of: where the avatar would be (`_avatar_box`)."""
        return self._avatar_box()

    def _start_shortcuts(self) -> None:
        """The keyboard shortcuts (Settings > Shortcuts) - held while the
        agent runs; the page changes them through `app.shortcuts`."""
        from ..platform_layer.hotkeys import Shortcuts
        try:
            # (No Delegate work shortcut any more, nor its quick box - the user, 2026-11-23.)
            self.app.shortcuts = Shortcuts(self.app.config,
                                           {"side_panel": self._side_panel_by_shortcut,
                                            "screenshot": self._screenshot_by_shortcut},
                                           on_main=self._on_the_main_thread)
            self.app.shortcuts.start()
            # THE SCREENSHOT'S WINDOW KEPT READY, a little after the start - not in its way
            threading.Timer(2.0, lambda: DesktopAgent._snip_ready(self)).start()
        except Exception:
            log.exception("the keyboard shortcuts could not be held")

    def _on_the_main_thread(self, work: Any) -> None:
        if threading.current_thread() is threading.main_thread():
            work()
        else:
            self.queue.put(("call", work))

    def _screenshot_by_shortcut(self) -> None:
        """A SCREENSHOT, AS WECHAT TAKES ONE (the user, 2026-11-30: "内置一个截图快捷键，默认是ctrl + alt + A ... 拖动矩形
        选择要截屏哪里，对全屏幕有效"): every screen frozen together, a drag across them, what was taken on the clipboard -
        Esc, nothing. Off Tk's thread. TIMED FROM THE PRESS (the user, 2026-12-01: "我点下快捷键到弹出那个截图的黑屏之间有点
        卡"): when the keys were pressed goes with the ask, each step of it logged from then."""
        import time as _time
        pressed = _time.time()
        # EVERY PRESS LOGGED (the user, 2026-12-02: Ctrl+Alt+A did nothing, and nothing was said of it)
        log.info("the screenshot keys pressed")
        self._off_this_thread(lambda: DesktopAgent._screenshot_to_clipboard(self, pressed), "screenshot")

    def _screenshot_to_clipboard(self, pressed: float = 0.0) -> None:
        import subprocess
        import sys as _sys
        from pathlib import Path
        from ..common.events.models import new_id
        from ..platform_layer.clipboard import copy_picture
        from . import snip
        # THE USER'S OWN, PRIVATE OR NOT (the user, 2026-12-21: "私密不应该影响我手动截图的功能" - four presses while a
        # private page was open had done nothing): what they take is theirs, onto their clipboard; nothing of the
        # agent's reads the clipboard or this folder. The agent's own pictures of the screen still stop
        # (privacy_folders.py why_no_picture).
        if getattr(self, "_snipping", False):
            log.info("the screenshot keys pressed while the last one is still open - this press left")
            return
        self._snipping = True
        try:
            # KEPT AS A FILE, the clipboard holding it as one (platform_layer/clipboard.py copy_picture) - the newest
            # SCREENSHOTS_KEPT, the older let go
            import time as _time
            folder = Path(self.app.paths.data_dir) / "screenshots"
            out = folder / f"screenshot-{_time.strftime('%Y%m%d-%H%M%S')}-{new_id('s')[-4:]}.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            taken = False
            try:
                # ON A MAC, AS ON WINDOWS (ui/snip_mac.py; the user, 2026-12-21: "把 Windows 那套截图程序移植到 Mac")
                if _sys.platform == "darwin":
                    DesktopAgent._snip_on_a_mac(self, out)
                # THE ONE KEPT READY, else one begun now (the user, 2026-11-30: "弹出来的那个框好像有点卡")
                elif not DesktopAgent._snip_by_ready(self, out, whole=True, pressed=pressed):
                    errors = DesktopAgent._snip_errors(self)
                    try:
                        child = subprocess.Popen(snip.command(out, whole=True), cwd=snip.folder(), stderr=errors,
                                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    finally:
                        if errors is not None:
                            errors.close()
                    try:                           # the keys pressed: this process may hand the front to it
                        import ctypes
                        ctypes.windll.user32.AllowSetForegroundWindow(child.pid)
                    except Exception:
                        pass
                    child.wait(timeout=self.SNIP_SECONDS)
                    log.info("a screenshot's window of its own ended (exit code %s: 0 taken, 1 not, 2 could not be "
                             "done)", child.returncode)
                if out.exists() and copy_picture(out.read_bytes(), file=out):
                    taken = True
                    log.info("a screenshot taken onto the clipboard")
            finally:
                if not taken:
                    log.info("no screenshot kept - Esc, or its window did not come (its errors: logs/%s)",
                             self.SNIP_ERRORS)
                    try:
                        out.unlink()
                    except OSError:
                        pass
                for old in sorted(folder.glob("screenshot-*.png"))[:-self.SCREENSHOTS_KEPT]:
                    try:
                        old.unlink()
                    except OSError:
                        pass
        except Exception:
            log.info("the screenshot could not be taken", exc_info=True)
        finally:
            self._snipping = False

    def _snip_on_a_mac(self, out: Any) -> None:
        """THE SCREENSHOT ON A MAC (ui/snip_mac.py), in a process of its own - Tk wants a process's first thread. Not
        allowed to see the screen (Screen Recording - the system asked, once, by it): the Mac's own screenshot instead,
        straight onto the clipboard, and said so."""
        import subprocess
        from . import snip, snip_mac
        errors = DesktopAgent._snip_errors(self)
        try:
            code = subprocess.run(snip.command(out, whole=True), cwd=snip.folder(), stderr=errors,
                                  timeout=self.SNIP_SECONDS).returncode
        finally:
            if errors is not None:
                errors.close()
        log.info("a Mac screenshot's window ended (exit code %s: 0 taken, 1 not, 2 could not be done, %s may not see "
                 "the screen)", code, snip_mac.NOT_ALLOWED)
        if code == snip_mac.NOT_ALLOWED:
            log.warning("the screen may not be seen by this application: System Settings > Privacy & Security > "
                        "Screen Recording - the Mac's own screenshot this time")
            subprocess.run(["screencapture", "-i", "-c"], timeout=self.SNIP_SECONDS)

    #: Where the screenshot's own programs write what went wrong, in the logs folder; begun again past SNIP_ERRORS_MOST.
    SNIP_ERRORS, SNIP_ERRORS_MOST = "snip.log", 1_000_000

    def _snip_errors(self) -> Any:
        """WHAT THE SCREENSHOT'S PROGRAMS SAY WENT WRONG, kept (the user, 2026-12-02: "把小程序的报错写进日志") - opened to
        be added to, None where it cannot be."""
        try:
            from pathlib import Path
            folder = Path(self.app.paths.logs_dir)
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / self.SNIP_ERRORS
            big = path.exists() and path.stat().st_size > self.SNIP_ERRORS_MOST
            return open(path, "w" if big else "a", encoding="utf-8")
        except Exception:
            log.info("the screenshot's error log could not be opened", exc_info=True)
            return None

    def _snip_ready(self) -> Any:
        """THE CUT-OUT KEPT WAITING (ui/snip.py serve) - begun now if there is none, or it has gone."""
        import subprocess
        import sys as _sys
        from . import snip
        if not _sys.platform.startswith("win"):
            return None
        ready = getattr(self, "_snip_helper", None)
        if ready is not None and ready.poll() is None:
            return ready
        errors = DesktopAgent._snip_errors(self)
        try:
            ready = subprocess.Popen(snip.serve_command(), cwd=snip.folder(), stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE,
                                     stderr=errors if errors is not None else subprocess.DEVNULL,
                                     text=True, encoding="utf-8", errors="replace",
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            log.info("the cut-out could not be kept ready", exc_info=True)
            return None
        finally:
            if errors is not None:
                errors.close()
        log.info("the screenshot's helper started (pid %s)", ready.pid)
        self._snip_helper = ready
        return ready

    def _snip_by_ready(self, out: Any, whole: bool, pressed: float = 0.0) -> bool:
        """One cut made by the one kept ready: True when it answered (whatever the user did), False when there was none
        to ask - then one is begun for this press as before."""
        ready = getattr(self, "_snip_helper", None)
        if ready is None or ready.poll() is not None:
            if ready is not None:                           # WHY IT WENT (the user, 2026-12-02)
                log.warning("the screenshot's helper had gone (pid %s, exit code %s) - its errors: logs/%s",
                            ready.pid, ready.returncode, self.SNIP_ERRORS)
            DesktopAgent._snip_ready(self)                  # for the next press
            return False
        try:
            try:
                import ctypes
                ctypes.windll.user32.AllowSetForegroundWindow(ready.pid)
            except Exception:
                pass
            # WHEN THE KEYS WERE PRESSED, with it - its steps timed from then (ui/snip.py serve)
            ready.stdin.write(f"{out}\t{'all' if whole else '-'}\t{pressed:.3f}\n" if pressed
                              else f"{out}\t{'all' if whole else '-'}\n")
            ready.stdin.flush()
            said = ready.stdout.readline()
            # WHERE ITS TIME WENT (ui/snip.py TIMES; the user, 2026-11-30: "你截图打开还是有点卡")
            log.info("a screenshot's window: %s", said.strip()[:200] or "no answer - the helper's output closed")
            return said.startswith("done")
        except Exception:
            log.info("the cut-out kept ready did not answer", exc_info=True)
            try:
                ready.kill()
            except Exception:
                pass
            self._snip_helper = None
            return False

    #: Screenshots kept as files - the clipboard may still hold the newest.
    SCREENSHOTS_KEPT = 20
    #: How long a cut-out is waited for.
    SNIP_SECONDS = 300

    def _side_panel_by_shortcut(self) -> None:
        """THE SIDE PANEL AT A KEY (the user, 2026-11-16): open, it is put away; put away or never opened,
        it comes in - at once, on the window's thread."""
        self.queue.put(("call", self._side_panel_in_or_out))

    def _side_panel_in_or_out(self) -> None:
        # PINNED, ITS KEYS GO TO ITS CHAT (the user, 2026-11-17: "当我sidebar pin的时候，打开sidebar的快捷键的功能变成焦点
        # 切换到sidebar的chat上（而不是展开/收起sidebar)" - "包括chat的快捷键也是"): shown, the keys to its box; put
        # away, back with the keys in its box. Not pinned: in, or away, as before.
        pinned = bool(getattr(self, "config", None) is not None and self.config.get("side_panel_pinned", False))
        if self._notes_open_now():
            if pinned and sys.platform == "win32":
                self._off_this_thread(lambda: DesktopAgent._keys_to_the_side_chat(self), "side-panel-keys")
                return
            self._off_this_thread(self.hide_notes_panel, "side-panel-away")
        else:
            self.open_notifications()
            if pinned and getattr(self, "root", None) is not None:
                # Once it is in: the keys to its box.
                self.root.after(self.KEYS_AFTER_OPEN_MS, lambda: self._off_this_thread(
                    lambda: DesktopAgent._keys_to_the_side_chat(self), "side-panel-keys"))

    #: How long after it is opened by its keys the keys are put in its box.
    KEYS_AFTER_OPEN_MS = 350

    def _keys_to_the_side_chat(self) -> None:
        """The side panel in front, where the user types: its window the active one and its page given the keys (by
        its host, where the window is - panel_host.focus_panel), and the page told to put them in its box."""
        from ..platform_layer import app_window
        host = getattr(self, "panel_host", None)
        focused = False
        try:
            focused = bool(host is not None and host.focus(self._notes_titles()))
        except Exception:
            log.debug("the side panel's host could not give it the keys", exc_info=True)
        if not focused:
            app_window.bring_back_titled(self._notes_titles())
        DesktopAgent._tell_the_panel(self, peeking=False, by_user=True, focus=True)

    def _side_panel_here(self) -> bool:
        """Whether the side panel - the chat now - opens here: Windows, or a Mac with its own panels."""
        if os.environ.get("PA_NO_DIALOGS"):
            return False
        return sys.platform == "win32" or self._notes_on_a_mac()

    def avatar_in_play(self, on: bool) -> None:
        """THE AVATAR WALKS IN THE WORLD INSTEAD (the user, 2026-11-17: "logo就不在显示在屏幕上，但是会显示在游戏视图里（主角的
        avatar, 有行走动画什么的)"): the Play view open, the character off the screen. NOTHING TO DO NOW (the user,
        2026-11-23: never shown, on every platform): Play walks it as before; its shutting brings nothing back - once it
        showed the avatar again here. Kept for /api/play/showing (api/routes.py). On Tk's thread."""
        self._never_shown()

    def _never_shown(self) -> None:
        """THE AVATAR OFF THE SCREEN FOR GOOD (the user, 2026-11-23: "之后avatar一直都是hide, 不会显示了"): withdrawn -
        on a Mac too - and said hidden; whatever asked for it shown."""
        self.character_hidden = True
        window = getattr(self, "agent_window", None)
        if window is None:
            return
        try:
            window.withdraw()
        except Exception:        # pragma: no cover - the window has gone
            log.debug("could not keep the avatar off the screen", exc_info=True)

    BLOCKERS_EVERY_MS = 3000
    #: How often where the pointer is is noted (`_follow_the_pointer`).
    POINTER_EVERY_MS = 200

    def _follow_the_pointer(self) -> None:
        """WHERE THE POINTER WENT, for the picture sent with a message (windows.pointer_elsewhere: where the mouse was
        off the agent's own windows - the side panel typed in): noted by the avatar's drawing while it was on the
        screen (`_animate_live`); the avatar never shown (the user, 2026-11-23), here. On Windows, as it was."""
        if sys.platform != "win32":
            return
        try:
            at = tuple(int(one) for one in self.root.winfo_pointerxy())
            if at != getattr(self, "_pointer_at", None):
                self._pointer_at = at
                from ..platform_layer import windows as windows_layer
                windows_layer.POINTER_TRAIL.append(at)
        except Exception:        # pragma: no cover - the window has gone
            log.debug("could not note where the pointer is", exc_info=True)
        try:
            self.root.after(DesktopAgent._pointer_every(self), self._follow_the_pointer)
        except Exception:        # pragma: no cover - closing
            pass

    #: The pointer looked at this often once the user left mouse and keys alone a while, and once they are away (ms) -
    #: it does not move by itself (platform_layer/power.py; the user, 2026-12-11: "电脑上也要考虑耗电问题").
    POINTER_IDLE_MS, POINTER_AWAY_MS = 1000, 3000

    def _pointer_every(self) -> int:
        from ..platform_layer import power
        return power.every(self.POINTER_EVERY_MS, self.POINTER_IDLE_MS, self.POINTER_AWAY_MS)

    @staticmethod
    def _off_this_thread(what, name: str = "open-page") -> None:
        """OPENED OFF THIS WINDOW'S THREAD (measured 2026-10-26): the first
        page opened looks for every browser on the PATH - seconds with the
        disk busy - and this window did not answer meanwhile, so a double
        click seemed not to have been taken, and was made again."""
        def run() -> None:
            try:
                what()
            except Exception:                       # pragma: no cover - logged
                log.warning("could not open the page", exc_info=True)
        threading.Thread(target=run, name=name, daemon=True).start()

    def _warm_up_when_idle(self, tries: int = 20) -> None:
        """The folder dialog's warm-up, once nothing has been touched for a
        while - asked again each half minute, and given up after ten."""
        ask = getattr(getattr(self.app.platform, "activity", None), "seconds_since_input", None)
        try:
            idle = float(ask()) if callable(ask) else 0.0
        except Exception:
            idle = 0.0
        if idle >= 20:
            chooser.warm_up(self.root)
        elif tries > 0:
            self.root.after(30000, lambda: self._warm_up_when_idle(tries - 1))

    def open_url(self, fragment: str = "/") -> None:
        # Through a sign-in link, every time: the page's requests need the
        # browser signed in (api/access.py), and a link made now is good for
        # this one opening and for two minutes - so the tray, the menu, the
        # chat and every "#tab" open the page signed in, and none of them
        # leaves a link behind that would sign anyone else in later.
        # A TAB OF THE PAGE, IN THE APP'S OWN WINDOW (the user, 2026-11-13: "现在open the report打开的
        # 是网站，而不是那个app，应该改成在app端打开") - the report as the overview: brought back where
        # it is open, and turned to that tab; opened at it where it is not.
        if re.fullmatch(r"/#[a-z_]+", fragment):
            self._off_this_thread(lambda: self._open_the_page(fragment))
            return
        self._off_this_thread(lambda: webbrowser.open(self.app.sign_in_url(fragment)))

    def open_page_at(self, tab: str, place: str = "") -> bool:
        """A PLACE OF THE PAGE, IN THE APP'S ONE WINDOW (the user, 2026-12-03: "是打开自己的panel, 不是网页，一次也只能打开
        一个，不重复打开"): the side panel's Report, an instruction's place - the window brought back where it is open,
        made where it is not, never a second, and turned to `place` ("show=...", "dailyreport=...") as it asks for it
        (`/api/page/wants`, app.js pagePlaceWanted). Whether it was a tab's name."""
        if not re.fullmatch(r"[a-z_]+", tab or ""):
            return False
        self._off_this_thread(lambda: self._open_the_page(f"/#{tab}", place))
        return True

    def _open_the_page(self, fragment: str = "/#overview", place: str = "") -> None:
        """THE PAGE IN ONE WINDOW, BROUGHT BACK AS IT WAS LEFT (the user, 2026-11-05: each double
        click was one more tab) - turned to `fragment`'s tab when it is not the overview, and to
        `place` in it (the page asks for them as it comes to the front: `page_wants`). No browser to
        make that window: a tab, as before."""
        from . import mac_panel
        from ..platform_layer import app_window
        tab = fragment[2:] if fragment.startswith("/#") else ""
        # Asked for BEFORE the window comes to the front: the page asks as it does.
        self.app.page_wants = ({"tab": tab, "at": time.time(), **({"hash": place} if place else {})}
                               if (tab and tab != "overview") or place else None)
        if sys.platform == "darwin" and mac_panel.available():
            # Apple's WebKit, whatever browser the Mac has: on the main thread.
            self.queue.put(("call", lambda: self._open_the_page_on_a_mac(fragment)))
            return
        if not app_window.OPENING.acquire(blocking=False):
            return                                   # it is on its way
        try:
            if app_window.bring_back_the_page():
                return
            url = self.app.sign_in_url(fragment)
            if app_window.open_the_page(url, self.app.paths.data_dir / app_window.PAGE_PROFILE):
                app_window.wait_for_the_page()
                # OPENED MAXIMIZED (the user, 2026-12-15: "我说的就是最大化"), brought back as it was left.
                app_window.maximize_the_page()
            else:
                webbrowser.open(url)
        finally:
            app_window.OPENING.release()

    def _open_the_page_on_a_mac(self, fragment: str = "/#overview") -> None:
        from . import mac_panel
        if mac_panel.bring_back_the_page():
            return
        url = self.app.sign_in_url(fragment)
        if not mac_panel.open_the_page(url):
            webbrowser.open(url)

    # -- conversation -------------------------------------------------------
    def open_side_chat(self) -> None:
        """THE CHAT IS THE SIDE PANEL (the user, 2026-11-16: "你现在的chat框取消，之后sidebar就是一个聊天框（当然可以有那个
        image panel), 所以不需要单独的chat"): the avatar pressed, its menu's Chat, the tray's - the side panel opened. The
        bubble beside the avatar that stood in for it where there was none went on 2026-11-23 (the user: "我现在都没chat
        panel了")."""
        pictures = getattr(self.app, "front_pictures", None)
        if pictures is not None:
            # Before anything of this covers it - and, the chat's, its words not read (the user,
            # 2026-11-08: "chat的这个可以跳过。不需要识别"): the picture goes as it was taken.
            pictures.take(words=False)
        self.open_notifications()

    def _write_kv(self, key: str, value: Any) -> None:
        """One of the window's writes, on the thread they are written on."""
        self.app.db.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) "
                            "DO UPDATE SET value = excluded.value", (key, value))

    def _front_for_chat(self, told: Optional[Dict[str, Any]] = None) -> tuple:
        """What goes with a message of the side panel's: what is in front of the user, and the picture of the
        screen with the words read in it - unless the user has moved on from what the picture shows. (note,
        pictures). `told` (the side panel's, which is in another process): filled with what goes with it -
        "picture", the picture as PNG bytes, "how" it went ("sent", "words", "not") and "why", or "withheld" and
        why none was taken."""
        from ..agent.front_screen import MOST_TEXT, front_now, note_of
        try:
            said = front_now(self.app.db, self.app.config)
        except Exception:                # a message goes, whatever this could not read
            log.info("what is in front of the user could not be read", exc_info=True)
            return "", []
        # ITS WINDOW'S ELEMENTS, READ BESIDE THE PICTURE (the user, 2026-11-29: "那你这个能在chat里 ... 也这么做吗"; "你其它的
        # 建议是可以的"): what the chat's look at the screen gives first, before the picture - read on a thread of its own
        # as the message goes, never in its way (agent/two_speed.py look_at_screen).
        excluded = getattr(getattr(self.app, "front_pictures", None), "_excluded", None)
        never = bool(callable(excluded) and said and excluded(said))   # a program never read: neither its elements
        # NOT IN PRIVATE MODE, NOR OF A PRIVATE WINDOW ITSELF - another one open elsewhere leaves this one read (the user,
        # 2026-12-12: "你只block对私密网页或者文件的读取，其它都正常").
        from ..common.privacy_folders import why_not_read, window_not_to_read
        never = never or bool(why_not_read(self.app.config)) or bool(
            said and window_not_to_read(said.get("application") or "", said.get("title") or "", self.app.config))
        if told is not None and said and not never and (said.get("handle") or said.get("pid")):
            told["elements"] = DesktopAgent._elements_later(said)
        pictures = getattr(self.app, "front_pictures", None)
        if pictures is None:
            return note_of(said), []
        # SHOWN FIRST, READ AFTER (the user, 2026-11-25: "先把照片显示出来再OCR呗"): taken unread - in the user's bubble at
        # once - its words read and looked through for a password behind it (`checked_later`), before any model sees it.
        again = getattr(pictures, "again_for_a_message", None)
        if callable(again):
            try:
                again(words=False)
            except TypeError:                    # one that takes no say in it
                again()
        taking = getattr(pictures, "for_a_message", None)
        shot = (taking(title=said.get("title", ""), words=False) if callable(taking)
                else pictures.latest(title=said.get("title", "")))
        checking = getattr(pictures, "checked_later", None)
        if told is not None and shot.get("path") and callable(checking):
            told["check"] = checking(shot)
        if shot.get("words"):
            said = dict(said, picture_words=shot["words"][:MOST_TEXT])
        if shot.get("pointer"):
            said = dict(said, pointer=shot["pointer"])    # where the mouse was (2026-11-13)
        seen = pictures.blocks(shot)
        if told is not None:
            DesktopAgent._tell_the_side_panel(self, told, pictures, shot, seen)
        return note_of(said), seen

    #: How long the chat's look at the screen waits for the window's elements, at most.
    ELEMENTS_WAIT_SECONDS = 4.0

    @staticmethod
    def _elements_later(said: Dict[str, Any]) -> Callable[[], str]:
        """The user's window's elements, read now on a thread of its own - what waits for them: its words ("" when none
        could be read, or they show a password or a key)."""
        held: Dict[str, str] = {}
        done = threading.Event()

        def read() -> None:
            try:
                from ..platform_layer import ui_elements
                from ..runtime.documents import shows_credentials
                got = ui_elements.of_window(handle=int(said.get("handle") or 0), pid=int(said.get("pid") or 0),
                                            title=str(said.get("title") or ""))
                words = ui_elements.said_of(got) if not got.get("error") else ""
                held["words"] = "" if words and shows_credentials(words) else words
            except Exception:
                log.debug("the window's elements could not be read for the chat", exc_info=True)
            finally:
                done.set()
        threading.Thread(target=read, name="chat-window-elements", daemon=True).start()

        def wait(seconds: float = DesktopAgent.ELEMENTS_WAIT_SECONDS) -> str:
            done.wait(seconds)
            return held.get("words", "")
        return wait

    def _tell_the_side_panel(self, told: Dict[str, Any], pictures: Any, shot: Dict[str, Any], seen: Any) -> None:
        """THE PICTURE THAT WENT WITH A MESSAGE FROM THE SIDE PANEL, as the bubble showed it (the user, 2026-11-16:
        "你现在那些之前的feature, 包括当前屏幕，context什么的都要实现"): the picture small, as PNG bytes - kept in
        memory only, never in a file - and whether it went, and why not."""
        if not seen:
            from ..common.privacy_folders import withheld
            held = str(getattr(pictures, "why", "") or "")
            if withheld(held):
                told["withheld"] = held
            return
        sees = DesktopAgent._chat_model_sees(self)
        how = "sent" if sees else "words"
        why = str(getattr(pictures, "why", "") or "")
        if how == "words" and not shot.get("words"):
            how, why = "not", "this model sees no pictures"
        told["how"], told["why"] = how, why
        try:
            import io

            from PIL import Image
            path = shot.get("path")
            if path:
                with Image.open(str(path)) as found:
                    view = found.convert("RGB")
                view.thumbnail((SIDE_PICTURE_SIDE, SIDE_PICTURE_SIDE))
                kept = io.BytesIO()
                view.save(kept, "PNG", optimize=True)
                told["picture"] = kept.getvalue()
        except Exception:
            log.debug("the picture sent could not be kept for the side panel", exc_info=True)

    def _chat_model_sees(self) -> bool:
        """Whether the chat's first model is given pictures, or their words only."""
        try:
            from ..models.vision import sees_images
            first = next(iter(self.app.models.chain("primary")), None)
            return first is None or sees_images(first.provider_id, first.model_id,
                                                self.app.config)
        except Exception:                        # said as seen: the picture went
            return True

    def _avatar_box(self) -> tuple:
        """Where the avatar is on the screen: (x, y, width, height). NEVER SHOWN (the user, 2026-11-23): the corner of
        the screen instead - what stood beside it (a bubble where there is no side panel, the line of what waits)
        stands at the bottom right of the part of the main screen windows may use (`_corner_box`)."""
        if getattr(self, "character_hidden", False):
            return DesktopAgent._corner_box(self)
        window = self.agent_window
        try:
            return (window.winfo_x(), window.winfo_y(),
                    max(1, window.winfo_width()), max(1, window.winfo_height()))
        except Exception:                        # pragma: no cover - a sketch of one
            return (window.winfo_x(), window.winfo_y(), 1, 1)

    def _corner_box(self) -> tuple:
        """THE SCREEN'S CORNER, AS A BOX OF NOTHING (the user, 2026-11-23: the avatar never shown): the bottom right of
        the part of the main screen windows may use (window_parts.work_area: above the taskbar, beside a Mac's Dock),
        a pixel inside it - so `beside` puts what stood beside the avatar into that corner, on that screen."""
        from .window_parts import work_area
        root = getattr(self, "root", None)
        try:
            screen = (root.winfo_screenwidth(), root.winfo_screenheight())
        except Exception:                        # pragma: no cover - a sketch of one
            screen = (1920, 1080)
        left, top, right, bottom = work_area(root) or (0, 0, screen[0], screen[1] - 40)
        return (max(left, right - 1), max(top, bottom - 1), 0, 0)

    def open_chat(self, initial_message: Optional[str] = None) -> None:
        """Open the conversation interface (section 7.1, as amended).

        The application already has a conversation interface; this opens it in
        a window of its own rather than building a second one in the desktop
        toolkit, which would drift from it and inherit this window's inability
        to take the keyboard.
        """
        query = []
        if self._conversation_id:
            query.append(f"conversation={urllib.parse.quote(self._conversation_id)}")
        if initial_message:
            query.append(f"message={urllib.parse.quote(initial_message)}")
        self.open_url("/chat.html" + ("?" + "&".join(query) if query else ""))

    # -- the small windows the agent puts on screen -------------------------
    def _popup_font(self) -> tuple:
        """The text size for what the agent says.

        Read each time rather than kept: the user changes it to be able to
        read the thing in front of them, so the next popup should already
        honour it without restarting the application.
        """
        try:
            size = int(self.config.get("popup_font_size", 9))
        except (TypeError, ValueError):
            size = 9
        # A window sized for text cannot survive an absurd value, and the
        # setting is the sort of thing that gets a stray keystroke.
        return ("Segoe UI", sizes.px(self.root, max(7, min(24, size))))

    def _words(self, text: str) -> str:
        """One of the application's own texts, in the display language."""
        return _sayer(self.app)(text)

    def _fill(self, key: str, *values: Any) -> str:
        """Words with numbered places, in the display language, filled in."""
        return _filler(self.app)(key, *values)

    def _drain_queue(self) -> None:
        # Asked for so long after the last time: anything more is the thread
        # held up - which a folder dialog open on it feels as a stutter.
        every = DesktopAgent._drain_every(self)
        now = time.monotonic()
        due = getattr(self, "_drain_due", now)
        chooser.late(now - due)
        self._drain_due = now + every / 1000.0
        try:
            DesktopAgent._drain_now(self)
        finally:
            self.root.after(every, self._drain_queue)

    #: The queue looked at this often while nothing wakes Tk's thread for it (ms); once something does (wake.py), this
    #: often all the same - for anything put in it some other way.
    DRAIN_EVERY_MS, DRAIN_WOKEN_EVERY_MS = 150, 2000

    def _drain_every(self) -> int:
        waker = getattr(self, "_waker", None)
        return self.DRAIN_WOKEN_EVERY_MS if waker is not None and waker.usable else self.DRAIN_EVERY_MS

    def _drain_now(self) -> None:
        """What waits in the queue done, on Tk's thread - and what Python let go of cleaned up (tk_finalizers)."""
        from . import tk_finalizers
        tk_finalizers.done_now()
        # ONE THING THAT FAILS IS SKIPPED, NOT EVERYTHING AFTER IT: a handler
        # that raised used to end this loop - it was never asked again, and
        # every bubble and note after it was silently lost until a restart.
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                try:
                    self._handle(kind, payload)
                except Exception:
                    log.warning("the desktop could not show a %s; going on with the rest",
                                kind, exc_info=True)
        except queue.Empty:
            pass

    def _handle(self, kind: str, payload: Any) -> None:
        """One thing from the queue, on the thread that owns the windows."""
        if kind == "call":
            # Work from another thread - the tray's menu - run here,
            # on the thread that owns the windows.
            payload()
        elif kind == "character":
            # The HTTP API runs off Tk's main thread. Queue the reload
            # so PhotoImage objects are still created by Tk itself.
            self._load_character()
            # Its name, which the avatar's may have changed with it.
            for window in (self.root, self.agent_window):
                window.title(self.app.avatar_name())
            tray = getattr(self, "tray", None)
            if tray is not None:
                tray.refresh()
        elif kind == "handed_note":
            self._show_handed_note(payload)
        elif kind == "waiting":
            self._show_waiting()
        elif kind == "notification":
            if isinstance(payload, dict):
                DesktopAgent._pop_by_the_system(self, payload.get("said"))
                self.notify_bubble(payload["text"],
                                   question_id=payload["question_id"],
                                   notification_id=payload.get(
                                       "notification_id", ""),
                                   template=payload.get("template", ""),
                                   content=bool(payload.get("content")),
                                   picture=payload.get("picture", ""),
                                   conversation=payload.get("conversation", ""),
                                   reason=payload.get("reason", ""),
                                   trigger=payload.get("trigger", ""),
                                   recommended=bool(payload.get("recommended")),
                                   through=bool(payload.get("through")),
                                   summary=bool(payload.get("summary")))
            else:                       # a plain string, from elsewhere
                self.notify_bubble(str(payload))
        elif kind == "proactive":
            # Section 7.4: the agent may raise something on its own.
            # It may not take the screen to do it - see notify_bubble.
            #
            # ALWAYS SHOWN (the user, 2026-12-20, of "Allow proactive messages": "不要这个开关，始终运行").
            self.notify_bubble(payload, emphasis=True)

    # -- bus subscriptions --------------------------------------------------
    def _on_notification(self, _topic: str, payload: Any) -> None:
        from ..common.notifications import told_from, what_set_it_off
        text = f"{payload.get('title')}: {payload.get('message')}"
        # A notification raised alongside a question carries its id, so the
        # bubble can offer that question's own buttons rather than a bare
        # acknowledgement that settles nothing.
        metadata = payload.get("metadata") or {}
        if metadata.get("level") == "collapse":      # no bubble: one more in the waiting list
            self.queue.put(("waiting", None))
            return
        question_id = str(metadata.get("question_id") or "")
        self.queue.put(("notification", {
            "text": text, "question_id": question_id,
            "notification_id": str(payload.get("id") or ""),
            "template": str(metadata.get("template") or ""),
            "content": bool(metadata.get("content")),
            "picture": str(metadata.get("picture") or ""),
            "conversation": str(metadata.get("chat_conversation") or ""),
            "reason": str(metadata.get("reason") or ""), "trigger": told_from(metadata),
            "set_off": what_set_it_off(metadata),
            "recommended": bool(metadata.get("recommended")),
            "summary": bool(metadata.get("summary")),
            "report": bool(metadata.get("report")),       # the report (common/notifications.py category_of)
            "through": bool(metadata.get("through")),
            # as it came - popped by the system while the side panel is put away (`_pop_by_the_system`)
            "said": payload}))

    def _pop_by_the_system(self, said: Any) -> bool:
        """THE SYSTEM'S OWN NOTIFICATION, WHILE THE SIDE PANEL IS PUT AWAY (platform_layer/system_notice.py; the user,
        2026-12-18: "系统消息弹出是在sidebar collapose的时候， 所有notifictaion都是系统消息弹出"): every one, the report's
        and the summaries too - shown, the panel pops it in the chat as before. None in quiet hours, none while the agent
        has the screen (held, told in the panel after), none where the panel does not open here. Whether it was."""
        notices = getattr(self, "system_notices", None)
        if not isinstance(said, dict) or notices is None or not getattr(notices, "ready", False):
            return False
        if said.get("quiet") or not DesktopAgent._side_panel_here(self):
            return False
        control = getattr(self.app, "screen_control", None)
        if control is not None and getattr(control, "on", False) is True:
            return False
        try:
            if DesktopAgent._side_panel_shown(self):
                return False
        except Exception:
            log.debug("whether the side panel is shown could not be read", exc_info=True)
            return False
        return bool(notices.show(said))

    def _on_proactive(self, _topic: str, payload: Any) -> None:
        self.queue.put(("proactive", str(payload.get("message", ""))))

    def _on_character_changed(self, _topic: str, _payload: Any) -> None:
        self.queue.put(("character", None))

    def _on_handed_opened(self, _topic: str, payload: Any) -> None:
        if isinstance(payload, dict):
            self.queue.put(("handed_note", payload))

    def notify_bubble(self, text: str, emphasis: bool = False,
                      question_id: str = "", notification_id: str = "",
                      template: str = "", content: bool = False,
                      picture: str = "", conversation: str = "", reason: str = "",
                      recommended: bool = False, through: bool = False,
                      trigger: str = "", summary: bool = False) -> None:
        """Queue something to say beside the character.

        Everything the agent raises of its own accord arrives this way. It used
        to be that a "proactive" message opened the conversation window - which
        takes focus, covers whatever the user was reading, and makes the agent
        deciding it has something to say cost the user their place. A bubble
        can be ignored; a window that steals focus cannot, and the agent is not
        in a position to know that what it has is worth that.

        **One at a time, and it waits for an answer.** Two things follow from
        the same observation: a notification the user did not happen to be
        looking at was a notification that never happened.

        Bubbles used to be drawn at the same spot and timed out on their own,
        so a busy minute stacked three of them into an unreadable pile and then
        erased all three - and the user could not tell afterwards that there
        had been anything at all. Now one is shown, it stays until it is
        answered, and the next follows. Nothing the agent says is lost to
        having looked away.

        ``emphasis`` is the whole of the difference between the loud kind and
        the quiet kind: a warmer colour and a visible edge, never a different
        mechanism.
        """
        item = {"text": text, "emphasis": emphasis, "question_id": question_id,
                "notification_id": notification_id, "template": template,
                "content": content, "picture": picture, "conversation": conversation,
                "reason": reason, "recommended": recommended, "through": through,
                "trigger": trigger, "summary": summary}
        if not self._merge_bubble(item):
            self._bubble_queue.append(item)
        self._show_next_bubble()
        # The one on screen was drawn before this arrived, so its count is now
        # wrong. Notifications turn up over time rather than in a batch, which
        # makes this the ordinary case and not the edge one.
        self._refresh_bubble_count()

    def _merge_bubble(self, item: Dict[str, Any]) -> bool:
        """Whether this is one already waiting, rather than another one.

        A reminder that repeats raises a notification every time it fires and
        each one points at the *same standing question* - so two bubbles are
        two copies of one interruption, and answering either answers both.
        Queueing both means the user dismisses the same words twice and the
        second one tells them nothing.

        Matched on the question where there is one, and on the words where
        there is not.
        """
        waiting = list(self._bubble_queue)
        if self._bubble is not None and self._showing is not None:
            waiting.append(self._showing)
        for other in waiting:
            same_question = (item["question_id"]
                             and item["question_id"] == other.get("question_id"))
            same_words = (not item["question_id"]
                          and not other.get("question_id")
                          and item["text"] == other.get("text"))
            if same_question or same_words:
                # The later raising is the current one, so its wording wins -
                # a repeating reminder may say something new each time.
                other["text"] = item["text"]
                other["emphasis"] = other.get("emphasis") or item["emphasis"]
                other["notification_id"] = (item.get("notification_id")
                                            or other.get("notification_id", ""))
                return True
        return False

    def _show_handed_note(self, note: Dict[str, Any]) -> None:
        """WHAT WAS HANDED OVER, HOW IT IS USED AND WHAT TO CHECK (the user, 2026-11-01; agent/work/handed.py) - ALWAYS
        IN THE SIDE PANEL'S INSTRUCTIONS (notes.js sideHandedPane), its ticks with it; the panel opened first when it is
        away. The card of its own on the desktop is gone (the user, 2026-11-26: "这个窗口我都不用了")."""
        side = getattr(self.app, "side_events", None)
        if side is None:
            return
        shown = dict(note)
        try:
            if shown.get("run"):
                row = self.app.db.query_one("SELECT value FROM kv WHERE key = ?",
                                            (f"handed.ticked.{shown['run']}.{int(shown.get('n') or 0)}",))
                shown["ticked"] = json.loads(row["value"]) if row and row["value"] else []
        except Exception:
            log.debug("its ticks could not be read", exc_info=True)

        def tell() -> None:
            try:
                side.tell("handed", note=shown, at=time.time())     # when: one told long ago is not opened again
            except Exception:
                log.info("the instructions could not go to the side panel", exc_info=True)
        if getattr(self, "_side_tab_on", False) or not self._notes_open_now():
            try:
                self.open_notifications()
            except Exception:
                log.info("the side panel could not be opened for the instructions", exc_info=True)
            self.root.after(self.HANDED_AFTER_OPEN_MS, tell)        # its page up first
            return
        tell()

    #: The side panel opened for the instructions: told them this long after, its page up.
    HANDED_AFTER_OPEN_MS = 900

    def _blocker(self) -> bool:
        """Whether a quiet holds every reminder now (the delivery's, as the activity clock last named it)."""
        return bool(getattr(getattr(self.app, "activity", None), "blocker", ""))

    def _blocked(self) -> bool:
        return self._blocker() and not self._bubbles_opened

    def _watch_the_blockers(self) -> None:
        """A BLOCKER IS FOR EVERY REMINDER (the user, 2026-11-04). What waits is
        collapsed into a small line saying how many, to be opened by hand, and
        comes by itself when it is over. One on the screen when it begins, as
        slides go up, goes back to the head of the line, unanswered."""
        self._look_for_work_waiting()
        if getattr(self, "_side_tab_on", False):
            DesktopAgent._side_tab_unread(self)      # its dot kept true
        if not self._blocker():
            self._bubbles_opened = False
            self._show_next_bubble()
        elif self._bubbles_opened:
            if self._bubble is None and not self._bubble_queue:
                self._bubbles_opened = False     # all read: the next ones wait again
        elif self._bubble is not None and self._showing is not None \
                and not self._showing.get("through"):
            self._bubble_queue.appendleft(self._showing)
            self._close_bubble()
        self._show_waiting()
        clock = getattr(self.app, "activity", None)
        if clock is not None:
            clock.reminders_waiting = len(self._bubble_queue) if self._blocker() else 0
        # Left alone, and on battery, looked at less often (platform_layer/power.py; 2026-12-11: "电脑上也要考虑耗电问题").
        from ..platform_layer import power
        every = int(self.BLOCKERS_EVERY_MS)
        self.root.after(power.every(every, every * 2, every * 3), self._watch_the_blockers)

    def _look_for_work_waiting(self) -> None:
        """Off Tk's thread: a run is asked, in its own process, and one look at a time."""
        self._kept_worker("work-waiting", self.app.tell_work_waiting)

    def _kept_worker(self, name: str, work: Any) -> None:
        """`work` done on ONE thread kept for it, told by an Event - Tk's thread never waits on it (2026-11-16: the
        avatar froze, black, deaf to the mouse - Tk's thread stood in Thread.start() waiting for a new thread to say
        it had begun, as it started one every few seconds; that one never did). Started the first time; asked while
        it works, it works once more after; asked many times meanwhile, once."""
        workers = self.__dict__.setdefault("_kept_workers", {})
        asked = workers.get(name)
        if asked is None:
            asked = workers[name] = threading.Event()

            def working() -> None:
                while True:
                    asked.wait()
                    asked.clear()
                    try:
                        work()
                    except Exception:                # the next time catches up
                        log.debug("%s could not be done", name, exc_info=True)
            threading.Thread(target=working, name=name, daemon=True).start()
        asked.set()

    def _open_waiting(self) -> None:
        """Pressed: what was kept, the list - the bubbles held while it is open, and coming again
        when it closes; nothing kept, what a blocker held, one at a time, as any bubble."""
        self._bubbles_opened = True
        self._hide_waiting()
        if self.app.notifications.waiting_count():
            self.open_notifications()
        else:
            self._show_next_bubble()

    #: Its window's title, as the page sets it (app.js, NOTES_SOLO) - in English and as shown.
    NOTES_TITLE = "Waiting notifications - Personal Agent WaterMelon"

    def open_notifications(self, quietly: bool = False, at_start: bool = False) -> None:
        """THE WAITING NOTIFICATIONS DOWN THE WHOLE SIDE OF THE SCREEN (the user, 2026-11-13: "你现在这个
        notifications/recommendation的channel太不现代了，能不能直接占满整个侧边框的那种（类似reports每个事项点击之后
        弹出来的内容)"): a page in a window of its own, docked to the right edge as tall as the screen -
        brought back when it is open already. The line beside the avatar goes as each is answered. quietly: shown,
        where the user is typing left in front (as its bubble was) - while the agent has the screen, or brought back
        as it was. No longer a notification's (the user, 2026-11-23: a notice never brings it out of its tab -
        `_show_next_bubble`): what below still says "a notification opened" is these quiet openings now. at_start: the
        application's own, once it is up (`_side_panel_at_start`) - as the user's, but the keys left where they type."""
        from ..platform_layer import app_window
        titles = self._notes_titles()
        on_a_mac = self._notes_on_a_mac()
        # NOT BESIDE THE OPEN PANEL (the user, 2026-11-13: "打开1 recommendation 之后, 1 recommendation的通知还
        # 存在"): the line and the bubbles held while it is shown - drawn again, those still unread, once
        # it is put away (`_watch_notes`). Where the panel cannot be seen from here, as before.
        if (sys.platform == "win32" or on_a_mac) and not os.environ.get("PA_NO_DIALOGS"):
            self._waiting_list_open(True)
            self._notes_since = time.monotonic()
            self._notes_seen = False
            if not getattr(self, "_notes_watching", False):
                self._notes_watching = True
                self.root.after(self.NOTES_WATCH_MS, self._watch_notes)
        if on_a_mac:
            # ON A MAC THE SAME (the user, 2026-11-13: "Mac上的面板为什么不改呢"): a panel of the agent's own,
            # Apple's WebKit, down the right side - made on the main thread, at once (no browser).
            self.queue.put(("call", lambda: DesktopAgent._open_notes_on_a_mac(self, quietly or at_start)))
            return

        # OPENED BY A NOTIFICATION, OVER THE WINDOWS ONLY (2026-11-16: pinned and put away, a notification took the
        # strip again and moved the user's windows as they typed) - and put away again untouched (`_put_away_untouched`).
        if quietly and not getattr(self, "_held_for_screen", False) and DesktopAgent._film_in_front(self):
            # NOT OVER A FILM (the user, 2026-11-16: "全屏的时候我把他collapse, 他自动又会出现"): a notification while
            # something fills the screen waits - told in the panel once it is over.
            if not getattr(self, "_notes_after_film", False):
                self._notes_after_film = True
                self.root.after(self.FILM_LOOK_MS, lambda: DesktopAgent._open_after_film(self))
            return
        self._side_tab_on = self._tab_for_cover = False      # opened: no longer its tab alone
        if getattr(self, "queue", None) is not None:
            self.queue.put(("call", lambda: DesktopAgent._hide_side_tab(self)))   # its tab away
        if quietly is False and not DesktopAgent._film_in_front(self):
            self._over_film = False            # opened again with no film: as usual
        # OVER A FILM WHEN THE USER OPENS IT (the user, 2026-11-16: "全屏时候，点ctrl+c 打开sidebar没用"): above it,
        # over the windows - its strip is no use while a film fills the screen.
        film = not quietly and DesktopAgent._film_in_front(self)
        if quietly:
            DesktopAgent._quiet_mark(self, DesktopAgent._notes_open_now(self))
        else:
            self._quiet_opened_at = None

        def go() -> None:
            # THE OTHER WINDOWS MAKE ROOM (dock.py): its strip of the screen taken as it slides in - when the user
            # opened it.
            pinned = DesktopAgent._side_dock(self)
            # PINNED, OVER A FILM TOO: its strip taken and the film made room for (dock.py `over_film`); not pinned,
            # over the film - its strip, if one was left, given back first.
            over = film and pinned is None
            dock = None if quietly or over else pinned
            if over:
                held = getattr(self, "_dock", None)
                if held is not None and held.docked:
                    held.undock()
            if film and dock is not None:
                dock.over_film = True
            # PUT AWAY, NOT CLOSED: slid back in at once - a browser started only the first time.
            wide = DesktopAgent._notes_width(self)               # as the user left it
            size = (wide, app_window.NOTES_SIZE[1])
            try:
                opened = app_window.slide_in_titled(titles, width=wide, dock=dock, activate=not (quietly or at_start))
            finally:
                if dock is not None:
                    dock.over_film = False
            if opened:
                if over:
                    app_window.on_top_titled(titles, True)
                    self.queue.put(("call", lambda: DesktopAgent._over_the_film(self)))
                # Opened by the user: the keys in its box, as by its keys (2026-11-17: "第一次按钮expand, 焦点会在search上").
                by_user = not (quietly or at_start)
                DesktopAgent._tell_the_panel(self, peeking=False, by_user=by_user, focus=by_user)
                return
            url = self.app.sign_in_url(self.NOTES_PATH)
            # IN WEBVIEW2, STARTED BEFORE IT WAS WANTED (panel_host.py; the user, 2026-11-14: "接进") - else, as
            # before, the browser's app mode. The first time too: put down the side before it is shown, then
            # slid in.
            if app_window.open_hosted_side_window(getattr(self, "panel_host", None), url,
                                                  size, self.NOTES_TITLE, titles, dock=dock,
                                                  **({"activate": False} if at_start else {})):
                return
            if not app_window.open_side_window(url, self.app.paths.data_dir / app_window.NOTES_PROFILE,
                                               size, titles=titles):
                webbrowser.open(url)
        self._off_this_thread(go, "open-notifications")

    #: The side panel's page - placed by the desktop, not moving itself.
    NOTES_PATH = "/notes.html?placed=1"          # its own small page (2026-11-14), not the whole application
    #: How often the open side panel is looked for; how long one being started is waited for.
    NOTES_WATCH_MS, NOTES_COMING_SECONDS = 700, 15.0

    def _side_dock(self) -> Any:
        """THE SIDE PANEL MAKES ROOM ONLY WHEN THE USER PINNED IT (the user, 2026-11-16: "所有notification弹出现在都是
        不缩放，只有user主动选择固定在右边，才是缩放的view(相当于右边固定被sidebar占据)"; dock.py) - on Windows; else
        None, and the panel opens over the other windows."""
        config = getattr(self, "config", None)
        if sys.platform != "win32" or config is None or not config.get("side_panel_pinned", False):
            return None
        dock = getattr(self, "_dock", None)
        if dock is None:
            from ..platform_layer.dock import Dock
            dock = self._dock = Dock(self.app.paths.data_dir / "side_panel_dock.json")
        return dock

    def _give_the_room_back(self) -> None:
        """Its strip of the screen given back and the windows moved for it put back - whatever the setting
        is now (one switched off while the panel was open)."""
        dock = getattr(self, "_dock", None)
        if dock is not None and dock.docked:
            dock.undock()
        on_a_mac = getattr(self, "_mac_dock", None)
        if on_a_mac is not None:
            DesktopAgent._stop_mac_guard(self)
            if on_a_mac.docked:
                on_a_mac.undock()

    def _mac_pinned_note(self, strip: Any) -> None:
        """WHETHER THE PANEL IS PINNED AND SHOWN, ON A MAC TOO (the user, 2026-12-21: "我点了b站全屏，好像没用"): the note
        the browser extension's full screen beside the panel reads (native_host "side-docked" - Windows' dock.py writes
        it), written while it is and taken away when it is not. `strip`: (the panel's strip, the rest of its screen) -
        the room beside it kept in the note ("room"), so that the browser's window is made that size at once, not
        maximized first and moved after (the user, 2026-12-21: "全屏没有那么丝滑，要先resize到整个屏幕")."""
        from pathlib import Path
        paths = getattr(getattr(self, "app", None), "paths", None)
        if paths is None:
            return
        note = Path(paths.data_dir) / "side_panel_dock.json"
        try:
            if strip is not None:
                said: Dict[str, Any] = {"on": "mac"}
                if len(strip) == 2 and strip[1][2] > strip[1][0] and strip[1][3] > strip[1][1]:
                    said["room"] = [int(one) for one in strip[1]]     # mac_panel.side_panel_strip: the rest beside it
                fresh = json.dumps(said)
                before = note.read_text(encoding="utf-8") if note.exists() else None
                if before != fresh:
                    note.write_text(fresh, encoding="utf-8")
                    if before is None:
                        log.info("the side panel pinned and shown: a page's full screen goes beside it")
            elif note.exists():
                note.unlink()
                log.info("the side panel not pinned and shown: a page's full screen is the browser's own")
        except OSError:
            log.debug("the pinned panel's note could not be kept", exc_info=True)

    def _stop_mac_guard(self) -> None:
        """No window watched for the panel's strip any more (dock_mac.MacDock.unguard) - on the main thread."""
        self._mac_strip = None                           # not pinned and shown: the whole screen in its picture
        if sys.platform == "darwin":
            DesktopAgent._mac_pinned_note(self, None)
        on_a_mac = getattr(self, "_mac_dock", None)
        if on_a_mac is None or not hasattr(on_a_mac, "unguard"):
            return
        if threading.current_thread() is threading.main_thread() or getattr(self, "queue", None) is None:
            on_a_mac.unguard()
        else:
            self.queue.put(("call", on_a_mac.unguard))

    def _notes_on_a_mac(self) -> bool:
        if sys.platform != "darwin":
            return False
        from . import mac_panel
        return mac_panel.available()

    #: How often a notification held back by a film looks again whether the film is over.
    FILM_LOOK_MS = 5000

    def _film_in_front(self) -> bool:
        """Whether a window fills its screen in front - a film, a game, a slide show (Windows) - this application's own
        windows passed over: the side panel or the avatar pressed on is not the end of the film."""
        if sys.platform != "win32":
            return False
        from ..platform_layer.dock import full_screen_now
        from ..platform_layer import windows
        return full_screen_now(skip={os.getpid(), *windows.OTHER_OWN_PROCESSES})

    def _over_the_film(self) -> None:
        """OPENED BY THE USER OVER A FILM (the user, 2026-11-16: "全屏的时候ctrl C, 显示出来了sidebar, 我又点了一下全屏的视频，
        sidebar好像被最小化了 ... 再ctrl + C, sidebar 的位置就没有靠着最右边"): its strip given back - the film is
        over all of it - so that it is not hidden for the film, nor put by the room the strip had left; above the
        film till the user puts it away. The film over and the panel still shown: pinned, its strip taken again;
        else among the windows again."""
        self._over_film = True
        if not getattr(self, "_film_watching", False):
            self._film_watching = True
            self.root.after(self.FILM_LOOK_MS, lambda: DesktopAgent._film_over_yet(self))

    def _film_over_yet(self) -> None:
        if getattr(self, "_over_film", False) and DesktopAgent._film_in_front(self):
            self.root.after(self.FILM_LOOK_MS, lambda: DesktopAgent._film_over_yet(self))
            return
        self._film_watching = False
        if not getattr(self, "_over_film", False):
            return
        self._over_film = False
        if not self._notes_open_now():
            return
        from ..platform_layer import app_window
        titles, width = self._notes_titles(), DesktopAgent._notes_width(self)
        dock = DesktopAgent._side_dock(self)

        def back() -> None:
            if dock is None or not app_window.dock_titled(titles, width, dock):
                app_window.on_top_titled(titles, False)
        threading.Thread(target=back, name="side-panel-after-film", daemon=True).start()

    def _open_after_film(self) -> None:
        if DesktopAgent._film_in_front(self):
            self.root.after(self.FILM_LOOK_MS, lambda: DesktopAgent._open_after_film(self))
            return
        self._notes_after_film = False
        if self.app.notifications.for_the_side():
            self.open_notifications(quietly=True)

    #: How long a side panel a notification opened stays, never touched, before it is put away again.
    UNTOUCHED_MS = 45000
    HELD_LOOK_MS = 1500

    def _hold_side_panel(self, on: bool) -> None:
        """HELD OUT WHILE THE AGENT HAS THE SCREEN (the user, 2026-11-18: "操控屏幕的时候claude 不能collapose sidebar"): brought
        in - quietly, the keys left where the agent types - over a film too, and never put away by itself (as one a
        notification opened is, untouched); looked at every HELD_LOOK_MS and brought in again whenever it is not shown.
        Let go when the screen is given back - the user's hand takes the screen first, so their own putting away is
        theirs."""
        self._held_for_screen = bool(on)
        if not on:
            return
        DesktopAgent.open_notifications(self, quietly=True)
        self._quiet_opened_at = None                     # not put away untouched

        def look() -> None:
            if not getattr(self, "_held_for_screen", False):
                return
            try:
                shown = DesktopAgent._side_panel_shown(self)
            except Exception:
                shown = True
            if not shown:
                DesktopAgent.open_notifications(self, quietly=True)
                self._quiet_opened_at = None
            self.root.after(self.HELD_LOOK_MS, look)
        self.root.after(self.HELD_LOOK_MS, look)

    def _quiet_mark(self, shown_before: bool) -> None:
        """BROUGHT IN QUIETLY: put away again untouched (`_put_away_untouched`) - only a panel not shown before.
        SHOWN ALREADY, THE USER'S (the user, 2026-12-09: "刚刚又多次自己collapose了" - "没有按过esc"): the agent taking the
        screen brings the panel in quietly; one the user had open was taken for one it opened, and put away 45 s
        after the screen was taken when it was given back sooner, the panel untouched meanwhile. One shown and marked
        so already keeps its first time."""
        marked = getattr(self, "_quiet_opened_at", None)
        if shown_before and marked is None:
            log.info("the side panel brought in quietly: shown already, left as the user's")
            return
        if shown_before and marked:
            return
        self._quiet_opened_at = at = time.monotonic()
        self.root.after(self.UNTOUCHED_MS, lambda: DesktopAgent._put_away_untouched(self, at))

    def _put_away_untouched(self, opened_at: float) -> None:
        """A side panel a notification opened, untouched since (pressed on, typed in - api/routes.py side_touched),
        put away again - not when the user opened it since; pinned or not. Never while the agent has the screen."""
        if getattr(self, "_held_for_screen", False):
            return
        if getattr(self, "_quiet_opened_at", None) != opened_at:
            return
        if float(getattr(self.app, "side_touched_at", 0.0) or 0.0) >= opened_at:
            return
        # PINNED TOO: it was put away before the notification opened it, and nothing took its strip for it (it stayed
        # over the windows for good - 2026-11-17).
        self._quiet_opened_at = None
        log.info("the side panel put away: brought in quietly %.0f s ago, untouched since", time.monotonic() - opened_at)
        self.hide_notes_panel()

    def _open_notes_on_a_mac(self, quietly: bool = False) -> None:
        from . import mac_panel
        from ..platform_layer import app_window
        url = self.app.sign_in_url(self.NOTES_PATH)
        if not mac_panel.side_panel(url, DesktopAgent._notes_width(self), self.NOTES_TITLE, activate=not quietly):
            webbrowser.open(url)
            return
        # ITS DRAWERS' OWN WINDOW, made hidden with it, its page loaded before a drawer is first opened (2026-12-13).
        if not mac_panel.has_drawer(self.DRAWER_TITLE):
            mac_panel.make_drawer(self.app.sign_in_url(self.DRAWER_PATH), self.DRAWER_TITLE, self.NOTES_TITLE)
        self._side_tab_on = False                        # opened: its tab away (as on Windows)
        DesktopAgent._hide_side_tab(self)
        DesktopAgent._make_room_on_a_mac(self)
        config = getattr(self, "config", None)
        if config is not None and config.get("side_panel_pinned", False):   # pinned: above the others, and kept so
            mac_panel.keep_side_panel_above(self.NOTES_TITLE, True)
            DesktopAgent._watch_mac_pin(self)

    def _make_room_on_a_mac(self) -> None:
        """THE OTHER WINDOWS MOVE OVER ON A MAC TOO (the user, 2026-11-16; platform_layer/dock_mac.py): those the
        shown panel covers, by the Accessibility API - asked for once, by the system, when it is not allowed. On
        the main thread (where the panel is read); the moving off it."""
        config = getattr(self, "config", None)
        if config is None or not config.get("side_panel_pinned", False):
            return
        try:
            from . import mac_panel
            from ..platform_layer.dock_mac import MacDock
            placed = mac_panel.side_panel_strip(self.NOTES_TITLE)
            self._mac_strip = placed[0] if placed is not None else None     # the screen's picture leaves it off
            if placed is None:
                return
            dock = getattr(self, "_mac_dock", None)
            if dock is None:
                dock = self._mac_dock = MacDock()
            dock.dock(*placed)
        except Exception:                        # the panel open over the others, then
            log.info("the other windows could not be moved for the side panel", exc_info=True)

    def _side_panel_box(self) -> Optional[Tuple[float, float, float, float]]:
        """The side panel on the screen as shares of it - left, top, right, bottom - as the agent's hands count them
        (platform_layer/input_control.py: of the whole desktop on Windows, of the main display on the Mac); None when it
        is not shown. Asked from the agent's thread."""
        titles = self._notes_titles()
        try:
            if sys.platform == "win32":
                import ctypes
                from ctypes import wintypes
                from ..platform_layer import app_window
                handle = app_window._windows_page(titles)
                if not handle:
                    return None
                user32 = ctypes.windll.user32
                rect = wintypes.RECT()
                # IN PHYSICAL PIXELS, as the agent's pictures and its list of a window's elements (displays.py, 2026-11-29).
                from ..platform_layer.displays import physical
                with physical():
                    user32.GetWindowRect(handle, ctypes.byref(rect))
                    vx, vy, vw, vh = (user32.GetSystemMetrics(n) for n in (76, 77, 78, 79))
                return ((rect.left - vx) / max(1, vw), (rect.top - vy) / max(1, vh),
                        (rect.right - vx) / max(1, vw), (rect.bottom - vy) / max(1, vh))
            if self._notes_on_a_mac():
                import Quartz
                from . import mac_panel
                from ..platform_layer import input_control
                # AS SHARES OF THE SCREEN THE AGENT WORKS ON (a second one too, 2026-11-29) - off it, past 0..1.
                area = input_control._MAC_AREA
                if area is None:
                    main = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
                    area = (main.origin.x, main.origin.y, main.size.width, main.size.height)
                for title in titles:
                    got = mac_panel.side_panel_strip(title)
                    if got:
                        left, top, right, bottom = got[0]
                        x0, y0, w, h = area[0], area[1], max(1.0, area[2]), max(1.0, area[3])
                        return (left - x0) / w, (top - y0) / h, (right - x0) / w, (bottom - y0) / h
        except Exception:
            log.debug("the side panel's place could not be read", exc_info=True)
        return None

    def _side_panel_shown(self) -> bool:
        """Whether the side panel is on the screen now - not put away, not hidden, not minimised, not slid off it."""
        box = DesktopAgent._side_panel_box(self)
        if box is None or box[0] >= 0.995 or box[2] <= 0.005:
            return False
        if sys.platform == "win32":
            import ctypes
            from ..platform_layer import app_window
            handle = app_window._windows_page(self._notes_titles())
            user32 = ctypes.windll.user32
            return bool(handle) and bool(user32.IsWindowVisible(handle)) and not user32.IsIconic(handle)
        return True

    def _side_panel_front(self) -> bool:
        """Whether the side panel has the keys now - typing would go into it."""
        titles = self._notes_titles()
        try:
            if sys.platform == "win32":
                import ctypes
                from ..platform_layer import app_window
                handle = app_window._windows_page(titles)
                return bool(handle) and ctypes.windll.user32.GetForegroundWindow() == handle
            if self._notes_on_a_mac():
                from . import mac_panel
                return any(found is not None and bool(found[0].isKeyWindow())
                           for found in (mac_panel._side.get(title) for title in titles))
        except Exception:
            log.debug("whether the side panel is in front could not be read", exc_info=True)
        return False

    def _notes_titles(self) -> set:
        from ..common.interface_words import shown
        return {self.NOTES_TITLE, shown(self.NOTES_TITLE, getattr(self.app, "config", None))}

    def _notes_open_now(self) -> bool:
        """Whether the side panel is on the screen now - however it was opened."""
        try:
            if self._notes_on_a_mac():
                from . import mac_panel
                return mac_panel.side_panel_shown(self.NOTES_TITLE)
            if sys.platform != "win32":
                return False
            from ..platform_layer import app_window
            return app_window.shown_titled(self._notes_titles())
        except Exception:
            return False

    def _watch_notes(self) -> None:
        """While the side panel is shown, nothing beside the avatar; put away or closed - by its ×, by
        the window's own, or empty - what still waits is drawn again."""
        shown = self._notes_open_now()
        dock = getattr(self, "_dock", None)
        if not shown and dock is not None and getattr(dock, "stepped_aside", False):
            # Out of the way of a film (dock.py), not put away: its strip kept, shown again when it is over.
            self.root.after(DesktopAgent._notes_watch_every(self), self._watch_notes)
            return
        if shown:
            self._notes_seen = True
            self._notes_gone_looks = 0
            DesktopAgent._keep_docked(self)
            DesktopAgent._tab_when_covered(self)
            DesktopAgent._no_tab_beside_it(self)
            # NOT PINNED, AS TALL AS A SCREEN THAT CHANGED (the user, 2026-11-23: "从大屏幕切到小屏幕，再到大屏幕上 ... agent高度没
            # 占满"); pinned, its strip's own watch does it (dock.py `_fit`).
            if sys.platform == "win32" and not getattr(self, "_notes_full", None):
                try:
                    from ..platform_layer import app_window
                    app_window.fit_titled(self._notes_titles(), dock)
                except Exception:
                    log.debug("the side panel could not be fitted to its screen", exc_info=True)
        elif self._notes_seen or time.monotonic() - getattr(self, "_notes_since", 0) > self.NOTES_COMING_SECONDS:
            # GONE ONLY WHEN NOT SEEN A FEW LOOKS IN A ROW (the user, 2026-11-17: "他是pined, 但是莫名其妙又不是置顶的了" -
            # its strip was given back, unlogged, while it stayed shown: one look that missed it was taken for its
            # end, and the watch stopped - nothing took the strip again).
            gone = self._notes_gone_looks = int(getattr(self, "_notes_gone_looks", 0) or 0) + 1
            if gone < self.NOTES_GONE_LOOKS:
                self.root.after(self.NOTES_WATCH_MS, self._watch_notes)
                return
            self._notes_gone_looks = 0
            self._notes_watching = False
            self._waiting_list_open(False)
            # GONE HOWEVER IT WENT - its window's own ×, say: the room it took given back.
            dock = getattr(self, "_dock", None)
            if dock is not None and dock.docked:
                log.info("the side panel is gone; its strip of the screen given back")
                threading.Thread(target=dock.undock, name="side-panel-room", daemon=True).start()
            on_a_mac = getattr(self, "_mac_dock", None)
            if on_a_mac is not None and on_a_mac.docked:
                on_a_mac.undock()                        # moves back off this thread itself
            return
        self.root.after(DesktopAgent._notes_watch_every(self), self._watch_notes)

    #: Told by Windows of the panel's windows (`_told_of_windows`), the panel looked at this often all the same - for what
    #: it says nothing of (ms): the user at the computer, left alone a while, away. Missed once, at NOTES_WATCH_MS.
    NOTES_TOLD_MS = (2000, 4000, 8000)

    def _notes_watch_every(self) -> int:
        if not DesktopAgent._told_of_windows(self):
            return self.NOTES_WATCH_MS
        from ..platform_layer import power
        return power.every(*DesktopAgent.NOTES_TOLD_MS)

    def _notes_looked_at(self) -> None:
        """Told one of the panel's windows changed, or another came in front: what its watch does while it is shown -
        its strip kept, its tab while covered - at once (the watch itself says when it is gone)."""
        if not self._notes_open_now():
            return
        DesktopAgent._keep_docked(self)
        DesktopAgent._tab_when_covered(self)
        DesktopAgent._no_tab_beside_it(self)

    def _tab_when_covered(self) -> None:
        """NOT PINNED, ITS TAB WHILE ANOTHER WINDOW IS OVER IT (the user, 2026-11-17: "取消pin之后，expand按钮缩放后也消失了，
        这个按钮不应该消失"): not pinned, the panel is a window among the others - a browser pressed on comes over it, and
        it was gone with no tab to bring it back. While one is over it, its tab at the screen's edge; pressed, the panel
        brought to the front (open_notifications); in front again, the tab away. Pinned, it stands above them all."""
        if sys.platform != "win32":
            return
        from ..platform_layer import app_window
        pinned = bool(getattr(self, "config", None) is not None and self.config.get("side_panel_pinned", False))
        covered = not pinned and app_window.covered_titled(self._notes_titles())
        if covered and not getattr(self, "_side_tab_on", False):
            self._side_tab_on = self._tab_for_cover = True
            DesktopAgent._show_side_tab(self)
        elif not covered and getattr(self, "_tab_for_cover", False):
            self._side_tab_on = self._tab_for_cover = False
            DesktopAgent._hide_side_tab(self)

    def _no_tab_beside_it(self) -> None:
        """THE PANEL ON THE SCREEN, ITS TAB AWAY (the user, 2026-12-11: the blue tab at the screen's edge beside the panel
        open) - whatever way it came back and left the tab out; the tab of a panel covered by another window kept
        (`_tab_when_covered`)."""
        if getattr(self, "_side_tab_on", False) and not getattr(self, "_tab_for_cover", False):
            log.info("the side panel is on the screen and its tab was out beside it: the tab put away")
            self._side_tab_on = False
            DesktopAgent._hide_side_tab(self)

    #: How many looks in a row the side panel must be missing to be taken as gone.
    NOTES_GONE_LOOKS = 3
    #: How long after one try the strip of a pinned panel shown without one is taken again, at the most often.
    REDOCK_SECONDS = 10.0

    def _keep_docked(self) -> None:
        """PINNED AND SHOWN, IN ITS STRIP: the panel the user opened, pinned, shown without its strip (given back by
        something that did not put it away) - the strip taken again, above the others as pinned. Not one a
        notification opened (over the windows only), nor over a film, nor one stepped aside for a film."""
        # A NOTIFICATION'S PANEL TOUCHED IS THE USER'S (the user, 2026-11-17: "在Pin的情况下，居然进入了pin的位置" - opened by a
        # notification over the windows, it stayed so for good once pressed on, and the windows came over its strip):
        # pressed on or typed in since, it is pinned as the user's own is - in its strip.
        quiet = getattr(self, "_quiet_opened_at", None)
        app = getattr(self, "app", None)
        if quiet and float(getattr(app, "side_touched_at", 0.0) or 0.0) >= quiet:
            self._quiet_opened_at = None
        if sys.platform != "win32" or getattr(self, "_quiet_opened_at", None) or getattr(self, "_over_film", False) \
                or getattr(self, "_notes_full", None):     # over the whole screen: never docked meanwhile
            return
        dock = DesktopAgent._side_dock(self)
        if dock is None or dock.docked or getattr(dock, "stepped_aside", False):
            return
        now = time.monotonic()
        if now - float(getattr(self, "_redocked_at", 0.0) or 0.0) < self.REDOCK_SECONDS:
            return
        self._redocked_at = now
        if DesktopAgent._film_in_front(self):
            return
        from ..platform_layer import app_window
        titles, width = self._notes_titles(), DesktopAgent._notes_width(self)
        log.info("the side panel is pinned and shown without its strip of the screen; taken again")
        self._off_this_thread(lambda: app_window.dock_titled(titles, width, dock), "side-panel-redock")

    #: THE SIDE PANEL'S WIDTH, AS THE USER LEFT IT (the user, 2026-11-16: "那个side bar 要允许我鼠标拖动size"), in the
    #: screen's own units - never narrower than this; as wide as the screen at most (the user, 2026-11-19: "sidebar整体
    #: 是不是不能拉的很右，这个允许他甚至占满整个屏幕" - it stopped at 900), the screen's own edge holding it. With its
    #: picture beside the chat ("有图的时候才展开") it is as wide again.
    NOTES_NARROWEST, NOTES_WIDEST = 320, 20000

    def _notes_width(self) -> int:
        from ..platform_layer import app_window
        config = getattr(self, "config", None)
        try:
            kept = int(config.get("side_panel_width", 0) or 0) if config is not None else 0
        except (TypeError, ValueError, AttributeError):
            kept = 0
        return max(DesktopAgent.NOTES_NARROWEST, min(DesktopAgent.NOTES_WIDEST, kept or app_window.NOTES_SIZE[0]))

    def pin_notes_panel(self, pinned: Optional[bool]) -> bool:
        """THE SIDE PANEL PINNED TO THE RIGHT, OR NOT (its pin): pinned, the strip down the right is its own and
        the other windows stand beside it - at once while it is shown, and each time it opens after; not, it
        opens over them. `pinned` None: only asked. Whether it is pinned."""
        config = self.config
        if pinned is None:
            return bool(config.get("side_panel_pinned", False))
        config.set("side_panel_pinned", bool(pinned), internal=True)
        if self._notes_on_a_mac():
            from . import mac_panel
            # Pinned: above the others, and watched (_watch_mac_pin); not: at the normal level, the windows put back.
            self.queue.put(("call", lambda: mac_panel.keep_side_panel_above(self.NOTES_TITLE, bool(pinned))))
            if pinned:
                self.queue.put(("call", lambda: DesktopAgent._make_room_on_a_mac(self)))
                self.queue.put(("call", lambda: DesktopAgent._watch_mac_pin(self)))     # Tk's thread
            else:
                DesktopAgent._give_the_room_back(self)
            return bool(pinned)
        if sys.platform != "win32":
            return bool(pinned)
        from ..platform_layer import app_window

        def change() -> None:
            if pinned:
                dock = DesktopAgent._side_dock(self)
                if dock is not None:
                    app_window.dock_titled(self._notes_titles(), DesktopAgent._notes_width(self), dock)
            else:
                DesktopAgent._give_the_room_back(self)
        self._off_this_thread(change, "side-panel-pin")
        return bool(pinned)

    def full_notes_panel(self, full: Optional[bool]) -> bool:
        """THE SIDE PANEL OVER THE WHOLE SCREEN, OR BACK (the user, 2026-11-20: "加一个全屏图标，是可以让整个sidebar最大化，
        再点一下恢复（全屏不作为attach的位置记录，只是单纯的全屏，很多时候是玩游戏用的）"): its strip of the screen given
        back while it is full - nothing docks it again meanwhile, and no width of it is kept; back, where it was, and
        pinned again as it was. `full` None: only asked. Whether it is full now."""
        if full is None:
            return bool(getattr(self, "_notes_full", None))
        if self._notes_on_a_mac():
            return DesktopAgent._full_notes_on_a_mac(self, full)
        if sys.platform != "win32":
            return False
        from ..platform_layer import app_window
        titles = self._notes_titles()
        if full:
            if getattr(self, "_notes_full", None):
                return True
            self._notes_full = ("pending",)          # the re-dock watch keeps off from now
            if getattr(self, "_notes_drawer", False):
                DesktopAgent.drawer_notes_panel(self, None, wait=True)   # a drawer at its left shut first (2026-11-24)
            DesktopAgent._give_the_room_back(self)
            before = app_window.fill_screen_titled(titles)
            self._notes_full = before
            if before is None:
                return False
            log.info("the side panel fills the screen")
            return True
        before = getattr(self, "_notes_full", None)
        self._notes_full = None
        if before and before != ("pending",):
            app_window.put_titled(titles, before)
        if self.config.get("side_panel_pinned", False):
            dock = DesktopAgent._side_dock(self)
            if dock is not None:
                self._off_this_thread(lambda: app_window.dock_titled(titles, DesktopAgent._notes_width(self), dock),
                                      "side-panel-unfull")
        log.info("the side panel is back from the whole screen")
        return False

    #: How often a pinned panel on a Mac looks for a window come over its strip (ms).
    MAC_PIN_EVERY_MS = 1500

    def _watch_mac_pin(self) -> None:
        """PINNED ON A MAC, KEPT SO (the user, 2026-11-21: "mac上的pin好像没用，其它页面还是会放到pin的上面（比如最大化之
        后）"): a Mac has no strip of the screen to take, so while the panel is pinned and shown - not over the whole
        screen - it is kept above the others, and every MAC_PIN_EVERY_MS a window come over its strip since (maximized,
        opened) is moved beside it (dock_mac.py, the Accessibility permission). Once; it stops when unpinned."""
        if getattr(self, "_mac_pin_watching", False):
            return
        self._mac_pin_watching = True

        def look() -> None:
            config = getattr(self, "config", None)
            if config is None or not config.get("side_panel_pinned", False) or not self._notes_on_a_mac():
                self._mac_pin_watching = False
                DesktopAgent._stop_mac_guard(self)
                return
            try:
                from . import mac_panel
                if mac_panel.side_panel_shown(self.NOTES_TITLE) and not getattr(self, "_notes_full", None):
                    # First, whatever comes of moving the others: pinned and shown, said (_mac_pinned_note) - and
                    # whatever comes of saying it, the rest done.
                    try:
                        placed_now = mac_panel.side_panel_strip(self.NOTES_TITLE)
                    except Exception:
                        placed_now = None
                    DesktopAgent._mac_pinned_note(self, placed_now or ())
                    mac_panel.keep_side_panel_above(self.NOTES_TITLE, True)
                    DesktopAgent._make_room_on_a_mac(self)
                    # AND AT ONCE (dock_mac.MacDock.guard): every program's windows watched, one come over the strip
                    # fitted beside it in the same moment - the strip as it is now, the programs started since added.
                    placed = mac_panel.side_panel_strip(self.NOTES_TITLE)
                    on_a_mac = getattr(self, "_mac_dock", None)
                    if placed is not None and on_a_mac is not None and hasattr(on_a_mac, "guard"):
                        on_a_mac.guard(*placed)
                else:
                    DesktopAgent._stop_mac_guard(self)
            except Exception:
                log.debug("the pinned panel could not be kept", exc_info=True)
            self.root.after(DesktopAgent.MAC_PIN_EVERY_MS, look)
        self.root.after(DesktopAgent.MAC_PIN_EVERY_MS, look)

    def _full_notes_on_a_mac(self, full: bool) -> bool:
        """THE WHOLE SCREEN ON A MAC TOO (the user, 2026-11-21: "你mac side panel怎么没有全屏这个"): the windows moved for
        the panel given back, then the panel made as large as the screen's room (ui/mac_panel.py fill_side_panel); back,
        where it was, and the windows moved over again if it is pinned. Done on the main thread; whether it is full."""
        from . import mac_panel
        if full:
            if getattr(self, "_notes_full", None):
                return True
            self._notes_full = ("pending",)
            on_a_mac = getattr(self, "_mac_dock", None)
            if on_a_mac is not None:
                on_a_mac.undock()                        # the windows moved for it, back

            def fill() -> None:
                before = mac_panel.fill_side_panel(self.NOTES_TITLE)
                self._notes_full = before
                if before is not None:
                    log.info("the side panel fills the screen")
            self.queue.put(("call", fill))
            return True
        before = getattr(self, "_notes_full", None)
        self._notes_full = None

        def back() -> None:
            if before and before != ("pending",):
                mac_panel.put_side_panel(self.NOTES_TITLE, before)
            DesktopAgent._make_room_on_a_mac(self)
            log.info("the side panel is back from the whole screen")
        self.queue.put(("call", back))
        return False

    def grab_notes_panel(self, wide: bool = False) -> bool:
        """THE SIDE PANEL'S LEFT EDGE PRESSED, ON WINDOWS: followed from here, where the pointer really is, till it
        is let go (app_window.drag_left_edge_titled) - then its width kept, and the other windows moved for it when
        it is pinned (`size_notes_panel`). False where the page follows it itself (a Mac)."""
        if sys.platform != "win32" or os.environ.get("PA_NO_DIALOGS") or self._notes_on_a_mac():
            return False
        from ..platform_layer import app_window
        times = 2 if wide else 1                  # its picture's column beside the chat: twice as wide

        def let_go(width: int) -> None:
            DesktopAgent.size_notes_panel(self, round(width / times), True, wide)
        return app_window.drag_left_edge_titled(self._notes_titles(), self.NOTES_NARROWEST * times,
                                                self.NOTES_WIDEST * times, let_go)

    #: The side panel's edge taken this far outside its line (pixels at 96 dpi) - the page takes as far inside it.
    SIDE_EDGE_OUTSIDE = 3                      # 2026-11-20: "6像素太宽了，要不改成3像素吧"
    #: How often the strip outside the edge follows the panel (ms).
    SIDE_EDGE_EVERY_MS = 300
    #: Every so many of those looks, a drawer window shown with no drawer out is hidden (`_side_edge_follow`).
    DRAWER_CHECK_EVERY = 7

    #: A drawer window shown while its page said it was empty, for so long: told once in the log (`_drawer_watch`).
    DRAWER_EMPTY_SHOWN_SECONDS = 3.0

    def _drawer_watch(self, app_window: Any) -> None:
        """THE DRAWER WINDOW WATCHED (the user, 2026-11-29: "这个你好好记"): each change of whether it is shown, said in the
        log - with whether this program's code did it (else Windows: an owned window shown again with the panel), what
        this side counts it as, and what its page last said of itself (api/routes.py /api/side/drawer_trail); shown for
        DRAWER_EMPTY_SHOWN_SECONDS while its page says it is empty - said once, loud, with all of that. Nothing changed
        here: it is only watched."""
        shown = app_window.drawer_window_visible({self.DRAWER_TITLE})
        # EVERY WINDOW OF THE PANEL'S HOST ON THE SCREEN, every few looks: each change said (the user, 2026-11-30: a
        # blank box at the panel's left after a message, while the drawer's own window was hidden).
        self._own_looks = (getattr(self, "_own_looks", 0) + 1) % DesktopAgent.DRAWER_CHECK_EVERY
        lister = getattr(app_window, "own_windows_shown", None)
        if not self._own_looks and callable(lister):
            now = lister({self.DRAWER_TITLE})
            if now is not None and now != getattr(self, "_own_seen", None):
                if getattr(self, "_own_seen", None) is not None:
                    log.info("host windows shown now: %s", "; ".join(now) or "none")
                self._own_seen = now
        if shown is None:
            return
        page = dict(getattr(self.app, "drawer_page_said", None) or {})
        was = getattr(self, "_drawer_seen", None)
        if shown != was:
            self._drawer_seen = shown
            if was is not None:
                by = app_window.drawer_window_moved_here()
                log.info("drawer window: now %s (%s); counted here as %r; its page last said, %s s ago: %s",
                         "SHOWN" if shown else "hidden",
                         f"by this program's code, just now ({by})" if by else "NOT by this program's code just now - "
                         "Windows, or the panel's host", getattr(self, "_notes_drawer", False),
                         round(time.monotonic() - page["at"]) if page.get("at") else "?", page.get("line") or "nothing yet")
            self._drawer_empty_since, self._drawer_empty_told = None, False
        empty = bool(shown and page and (page.get("column") != "shown" or page.get("filled") is False))
        if not empty:
            self._drawer_empty_since, self._drawer_empty_told = None, False
            return
        since = getattr(self, "_drawer_empty_since", None) or time.monotonic()
        self._drawer_empty_since = since
        if not getattr(self, "_drawer_empty_told", False) and \
                time.monotonic() - since >= DesktopAgent.DRAWER_EMPTY_SHOWN_SECONDS:
            self._drawer_empty_told = True
            log.warning("drawer window: SHOWN EMPTY for %.0f s - counted here as %r; its page last said, %s s ago: %s",
                        time.monotonic() - since, getattr(self, "_notes_drawer", False),
                        round(time.monotonic() - page["at"]) if page.get("at") else "?", page.get("line") or "?")

    def _side_edge_follow(self, by_event: bool = False) -> None:
        """THE PANEL'S EDGE TAKEN ON BOTH SIDES OF ITS LINE (the user, 2026-11-20: "我把鼠标放在白色线的中间，就应该变成缩放的
        形状，但是现在是放在白色线右边才有"): the page's grip is inside the panel; outside it, a strip of this window's own -
        all but unseen, the resizing pointer over it, pressed it drags the edge as the grip does - kept beside the
        panel's edge while the panel is shown, hidden when it is not (put away, over the whole screen, closed)."""
        strip = getattr(self, "_side_edge", None)
        DesktopAgent._side_tab_follow(self)
        try:
            from ..platform_layer import app_window
            # THE DRAWER'S OWN WINDOW KEPT AGAINST THE PANEL'S LEFT EDGE while it is shown (2026-11-24), hidden with it.
            if getattr(self, "_notes_drawer", False) == "apart" and \
                    not app_window.drawer_apart_follow_titled(self._notes_titles(), {self.DRAWER_TITLE}):
                self._notes_drawer = False
                log.info("drawer window: no longer counted out here - it was found not shown while following the panel")
            # WATCHED IN A BUILD WITH THE DEBUGGER ONLY (the user, 2026-12-03: "安装版没有log, 也不会运行代码（不然会卡）" -
            # of this watch: "可以的"); what follows mends, and runs in every build.
            if app_window.drawer_trail_on():
                DesktopAgent._drawer_watch(self, app_window)
            # NEVER SHOWN WITH NO DRAWER OUT (the user, 2026-11-26: "又出现这个bug了 ... 已经第三次了" - an empty box at the
            # panel's left): every few looks, the drawer's own window shown while none is out here is hidden, and said.
            # Told by Windows (`by_event`), only what follows the windows; what mends, at the watch's own looks.
            if not by_event:
                self._drawer_looks = (getattr(self, "_drawer_looks", 0) + 1) % DesktopAgent._drawer_check_every(self)
            if not by_event and not getattr(self, "_drawer_looks", 0) and \
                    getattr(self, "_notes_drawer", False) != "apart" and \
                    time.monotonic() - getattr(self, "_drawer_opening_at", 0.0) > 3.0 and \
                    app_window.drawer_apart_hide_titled({DesktopAgent.DRAWER_TITLE}):
                log.info("the side panel's drawer window stood shown with no drawer out - hidden")
            # ITS PAGE DRAWN WHERE IT IS SEEN (the user, 2026-12-03, the panel black: WebView2 drew it into a child window
            # 32000 px off - "改"): every few looks, each shown window of the panel's host checked, and mended - in every
            # build; said in the log only with the Debugger.
            if not by_event and not self._drawer_looks:
                for titles in (self._notes_titles(), {DesktopAgent.DRAWER_TITLE}, {DesktopAgent.PROJECT_POP_TITLE},
                               {DesktopAgent.CHAT_POP_TITLE}):
                    for done in app_window.mend_webview_drawn(titles):
                        if app_window.drawer_trail_on():
                            log.info("a page drawn out of its window's place: %s - %s", sorted(titles)[0], done)
            if sys.platform == "win32":
                try:
                    DesktopAgent._window_edge_strips(self)
                except Exception:
                    log.debug("the windows' edge strips could not be kept", exc_info=True)
            if strip is None:
                strip = self._side_edge = tk.Toplevel(self.root)
                strip.withdraw()
                strip.overrideredirect(True)
                strip.configure(bg="#000000", cursor="sb_h_double_arrow")
                strip.attributes("-alpha", 0.01)           # unseen, but there for the pointer
                strip.bind("<ButtonPress-1>", lambda _event: DesktopAgent._side_edge_pressed(self))
                strip.update_idletasks()
                try:                                       # pressed, it takes no focus from what is in front
                    import ctypes
                    handle = ctypes.windll.user32.GetParent(strip.winfo_id()) or strip.winfo_id()
                    style = ctypes.windll.user32.GetWindowLongW(handle, -20)
                    ctypes.windll.user32.SetWindowLongW(handle, -20, style | 0x08000000 | 0x80)   # NOACTIVATE, TOOLWINDOW
                except Exception:
                    pass
            import ctypes
            handle = ctypes.windll.user32.GetParent(strip.winfo_id()) or strip.winfo_id()
            # A DRAWER OUT AT ITS LEFT (drawer_notes_panel, 2026-11-24): no edge to size it by meanwhile - hidden.
            shown = not getattr(self, "_notes_full", None) and not getattr(self, "_notes_drawer", False) and \
                app_window.edge_strip_titled(self._notes_titles(), handle, self.SIDE_EDGE_OUTSIDE)
            if shown and strip.state() == "withdrawn":
                strip.deiconify()
                app_window.edge_strip_titled(self._notes_titles(), handle, self.SIDE_EDGE_OUTSIDE)
            elif not shown and strip.state() != "withdrawn":
                strip.withdraw()
        except Exception:
            log.debug("the side panel's edge outside could not be kept", exc_info=True)
        if by_event:
            return
        DesktopAgent._window_events_kept(self)
        self.root.after(DesktopAgent._side_edge_every(self), lambda: DesktopAgent._side_edge_follow(self))

    #: TOLD BY WINDOWS WHEN THE PANEL'S WINDOWS MOVE (platform_layer/window_events.py; the user, 2026-12-11: "电脑上也要考虑耗电
    #: 问题"): the edges followed at once, and looked at this often all the same (ms) - for a screen taken away, another
    #: scale: the user at the computer, left alone a while, away.
    SIDE_EDGE_TOLD_MS = (1500, 3000, 6000)
    #: Told, what follows the windows done at most this often while they move (a window dragged says so each few ms).
    WINDOWS_CHANGED_LEAST_MS = 100

    def _side_edge_every(self) -> int:
        if not DesktopAgent._told_of_windows(self):
            return self.SIDE_EDGE_EVERY_MS
        from ..platform_layer import power
        return power.every(*DesktopAgent.SIDE_EDGE_TOLD_MS)

    def _drawer_check_every(self) -> int:
        """Every so many looks what mends is done: each look once they are seconds apart."""
        return 1 if DesktopAgent._told_of_windows(self) else DesktopAgent.DRAWER_CHECK_EVERY

    def _told_of_windows(self) -> bool:
        """Whether Windows tells of the side panel's windows - its host's (window_events.watch) - and Tk's thread can be
        woken for it (wake.py): then the loops that follow them look only now and then."""
        waker = getattr(self, "_waker", None)
        return bool(waker is not None and waker.usable and getattr(self, "_window_events_stop", None)
                    and getattr(self, "_window_events_pid", 0))

    def _window_events_kept(self) -> None:
        """Windows asked to tell of the panel host's windows - again for a host started anew - off this thread."""
        waker = getattr(self, "_waker", None)
        if sys.platform != "win32" or waker is None or not waker.usable or getattr(self, "_window_events_asking", False):
            return
        host = getattr(self, "panel_host", None)
        child = getattr(host, "_child", None)
        try:
            pid = int(child.pid) if child is not None and child.poll() is None else 0
        except Exception:
            pid = 0
        if pid == getattr(self, "_window_events_pid", 0) and (getattr(self, "_window_events_stop", None) or not pid):
            return
        self._window_events_asking = True
        before = getattr(self, "_window_events_stop", None)
        self._window_events_stop = None

        def ask() -> None:
            from ..platform_layer import window_events
            try:
                if before is not None:
                    before()
                stop = window_events.watch(lambda: waker.wake("windows"), pid or None) if pid else None
                self._window_events_stop, self._window_events_pid = stop, (pid if stop else 0)
                log.info("the side panel host's windows (pid %s) %s", pid,
                         "told of by Windows: their edges followed as they move" if stop else
                         "not told of by Windows: looked at as before")
            except Exception:
                log.info("Windows could not be asked to tell of the side panel's windows", exc_info=True)
            finally:
                self._window_events_asking = False
        threading.Thread(target=ask, name="window-events-ask", daemon=True).start()

    def _windows_changed(self) -> None:
        """TOLD that one of the panel's windows was shown, hidden, moved or sized, or another window came in front: its
        edges, its watch and its tab followed now - at most every WINDOWS_CHANGED_LEAST_MS, the last always done."""
        if sys.platform != "win32":
            return
        now = time.monotonic()
        wait = self.WINDOWS_CHANGED_LEAST_MS / 1000.0 - (now - float(getattr(self, "_windows_changed_at", 0.0) or 0.0))
        if wait > 0:
            if not getattr(self, "_windows_changed_later", False):
                self._windows_changed_later = True

                def later() -> None:
                    self._windows_changed_later = False
                    DesktopAgent._windows_changed(self)
                self.root.after(max(1, int(wait * 1000)), later)
            return
        self._windows_changed_at = now
        for what, step in (("edges", lambda: DesktopAgent._side_edge_follow(self, by_event=True)),
                           ("panel", lambda: DesktopAgent._notes_looked_at(self)
                            if getattr(self, "_notes_watching", False) else None),
                           ("tab", lambda: DesktopAgent._side_tab_on_top(self, by_event=True)
                            if getattr(self, "_side_tab_watching", False) else None)):
            try:
                step()
            except Exception:
                log.debug("the side panel's %s could not follow its windows", what, exc_info=True)

    def _side_edge_pressed(self) -> None:
        """Its edge pressed outside the line: dragged as from the page's grip - twice as wide when its picture's column
        is open (its width now against the chat's)."""
        try:
            import ctypes
            from ctypes import wintypes
            from ..platform_layer import app_window
            handle = app_window._windows_page(set(self._notes_titles()))
            wide = False
            if handle:
                rect = wintypes.RECT()
                ctypes.windll.user32.GetWindowRect(handle, ctypes.byref(rect))
                dpi = int(ctypes.windll.user32.GetDpiForWindow(handle) or 96)
                wide = (rect.right - rect.left) * 96 / dpi > 1.5 * self._notes_width()
            DesktopAgent.grab_notes_panel(self, wide)
        except Exception:
            log.debug("the side panel's edge could not be taken", exc_info=True)

    def size_notes_panel(self, width: int, final: bool, wide: bool = False) -> bool:
        """THE SIDE PANEL MADE AS WIDE AS IT IS DRAGGED (its left edge): `width` the chat's - twice it with its
        picture beside it (`wide`); while dragged, only itself - the other windows moved once, when it is let
        go - and that width kept for the next time. False where it cannot be."""
        from ..platform_layer import app_window
        if getattr(self, "_notes_full", None):            # over the whole screen: no width of it kept
            return False
        chat = max(self.NOTES_NARROWEST, min(self.NOTES_WIDEST, int(width)))
        if final:
            self.config.set("side_panel_width", chat, internal=True)
        width = chat * 2 if wide else chat
        if self._notes_on_a_mac():
            from . import mac_panel
            if not mac_panel.has_side_panel(self.NOTES_TITLE):
                return False

            def sized() -> None:
                if mac_panel.resize_side_panel(self.NOTES_TITLE, width) and final:
                    self._make_room_on_a_mac()
            self.queue.put(("call", sized))
            return True
        if sys.platform != "win32":
            return False
        dock = getattr(self, "_dock", None)
        done = app_window.resize_titled(self._notes_titles(), width, dock=dock if final else None)
        # SAID WHEN IT IS LET GO (2026-11-16: "我现在都没法拖动size了") - what was asked and what came of it.
        if final or not done:
            log.info("the side panel dragged to %s (%s): %s%s", width, "let go" if final else "while dragged",
                     "done" if done else "NOT done", ", pinned" if dock is not None and dock.docked else "")
        return done

    def widen_notes_panel(self, wide: bool) -> bool:
        """The side panel made wide for its picture's column, or as narrow as the chat again - the room it
        takes on the screen with it. False where it cannot be here: the page shows the picture above the
        chat instead."""
        from ..platform_layer import app_window
        width = self._notes_width() * 2 if wide else self._notes_width()
        if self._notes_on_a_mac():
            from . import mac_panel
            if not mac_panel.has_side_panel(self.NOTES_TITLE):
                return False
            # On the main thread, as every window of a Mac's is changed (`hide_notes_panel`) - and the windows
            # it now covers moved over too.
            def wider() -> None:
                if mac_panel.resize_side_panel(self.NOTES_TITLE, width):
                    self._make_room_on_a_mac()
            self.queue.put(("call", wider))
            return True
        if sys.platform != "win32":
            return False
        return app_window.resize_titled(self._notes_titles(), width, dock=getattr(self, "_dock", None))

    def drawer_notes_panel(self, width: Optional[int], wait: bool = False) -> bool:
        """A DRAWER OF THE SIDE PANEL'S RAIL OUT TO ITS LEFT, OUTSIDE IT (the user, 2026-11-24: "不要弹在sidebar里，弹在sidebar
        左边" - "空间更大"), `width` wide at the screen's scaling - or, `width` None, shut: the panel's own window wider
        leftwards or as narrow again, one move of it alone (app_window.drawer_out_titled) - its strip, when it is pinned,
        and every other window left as they are, so it opens and shuts at once (2026-11-23: "每次展开都很卡" was the strip
        taken again and the windows moved, `widen_notes_panel`). Its edge's strip outside hidden meanwhile. Out: whether
        it is; shut: whether it was out. False where it cannot be - a Mac, Linux, the panel over the whole screen, no room
        left of it: the page opens the drawer over the chat, as before."""
        from ..platform_layer import app_window
        if width is None:
            if getattr(self, "_notes_drawer", False):
                log.info("drawer window: shut asked by the page (was counted %r)", self._notes_drawer)
            self._notes_drawer = False
            if sys.platform == "darwin" and self._notes_on_a_mac():
                from . import mac_panel
                if not mac_panel.has_drawer(self.DRAWER_TITLE):
                    return False
                return bool(DesktopAgent._on_main(self, lambda: mac_panel.hide_drawer(self.DRAWER_TITLE)))
            if sys.platform != "win32":
                return False
            hidden = app_window.drawer_apart_hide_titled({DesktopAgent.DRAWER_TITLE})
            return bool(app_window.drawer_in_titled(self._notes_titles(), wait=wait) or hidden)
        if sys.platform != "win32" or self._notes_on_a_mac() or getattr(self, "_notes_full", None):
            return False
        out = app_window.drawer_out_titled(self._notes_titles(), int(width))
        self._notes_drawer = "wide" if out else False
        return out

    #: THE DRAWER'S OWN WINDOW (app_window.drawer_apart_titled; the user, 2026-11-24: "你这些按钮弹出左边的sidebar, 还是要
    #: 先闪一下 ... 能不能有不闪的方法"): the side panel's page in its drawer's form, made hidden with the panel by its host.
    DRAWER_TITLE = "Side drawer - Personal Agent WaterMelon"
    DRAWER_PATH = "/notes.html?placed=1&drawer=1"

    def _drawer_turned(self, which: str, shown: bool) -> bool:
        """EACH DRAWER AS LARGE, AND WHERE, AS IT WAS ITSELF LEFT (the user, 2026-12-11: "要注意work, calender这些panel, 每个打开
        的大小和位置都是单独保存的"): they share one window, so the place of the one now in it is taken up - its own, kept as
        it was moved or sized (`window_drag`); one never moved, where they all stood before each had its own, else at the
        panel's left. What was handed over, opened from a card in the window shown, stays where that stands till it has a
        place of its own. `shown`: the window is; the same drawer in it - nothing is taken up. Whether another came in."""
        from ..platform_layer import app_window
        kept = app_window._DRAWER_SIZE
        was = str(kept.get("which") or "")
        which = str(which or "") or was
        if shown and which == was:
            return False
        kept["which"] = which
        config = getattr(self, "config", None)
        places = config.get(DesktopAgent.DRAWER_PLACES, None) if config is not None else None
        at = places.get(which) if isinstance(places, dict) else None
        if at is None:
            if shown and which == "handed":
                return True
            at = config.get(DesktopAgent.DRAWER_AT, None) if config is not None else None
        kept["box"] = tuple(int(one) for one in at) if isinstance(at, (list, tuple)) and len(at) == 4 else None
        return True

    def drawer_size_notes_panel(self, size: str, which: str = "") -> bool:
        """THE DRAWER'S WINDOW AS TALL AS ASKED (app_window.DRAWER_SIZES - the instructions panel's collapse and size
        buttons; the user, 2026-11-30): placed at once while it is shown. Whether it was."""
        from ..platform_layer import app_window
        if sys.platform == "darwin" and self._notes_on_a_mac():
            return bool(DesktopAgent._on_main(self, lambda: DesktopAgent._mac_drawer_size(self, str(size or "full"),
                                                                                          which)))
        if sys.platform != "win32":
            return False
        # ANOTHER DRAWER IN THE WINDOW SHOWN (`which`): to that one's own place (_drawer_turned).
        shown = bool(which) and app_window._windows_page({self.DRAWER_TITLE}) is not None
        if which and DesktopAgent._drawer_turned(self, which, shown) and shown:
            app_window._DRAWER_SIZE["mode"] = size if size in app_window.DRAWER_SIZES else "full"
            placed = app_window.drawer_apart_titled(self._notes_titles(), {self.DRAWER_TITLE},
                                                    DesktopAgent._drawer_width(self, getattr(self, "_drawer_wide", 600)))
            DesktopAgent._strips_now(self)
            return placed
        return app_window.drawer_apart_size_titled(self._notes_titles(), {self.DRAWER_TITLE}, str(size or "full"))

    def _drawer_width(self, width: int) -> int:
        """A drawer's width where none was placed: as they were last sized (the user, 2026-11-26: "这个work panel也要可以鼠标
        resize", at 96 dpi), else as the page asks."""
        config = getattr(self, "config", None)
        kept = config.get(DesktopAgent.DRAWER_WIDTH, 0) if config is not None else 0
        return int(kept) if isinstance(kept, (int, float)) and kept >= DesktopAgent.DRAWER_LEAST[0] else int(width)

    def drawer_apart_notes_panel(self, width: int, size: str = "full", which: str = "") -> bool:
        """A RAIL'S DRAWER IN A WINDOW OF ITS OWN, AGAINST THE PANEL'S LEFT EDGE - NOTHING FLASHES (the user, 2026-11-24:
        "还是要先闪一下，似乎是把chat先放在左边再放在右边"): the panel's own window never touched, so its chat cannot move;
        the drawer's window - made hidden with the panel (`_prepare_drawer`) - shown and placed, `width` wide at the
        screen's scaling, as tall as the panel (app_window.drawer_apart_titled). One not made yet (the host started
        before this was there): made now, for the next time. False where it cannot be - no panel host (the panel in
        the browser), a Mac, Linux, the panel over the whole screen, no room: the page widens the panel as before."""
        from ..platform_layer import app_window
        if sys.platform == "darwin" and self._notes_on_a_mac() and not getattr(self, "_notes_full", None):
            return bool(DesktopAgent._on_main(self, lambda: DesktopAgent._mac_drawer_out(self, width, size, which)))
        if sys.platform != "win32" or self._notes_on_a_mac() or getattr(self, "_notes_full", None):
            return False
        if app_window._windows_page({self.DRAWER_TITLE}, hidden=True) is None:
            DesktopAgent._prepare_drawer(self)
            return False
        self._drawer_opening_at = time.monotonic()       # not taken for one shown with none out (`_side_edge_follow`)
        config = getattr(self, "config", None)
        self._drawer_wide = int(width)
        width = DesktopAgent._drawer_width(self, width)
        # AS TALL AS IT WAS LEFT (full, its head alone, small - its head at the top), each its own (notes.js
        # sideDrawerSizeKept); small as tall as the user last dragged it
        app_window._DRAWER_SIZE["mode"] = size if size in app_window.DRAWER_SIZES else "full"
        high = config.get(DesktopAgent.DRAWER_SMALL_HEIGHT, 0) if config is not None else 0
        app_window._DRAWER_SIZE["small_h"] = int(high) if isinstance(high, (int, float)) and high > 0 else 0
        # WHERE THE USER LEFT IT, FLOATING (the user, 2026-12-09: "你可以把那些弹出框都变成浮动的，不一定和侧边栏在一起") - shown
        # already with the same drawer in it, where it stands; never moved by the user, at the panel's left.
        DesktopAgent._drawer_turned(self, which, bool(app_window._windows_page({self.DRAWER_TITLE})))
        out = app_window.drawer_apart_titled(self._notes_titles(), {self.DRAWER_TITLE}, int(width))
        if out:
            self._notes_drawer = "apart"
            DesktopAgent._strips_now(self)                 # its edge's strip beside it at once
        else:
            log.info("drawer window: could not be shown apart (%s px) - the page opens it otherwise", width)
        return out

    def drawer_window_shown(self) -> bool:
        """Whether the drawer's own window is shown on the screen, as Windows says - True where there is no such window
        to ask of (not Windows): the page's own word then stands. On a Mac, as its code last left it."""
        if sys.platform == "darwin" and self._notes_on_a_mac():
            from . import mac_panel
            return mac_panel.drawer_seen(self.DRAWER_TITLE) if mac_panel.has_drawer(self.DRAWER_TITLE) else True
        if sys.platform != "win32":
            return True
        from ..platform_layer import app_window
        return app_window._windows_page({self.DRAWER_TITLE}) is not None

    #: The drawer's window: its width as last sized (internal setting, pixels at 96 dpi), and at least so large.
    DRAWER_WIDTH, DRAWER_LEAST = "drawer_apart_width", (320, 200)
    #: Small, its height as the user last dragged it (internal setting, pixels at 96 dpi).
    DRAWER_SMALL_HEIGHT = "drawer_apart_small_height"
    #: Where the user left it floating (internal setting: x, y, width, height whole - in the screen's own pixels).
    DRAWER_AT = "drawer_apart_at"
    #: ... each drawer's own (`_drawer_turned`): {"ongoing": [x, y, width, height whole], "calendar": ...}; DRAWER_AT and
    #: DRAWER_WIDTH, from before, are where one never moved starts from.
    DRAWER_PLACES = "drawer_apart_places"

    def drawer_front(self) -> Dict[str, Any]:
        """A TASK'S BUTTON PRESSED WHILE ITS DRAWER STANDS OPEN (the user, 2026-12-12: "为什么很多时候我点了work progress
        panel, 他没有直接弹出来，而是我要再点击一下" - its window was behind another program's, and the press shut it;
        ten of the day's thirteen such presses were followed by another within 4 s): seen - the press shuts it, as
        before; out of sight - brought to the front, not shut. A drawer's own button on the panel's rail (Work, Calendar)
        asks the same (the user, 2026-12-16: "他还是直接关了work panel, 而不是移到最前" - "改"). {"in_sight": True | False | None (cannot be told),
        "brought": whether it now is in front, "why": why it was not in sight}."""
        from ..platform_layer import app_window
        titles = {self.DRAWER_TITLE}
        why = app_window.in_sight_titled(titles)
        if why is None:
            return {"in_sight": None, "brought": False, "why": "cannot be told here"}
        if not why:
            return {"in_sight": True, "brought": False, "why": ""}
        brought = False
        if why != "not shown" and app_window.bring_back_titled(titles):
            brought = app_window.in_sight_titled(titles) == ""
        log.info("drawer window: its button pressed while it was out of sight (%s) - %s", why,
                 "brought to the front" if brought else "opened again")
        return {"in_sight": False, "brought": brought, "why": why}

    def _on_main(self, work: Any, wait: float = 3.0) -> Any:
        """`work()` done on the main thread - where a Mac's windows are touched - and its answer waited for, at most
        `wait` s (None then). Done at once when this is the main thread."""
        if threading.current_thread() is threading.main_thread():
            return work()
        done, out = threading.Event(), []

        def run() -> None:
            try:
                out.append(work())
            except Exception:
                log.warning("a window could not be changed on the main thread", exc_info=True)
            finally:
                done.set()
        self.queue.put(("call", run))
        if not done.wait(wait):
            log.info("the main thread did not answer within %.1f s", wait)
            return None
        return out[0] if out else None

    # -- THE DRAWERS' OWN WINDOW, FLOATING, ON A MAC (the user, 2026-12-13: "在Mac上，好像calender/work panel什么的都不能
    # 拖动呀" - "可以，给Mac做浮动面板"): as on Windows (drawer_apart_notes_panel, window_drag), its window of Apple's own
    # (ui/mac_panel.py make_drawer). Places in points from the main screen's top left, kept per drawer as on Windows
    # (DRAWER_PLACES); all on the main thread. --

    #: While its head or an edge is held, the pointer looked at this often (ms).
    MAC_DRAG_STEP_MS = 12

    @staticmethod
    def _mac_on_a_screen(box: Tuple[int, int, int, int], rooms: List[Tuple[int, int, int, int]]) -> bool:
        """Whether enough of a drawer's head at `box` is on one of the screens' rooms to be taken hold of again."""
        x, y, w, _h = box
        for rx, ry, rw, rh in rooms:
            if min(x + w, rx + rw) - max(x, rx) >= 60 and min(y + 38, ry + rh) - max(y, ry) >= 20:
                return True
        return False

    @staticmethod
    def _mac_whole(high: int, left: int, top: int, rooms: List[Tuple[int, int, int, int]]) -> int:
        """Its height whole (app_window._drawer_whole): as kept - one too low to be it, down to the foot of the room of
        the screen it is on."""
        from ..platform_layer import app_window
        if high >= app_window.DRAWER_WHOLE_LEAST:
            return high
        for rx, ry, rw, rh in rooms:
            if rx <= left < rx + rw and ry <= top < ry + rh:
                return max(app_window.DRAWER_WHOLE_LEAST, ry + rh - top)
        return app_window.DRAWER_WHOLE_LEAST

    def _mac_drawer_out(self, width: int, size: str, which: str, turn: bool = True) -> bool:
        """The drawer's window shown where `which` was itself left, else against the side panel's left edge, `width`
        wide (as drawer_apart_notes_panel on Windows), as tall as `size`. `turn` False: its place taken up already.
        False - the page opens it over the chat - when the panel is not shown, is over the whole screen, or less than
        app_window.DRAWER_LEAST is left of it."""
        from . import mac_panel
        from ..platform_layer import app_window
        title = self.DRAWER_TITLE
        if not mac_panel.side_panel_shown(self.NOTES_TITLE):
            return False
        if not mac_panel.has_drawer(title) and not mac_panel.make_drawer(
                self.app.sign_in_url(self.DRAWER_PATH), title, self.NOTES_TITLE):
            return False
        self._drawer_opening_at = time.monotonic()
        config = getattr(self, "config", None)
        self._drawer_wide = int(width)
        width = DesktopAgent._drawer_width(self, width)
        kept = app_window._DRAWER_SIZE
        kept["mode"] = size if size in app_window.DRAWER_SIZES else "full"
        high = config.get(DesktopAgent.DRAWER_SMALL_HEIGHT, 0) if config is not None else 0
        kept["small_h"] = int(high) if isinstance(high, (int, float)) and high > 0 else 0
        if turn:
            DesktopAgent._drawer_turned(self, which, mac_panel.drawer_shown(title))
        rooms = mac_panel.screens()
        box = kept.get("box")
        if box and len(box) == 4 and DesktopAgent._mac_on_a_screen(tuple(int(one) for one in box), rooms):
            left, top, wide, high = (int(one) for one in box)
            high = DesktopAgent._mac_whole(high, left, top, rooms)
        else:
            placed = mac_panel.panel_box(self.NOTES_TITLE)
            if placed is None:
                return False
            (px, py, pw, ph), (sx, _sy, sw, _sh) = placed
            if px <= sx and px + pw >= sx + sw:
                return False                               # over the whole screen: no room left of it
            left = max(sx, px - int(width))
            if px - left < app_window.DRAWER_LEAST:
                return False
            top, wide, high = py, px - left, ph
        kept["box"] = (left, top, wide, high)
        upper, lower = app_window._drawer_rows(top, top + high, 96)
        if not mac_panel.show_drawer(title, (left, upper, wide, lower - upper)):
            return False
        self._notes_drawer = "apart"
        if app_window.drawer_trail_on():
            log.info("drawer window: shown on a Mac (%s), %s x %s pt at x=%s, y=%s, %s (whole: %s high)",
                     kept.get("which") or "no one said", wide, lower - upper, left, upper, kept.get("mode"), high)
        return True

    def _mac_drawer_size(self, size: str, which: str) -> bool:
        """The drawer's window made `size` tall where it stands - its top and left kept - or, another drawer in it now,
        taken to that one's own place (as drawer_size_notes_panel on Windows). Whether it was placed."""
        from . import mac_panel
        from ..platform_layer import app_window
        title = self.DRAWER_TITLE
        if not mac_panel.has_drawer(title):
            return False
        shown = mac_panel.drawer_shown(title)
        if which and DesktopAgent._drawer_turned(self, which, shown) and shown:
            return DesktopAgent._mac_drawer_out(self, int(getattr(self, "_drawer_wide", 600) or 600), size, which,
                                                turn=False)
        if size not in app_window.DRAWER_SIZES:
            return False
        app_window._DRAWER_SIZE["mode"] = size
        now = mac_panel.drawer_box(title)
        if now is None:
            return False
        kept = app_window._DRAWER_SIZE.get("box")
        whole = DesktopAgent._mac_whole(int(kept[3]) if kept else now[3], now[0], now[1], mac_panel.screens())
        app_window._DRAWER_SIZE["box"] = (now[0], now[1], now[2], whole)
        upper, lower = app_window._drawer_rows(now[1], now[1] + whole, 96)
        return mac_panel.place_drawer(title, (now[0], upper, now[2], lower - upper))

    def _mac_drawer_follow(self, sides: str, least: Tuple[int, int], let_go: Any) -> None:
        """Its head or edges (`sides`, as app_window.drag_edges_titled) following the pointer while the button that
        pressed is held, a step each MAC_DRAG_STEP_MS on the main thread; let go, `let_go(box)` - `let_go(None)` when
        it was only pressed (its head pressed: the page's click makes it the next size)."""
        from . import mac_panel
        from ..platform_layer import app_window
        title = self.DRAWER_TITLE
        start, at = mac_panel.drawer_box(title), mac_panel.pointer()
        if start is None or at is None:
            let_go(None)
            return
        left, top, wide, high = start
        state = {"last": start, "end": time.monotonic() + app_window.EDGE_LONGEST_SECONDS}

        def step() -> None:
            try:
                if time.monotonic() < state["end"] and mac_panel.button_held():
                    now = mac_panel.pointer()
                    if now is not None:
                        box = app_window.sized_box((left, top, left + wide, top + high), sides, now[0] - at[0],
                                                   now[1] - at[1], int(least[0]), int(least[1]))
                        if box != state["last"] and mac_panel.place_drawer(title, box):
                            state["last"] = box
                    self.root.after(self.MAC_DRAG_STEP_MS, step)
                    return
            except Exception:
                log.debug("the drawer's window could not follow the pointer", exc_info=True)
            let_go(state["last"] if state["last"] != start else None)
        step()

    def window_drag(self, which: str, sides: str) -> bool:
        """A PRESS ON A WINDOW'S EDGE OR HEAD, FOLLOWED WHERE THE POINTER REALLY IS (app_window.drag_edges_titled; the user,
        2026-11-26: "这个work panel也要可以鼠标resize" - "包括你刚刚那个project detail panel也要有"): "project" - the card's
        project's window, moved ("move") or sized by any edge or corner; "drawer" - the drawer's window, floating, the
        same (2026-12-09), where it was left kept for next time. Whether it is followed."""
        from ..platform_layer import app_window
        sides = str(sides or "")
        if which in ("project", "chat"):
            if sides != "move" and (not sides or set(sides) - set("nsew")):
                return False
            # FOLDED TO ITS HEAD (chat_pop_fold): moved only - opened by its head again before it is sized.
            if which == "chat" and sides != "move" and self.__dict__.get("_chat_pop_folded") is not None:
                return False
            title, least = ((self.PROJECT_POP_TITLE, self.PROJECT_POP_LEAST) if which == "project"
                            else (self.CHAT_POP_TITLE, self.CHAT_POP_LEAST))
            return app_window.drag_edges_titled({title}, sides, least,
                                                strips=DesktopAgent._strip_handles(self, which),
                                                outside=DesktopAgent.WINDOW_EDGE_OUTSIDE)
        # THE DRAWER, FLOATING (the user, 2026-12-09: "你可以把那些弹出框都变成浮动的，不一定和侧边栏在一起"): moved by its head,
        # sized by any edge or corner - its head alone ("bar") by its sides only; let go, where it stands kept for the
        # next time, its width too, and small, its height (the user, 2026-11-30: "在小窗口延展的时候，可以在下面用鼠标
        # resize, resize的大小保持").
        if which == "drawer":
            mode = app_window._DRAWER_SIZE.get("mode")
            if sides != "move" and (not sides or set(sides) - set("nsew") or (mode == "bar" and set(sides) & set("ns"))):
                return False
            titles = {self.DRAWER_TITLE}
            which_now = str(app_window._DRAWER_SIZE.get("which") or "")

            def kept(box: Optional[Tuple[int, int, int, int]]) -> None:
                try:
                    if box is None:
                        return                             # only pressed: its head, to collapse it or make it whole
                    scale = app_window.dpi_titled(titles) / 96
                    # Its height only when that was dragged, whole as it was pressed (2026-12-11, drawer_let_go).
                    at = app_window.drawer_let_go(box, sized=mode == "full" and bool(set(sides) & set("ns"))
                                                  and sides != "move")
                    if which_now:                          # its own place, the others' left as they are
                        places = self.config.get(DesktopAgent.DRAWER_PLACES, None)
                        places = dict(places) if isinstance(places, dict) else {}
                        places[which_now] = list(at)
                        self.config.set(DesktopAgent.DRAWER_PLACES, places, internal=True)
                    else:
                        self.config.set(self.DRAWER_AT, list(at), internal=True)
                        self.config.set(self.DRAWER_WIDTH, max(self.DRAWER_LEAST[0], round(box[2] / scale)),
                                        internal=True)
                    if mode == "small" and sides != "move":
                        high = max(app_window.DRAWER_SMALL_FEWEST, round(box[3] / scale))
                        app_window._DRAWER_SIZE["small_h"] = high
                        self.config.set(self.DRAWER_SMALL_HEIGHT, high, internal=True)
                finally:
                    app_window._DRAWER_SIZE["dragging"] = False
            least = (self.DRAWER_LEAST[0], app_window.DRAWER_SMALL_FEWEST if mode == "small" else self.DRAWER_LEAST[1])
            if sys.platform == "darwin" and self._notes_on_a_mac():                     # where the pointer really is, on the main thread
                from . import mac_panel
                if not mac_panel.has_drawer(self.DRAWER_TITLE) or not mac_panel.drawer_seen(self.DRAWER_TITLE):
                    return False
                app_window._DRAWER_SIZE["dragging"] = True
                self.queue.put(("call", lambda: DesktopAgent._mac_drawer_follow(self, sides, least, kept)))
                return True
            app_window._DRAWER_SIZE["dragging"] = True
            held = app_window.drag_edges_titled(titles, sides, least, kept,
                                                strips=DesktopAgent._strip_handles(self, which),
                                                outside=DesktopAgent.WINDOW_EDGE_OUTSIDE)
            if not held:
                app_window._DRAWER_SIZE["dragging"] = False
            return held
        return False

    def _strip_handles(self, which: str) -> Dict[str, int]:
        """The strips outside a window's edges that are shown now, by side - each its window's handle."""
        out: Dict[str, int] = {}
        for (owner, side), strip in dict(self.__dict__.get("_window_strips") or {}).items():
            if owner != which:
                continue
            try:
                if strip.state() == "withdrawn":
                    continue
                import ctypes
                out[side] = ctypes.windll.user32.GetParent(strip.winfo_id()) or strip.winfo_id()
            except Exception:
                continue
        return out

    def _strips_now(self) -> None:
        """The strips set beside their windows at once - a window just shown or placed - on Tk's own thread."""
        try:
            self.queue.put(("call", lambda: DesktopAgent._window_edge_strips(self)))
        except Exception:
            log.debug("the windows' edge strips could not be asked for", exc_info=True)

    #: Strips just outside its windows' edges - the edge taken on both sides of its line (the user, 2026-11-26:
    #: "resize应该是中轴线左右两边都有一些余量"): this wide (pixels at 96 dpi); a corner this far along an edge's strip.
    WINDOW_EDGE_OUTSIDE, WINDOW_EDGE_CORNER = 4, 14

    def _window_edge_strips(self) -> None:
        """Each strip kept just outside its window's edge while the window is shown, hidden when not: the project's window
        on its four sides, the chat's and the drawer's too (its head alone, its left and right). Pressed, it sizes as the
        page's own edge inside does."""
        from ..platform_layer import app_window
        import ctypes
        strips = self.__dict__.setdefault("_window_strips", {})
        drawer_out = getattr(self, "_notes_drawer", False) == "apart"
        # Each window looked up once a look (every look goes through every window), none while it is not wanted.
        windows = {"project": app_window._windows_page({self.PROJECT_POP_TITLE}),
                   "chat": app_window._windows_page({self.CHAT_POP_TITLE}),
                   "drawer": app_window._windows_page({self.DRAWER_TITLE}) if drawer_out else None}
        # The drawer floating, on its four sides too (2026-12-09) - its head alone, on its left and right only.
        bar = app_window._DRAWER_SIZE.get("mode") == "bar"
        wanted = [("project", side, {self.PROJECT_POP_TITLE}) for side in "nsew"] + \
            [("chat", side, {self.CHAT_POP_TITLE}) for side in "nsew"] + \
            [("drawer", side, {self.DRAWER_TITLE}) for side in ("ew" if bar else "nsew")]
        for side in ("ns" if bar else ""):                 # its upper and lower strips put away while it is a bar
            strip = strips.get(("drawer", side))
            if strip is not None and strip.state() != "withdrawn":
                strip.withdraw()
        for which, side, titles in wanted:
            key = (which, side)
            strip = strips.get(key)
            target = windows[which]
            if strip is None:
                if target is None:
                    continue                             # made when its window first shows
                strip = strips[key] = DesktopAgent._make_edge_strip(self, which, side)
            handle = ctypes.windll.user32.GetParent(strip.winfo_id()) or strip.winfo_id()
            shown = target is not None and app_window.outside_strip_titled(
                titles, handle, self.WINDOW_EDGE_OUTSIDE, side, target)
            if shown and strip.state() == "withdrawn":
                strip.deiconify()
                app_window.outside_strip_titled(titles, handle, self.WINDOW_EDGE_OUTSIDE, side, target)
            elif not shown and strip.state() != "withdrawn":
                strip.withdraw()

    def _make_edge_strip(self, which: str, side: str) -> Any:
        """A strip all but unseen, the sizing pointer over it - at a corner of a top or bottom strip, the corner's."""
        strip = tk.Toplevel(self.root)
        strip.withdraw()
        strip.overrideredirect(True)
        across = side in "ew"
        strip.configure(bg="#000000", cursor="sb_h_double_arrow" if across else "sb_v_double_arrow")
        strip.attributes("-alpha", 0.01)                   # unseen, but there for the pointer

        def sides_at(event: Any) -> str:
            if across:
                return side
            corner = round(self.WINDOW_EDGE_CORNER * max(1.0, DesktopAgent._screen_scale(self)))
            if event.x <= corner:
                return side + "w"
            if event.x >= strip.winfo_width() - corner:
                return side + "e"
            return side

        def pointer(event: Any) -> None:
            at = sides_at(event)
            cursor = {"nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw"}.get(
                at, "sb_h_double_arrow" if at in ("e", "w") else "sb_v_double_arrow")
            try:
                strip.configure(cursor=cursor)
            except tk.TclError:                            # pragma: no cover - a cursor this Tk has not
                pass
        strip.bind("<Motion>", pointer)
        strip.bind("<ButtonPress-1>", lambda event: DesktopAgent.window_drag(self, which, sides_at(event)))
        strip.update_idletasks()
        try:                                               # pressed, it takes no focus from what is in front
            import ctypes
            handle = ctypes.windll.user32.GetParent(strip.winfo_id()) or strip.winfo_id()
            style = ctypes.windll.user32.GetWindowLongW(handle, -20)
            ctypes.windll.user32.SetWindowLongW(handle, -20, style | 0x08000000 | 0x80)   # NOACTIVATE, TOOLWINDOW
        except Exception:
            pass
        return strip

    #: A CARD'S PROJECT IN A WINDOW OF ITS OWN (the user, 2026-11-26: "那个panel允许拖到左边屏幕上" - drawn in the panel's
    #: page it could go no further than the panel's edge): its page (api/web/project_pop.html), made hidden by the
    #: panel's host; moved by its head anywhere on the screens; where it was shut, where it opens next.
    PROJECT_POP_TITLE = "Project - Personal Agent WaterMelon"
    PROJECT_POP_PATH = "/project_pop.html"
    #: Its size at first (pixels at 96 dpi), and where it is kept (internal setting: x, y, width, height on the screen).
    PROJECT_POP_SIZE, PROJECT_POP_AT = (380, 460), "project_pop_at"

    def project_pop(self, show: bool, top: int = 0) -> bool:
        """THE PROJECT'S WINDOW SHOWN - where it was last, else at the panel's left, `top` pixels down from its top
        (the project's name) - or, `show` false, hidden and its place kept. Shown: whether it is; false where it
        cannot be (no host, a Mac, Linux; not made yet - made now, for the next time): the page shows it in itself."""
        from ..platform_layer import app_window
        titles = {self.PROJECT_POP_TITLE}
        if not show:
            box = app_window.rect_titled(titles)
            if box is not None and app_window.on_a_screen(box):
                try:
                    self.config.set(self.PROJECT_POP_AT, list(box), internal=True)
                except Exception:
                    log.debug("the project window's place could not be kept", exc_info=True)
            return bool(app_window.show_titled(titles, False))
        if sys.platform != "win32" or self._notes_on_a_mac():
            return False
        if app_window._windows_page(titles, hidden=True) is None:
            DesktopAgent._prepare_window(self, self.PROJECT_POP_TITLE, self.PROJECT_POP_PATH, *self.PROJECT_POP_SIZE)
            return False
        # ONE WINDOW, ANOTHER PROJECT IN IT WHERE IT STANDS (the user, 2026-11-26: "如果我点击了另一个project detail, 之前的
        # 没关，现在是会再开一个还是就切回去"): shown already, it is not moved back to where it was last shut.
        # Brought in front of the windows that may have covered it since (2026-12-09).
        if app_window.shown_titled(titles):
            box = app_window.rect_titled(titles)
            if box is not None:
                app_window.show_titled_at(titles, set(), tuple(box))
            return True
        kept = self.config.get(self.PROJECT_POP_AT, None)
        box = tuple(int(one) for one in kept) if isinstance(kept, (list, tuple)) and len(kept) == 4 else None
        if box is None or not app_window.on_a_screen(box):
            panel = app_window.rect_titled(self._notes_titles())
            scale = app_window.dpi_titled(self._notes_titles()) / 96
            w, h = round(self.PROJECT_POP_SIZE[0] * scale), round(self.PROJECT_POP_SIZE[1] * scale)
            if panel is None:
                return False
            box = (max(0, panel[0] - w - round(8 * scale)), panel[1] + max(0, int(top)), w, h)
        # A WINDOW AMONG THE OTHERS, NOT THE PANEL'S OWNED ONE OVER THEM ALL (the user, 2026-12-09: "sidebar是一直置顶的，但是
        # sidebar弹出的东西不是"): any window brought in front covers it; on the taskbar, to be found again.
        shown = app_window.show_titled_at(titles, set(), box)
        if shown:
            DesktopAgent._strips_now(self)                 # its edges' strips beside it at once
        return shown

    #: The project's window at least this large (pixels at 96 dpi), however it is sized.
    PROJECT_POP_LEAST = (240, 160)

    #: A CHAT IN A WINDOW OF ITS OWN (the user, 2026-12-06: "这个地方加一个按钮，点击后展开chat" - "在screen上打开chat ...
    #: 就是单独的chat panel" - "一个新的、分开的对话"): its page (api/web/chat_pop.html, a conversation of its own), made
    #: hidden by the panel's host the first time it is asked for, then shown; moved and sized as the project's window;
    #: hidden, not closed, so its conversation is there at the next press; where it was hidden, where it shows next.
    CHAT_POP_TITLE = "Chat - Personal Agent WaterMelon"
    CHAT_POP_PATH = "/chat_pop.html"
    CHAT_POP_SIZE, CHAT_POP_AT, CHAT_POP_LEAST = (760, 620), "chat_pop_at", (280, 240)
    #: The page where the window is the system's own (a Mac's) or a browser's tab: no head nor edges of its own.
    CHAT_POP_OS_PATH = "/chat_pop.html?frame=os"
    #: How long its window, asked for the first time, is waited for before it is shown (seconds).
    CHAT_POP_MAKING = 12.0

    def chat_pop(self, show: bool) -> bool:
        """THE CHAT'S WINDOW SHOWN - where it was last, else at the side panel's left, its foot near the panel's - or,
        `show` false, hidden and its place kept. Not made yet: made now and shown once it is. On a Mac a window of its
        own too (ui/mac_panel.py; the user, 2026-12-06: "mac也得是独立窗口？"); where there is no host at all (Linux):
        the page in the browser. Whether it is shown, or on its way."""
        from ..platform_layer import app_window
        titles = {self.CHAT_POP_TITLE}
        if sys.platform == "darwin" and self._notes_on_a_mac():
            return DesktopAgent._chat_pop_mac(self, show)
        if not show:
            # As large as the screen: the place it had before is the one kept.
            box = self.__dict__.get("_chat_pop_before") or app_window.rect_titled(titles)
            # Folded to its head: kept as large as it was before (`chat_pop_fold`), and shown so the next time.
            folded = self.__dict__.pop("_chat_pop_folded", None)
            if folded is not None and box is not None and not self.__dict__.get("_chat_pop_before"):
                box = (box[0], box[1], folded[2], folded[3])
            if box is not None and app_window.on_a_screen(box):
                try:
                    self.config.set(self.CHAT_POP_AT, list(box), internal=True)
                except Exception:
                    log.debug("the chat window's place could not be kept", exc_info=True)
            self.__dict__.pop("_chat_pop_before", None)
            return bool(app_window.show_titled(titles, False))
        if sys.platform != "win32" or getattr(self, "panel_host", None) is None:
            self.open_url(self.CHAT_POP_OS_PATH)
            return True
        if app_window.shown_titled(titles):
            # SHOWN, PERHAPS UNDER OTHERS: brought to their front where it is (never over them all - it is not the
            # side panel's own; the user, 2026-12-06: "这个chat好像是固定置顶的一样").
            box = app_window.rect_titled(titles)
            return bool(box is None or app_window.show_titled_at(titles, set(), box))
        if app_window._windows_page(titles, hidden=True) is not None:
            return DesktopAgent._chat_pop_place(self)
        DesktopAgent._prepare_window(self, self.CHAT_POP_TITLE, self.CHAT_POP_PATH, *self.CHAT_POP_SIZE)

        def when_made() -> None:
            began = time.monotonic()
            while time.monotonic() - began < self.CHAT_POP_MAKING:
                if app_window._windows_page(titles, hidden=True) is not None:
                    time.sleep(0.3)                      # its page given a moment to be drawn
                    DesktopAgent._chat_pop_place(self)
                    return
                time.sleep(0.2)
            log.info("the chat's own window was not made in time")
        threading.Thread(target=when_made, name="chat-pop-make", daemon=True).start()
        return True

    def chat_pop_toggle(self) -> str:
        """ITS BUTTON PRESSED (the user, 2026-12-15: "这个chat按钮也是和work/calender 按钮一样，已经有在首页的内容再点一下会把chat
        消失"): seen, in front of what is behind it - put away, as its own button shuts a drawer; else (hidden, minimized,
        under another window) shown, in front. "hidden" or "shown"."""
        from ..platform_layer import app_window
        if sys.platform == "darwin" and self._notes_on_a_mac():
            from . import mac_panel
            # Told and done on the main thread, where a Mac's windows are touched.
            # SEEN, NOT "IN FRONT" (2026-12-19: the side panel's button pressed has the keys - it never was): seen, put
            # away; hidden, in the Dock or all under others, shown.
            front = DesktopAgent._on_main(self, lambda: mac_panel.panel_in_sight(self.CHAT_POP_TITLE))
            log.info("the chat's own window's button pressed on a Mac: %s", "seen - put away" if front else "shown")
            DesktopAgent._chat_pop_mac(self, not front)
            return "hidden" if front else "shown"
        if sys.platform == "win32" and getattr(self, "panel_host", None) is not None \
                and app_window.in_sight_titled({self.CHAT_POP_TITLE}) == "":
            DesktopAgent.chat_pop(self, False)
            return "hidden"
        DesktopAgent.chat_pop(self, True)
        return "shown"

    def _chat_pop_mac(self, show: bool) -> bool:
        """THE CHAT'S WINDOW ON A MAC: a window of the agent's own with Apple's WebKit in it (mac_panel.open_panel), its
        own title bar - moved, sized and made as large as the screen as every Mac window is, the page's own head left
        out - made on the main thread; shut, only put away (brought back as it was). The browser should it fail."""
        from . import mac_panel

        def work() -> None:
            if not show:
                mac_panel.hide_panel(self.CHAT_POP_TITLE)
                return
            if mac_panel.show_panel(self.CHAT_POP_TITLE):
                return
            url = self.app.sign_in_url(self.CHAT_POP_OS_PATH)
            if not mac_panel.open_panel(url, self.CHAT_POP_SIZE, self.CHAT_POP_TITLE, keeps=True):
                self.open_url(self.CHAT_POP_OS_PATH)
        self.queue.put(("call", work))
        return True

    def chat_pop_max(self) -> bool:
        """ITS HEAD PRESSED (the user, 2026-12-06: "这个chat 的header点击可以最大化/最小化"): as large as the work area of its
        screen - or, so already, back where and as large as it was. Whether it is as large as the screen now."""
        from ..platform_layer import app_window
        titles = {self.CHAT_POP_TITLE}
        box = app_window.rect_titled(titles)
        work = app_window.work_area_titled(titles)
        if box is None or work is None:
            return False
        # Folded to its head: what it was before it was folded, where it is now, is what is made larger or back.
        folded = self.__dict__.pop("_chat_pop_folded", None)
        if folded is not None:
            box = (box[0], box[1], folded[2], folded[3])
        full = (work[0], work[1], work[2] - work[0], work[3] - work[1])
        before = self.__dict__.get("_chat_pop_before")
        if before is not None and all(abs(a - b) <= 2 for a, b in zip(box, full)):
            self.__dict__.pop("_chat_pop_before", None)
            app_window.move_titled(titles, *before)
            DesktopAgent._strips_now(self)
            return False
        self._chat_pop_before = tuple(box)
        app_window.move_titled(titles, *full)
        DesktopAgent._strips_now(self)
        return True

    def chat_pop_fold(self, head: float = 0, view: float = 0) -> bool:
        """ITS HEAD PRESSED: FOLDED TO IT, OR OPENED AGAIN (the user, 2026-12-15: "点击Header只切换最小化, 最大化有一个专门按钮"):
        only its head left - `head` its foot and `view` the page's height, both in the screen's own pixels as the page
        is drawn (its zoom in them: "最小化的时候header 只有一半" when it was the screen's scaling alone), the window's
        frame kept under it - where it is; pressed again, as large as it was, where it is now (moved while folded, it
        opens where it was moved to), inside its screen. Whether it is folded now."""
        from ..platform_layer import app_window
        titles = {self.CHAT_POP_TITLE}
        box = app_window.rect_titled(titles)
        if box is None:
            return False
        folded = self.__dict__.pop("_chat_pop_folded", None)
        if folded is not None:
            width, height = folded[2], folded[3]
            x, y = box[0], box[1]
            work = app_window.work_area_titled(titles)
            if work is not None:
                y = max(work[1], min(y, work[3] - height))
            app_window.move_titled(titles, x, y, width, height)
            DesktopAgent._strips_now(self)
            return False
        scale = app_window.dpi_titled(titles) / 96
        head, view = float(head or 0), float(view or 0)
        frame = box[3] - view if 0 < view <= box[3] else 0
        tall = max(round(24 * scale), round(head + frame) if head > 0 else round(36 * scale))
        if tall >= box[3]:
            return False
        self._chat_pop_folded = tuple(box)
        app_window.move_titled(titles, box[0], box[1], box[2], tall)
        DesktopAgent._strips_now(self)
        return True

    def _chat_pop_place(self) -> bool:
        """The chat's window, made, shown where it was last - else left of the side panel, its foot near the panel's."""
        from ..platform_layer import app_window
        titles = {self.CHAT_POP_TITLE}
        kept = self.config.get(self.CHAT_POP_AT, None)
        box = tuple(int(one) for one in kept) if isinstance(kept, (list, tuple)) and len(kept) == 4 else None
        if box is None or not app_window.on_a_screen(box):
            panel = app_window.rect_titled(self._notes_titles())
            if panel is None:
                return False
            scale = app_window.dpi_titled(self._notes_titles()) / 96
            w, h = round(self.CHAT_POP_SIZE[0] * scale), round(self.CHAT_POP_SIZE[1] * scale)
            box = (max(0, panel[0] - w - round(8 * scale)), max(panel[1], panel[1] + panel[3] - h - round(64 * scale)), w, h)
        # A WINDOW AMONG THE OTHERS, not the side panel's owned one over everything (the user, 2026-12-06: "不能正常操作其它
        # 屏幕（这个chat好像是固定置顶的一样)").
        shown = app_window.show_titled_at(titles, set(), box)
        if shown:
            DesktopAgent._strips_now(self)                 # its edges' strips beside it at once
        return shown

    def project_pop_move(self, x: Optional[int] = None, y: Optional[int] = None, w: Optional[int] = None,
                         h: Optional[int] = None) -> Optional[Tuple[int, int, int, int]]:
        """ITS WINDOW MOVED BY ITS HEAD (api/web/project_pop.js; the user, 2026-11-26: "我现在点击拖动他就会瞬移位置" -
        pywebview's own drag set the screen's scaled pixels as its unscaled ones): (x, y) in the screen's own pixels -
        or, none given, where it is now. Where it is after."""
        from ..platform_layer import app_window
        titles = {self.PROJECT_POP_TITLE}
        if x is not None and y is not None:
            if w is not None and h is not None:
                # SIZED BY ITS EDGES (the user, 2026-11-26: "鼠标拖动改变size之类的") - never smaller than PROJECT_POP_LEAST.
                scale = app_window.dpi_titled(titles) / 96
                w = max(round(self.PROJECT_POP_LEAST[0] * scale), int(w))
                h = max(round(self.PROJECT_POP_LEAST[1] * scale), int(h))
                app_window.move_titled(titles, int(x), int(y), w, h)
            else:
                app_window.move_titled(titles, int(x), int(y))
        return app_window.rect_titled(titles)

    def _prepare_window(self, title: str, path: str, width: int, height: int) -> None:
        """A window of the panel's page kind made hidden (at app_window.HIDDEN_SPOT) by the panel's host - once; nothing where
        there is no host."""
        from ..platform_layer import app_window
        host = getattr(self, "panel_host", None)
        if host is None or app_window._windows_page({title}, hidden=True) is not None:
            return
        asked = self.__dict__.setdefault("_windows_asked", set())
        if title in asked:
            return
        asked.add(title)

        def make() -> None:
            try:
                host.open(self.app.sign_in_url(path), title, width, height, app_window.HIDDEN_SPOT[0],
                          app_window.HIDDEN_SPOT[1], hidden=True)
            except Exception:
                log.info("a window of the side panel's could not be made: %s", title, exc_info=True)
            finally:
                asked.discard(title)
        threading.Thread(target=make, name="side-window-make", daemon=True).start()

    def _prepare_drawer(self) -> None:
        """The drawer's own window made hidden (at app_window.HIDDEN_SPOT) by the panel's host - once; nothing where there is no
        host (the panel opens in the browser: its drawers widen it)."""
        from ..platform_layer import app_window
        host = getattr(self, "panel_host", None)
        if host is None or app_window._windows_page({self.DRAWER_TITLE}, hidden=True) is not None:
            return
        if getattr(self, "_drawer_asked", False):
            return
        self._drawer_asked = True

        def make() -> None:
            try:
                host.open(self.app.sign_in_url(self.DRAWER_PATH), self.DRAWER_TITLE, 640, app_window.NOTES_SIZE[1],
                          app_window.HIDDEN_SPOT[0], app_window.HIDDEN_SPOT[1], hidden=True)
            except Exception:
                log.info("the side panel's drawer window could not be made", exc_info=True)
            finally:
                self._drawer_asked = False
        threading.Thread(target=make, name="side-drawer-make", daemon=True).start()

    def hide_notes_panel(self) -> bool:
        """THE SIDE PANEL PUT AWAY - slid out and kept, hidden, to be slid back in (its × and Escape,
        and when the last in it is answered). False where it cannot be: the page closes itself."""
        from ..platform_layer import app_window
        if self._notes_on_a_mac():
            from . import mac_panel
            if not mac_panel.has_side_panel(self.NOTES_TITLE):
                return False
            self.queue.put(("call", lambda: mac_panel.hide_side_panel(self.NOTES_TITLE)))   # main thread
            self.queue.put(("call", lambda: mac_panel.hide_drawer(self.DRAWER_TITLE)))       # its drawer with it
            on_a_mac = getattr(self, "_mac_dock", None)
            if on_a_mac is not None:
                DesktopAgent._stop_mac_guard(self)       # nothing watched for it, the whole screen in pictures
                on_a_mac.undock()                        # the windows moved for it, back
            # Put away, its tab at the edge again (2026-11-21: on a Mac as on Windows).
            self._side_tab_on = True
            self.queue.put(("call", lambda: DesktopAgent._show_side_tab(self)))
            return True
        # PUT AWAY, ITS TAB ALONE LEFT AT THE SCREEN'S EDGE (the user, 2026-11-16: "collapse的时候这个凸起还是在边框外（这样我
        # 可以点击展开)" - "还是一整个bar, 不能就留一个按钮吗"): the panel hidden at once, kept as large as it is (never
        # laid out anew - it comes back at once); a small window of the avatar's own, the tab, in the middle of the right
        # edge, above every window - over a film too ("全屏的时候，哪怕是collapse状态，那个expand button还是要能显示").
        dock = getattr(self, "_dock", None)
        # A DRAWER OUT AT ITS LEFT shut first (2026-11-24): put away and back, it comes as narrow as the chat.
        if getattr(self, "_notes_drawer", False):
            DesktopAgent.drawer_notes_panel(self, None, wait=True)
        hidden = app_window.slide_out_titled(self._notes_titles(), dock=dock)
        if not hidden:
            DesktopAgent._give_the_room_back(self)
        DesktopAgent._tell_the_panel(self, peeking=hidden)
        self._side_tab_on, self._peek_hidden = bool(hidden), False
        if hidden:
            self.queue.put(("call", lambda: DesktopAgent._show_side_tab(self)))
        return hidden

    #: The tab's size, at 96 dpi; its colours (the panel's dark, the accent of its edge and arrow).
    SIDE_TAB_SIZE = (16, 64)          # (the user, 2026-11-17: "高度不变，宽度小一点" - 24 wide was)
    SIDE_TAB_LOOK = {"bg": "#232325", "edge": "#4b91ff", "dot": "#4b91ff", "key": "#010203"}

    def _show_side_tab(self) -> None:
        """The tab, shown at the middle of the right edge of the screen the panel was on - on Tk's thread."""
        if not getattr(self, "_side_tab_on", False):
            return
        # FROM WHEN IT IS AWAY (`_side_tab_unread`): the first showing of the tab, kept until the panel is out again.
        if getattr(self, "_side_away_at", None) is None:
            self._side_away_at = datetime.now(timezone.utc).isoformat()
        look = self.SIDE_TAB_LOOK
        tab = getattr(self, "_side_tab", None)
        # THE SAME SIZE AS THE PANEL'S OWN TAB (the user, 2026-11-17: "这个button在collapse和expand状态下的size大小要一
        # 致"): 24 x 64 at 96 dpi, by the dpi of the screen it goes on - the panel's page is drawn by that screen's dpi
        # too (and its tab kept at that size whatever the page's zoom); Tk's own dpi is the first screen's only.
        scale = DesktopAgent._side_tab_scale(self)
        if tab is not None and getattr(self, "_side_tab_scale_built", None) != scale:
            try:
                tab.destroy()
            except tk.TclError:
                pass
            tab = self._side_tab = None
        if tab is None:
            tab = self._side_tab = tk.Toplevel(self.root)
            tab.withdraw()
            tab.overrideredirect(True)                 # no frame, no taskbar button
            tab.attributes("-topmost", True)
            # Nothing round its rounded edge: a colour made clear on Windows; on a Mac the window itself clear
            # ("systemTransparent" - Tk there has no -transparentcolor).
            clear = look["key"]
            if sys.platform == "darwin":
                clear = "systemTransparent"
                try:
                    tab.attributes("-transparent", True)
                except tk.TclError:
                    pass
            tab.configure(bg=clear)
            if sys.platform == "win32":
                try:
                    tab.attributes("-transparentcolor", look["key"])
                except tk.TclError:
                    pass
            self._side_tab_scale_built = scale
            wide, tall = (round(one * scale) for one in self.SIDE_TAB_SIZE)
            canvas = tk.Canvas(tab, width=wide, height=tall, bg=clear, highlightthickness=0, bd=0,
                               cursor="hand2")
            canvas.pack()
            r, e = round(10 * scale), max(1, round(1.5 * scale))
            # Rounded on the left, flat against the screen's edge on the right.
            points = [r, e, wide + r, e, wide + r, tall - e, r, tall - e, e, tall - e, e, tall - r, e, r, e, e]
            canvas.create_polygon(points, smooth=True, fill=look["bg"], outline=look["edge"], width=e)
            canvas.create_text(wide // 2 + round(1 * scale), tall // 2, text="«", fill=look["edge"],
                               font=("Segoe UI", -max(12, round(15 * scale)), "bold"))   # pixels, as the page's
            self._side_tab_dot = canvas.create_oval(wide - round(9 * scale), round(7 * scale), wide - round(3 * scale),
                                                    round(13 * scale), fill=look["dot"], outline="", state="hidden")
            self._side_tab_canvas = canvas
            canvas.bind("<ButtonRelease-1>", lambda _event: self.open_notifications())
            self._side_tab_size = (wide, tall)
        wide, tall = self._side_tab_size
        right, top, bottom = DesktopAgent._side_tab_edge(self)
        tab.geometry(f"{wide}x{tall}+{right - wide}+{(top + bottom) // 2 - tall // 2}")
        tab.deiconify()
        tab.attributes("-topmost", True)
        tab.lift()
        DesktopAgent._side_tab_unread(self)
        if sys.platform == "win32" and not getattr(self, "_side_tab_watching", False):
            self._side_tab_watching = True
            self.root.after(self.SIDE_TAB_ON_TOP_MS, lambda: DesktopAgent._side_tab_on_top(self))

    #: How often the shown tab looks whether it was pushed under other windows (milliseconds); how often, at most, a
    #: Debugger build says it was (seconds).
    SIDE_TAB_ON_TOP_MS, SIDE_TAB_PUSHED_SAID_EVERY = 1500, 60.0

    def _side_tab_on_top(self, by_event: bool = False) -> None:
        """THE TAB KEPT ABOVE EVERY WINDOW WHILE IT IS SHOWN (the user, 2026-12-06: its topmost mark still set, it stood
        under Firefox in full screen, a terminal, Slack and WeChat - "全屏的时候，哪怕是collapse状态，那个expand button还是要
        能显示", 2026-11-17): every SIDE_TAB_ON_TOP_MS, another program's ordinary window over it puts it on top again
        (app_window.kept_on_top - windows looked at only, no model). In a Debugger build, when it was pushed under and
        what was in front (its program, its class, whether it filled the screen - never a title), at most once a
        SIDE_TAB_PUSHED_SAID_EVERY. Stops once the tab is not shown; started again as it is shown."""
        tab = getattr(self, "_side_tab", None)
        try:
            shown = tab is not None and bool(tab.winfo_viewable())
        except tk.TclError:
            shown = False
        if not shown:
            if not by_event:
                self._side_tab_watching = False
            return
        try:
            import ctypes
            from ..platform_layer import app_window
            handle = ctypes.windll.user32.GetParent(tab.winfo_id()) or tab.winfo_id()
            pushed = app_window.kept_on_top(handle)
            now = time.monotonic()
            if pushed and DesktopAgent._debugger_built() and \
                    now - float(getattr(self, "_side_tab_pushed_said", 0.0) or 0.0) >= self.SIDE_TAB_PUSHED_SAID_EVERY:
                self._side_tab_pushed_said = now
                log.info("the side panel's tab was under %d other window(s) - put on top again; in front: %s %s%s",
                         pushed["over"], pushed["front"] or "?", pushed["front_class"] or "?",
                         ", full screen" if pushed["full_screen"] else "")
        except Exception:
            log.debug("whether the side panel's tab was pushed under could not be looked at", exc_info=True)
        if not by_event:
            self.root.after(DesktopAgent._side_tab_on_top_every(self), lambda: DesktopAgent._side_tab_on_top(self))

    #: Told by Windows when another window comes in front (`_windows_changed`), the tab looked at this often all the same
    #: (ms): the user at the computer, left alone a while, away.
    SIDE_TAB_TOLD_MS = (5000, 5000, 10000)

    def _side_tab_on_top_every(self) -> int:
        if not DesktopAgent._told_of_windows(self):
            return self.SIDE_TAB_ON_TOP_MS
        from ..platform_layer import power
        return power.every(*DesktopAgent.SIDE_TAB_TOLD_MS)

    @staticmethod
    def _debugger_built() -> bool:
        try:
            from ..build_flags import debugger_available
            return bool(debugger_available())
        except Exception:
            return False

    def _side_tab_scale(self) -> float:
        """The dpi of the screen the pointer is on, over 96 - the screen the tab goes on - times Windows' text size
        (Settings > Accessibility > Text size): the panel's page, WebView2, is drawn that much larger too (2026-11-17:
        at 179 % its tab was 43 x 115 pixels, this one 24 x 64 - "collapse和expand还是不一样大小"). On a Mac, where Tk
        counts in points and the screen's scale is always 1 to it, MAC_TAB_SCALE (the user, 2026-11-21: "mac屏幕的凸起标志
        是不是太小了点（你和windows比较下）" - as large as Windows' at 150 %)."""
        if sys.platform == "darwin":
            return self.MAC_TAB_SCALE
        return DesktopAgent._screen_scale(self) * DesktopAgent._text_scale()

    #: The tab on a Mac, times SIDE_TAB_SIZE (points).
    MAC_TAB_SCALE = 1.5

    @staticmethod
    def _text_scale() -> float:
        """Windows' text size, 1.0 to 2.25 (HKCU Accessibility TextScaleFactor, in per cent); 1.0 where not set."""
        if sys.platform != "win32":
            return 1.0
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Accessibility") as key:
                said, _kind = winreg.QueryValueEx(key, "TextScaleFactor")
            return max(1.0, min(2.25, float(said) / 100.0))
        except (OSError, ValueError, TypeError):
            return 1.0

    def _screen_scale(self) -> float:
        """The dpi of the screen the pointer is on, over 96."""
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            point = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(point))
            user32.MonitorFromPoint.restype = ctypes.c_void_p
            monitor = user32.MonitorFromPoint(point, 2)
            dpi_x, dpi_y = ctypes.c_uint(), ctypes.c_uint()
            if ctypes.windll.shcore.GetDpiForMonitor(ctypes.c_void_p(monitor), 0, ctypes.byref(dpi_x),
                                                      ctypes.byref(dpi_y)) == 0 and dpi_x.value:
                return max(1.0, dpi_x.value / 96.0)
        except Exception:
            log.debug("the screen's dpi could not be read", exc_info=True)
        try:
            return max(1.0, float(self.root.winfo_fpixels("1i")) / 96.0)
        except Exception:
            return 1.0

    def _side_tab_edge(self) -> tuple:
        """The right edge of the screen the panel was on - its top and bottom (the pointer's screen, else the first)."""
        if sys.platform == "darwin":
            return DesktopAgent._side_tab_edge_on_a_mac(self)
        # Read in this thread's own units - Tk's - never changing how this thread is told the screen's size.
        try:
            import ctypes
            from ctypes import wintypes

            class _Info(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                            ("dwFlags", wintypes.DWORD)]
            user32 = ctypes.windll.user32
            point = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(point))
            user32.MonitorFromPoint.restype = ctypes.c_void_p
            info = _Info()
            info.cbSize = ctypes.sizeof(_Info)
            if user32.GetMonitorInfoW(ctypes.c_void_p(user32.MonitorFromPoint(point, 2)), ctypes.byref(info)):
                return info.rcMonitor.right, info.rcWork.top, info.rcWork.bottom
        except Exception:
            log.debug("the screen the tab goes on could not be read", exc_info=True)
        return self.root.winfo_screenwidth(), 0, self.root.winfo_screenheight()

    def _side_tab_edge_on_a_mac(self) -> tuple:
        """On a Mac: the right edge of the main screen's room for windows - under the menu bar, beside a Dock on
        the right, above one at the bottom (NSScreen's visibleFrame, turned to Tk's top-left points)."""
        try:
            from AppKit import NSScreen
            screens = NSScreen.screens()
            whole = screens[0].frame()                   # the menu bar's screen: Tk's (0, 0) at its top left
            room = (NSScreen.mainScreen() or screens[0]).visibleFrame()
            tall = whole.size.height
            right = int(room.origin.x + room.size.width)
            top = int(tall - (room.origin.y + room.size.height))
            bottom = int(tall - room.origin.y)
            if right > 0 and bottom > top:
                return right, top, bottom
        except Exception:
            log.debug("the Mac's screen could not be read for the tab", exc_info=True)
        return self.root.winfo_screenwidth(), 25, self.root.winfo_screenheight()

    def _side_tab_unread(self) -> None:
        """ITS DOT: SOMETHING NEW SINCE THE PANEL WAS PUT AWAY (the user, 2026-12-23: "现在这个蓝点，好像没新消息呀" - it
        was on for every notification not answered in 48 hours, seen or not; "打开一次侧边面板之后蓝点就灭"; "注意
        notification和chat两个面板都是的"): the agent said something unread, in the Chat or in Notifications, after the tab
        came out (agent/side_reads.py `said_after`) - opened, the dot is gone, whatever is still unanswered."""
        from ..agent import side_reads as _side_reads
        canvas, dot = getattr(self, "_side_tab_canvas", None), getattr(self, "_side_tab_dot", None)
        if canvas is None or dot is None:
            return
        try:
            unread = _side_reads.said_after(self.app.db, self.app.side_conversation(), self.app.notes_conversation(),
                                            str(getattr(self, "_side_away_at", None) or ""))
        except Exception:
            unread = False
        try:
            canvas.itemconfigure(dot, state="normal" if unread else "hidden")
        except tk.TclError:
            pass

    def _side_tab_follow(self) -> None:
        """THE TAB KEPT AGAINST THE SCREEN'S RIGHT EDGE (the user, 2026-11-24, after a screen was unplugged and its scale
        changed: the tab stood ~180 short of the edge until the panel was opened and put away again): while it is
        shown, its place is worked out again as it was shown (`_side_tab_edge`) and it is moved there if that changed -
        a screen taken away, another scale. Nothing done while it is where it belongs."""
        tab = getattr(self, "_side_tab", None)
        size = getattr(self, "_side_tab_size", None)
        if tab is None or size is None:
            return
        try:
            if not tab.winfo_viewable():
                return
            wide, tall = size
            # The screen the TAB is on (nearest, a screen gone), never the pointer's - with two screens the pointer
            # going to the other one must not take the tab with it.
            edge = DesktopAgent._screen_edge_of_window(self, tab) if sys.platform == "win32" else None
            right, top, bottom = edge or DesktopAgent._side_tab_edge(self)
            want = (right - wide, (top + bottom) // 2 - tall // 2)
            if (tab.winfo_x(), tab.winfo_y()) != want:
                tab.geometry(f"{wide}x{tall}+{want[0]}+{want[1]}")
                log.info("the side panel's tab moved back to the screen's edge: %s", want)
        except (tk.TclError, ValueError, TypeError):
            pass

    @staticmethod
    def _screen_edge_of_window(self, window: Any) -> Optional[tuple]:
        """The right edge, top and bottom of the room for windows on the screen a Tk window is on (or nearest) - in
        Tk's own units, as `_side_tab_edge`. None where it cannot be read."""
        try:
            import ctypes
            from ctypes import wintypes

            class _Info(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                            ("dwFlags", wintypes.DWORD)]
            user32 = ctypes.windll.user32
            user32.MonitorFromWindow.restype = ctypes.c_void_p
            handle = user32.GetParent(window.winfo_id()) or window.winfo_id()
            info = _Info()
            info.cbSize = ctypes.sizeof(_Info)
            if user32.GetMonitorInfoW(ctypes.c_void_p(user32.MonitorFromWindow(handle, 2)), ctypes.byref(info)):
                return info.rcMonitor.right, info.rcWork.top, info.rcWork.bottom
        except Exception:
            log.debug("the screen of a window could not be read", exc_info=True)
        return None

    def _hide_side_tab(self) -> None:
        self._side_away_at = None                        # the panel out: what it shows is in front of the user
        tab = getattr(self, "_side_tab", None)
        if tab is not None:
            try:
                tab.withdraw()
            except tk.TclError:
                pass

    def toggle_notes_panel(self) -> bool:
        """ITS TAB PRESSED: put away, or back - whether it is put away now."""
        if not self._notes_open_now():
            self.open_notifications()
            return False
        return self.hide_notes_panel()

    def _tell_the_panel(self, peeking: bool, by_user: bool = False, focus: bool = False) -> None:
        """The page told whether it is put away to its tab - its arrow pointing the way it will go - and whether the
        user opened it themselves: what it shows is seen then (notes.js sideLooked); `focus`: the keys to its box."""
        side = getattr(self.app, "side_events", None)
        if side is not None:
            try:
                side.tell("panel", peeking=bool(peeking), by_user=bool(by_user), focus=bool(focus))
            except Exception:
                log.debug("the side panel could not be told", exc_info=True)

    def _waiting_list_open(self, opened: bool) -> None:
        """THE WAITING LIST OPEN, NO BUBBLE BESIDE IT (the user, 2026-11-11: "我打开waiting
        notifications时...那些通知先隐藏，关闭之后如果还有再显示"): the one shown back to the head of the
        line, unanswered, and none drawn while it is open; closed, they come again - those still
        unread (one answered in the list meanwhile is not shown again)."""
        self._list_holds = opened
        if opened:
            # The line of what waits, too: the list is what it says (`_show_waiting` draws none
            # while the list is open).
            self._hide_waiting()
            if self._bubble is not None and self._showing is not None:
                self._bubble_queue.appendleft(self._showing)
                try:
                    self._bubble.destroy()
                except tk.TclError:          # pragma: no cover - already gone
                    pass
                self._bubble = None
                self._showing = None
            return
        # ANSWERED IN THE LIST, NOT YET KEPT (the user, 2026-11-13: "这个1 summary还是要很久才关掉。你已经
        # 修这个好多次了，好好修一下"): the list closes on the press of its last answer, BEFORE the
        # answer is written - and the line was drawn from the database then, "1 summary" again, and
        # stayed until the next look. Those answered are not counted while they are kept.
        if not hasattr(self, "_answering"):
            self._answering = {}
        answering = self._answering
        unread = self._still_unread
        # PUT AWAY, IT STAYS AWAY (the user, 2026-11-16: "全屏的时候我把他collapse ... sidebar又会出现"): where the side
        # panel is where they are told, those that came while it was open are in it - told again, the panel opened
        # again at once, every time it was put away. Kept there, for when the user opens it.
        side = DesktopAgent._side_panel_here(self)
        kept = [one for one in self._bubble_queue
                if not one.get("notification_id") or (not side and one["notification_id"] not in answering
                                                      and unread(one["notification_id"]))]
        self._bubble_queue.clear()
        self._bubble_queue.extend(kept)
        self.root.after(300, self._show_next_bubble)
        self._show_waiting()

    def _still_unread(self, notification_id: str) -> bool:
        try:
            shown = self.app.notifications.get(notification_id)
        except Exception:                    # pragma: no cover - shown, then
            return True
        return shown is None or not shown.get("read")

    def _hide_waiting(self) -> None:
        line, self._waiting_line = getattr(self, "_waiting_line", None), None
        self._waiting_at = None
        if line is not None:
            try:
                line.destroy()
            except tk.TclError:          # pragma: no cover - already gone
                pass

    def _show_waiting(self) -> None:
        """The small line beside the avatar: how many wait, a row a kind in its colour (the user,
        2026-11-07: "要写清楚category", "分行", "每行不同的颜色"). It takes no focus."""
        from ..common.notifications import category_of, waiting_lines
        # ONE JUST ANSWERED IS NOT COUNTED, whether or not its answer is kept yet (the user,
        # 2026-11-12: after Good to know "1 recommendation" still stayed two seconds).
        answering = getattr(self, "_answering", None) or {}
        if not answering:
            counts = self.app.notifications.waiting_by_category()
        else:
            counts = {}
            for row in self.app.notifications.waiting(1000):
                if str(row.get("id") or "") in answering:
                    continue
                name = category_of(row)
                counts[name] = counts.get(name, 0) + 1
        if self._blocked():
            for item in self._bubble_queue:
                name = ("Report" if item.get("report") else "Summaries" if item.get("summary") else
                        "Recommended content" if item.get("recommended") else "Reminders")
                counts[name] = counts.get(name, 0) + 1
        count = sum(counts.values())
        self._waiting_counts = dict(counts)
        # NO LINE BESIDE THE AVATAR WHERE THE SIDE PANEL IS (the user, 2026-11-17: "logo旁边的1 recommendation这种提示直接
        # 取消"): what waits is told in the panel - a dot on its tab while it is put away.
        if DesktopAgent._side_panel_here(self):
            self._hide_waiting()
            return
        # NOT BESIDE THE SIDE PANEL, HOWEVER IT CAME TO BE OPEN (the user, 2026-11-13: the panel open, "1
        # recommendation" still beside the avatar - it was open from before the agent started again): seen
        # open, held - and watched, drawn again once it is put away.
        open_now = getattr(self, "_notes_open_now", None)
        if count and not getattr(self, "_list_holds", False) and callable(open_now) and open_now():
            self._waiting_list_open(True)
            self._notes_since, self._notes_seen = time.monotonic(), True
            if not getattr(self, "_notes_watching", False):
                self._notes_watching = True
                self.root.after(self.NOTES_WATCH_MS, self._watch_notes)
            return
        # NOT BESIDE THE OPEN LIST (the user, 2026-11-11: the list open, "1 recommendation" still
        # there - the blockers' watch drew it again every few seconds). Drawn when it closes.
        if not count or getattr(self, "_list_holds", False):
            self._hide_waiting()
            return
        rows = waiting_lines(counts, self._words)
        if self._waiting_line is not None:
            self._draw_waiting(rows)
            return
        from .on_top import stay_on_top
        look = BUBBLE_LOOK[False]
        line = tk.Toplevel(self.root)
        line.overrideredirect(True)
        line.attributes("-topmost", True)
        line.configure(bg=look["outline"])
        self._waiting_box = tk.Frame(line, bg=look["bg"], padx=8, pady=3, cursor="hand2")
        self._waiting_box.pack(padx=1, pady=1)
        self._waiting_line = line
        self._draw_waiting(rows)
        stay_on_top(line)
        # ZOOMED AS EVERY OTHER WINDOW OF THE AGENT'S (the user, 2026-11-09: "1 recommendation的字体也
        # 太大了，应该这个也是鼠标放上面可以滚轮调整"): the pointer on it, Ctrl and the wheel, or Ctrl
        # + and -; one zoom for them all (zoom_popups).
        self._zoom_keys(line)

    def _redraw_waiting(self) -> None:
        """The line drawn again at the zoom just chosen."""
        if self._waiting_line is not None:
            self._show_waiting()

    def _draw_waiting(self, rows: List[Tuple[str, str]]) -> None:
        """Its rows, drawn again, and the line placed for its new size."""
        from .window_parts import beside, work_area
        from .on_top import on_release
        line, box = self._waiting_line, self._waiting_box
        look = BUBBLE_LOOK[False]
        font = self._popup_font()
        try:
            for old in box.winfo_children():
                old.destroy()
            for kind, said in rows:
                row = tk.Label(box, text=said, bg=look["bg"], fg=WAITING_INK.get(kind, look["ink"]),
                               # SMALLER THAN A BUBBLE'S WORDS (the user, 2026-11-09: "字体也太大了"):
                               # it is a hint beside the avatar, not something to read.
                               font=(font[0], sizes.zoomed(max(6, font[1] - 2), self._bubble_zoom())),
                               anchor="w", justify="left", cursor="hand2")
                row.pack(fill="x")
                on_release(row, self._open_waiting)
            on_release(box, self._open_waiting)
            line.update_idletasks()
        except tk.TclError:                  # pragma: no cover - the line went
            return
        self._place_waiting()

    def _place_waiting(self) -> None:
        """The line beside the avatar where it is now - as large as it is drawn."""
        from .window_parts import beside, work_area
        line = getattr(self, "_waiting_line", None)
        if line is None:
            return
        try:
            size = (line.winfo_reqwidth(), line.winfo_reqheight())
            x, y = beside(self._beside_box(), size,
                          (line.winfo_screenwidth(), line.winfo_screenheight()), work_area(line))
            if (x, y) != getattr(self, "_waiting_at", None):
                line.geometry(f"+{x}+{y}")
                self._waiting_at = (x, y)
        except tk.TclError:                  # pragma: no cover - the line went
            pass

    def _copyable(self, parent: Any, text: str, font: tuple, ink: str, look: Dict[str, str],
                  wide: int, tallest: int = 0) -> Any:
        """Words that look like a label and can be selected and copied: Ctrl+C,
        Ctrl+A, or the right button for all of them. `tallest`, in pixels: past it they scroll,
        with a bar. An address in them is a link (the user, 2026-11-06: a call's, to be joined)."""
        import tkinter.font as tkfont
        from .window_parts import links_in, write_links
        written, text = text, "".join(words for words, _address in links_in(text))
        measured = tkfont.Font(font=font)
        chars = max(1, wide // max(1, measured.measure("0")))
        # Its height by the font: a Text not yet on the screen counts its lines at
        # a width of nothing, and a bubble came out taller than the screen.
        lines = lines_of(text, measured.measure, chars * measured.measure("0"))
        shown = max(3, tallest // max(1, measured.metrics("linespace"))) if tallest else lines
        holder = tk.Frame(parent, bg=look["bg"]) if lines > shown else None
        box = tk.Text(holder or parent, wrap="word", font=font, bg=look["bg"], fg=ink, relief="flat",
                      bd=0, highlightthickness=0, padx=0, pady=0, cursor="xterm", takefocus=0,
                      height=min(lines, shown), width=chars,
                      selectbackground=look["button_hover"], selectforeground=look["ink"],
                      inactiveselectbackground=look["button_hover"])
        write_links(box, "1.0", written, (), look["primary_hover"])
        box.configure(state="disabled")

        def everything(_event: Any = None) -> str:
            box.tag_add("sel", "1.0", "end-1c")
            return "break"
        from .on_top import with_copy
        box.bind("<Button-1>", lambda _e: box.focus_force(), add="+")
        box.bind("<Control-a>", everything)
        with_copy(box, self._words("Copy"), whole=text)
        if holder is None:
            return box
        from .window_parts import ScrollBar
        bar = ScrollBar(holder, wide=sizes.px(parent, BAR_WIDE), thumb=sizes.px(parent, BAR_THUMB),
                        bg=look["bg"], ink=look["muted"], hot=look["ink"])
        box.configure(yscrollcommand=bar.shown)
        bar.scrolls(box)
        box.pack(side="left", fill="both", expand=True)
        return holder

    def _bubble_chat(self, parent: Any, item: Dict[str, Any], look: Dict[str, str],
                     font: tuple) -> None:
        """A BOX UNDER EVERY NOTIFICATION: what is written is a lesson, and the
        notification closes. Nothing answers it."""
        from .on_top import on_release
        row = tk.Frame(parent, bg=look["button"], padx=8, pady=5)
        row.pack(fill="x", pady=(8, 0))
        box = tk.Entry(row, bg=look["button"], fg=look["ink"], insertbackground=look["ink"],
                       relief="flat", bd=0, highlightthickness=0, cursor="xterm",
                       font=(font[0], max(sizes.SMALLEST_WORDS, font[1] - 1)))
        box.pack(side="left", fill="x", expand=True)
        hint = self._words("Tell the agent for next time...")
        box.insert(0, hint)
        box.configure(fg=look["muted"])

        def begin(_event: Any = None) -> None:
            if box.get() == hint:
                box.delete(0, "end")
                box.configure(fg=look["ink"])
            box.focus_force()

        def send(_event: Any = None) -> str:
            said = box.get().strip()
            if said and said != hint:
                self._bubble_said(item, said)
            return "break"
        box.bind("<Button-1>", begin, add="+")
        box.bind("<Return>", send)
        go = tk.Label(row, text=self._words("Send"), bg=look["button"], fg=look["ink"],
                      font=(font[0], max(sizes.SMALLEST_WORDS, font[1] - 1), "bold"), cursor="hand2",
                      padx=4)
        go.pack(side="right")
        on_release(go, send)

    def _bubble_said(self, item: Dict[str, Any], said: str) -> None:
        self._close_bubble()

        def tell() -> None:
            try:
                self.app.notification_chat(item["notification_id"], said)
            except Exception:
                log.exception("what was written on a notification could not be taken")
        threading.Thread(target=tell, name="bubble-chat", daemon=True).start()

    def _bubble_read_reply(self, item: Dict[str, Any]) -> None:
        """The whole reply, in the chat page, on its conversation."""
        self._conversation_id = item["conversation"]
        self._bubble_answered("", "", item["emphasis"], item.get("notification_id", ""))
        self.open_chat()

    def _open_summary(self, item: Dict[str, Any]) -> None:
        """The report opened from its notification: the notification read and closed."""
        self._bubble_answered("", "", item.get("emphasis"), item.get("notification_id", ""))
        self.open_report()

    def open_report_window(self) -> bool:
        """The app's window turned to the report, for a place in it the page then asks for (`report_wanted`) -
        the side panel put away, not to stand in front of it; PINNED, LEFT WHERE IT IS (the user, 2026-11-17: "点了你的
        report, 打开窗口之后，pin的sidebar直接collapse了") - its strip is its own, the report's window beside it."""
        self.open_url("/#report")
        config = getattr(self, "config", None)
        if config is not None and config.get("side_panel_pinned", False):
            return True
        try:
            self.hide_notes_panel()
        except Exception:                        # pragma: no cover - left where it is
            log.debug("the side panel could not be put away", exc_info=True)
        return True

    def open_report(self) -> None:
        """THE REPORT, IN ITS OWN TAB OF THE PAGE (the user, 2026-11-12: "summary要和newspaper一样单独有一个
        panel") - its latest issue first; not a panel beside the avatar ("现在汇报的那个窗口很卡"). Opened,
        its summaries are read: "1 summary" goes from beside the avatar at once."""
        def read() -> None:
            try:
                self.app.notifications.read_report_summaries()
            except Exception:                    # pragma: no cover - read at the page's opening
                log.debug("the report's summaries could not be read", exc_info=True)
        threading.Thread(target=read, name="report-read", daemon=True).start()
        self.open_url("/#report")

    def _bubble_is_summary(self, notification_id: str) -> bool:
        """Whether this notification is a summary of what waits for approval (agent/approvals.py)."""
        if not notification_id or getattr(self.app, "notifications", None) is None:
            return False
        try:
            said = (self.app.notifications.get(notification_id) or {}).get("metadata") or {}
        except Exception:
            return False
        return bool(said.get("approvals"))

    def _bubble_part_of(self, notification_id: str) -> str:
        """The work a notification is part of, read as it is drawn: the link is
        made by the state heartbeat, after the notification was."""
        try:
            links = getattr(self.app, "item_links", None)      # (gone with the grouping, 2026-11-28)
            names = [one["title"] for one in links.of("notification", notification_id)] if links is not None else []
        except Exception:
            return ""
        return self._words("Part of: {0}").replace("{0}", ", ".join(names)) if names else ""

    def _bubble_picture(self, name: str, width: int) -> Any:
        """A notification's picture, as wide as the card at most - or None, and
        the notification is shown without it."""
        if not name or not PIL_AVAILABLE:
            return None
        try:
            path = self.app.notification_picture(name)
            if path is None:
                return None
            with Image.open(path) as found:
                picture = found.convert("RGBA")
            picture.thumbnail((width, BUBBLE_PICTURE_HEIGHT))
            return ImageTk.PhotoImage(picture)
        except Exception:
            log.debug("a notification's picture could not be drawn", exc_info=True)
            return None

    def _next_bubble(self) -> Optional[Dict[str, Any]]:
        """The next in line. While a blocker holds, only what comes through it (the user,
        2026-11-06: a scam warning is not held for a meeting)."""
        if not self._blocked():
            return self._bubble_queue.popleft() if self._bubble_queue else None
        for one in self._bubble_queue:
            if one.get("through"):
                self._bubble_queue.remove(one)
                return one
        return None

    def _show_next_bubble(self) -> None:
        """Draw the next bubble, if the last one has been dealt with - not while the waiting list
        is open (`_waiting_list_open`)."""
        if getattr(self, "_list_holds", False):
            return
        item = None if self._bubble is not None else self._next_bubble()
        if item is None:
            return
        # THE AGENT SPEAKS IN THE SIDE PANEL (the user, 2026-11-16: "这种Notification和chat以后都是在sidebar里
        # (notification相当于是agent主动说话)"): where it opens, a notification is its message there - in its list
        # and its chat (app.py _side_said_notification); the bubbles waiting with it are in it too.
        # NEVER OUT OF ITS TAB FOR ONE (the user, 2026-11-23: "我说的弹是指sidebar collapse的时候不会跳出来，显示是都可以
        # 显示的"): it used to be brought in, quietly, for each - now put away it stays away, the dot on its tab saying
        # something is new; it opens only when the user opens it. Open, it shows it as it comes.
        if item.get("notification_id") and DesktopAgent._side_panel_here(self):
            self._bubble_queue = collections.deque(
                one for one in self._bubble_queue if not one.get("notification_id"))
            DesktopAgent._side_tab_unread(self)
            self._show_next_bubble()                     # one not of a notification, drawn as any bubble
            return
        self._showing = item
        look = RECOMMENDED_LOOK if item.get("recommended") else BUBBLE_LOOK[bool(item["emphasis"])]
        options = self._options_for(item["question_id"])

        bubble = tk.Toplevel(self.root)
        bubble.overrideredirect(True)
        bubble.attributes("-topmost", True)
        bubble.configure(bg=look["outline"])
        font = self._popup_font()
        # ITS OWN SIZE OF WORDS, as every panel has (the user, 2026-11-04: "鼠标放上去ctrl +-缩放就行"):
        # Ctrl with + and - or the wheel, kept, shown in no Settings.
        family, points = font[0], sizes.zoomed(font[1], self._bubble_zoom())
        font = (family, points) + tuple(font[2:])
        self._zoom_keys(bubble)
        # The bubble is sized from the text, not fixed: a larger font in a
        # fixed window just cuts the message off, which defeats setting it.
        width = 340 + (points - 9) * 20
        # The outline is the window behind the card: tk draws no outline on an
        # overrideredirect window, so the edge has to be something with a size.
        frame = tk.Frame(bubble, bg=look["bg"], padx=20, pady=16)
        frame.pack(fill="both", expand=True, padx=1, pady=1)

        # What it is, and how many wait behind it.
        head = tk.Frame(frame, bg=look["bg"])
        head.pack(fill="x")
        dot = tk.Canvas(head, width=10, height=10, bg=look["bg"], highlightthickness=0, bd=0)
        dot.create_oval(1, 1, 9, 9, fill=SUMMARY_DOT if item.get("summary") else look["dot"],
                        outline="")
        dot.pack(side="left", padx=(0, 7))
        # What the model sends asks nothing, though it has answers of its own.
        kind = "Work summary" if item.get("summary") else \
            "Recommended content" if item.get("recommended") else \
            "Notification" if item.get("content") else "Question" if item["question_id"] else \
            "Notification" if item.get("notification_id") else "From your agent"
        tk.Label(head, text=self._words(kind), bg=look["bg"], fg=look["muted"],
                 font=(family, max(sizes.SMALLEST_WORDS, points - 2), "bold")).pack(side="left")
        # How many are behind this one. Without it, answering reads as having
        # done nothing when the next bubble appears in the same place. The
        # label is made even when the count is zero, because more may arrive
        # while this one is still waiting to be answered.
        self._bubble_count = tk.Label(head, text="", bg=look["bg"], fg=look["muted"],
                                      font=(family, max(sizes.SMALLEST_WORDS, points - 2)))
        self._bubble_count.pack(side="right")
        self._refresh_bubble_count()

        # Its title in bold over its words - a notification is "title: words".
        # WHOLE (the user, 2026-11-05: the day's report stopped in mid-word at 400 letters, with
        # nowhere to read the rest): past a part of the screen, its words scroll.
        text = item["text"]
        title, words = "", text
        if item.get("notification_id") and ": " in text:
            title, words = text.split(": ", 1)
        # TO BE COPIED, ITS TITLE AND ITS WORDS (the user, 2026-11-04).
        if title:
            self._copyable(frame, title, (family, points + 1, "bold"), look["ink"], look,
                           width - 34).pack(fill="x", pady=(8, 0))
        self._copyable(frame, words, (family, points), look["ink"] if not title else look["muted"],
                       look, width - 34,
                       tallest=int(bubble.winfo_screenheight() * WORDS_SHARE_OF_SCREEN)
                       ).pack(fill="x", pady=(4 if title else 8, 0))
        # WHY IT IS TOLD (the user, 2026-11-04).
        if item.get("reason"):
            self._copyable(frame, self._words("Why: {0}").replace("{0}", item["reason"]),
                           (family, max(sizes.SMALLEST_WORDS, points - 1), "italic"), look["muted"], look,
                           width - 34).pack(fill="x", pady=(6, 0))
        # WHAT SET IT OFF (the user, 2026-11-06).
        if item.get("trigger"):
            self._copyable(frame, self._words("Trigger: {0}").replace(
                "{0}", self._words(item["trigger"])
                + (f" - {item['set_off']}" if item.get("set_off") else "")),
                (family, max(sizes.SMALLEST_WORDS, points - 1)),
                look["muted"], look, width - 34).pack(fill="x", pady=(4, 0))
        part_of = self._bubble_part_of(item.get("notification_id", ""))
        if part_of:
            tk.Label(frame, text=part_of, bg=look["bg"], fg=look["muted"],
                     font=(family, max(sizes.SMALLEST_WORDS, points - 2)), wraplength=width - 34, justify="left",
                     anchor="w").pack(fill="x", pady=(6, 0))
        picture = self._bubble_picture(item.get("picture", ""), width - 34)
        if picture is not None:
            self._bubble_image = picture         # Tk keeps no hold on it itself
            tk.Label(frame, image=picture, bg=look["bg"], bd=0).pack(anchor="w", pady=(8, 0))

        buttons = tk.Frame(frame, bg=look["bg"])
        buttons.pack(fill="x", pady=(12, 0))
        # A NOTIFICATION'S BUTTONS EACH SAY WHAT HAPPENS - and are long for
        # it, so one to a line, each as wide as the card.
        stacked = bool(item.get("notification_id"))
        if item.get("notification_id") and not item.get("question_id"):
            from ..agent.feedback.templates import GOT_IT
            options = [dict(one, label=GOT_IT) if not one.get("key") else one
                       for one in options]

        def button(words: str, act: Any, primary: bool = False) -> None:
            fill, hover = ((look["primary"], look["primary_hover"]) if primary
                           else (look["button"], look["button_hover"]))
            face = tk.Label(buttons, text=words, bg=fill,
                            fg=look["on_primary"] if primary else look["ink"],
                            font=(family, max(sizes.SMALLEST_WORDS, points - 1),
                                  "bold" if primary else "normal"),
                            padx=12, pady=5, cursor="hand2",
                            anchor="w" if stacked else "center",
                            wraplength=width - 60 if stacked else 0, justify="left")
            face.bind("<Enter>", lambda _e: face.configure(bg=hover))
            face.bind("<Leave>", lambda _e: face.configure(bg=fill))
            on_release(face, act)                # done when let go over it
            if stacked:
                face.pack(side="top", fill="x", pady=(0, 6))
            else:
                face.pack(side="right", padx=(6, 0))
        if item.get("conversation"):
            button(self._words("Read the whole reply"), lambda: self._bubble_read_reply(item),
                   primary=True)
        # (The plan's approvals opened from its reminder went with the old daily agenda - the user, 2026-11-23.)
        if self._bubble_is_summary(item.get("notification_id", "")):
            # THE SUMMARY OF WHAT WAITS FOR APPROVAL (2026-11-12): all of it, in one panel - and the
            # summary closed as it opens (the user: "我点open approval之后，这个notification应该关掉").
            button(self._words("Open the report"), lambda: self._open_summary(item),
                   primary=True)
        for option in options:
            # A button with no words on it is not a button. Whatever the
            # option carries, something legible goes on the face of it.
            button(self._words(str(option.get("label") or option.get("key") or "OK")),
                   lambda key=option.get("key", ""): self._bubble_answered(
                       item["question_id"], key, item["emphasis"],
                       item.get("notification_id", "")),
                   primary=(bool(option.get("primary")) or len(options) == 1)
                   and not item.get("conversation"))
        # REMIND ME LATER, on a reminder: the same one again in half an hour.
        if item.get("notification_id") and item.get("template") != "passive" \
                and not item.get("question_id"):
            from ..agent.feedback.templates import delay_label
            button(self._words(delay_label(self.app.REMIND_LATER_MINUTES * 60)),
                   lambda: self._bubble_later(item["notification_id"]))
        # ("Add to to-do" went with the to-do list - the user, 2026-11-28.)
        # EVERY NOTIFICATION CAN BE CALLED A BAD ONE - a quiet link under the
        # rest. Saying so dismisses it and is kept as a lesson - the
        # notification and the event it came from, whole - which the agent
        # heartbeat reads before it schedules the next
        # (heartbeat/core/calendar_nature.py).
        if item.get("notification_id"):
            from ..agent.feedback.templates import BAD_LABEL
            bad = tk.Label(frame, text=self._words(BAD_LABEL), bg=look["bg"], fg=look["muted"],
                           font=(family, max(sizes.SMALLEST_WORDS, points - 2), "underline"), cursor="hand2",
                           wraplength=width - 34, justify="left", anchor="w")
            bad.bind("<Enter>", lambda _e: bad.configure(fg=look["ink"]))
            bad.bind("<Leave>", lambda _e: bad.configure(fg=look["muted"]))
            on_release(bad, lambda: self._bubble_bad(item["notification_id"]))
            bad.pack(fill="x", pady=(4, 0))
            self._bubble_chat(frame, item, look, (family, points))
        bubble.update_idletasks()
        # Rounded where Windows rounds windows (11 and later).
        if sys.platform.startswith("win"):
            try:
                import ctypes
                handle = ctypes.windll.user32.GetParent(bubble.winfo_id()) or bubble.winfo_id()
                prefer = ctypes.c_int(2)                 # DWMWCP_ROUND
                ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 33, ctypes.byref(prefer),
                                                           ctypes.sizeof(prefer))
            except Exception:                            # pragma: no cover - square, then
                pass
        bubble.configure(width=width)

        bubble.update_idletasks()
        # BESIDE THE AVATAR (the user, 2026-11-01): at its left, level with
        # its middle - at its right where the left has no room.
        # ALL OF IT ON THE SCREEN, ITS BUTTONS ABOVE THE TASKBAR (the user,
        # 2026-11-02: "notification是不是太靠下了，我都不能点击button了"): its
        # size is its card's - the window's own, asked before it is shown,
        # was 1 pixel tall, and a bubble put level with the avatar's middle
        # ran past the bottom of the screen (measured: to 1204 of 1080) -
        # and it is placed again by its size once shown.
        # THE AVATAR NEVER SHOWN (the user, 2026-11-23): its box is the screen's corner (`_avatar_box`) - the bubble there.
        # AT THE TOP RIGHT OF THE SCREEN, ALWAYS (the user, 2026-12-03: "弹框从屏幕右上角弹出，永远是在屏幕的右上角（也就是如果
        # sidepanel是expand的，不算sidepanel的位置的右上)"; "注意mac也要兼容"): the room for windows, the side panel shown
        # left out (popups.popup_area) - on Windows and on a Mac alike.
        from .popups import top_right
        size = (max(bubble.winfo_reqwidth(), frame.winfo_reqwidth() + 2),
                max(bubble.winfo_reqheight(), frame.winfo_reqheight() + 2))
        x, y = top_right(self, bubble, size)
        bubble.geometry(f"+{x}+{y}")
        bubble.update_idletasks()
        shown = (bubble.winfo_width(), bubble.winfo_height())
        if shown[1] > size[1] or shown[0] > size[0]:
            x, y = top_right(self, bubble, shown)
            bubble.geometry(f"+{x}+{y}")
        # MOVED BY HAND (the user: "notification无法移动"): dragged by any of
        # it but its buttons - each press of those stays a press.
        self._draggable_bubble(bubble, frame)
        from .on_top import stay_on_top
        stay_on_top(bubble)                  # on a Mac, asked before it was laid out: lost
        self._bubble = bubble
        # Counted now it is the one shown: before, it was not yet, and the
        # count stayed empty until another arrived.
        self._refresh_bubble_count()
        # Deliberately no timer. A bubble that erases itself is one the user
        # can miss entirely, and if it carries a question, the question's
        # moment goes with it.

    @staticmethod
    def _draggable_bubble(bubble: Any, frame: Any) -> None:
        """The bubble dragged by its card and its words - never by a button
        (a label that answers a press, by its hand cursor)."""
        grabbed = {"at": None}

        def grab(event: Any) -> None:
            grabbed["at"] = (event.x_root - bubble.winfo_x(), event.y_root - bubble.winfo_y())

        def move(event: Any) -> None:
            if grabbed["at"] is None:
                return
            dx, dy = grabbed["at"]
            try:
                bubble.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")
            except tk.TclError:                          # pragma: no cover - answered meanwhile
                pass

        def every(widget: Any) -> None:
            try:
                if str(widget.cget("cursor")) in ("hand2", "xterm"):
                    return                               # a press, or words to select
            except tk.TclError:
                pass
            widget.bind("<ButtonPress-1>", grab, add="+")
            widget.bind("<B1-Motion>", move, add="+")
            for child in widget.winfo_children():
                every(child)
        every(frame)

    def _refresh_bubble_count(self) -> None:
        """Keep "N more waiting" true while the bubble is on screen."""
        label = getattr(self, "_bubble_count", None)
        if label is None or self._bubble is None:
            return
        waiting = len(self._bubble_queue)
        try:
            label.configure(text=self._fill("{0} more waiting", waiting) if waiting else "")
        except tk.TclError:                # pragma: no cover - window gone
            pass

    def _options_for(self, question_id: str) -> List[Dict[str, Any]]:
        """The buttons this bubble offers.

        A question brings its own, from the template it was built with, so the
        bubble and the conversation view offer the same words and the same
        consequences. Anything else gets one button, because "it waits until
        you answer" needs something to answer with.
        """
        if question_id:
            try:
                question = self.app.questions.get(question_id)
            except Exception:              # pragma: no cover - a bubble is an aid
                log.debug("could not read question %s", question_id, exc_info=True)
                question = None
            if question is not None and question.status == "pending":
                offered = list(question.options)
                if offered:
                    offered[0] = {**offered[0], "primary": True}
                    return offered
        return [{"key": "", "label": "Got it", "primary": True}]

    def _bubble_answered(self, question_id: str, key: str, emphasis: bool,
                         notification_id: str = "") -> None:
        """Close this bubble, record the answer, and show the next.

        The bubble closes first. Answering touches the database and the
        scheduler, and a button that stays down while that happens reads as a
        button that did not work.
        """
        self._answered_now()
        self._close_bubble()
        if question_id and key:
            threading.Thread(
                target=self._then_waiting(self._answer_question),
                args=(question_id, key, notification_id),
                name="bubble-answer", daemon=True).start()
        elif notification_id:
            # "Got it (no more notifications)": read, and that is the end of it.
            threading.Thread(target=self._then_waiting(self.app.notification_got_it, read=True),
                             args=(notification_id,), name="bubble-read",
                             daemon=True).start()
        # Dismissing a proactive message completes the interaction. Do not
        # open the browser here: webbrowser.open activates its macOS Space and
        # pulls the user away from the desktop they are using. The character
        # click remains the explicit way to open the conversation.

    def _bubble_later(self, notification_id: str) -> None:
        """Close this bubble; the same reminder comes back in half an hour."""
        self._answered_now()
        self._close_bubble()
        threading.Thread(target=self._then_waiting(self._remind_later, read=True),
                         args=(notification_id,),
                         name="bubble-later", daemon=True).start()

    def _then_waiting(self, work: Any, read: bool = False) -> Any:
        """`work`, then the line of what waits drawn again at once (the user, 2026-11-09: closed,
        "1 recommendation" stayed a second or more) - not at the next look, seconds away. `read`:
        its notification (the first of `args`) read FIRST and the line drawn then (the user,
        2026-11-11: "X summary/notification 还是要等几秒才关闭" - the learning from the answer took
        seconds, and the line waited for it)."""
        def done(*args: Any) -> None:
            try:
                if read and args and args[0]:
                    try:
                        self.app.notifications.mark_read(str(args[0]))
                    finally:
                        self.on_main_thread(self._show_waiting)
                work(*args)
            finally:
                # Kept now - read or not, as it was answered: counted as the database says.
                for one in args:
                    getattr(self, "_answering", {}).pop(str(one), None)
                self.on_main_thread(self._show_waiting)
        return done

    def _answered_now(self) -> None:
        """THE ANSWERED ONE OFF THE LINE BESIDE THE AVATAR AT ONCE - on the press, before anything
        is kept (the user, 2026-11-12: after Good to know "1 recommendation" still stayed two
        seconds): the line drawn from what it last showed, less this one, touching no database;
        and not counted again until its answer is kept (`_show_waiting`)."""
        item = self._showing or {}
        notification_id = str(item.get("notification_id") or "")
        if not notification_id:
            return
        if not hasattr(self, "_answering"):
            self._answering = {}
        if notification_id in self._answering:
            return
        name = ("Report" if item.get("report") else "Summaries" if item.get("summary") else
                "Recommended content" if item.get("recommended") else "Reminders")
        counts = dict(getattr(self, "_waiting_counts", None) or {})
        if name == "Reminders" and not counts.get(name):
            # One not a reminder: the work's, counted where it is (category_of - no "Other" since 2026-11-29).
            from ..common.notifications import NEEDS_YOU, WORK_DONE, WORK_UPDATE
            name = next((kind for kind in (NEEDS_YOU, WORK_UPDATE, WORK_DONE) if counts.get(kind)), name)
        self._answering[notification_id] = name
        if counts.get(name):
            counts[name] -= 1
        counts = {kind: n for kind, n in counts.items() if n > 0}
        self._waiting_counts = counts
        try:
            if not counts:
                self._hide_waiting()
            elif getattr(self, "_waiting_line", None) is not None:
                from ..common.notifications import waiting_lines
                self._draw_waiting(waiting_lines(counts, self._words))
        except tk.TclError:                  # pragma: no cover - drawn at the next look
            pass

    def _remind_later(self, notification_id: str) -> None:
        try:
            self.app.remind_later(notification_id)
        except Exception:                  # pragma: no cover - reported, not fatal
            log.exception("could not remind again about %s", notification_id)

    def _bubble_bad(self, notification_id: str) -> None:
        """Close this bubble, keep it as a bad notification, show the next."""
        self._answered_now()
        self._close_bubble()
        threading.Thread(target=self._then_waiting(self._mark_bad, read=True), args=(notification_id,),
                         name="bubble-bad", daemon=True).start()

    def _mark_bad(self, notification_id: str) -> None:
        try:
            self.app.bad_notification(notification_id)
        except Exception:                  # pragma: no cover - reported, not fatal
            log.exception("could not keep %s as a bad notification",
                          notification_id)

    def _answer_question(self, question_id: str, key: str,
                         notification_id: str = "") -> None:
        """READ FIRST, THEN ANSWERED (the user, 2026-11-10: after a recommendation's answer it
        still took two seconds to go): the notification is read and the line beside
        the avatar drawn again at once; then the answer."""
        try:
            if notification_id:
                self.app.notifications.mark_read(notification_id)
                self.on_main_thread(self._show_waiting)
            self.app.feedback.answer(question_id, key, notification_id=notification_id)
        except Exception:                  # pragma: no cover - reported, not fatal
            log.exception("could not record the answer to %s", question_id)

    def _zoom_keys(self, bubble: Any) -> None:
        """The keys reach what has the keyboard: the pointer on it, it has it - unless something
        in it already does, the box being written in."""
        from .on_top import keys_on_hover

        def zoomed(step: int) -> str:
            self._zoom_bubble(step)
            return "break"
        modifier = "Command" if sys.platform == "darwin" else "Control"
        keys_on_hover(bubble)
        for key, step in (("plus", 1), ("equal", 1), ("KP_Add", 1), ("minus", -1), ("KP_Subtract", -1)):
            bubble.bind(f"<{modifier}-{key}>", lambda _e, one=step: zoomed(one))
        bubble.bind(f"<{modifier}-MouseWheel>", lambda event: zoomed(1 if event.delta > 0 else -1))

    def _bubble_zoom(self) -> int:
        return sizes.popup_zoom(getattr(self, "config", None))

    def _zoom_bubble(self, step: int) -> None:
        zoom_popups(self, self._bubble_zoom() + step)

    def _redraw_bubble(self) -> None:
        """The notification shown drawn again at the new size."""
        shown = self._showing
        if shown is None or self._bubble is None:
            return
        self._bubble.destroy()
        self._bubble = None
        self._bubble_queue.appendleft(shown)
        self._show_next_bubble()

    def _close_bubble(self) -> None:
        if self._bubble is not None:
            try:
                self._bubble.destroy()
            except tk.TclError:            # pragma: no cover - already gone
                pass
            self._bubble = None
        self._showing = None
        # A beat between bubbles, so that the next one registers as a new thing
        # rather than as the first one having failed to close.
        self.root.after(300, self._show_next_bubble)

    # -- lifecycle ----------------------------------------------------------
    def on_main_thread(self, work: Any) -> None:
        """Run this on the thread that owns the windows.

        Tk may only be touched from the thread that created it. Anything
        the start-up thread wants to show has to come back here, and
        `after(0, ...)` is the queue for that.
        """
        try:
            self.root.after(0, work)
        except Exception:        # pragma: no cover - the window has gone
            log.debug("could not reach the window thread", exc_info=True)

    def say_hello(self) -> None:
        """A word when the agent is actually up.

        NOT WHEN THE WINDOW APPEARS - the window now appears first and the
        machinery follows, so a greeting posted with the window would be
        claiming something that is not true yet. This runs when the last
        of it has started, which makes it the one honest signal that the
        application is ready. (Its greeting was said on the hover readout, gone with the avatar.)
        """
        # The browsers looked for now, off this thread: the first page
        # opened - a double click - then opens at once.
        self._off_this_thread(webbrowser.get, name="find-the-browser")
        DesktopAgent._side_panel_at_start(self)
        # The first folder dialog is slow to appear, so one is opened unseen
        # (chooser.warm_up) - which holds this window's thread for a few
        # seconds (6 s measured, 2026-10-26). Not on Windows, where adding a
        # work directory has the system's own chooser, made ready by nothing
        # here; elsewhere, only once the user has left the computer alone.
        if sys.platform != "win32":
            self.root.after(30000, self._warm_up_when_idle)

    def say_it_could_not_start(self) -> None:
        """And when it did not start, which matters more than a greeting.

        The window is already up by then, so without this it would sit
        there looking like a working application with nothing behind it.
        """
        try:
            self.app.notifications.system(
                self.app.avatar_name(),
                "I could not start. The log in internal/logs has the "
                "reason; nothing has been recorded in the meantime.",
                kind="error", dedupe_key="start-failed", startup=True)
        except Exception:        # pragma: no cover
            log.debug("could not report the failure", exc_info=True)

    def run(self) -> None:
        self._start_panel_host()
        # THE WINDOW'S THREAD STANDING STILL, SAID - IN A BUILD WITH THE DEBUGGER ONLY (stall_watch.py; the user, 2026-12-11:
        # "放到debugger里吧"): it beat four times a second and was looked at eight, all day.
        if DesktopAgent._debugger_built():
            try:
                self._stalls.start(self.root)
            except Exception:        # pragma: no cover - watched or not, the window runs
                log.debug("the window's thread could not be watched", exc_info=True)
            DesktopAgent._focus_said(self)
        waker = getattr(self, "_waker", None)
        if waker is not None:
            waker.start()
        # A strip of the screen the side panel took and the application ended without giving back: given
        # back now (dock.py) - the setting off or not.
        if sys.platform == "win32":
            from ..platform_layer.dock import Dock
            self._dock = Dock(self.app.paths.data_dir / "side_panel_dock.json")
            threading.Thread(target=self._dock.give_back_left_over, name="side-panel-room-back",
                             daemon=True).start()
            # The picture of the screen taken beside the pinned panel's strip, not under it (windows.py).
            from ..platform_layer import windows as windows_layer
            windows_layer.SIDE_STRIP.append(
                lambda dock=self._dock: dock.strip if dock.docked and not dock.stepped_aside else None)
            self.root.after(self.SIDE_TAB_AT_START_MS, lambda: DesktopAgent._side_tab_at_start(self))
            if not os.environ.get("PA_NO_DIALOGS"):
                self.root.after(self.SIDE_TAB_AT_START_MS + 500, lambda: DesktopAgent._side_edge_follow(self))
        elif sys.platform == "darwin":
            DesktopAgent._mac_pinned_note(self, None)        # one the application ended without taking away
            # THE TAB ON A MAC TOO (the user, 2026-11-21: "为什么还是跳出来一个西瓜，而不是侧边框" - "肯定要做啊"): at the
            # right edge from the start, pressed to slide the side panel in (ui/mac_panel.py); back when it is put away.
            self.root.after(self.SIDE_TAB_AT_START_MS, lambda: DesktopAgent._side_tab_at_start(self))
            # The picture of the screen beside the pinned panel's strip, not with its empty room (screen_picture.py).
            from ..platform_layer import screen_picture
            screen_picture.MAC_SIDE_STRIP.append(
                lambda: getattr(self, "_mac_strip", None) if self.config.get("side_panel_pinned", False) else None)
        # NEVER ON THE SCREEN (the user, 2026-11-17: "已经不需要logo在屏幕上了"; 2026-11-23: "之后avatar一直都是hide, 不会
        # 显示了", every platform): withdrawn as it was made (__init__), never shown and hidden a moment later as it was;
        # the side panel's tab, its shortcuts and the tray reach everything; the watermelon walks in the Play view.
        DesktopAgent._never_shown(self)
        self.root.mainloop()

    def _focus_said(self) -> None:
        """A WINDOW OF OURS TAKING OR LOSING THE FOCUS, SAID (the user, 2026-12-16: two crashes inside Windows' text
        input, each seconds after the hidden icons were opened - "可以，你加吧"; common/last_moments.py): in the log
        and the last moments, once a window - not each of its widgets."""
        held = {"window": None}

        def said(event: Any, took: bool) -> None:
            try:
                window = event.widget.winfo_toplevel() if hasattr(event.widget, "winfo_toplevel") else None
                if window is None or event.widget is not window:      # a widget within it: not the window's own
                    return
                name = str(window)
                if took == (held["window"] == name):
                    return
                held["window"] = name if took else None
                title = window.title() if window is not None and hasattr(window, "title") else ""
                line = f"the window {name} ({title}) {'took' if took else 'lost'} the focus"
                log.info("%s", line)
                from ..common.last_moments import note
                note(line)
            except Exception:
                log.debug("a focus change could not be said", exc_info=True)
        try:
            self.root.bind_all("<FocusIn>", lambda event: said(event, True), add="+")
            self.root.bind_all("<FocusOut>", lambda event: said(event, False), add="+")
        except Exception:
            log.debug("focus changes could not be watched", exc_info=True)

    #: How long after the start the side panel's tab is put at the screen's edge.
    SIDE_TAB_AT_START_MS = 1500
    #: The side panel on its way in at the start: the tab looked at again so long after.
    SIDE_TAB_AGAIN_MS = 1000

    def _side_tab_at_start(self) -> None:
        """ITS TAB FROM THE START (the user, 2026-11-17: "agent启动之后就要有凸起的按钮让我可以expand, 而不是我第一次展开
        之后才有"): at the screen's edge, pressed to open the panel - unless it is open already."""
        if os.environ.get("PA_NO_DIALOGS") or not (sys.platform == "win32" or self._notes_on_a_mac()):
            return
        try:
            if self._notes_open_now():
                return
            # NOT WHILE THE PANEL IS ON ITS WAY IN (the user, 2026-12-11: "现在屏幕右边这个蓝色的按钮" - brought in at the start,
            # `_side_panel_at_start`, it shows only once its host is up, ~3 s; the tab put out meanwhile stayed beside it):
            # looked at again a moment later - not in by NOTES_COMING_SECONDS, the tab after all.
            coming = float(getattr(self, "_side_coming_at", 0) or 0)
            if coming and time.monotonic() - coming < self.NOTES_COMING_SECONDS:
                self.root.after(self.SIDE_TAB_AGAIN_MS, lambda: DesktopAgent._side_tab_at_start(self))
                return
            self._side_tab_on = True
            DesktopAgent._show_side_tab(self)
        except Exception:
            log.debug("the side panel's tab could not be shown at the start", exc_info=True)

    def _side_panel_at_start(self, waited: bool = False) -> None:
        """OUT FROM THE START (the user, 2026-12-10: "下次打开的时候的sidebar默认是打开的(expanded)"): the side panel brought in
        once the application is up, however it was left - its strip taken if it is pinned, the keys left where the user
        types, not put away again by itself. Not over a film or a game: its tab stays, to be pressed."""
        try:
            if not DesktopAgent._side_panel_here(self):
                return
            # WHY NOT, SAID (2026-12-22: not out after a restart, and nothing in the log of why).
            if getattr(self, "_quitting", False):
                return
            if self._notes_open_now():
                if not waited:
                    log.info("the side panel not brought in at the start: it is out already")
                return
            if DesktopAgent._film_in_front(self):
                # OUT WHEN THE FILM IS OVER (the user, 2026-12-22: "等全屏结束再弹 ... 可以"): looked at again every few
                # seconds; out of full screen, it comes in - unless the user has brought it in meanwhile.
                if not waited:
                    log.info("the side panel waits for the window filling the screen to be over")
                self.root.after(self.FILM_LOOK_MS, lambda: DesktopAgent._side_panel_at_start(self, waited=True))
                return
            log.info("the side panel brought in at the start%s", " - the full screen over" if waited else "")
            self._side_coming_at = time.monotonic()      # its tab not put out meanwhile (`_side_tab_at_start`)
            self.open_notifications(at_start=True)
        except Exception:
            log.info("the side panel could not be brought in at the start", exc_info=True)

    def _start_panel_host(self) -> None:
        """THE SIDE PANEL'S OWN PROCESS, WEBVIEW2 STARTED BEFORE IT IS WANTED (panel_host.py; the user,
        2026-11-14: "这个做") - on Windows, a while after the agent starts. Where it cannot be (no pywebview, no
        WebView2 runtime), nothing: the panel opens in the browser as before."""
        if sys.platform != "win32" or os.environ.get("PA_NO_DIALOGS"):
            return
        try:
            from ..platform_layer.panel_host import PanelHost
            self.panel_host = PanelHost(self.app.paths.data_dir / "notes_webview")
            self.panel_host.start_later(then=self._prepare_notes)
        except Exception:        # pragma: no cover - the panel opens as before
            log.info("the side panel's host could not be set up", exc_info=True)

    def _prepare_notes(self) -> None:
        """THE PANEL MADE BEFORE IT IS WANTED, HIDDEN: the first open only shows it (slide_in_titled finds one put
        away) - unless one is there already."""
        from ..platform_layer import app_window
        if app_window._windows_page(self._notes_titles(), hidden=True) is not None:
            DesktopAgent._prepare_drawer(self)
            DesktopAgent._prepare_window(self, self.PROJECT_POP_TITLE, self.PROJECT_POP_PATH, *self.PROJECT_POP_SIZE)
            return
        self.panel_host.open(self.app.sign_in_url(self.NOTES_PATH), self.NOTES_TITLE, DesktopAgent._notes_width(self),
                             app_window.NOTES_SIZE[1], app_window.HIDDEN_SPOT[0], app_window.HIDDEN_SPOT[1],
                             hidden=True)
        # And its drawers' own window, hidden too (2026-11-24: shown at its left, nothing flashes).
        DesktopAgent._prepare_drawer(self)
        # And a card's project's (2026-11-26: "那个panel允许拖到左边屏幕上").
        DesktopAgent._prepare_window(self, self.PROJECT_POP_TITLE, self.PROJECT_POP_PATH, *self.PROJECT_POP_SIZE)

    def quit(self) -> None:
        """Stop the agent. Quit is an explicit choice, so it is not queried.

        The user reached this from the menu item that says Quit; asking again
        adds a step without adding information, and nothing is lost - state is
        already persisted, and starting the agent again restores it.
        """
        # OFF THE SCREEN FIRST, THEN THE WORK. Stopping the agent takes a
        # second or two in the ordinary case - heartbeats finishing the
        # phase they are in, listeners being let go, the api closing - and
        # all of that used to happen with the window still up. Tk is
        # single-threaded, so the window was not merely visible, it was
        # frozen: the title bar stopped responding, the mouse became a
        # spinner, and quitting looked like hanging.
        #
        # ONCE (2026-12-22: Quit pressed twice while a chooser held this thread - both ran when it closed, and
        # the second found the windows gone: "can't invoke destroy"). And no chooser is opened after it.
        if getattr(self, "_quitting", False):
            return
        self._quitting = True
        from ..common import chooser
        chooser.dialogs_off()
        #
        # Nothing about the work changes. What changes is that the window
        # is withdrawn and the screen repainted BEFORE it starts, so the
        # last thing the user sees is the application going away at the
        # moment they asked for it. The seconds are still spent; they are
        # just not spent in front of them.
        # EVERY WINDOW, FOUND RATHER THAN LISTED. Withdrawing the root does
        # not hide a Toplevel - each is a window in its own right - and a
        # list of them here goes stale the moment another is added, which
        # is exactly what happened: a readout stayed on screen
        # after the rest of the interface had gone, because it was a
        # window this did not know about. Asking Tk for its children
        # cannot fall behind in that way.
        windows = []
        try:
            # Anything that can be withdrawn is a window for this purpose.
            # Asking `isinstance(kid, tk.Toplevel)` would be narrower and
            # also untestable without a display.
            windows = [kid for kid in self.root.winfo_children()
                       if hasattr(kid, "withdraw")]
        except Exception:        # pragma: no cover - already tearing down
            windows = [one for one in (getattr(self, "_bubble", None),
                                       self.agent_window) if one is not None]
        for window in [*windows, self.root]:
            if window is None:
                continue
            try:
                window.withdraw()
            except Exception:    # pragma: no cover - already gone
                pass
        try:
            # Tk only repaints when asked, and this is the one repaint that
            # has to happen before the blocking call rather than after it.
            # THE REPAINT ONLY, NOT EVERYTHING WAITING (2026-12-22, the user: "Mac的西瓜无法关闭了"): a full
            # update() ran all that waited - the queue's drain among it, and the second Quit within it - and on a
            # Mac never came back, at 127% of the processor; the agent was never stopped.
            self.root.update_idletasks()
        except Exception:        # pragma: no cover - a repaint, not the work
            pass
        tray = getattr(self, "tray", None)
        if tray is not None:
            tray.stop()
        # THE OVERVIEW'S WINDOW GOES WITH IT (the user, 2026-11-09: "agent关闭之后，自动把overview panel
        # 也关了"): a page with no agent behind it only says it cannot reach it.
        # The side panel's own process FIRST, its windows with it: a WebView2 form does not close on WM_CLOSE
        # (measured 2026-11-14), and close_titled would wait two seconds on each.
        host = getattr(self, "panel_host", None)
        if host is not None:
            try:
                host.stop()
            except Exception:    # pragma: no cover
                log.debug("the side panel's host could not be stopped", exc_info=True)
        try:
            from ..platform_layer.app_window import close_the_page, close_titled
            close_the_page()
            close_titled(self._notes_titles())          # the side panel too - put away or not
        except Exception:        # pragma: no cover - the agent stops whatever
            log.debug("the page's window could not be closed", exc_info=True)
        # The side panel's strip of the screen given back, the windows moved for it put back.
        try:
            self._give_the_room_back()
        except Exception:        # pragma: no cover - the agent stops whatever
            log.debug("the side panel's room could not be given back", exc_info=True)
        # What the window handed over to be written (a draft, a tick) written before the database closes.
        stalls = getattr(self, "_stalls", None)
        if stalls is not None:
            stalls.stop()
        waker = getattr(self, "_waker", None)
        if waker is not None:
            waker.end()
        told = getattr(self, "_window_events_stop", None)
        if told is not None:
            self._window_events_stop = None
            threading.Thread(target=told, name="window-events-end", daemon=True).start()
        if not window_writes(self).flush(5.0):
            log.warning("what the window handed over was not all written before it closed")
        try:
            self.app.stop()
        finally:
            self.root.destroy()


def _sayer(app: Any) -> Any:
    """The application's own texts in `app`'s display language
    (common/interface_words.py)."""
    return lambda text: interface_words.shown(text, getattr(app, "config", None))


def _filler(app: Any) -> Any:
    """Words with numbered places, in `app`'s display language, filled in."""
    from ..common.languages import display_language
    code = display_language(getattr(app, "config", None))
    return lambda key, *values: interface_words.fill(key, code, *values)


