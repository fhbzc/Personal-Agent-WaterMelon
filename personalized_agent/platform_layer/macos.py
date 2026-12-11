"""macOS specific implementations of the platform interfaces."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Dict, Optional

from ..common import children
from .base import (
    ActiveWindow,
    Platform,
    PlatformActivityProvider,
    PlatformCapabilities,
    PlatformNotificationProvider,
    PsutilProcessProvider,
    IsolatedSandbox,
    which,
)

log = logging.getLogger(__name__)

try:
    import psutil
except Exception:  # pragma: no cover
    psutil = None

_DISPLAY_HELD = re.compile(r"pid\s+(\d+)\(([^)]*)\).*PreventUserIdleDisplaySleep")


def video_held_by_front(assertions: str, window: ActiveWindow) -> bool:
    """Whether `pmset -g assertions` shows the program in front keeping the display awake - what
    a player or a browser does while a video plays. Safari's video is played by WebKit's own
    process, so for Safari a WebKit holder counts."""
    front = str(window.application or "").strip().lower()
    for line in assertions.splitlines():
        found = _DISPLAY_HELD.search(line)
        if not found:
            continue
        pid, holder = int(found.group(1)), found.group(2).strip().lower()
        if window.pid and pid == int(window.pid):
            return True
        if front and (holder == front or (front == "safari" and "webkit" in holder)):
            return True
    return False


_FRONT_APP_SCRIPT = """
tell application "System Events"
    set frontProcess to first process whose frontmost is true
    set applicationName to name of frontProcess
    set processID to unix id of frontProcess
    try
        set windowTitle to name of front window of frontProcess
    on error
        set windowTitle to ""
    end try
    return applicationName & "|" & processID & "|" & windowTitle
end tell
"""


class MacActivityProvider(PlatformActivityProvider):
    def __init__(self) -> None:
        self._osascript = which("osascript")
        self.last_error: Optional[str] = None

    @property
    def available(self) -> bool:
        return self._osascript is not None

    def _run(self, script: str) -> Optional[str]:
        if not self._osascript:
            self.last_error = "macOS activity tracking requires the osascript command"
            return None
        try:
            completed = children.run_short(
                [self._osascript, "-e", script], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=5
            )
            if completed.returncode != 0:
                self.last_error = (completed.stderr.strip() or
                                   "macOS denied access to System Events")[:300]
                return None
            self.last_error = None
            return completed.stdout.strip()
        except Exception as exc:
            self.last_error = f"could not query macOS System Events: {exc}"
            log.debug("osascript failed", exc_info=True)
            return None

    def get_active_window(self) -> ActiveWindow:
        raw = self._run(_FRONT_APP_SCRIPT)
        if not raw:
            return ActiveWindow()
        parts = raw.split("|")
        name = parts[0].strip() or None
        pid = None
        if len(parts) > 1:
            try:
                pid = int(parts[1].strip())
            except ValueError:
                pid = None
        title = parts[2].strip() if len(parts) > 2 else None
        return ActiveWindow(application=name, title=title or None, pid=pid)

    def get_active_application(self) -> Optional[str]:
        return self.get_active_window().application

    def watch_front(self, told):
        """The system's word that another program became active. Delivered on the main thread, as
        the avatar's loop runs it. Between the windows of one program it says nothing: those are
        still looked at."""
        try:
            import objc
            from AppKit import NSWorkspace, NSWorkspaceDidActivateApplicationNotification
            with objc.autorelease_pool():
                center = NSWorkspace.sharedWorkspace().notificationCenter()
                observer = center.addObserverForName_object_queue_usingBlock_(
                    NSWorkspaceDidActivateApplicationNotification, None, None, lambda _said: told())
        except Exception:
            log.info("cannot be told what comes to the front", exc_info=True)
            return None
        return lambda: center.removeObserver_(observer)

    def peek_foreground_application(self) -> Optional[str]:
        """Cheap focus hint for chat sampling; never reads window contents."""
        import objc
        from AppKit import NSWorkspace
        with objc.autorelease_pool():
            front = NSWorkspace.sharedWorkspace().frontmostApplication()
            return str(front.localizedName() or '') if front is not None else None

    def _text_reader(self):
        from .macos_window_text import MacWindowTextReader
        if not hasattr(self, "_mac_text_reader"):
            self._mac_text_reader = MacWindowTextReader()
        return self._mac_text_reader

    def text_in_front_allowed(self, allowed):
        # Section 19.2: the listener's policy is checked before AX or OCR,
        # then again before a result leaves the platform boundary.
        try:
            import objc
        except ImportError:
            return self._text_reader().read(allowed)

        # The listener is a Python worker thread, not AppKit's event loop.
        # Release native AX objects and OCR images after each reading.
        with objc.autorelease_pool():
            return self._text_reader().read(allowed)


    def text_in_front(self):
        return self.text_in_front_allowed(lambda front: True)

    @property
    def window_text_error(self) -> str:
        return self._text_reader().last_error

    def window_text_status(self):
        return self._text_reader().status()

    def count_windows(self) -> Optional[int]:
        """The windows of the programs in the Dock, by what the system says of any window with
        no permission asked: its owner, layer and size, never its title.

        ALL OF THEM, not those on the screen: going to another Space, hiding a program or
        minimising takes windows off the screen and would read as closing them. Only closing
        one takes it out of this count. Programs with no place in the Dock are left out,
        their hidden windows would make what is closed look a small share."""
        try:
            import objc
            import Quartz
            from AppKit import NSWorkspace
        except ImportError:
            return None
        try:
            with objc.autorelease_pool():
                dock = {int(one.processIdentifier())
                        for one in NSWorkspace.sharedWorkspace().runningApplications()
                        if int(one.activationPolicy()) == 0}     # NSApplicationActivationPolicyRegular
                listed = Quartz.CGWindowListCopyWindowInfo(
                    Quartz.kCGWindowListOptionAll | Quartz.kCGWindowListExcludeDesktopElements,
                    Quartz.kCGNullWindowID)
                found = 0
                for window in listed or []:
                    bounds = window.get("kCGWindowBounds") or {}
                    if (int(window.get("kCGWindowOwnerPID") or 0) in dock
                            and int(window.get("kCGWindowLayer") or 0) == 0
                            and float(window.get("kCGWindowAlpha", 1) or 0) > 0
                            and float(bounds.get("Width") or 0) >= 120
                            and float(bounds.get("Height") or 0) >= 90):
                        found += 1
                return found
        except Exception:
            log.debug("could not count the windows", exc_info=True)
            return None

    def seconds_since_input(self) -> Optional[float]:
        try:
            import Quartz
            return float(Quartz.CGEventSourceSecondsSinceLastEventType(
                Quartz.kCGEventSourceStateCombinedSessionState,
                Quartz.kCGAnyInputEventType))
        except (ImportError, AttributeError):
            return None

    def media_playing_in_front(self, window: ActiveWindow) -> Optional[bool]:
        """A video playing in the program in front: a player or a browser keeps the display
        awake while one plays, and `pmset -g assertions` says who (read only)."""
        pmset = which("pmset")
        if not pmset:
            return None
        try:
            done = children.run_short([pmset, "-g", "assertions"], capture_output=True,
                                      text=True, encoding="utf-8", errors="replace", timeout=3)
        except Exception:
            return None
        if done.returncode != 0:
            return None
        return video_held_by_front(done.stdout or "", window)

    def seconds_since_keyboard_input(self) -> Optional[float]:
        """Age only, no event monitor, key codes, characters or stored input."""
        try:
            import Quartz
            return float(Quartz.CGEventSourceSecondsSinceLastEventType(
                Quartz.kCGEventSourceStateCombinedSessionState, Quartz.kCGEventKeyDown))
        except (ImportError, AttributeError):
            return None

    def front_window_image(self) -> Optional[Any]:
        """The front window, by its position and size, with the system's own
        screencapture. Needs the Screen Recording permission; without it the
        picture is of the desktop only, and the provider's measures see an
        empty window and take nothing."""
        script = ('tell application "System Events" to tell (first process '
                  'whose frontmost is true) to get {position, size} of window 1')
        raw = self._run(script)
        if not raw:
            return None
        try:
            x, y, w, h = [int(float(part)) for part in raw.replace(" ", "").split(",")[:4]]
        except ValueError:
            return None
        if w < 120 or h < 90:
            return None
        import tempfile
        try:
            from PIL import Image
            with tempfile.TemporaryDirectory() as folder:
                out = f"{folder}/front.png"
                children.run_short(["screencapture", "-x", "-R", f"{x},{y},{w},{h}", out],
                                   capture_output=True, timeout=10)
                image = Image.open(out)
                image.load()
                return image
        except Exception:
            log.debug("could not take the window in front", exc_info=True)
            return None

    def user_screen_image(self, title: str = "", hidden: Optional[Any] = None,
                          **_ignored: Any) -> Optional[Any]:
        """THE WHOLE SCREEN THE USER'S WINDOW IS ON, WITHOUT THIS APPLICATION'S WINDOWS (the user,
        2026-11-08: "mac不要涂灰，我要的效果就是不带chat的截图"): made of the windows on it, from the
        front - this application's, and every window `hidden(application, title)` says is never
        read, left out: what is behind them shows, nothing painted. Needs Screen Recording, as
        every picture of a window here does; without it, or where the system will not, None."""
        try:
            import os

            import Quartz
            from PIL import Image

            from .screen_picture import display_of, kept_in_picture, mac_windows, the_window_meant
            if not Quartz.CGPreflightScreenCaptureAccess():
                return None
            infos = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly,
                                                      Quartz.kCGNullWindowID)
            windows = mac_windows(infos, os.getpid())
            error, ids, count = Quartz.CGGetActiveDisplayList(16, None, None)
            displays = []
            for one in list(ids or [])[:int(count or 0)]:
                rect = Quartz.CGDisplayBounds(one)
                displays.append((int(rect.origin.x), int(rect.origin.y),
                                 int(rect.origin.x + rect.size.width),
                                 int(rect.origin.y + rect.size.height)))
            meant = the_window_meant(windows, title)
            screen = display_of(meant["box"] if meant else None, displays)
            if screen is None:
                return None
            # PINNED, ITS STRIP LEFT OFF (2026-11-21: "只是把sidebar抹去，那个空位还是在的"): the screen to its left, as
            # on Windows; not pinned, the whole screen - the windows under the panel are in it.
            from .screen_picture import mac_strip_left_off
            screen = mac_strip_left_off(tuple(screen))
            keep = kept_in_picture(windows, hidden)
            if not keep:
                return None
            picture = Quartz.CGWindowListCreateImageFromArray(
                Quartz.CGRectMake(screen[0], screen[1], screen[2] - screen[0], screen[3] - screen[1]),
                keep, Quartz.kCGWindowImageDefault)
            if picture is None:
                return None
            from Foundation import NSMutableData
            data = NSMutableData.data()
            destination = Quartz.CGImageDestinationCreateWithData(data, "public.png", 1, None)
            if destination is None:
                return None
            Quartz.CGImageDestinationAddImage(destination, picture, None)
            if not Quartz.CGImageDestinationFinalize(destination):
                return None
            import io
            image = Image.open(io.BytesIO(bytes(data)))
            image.load()
            image = image.convert("RGB")
            # THE MOUSE POINTER, DRAWN WHERE IT WAS (2026-11-13: "你要能截取我的鼠标位置") - its place in points,
            # the picture in pixels (twice as many on a Retina screen).
            try:
                from .screen_picture import draw_pointer
                at = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
                scale = image.width / max(1, screen[2] - screen[0])
                image = draw_pointer(image, (0, 0, image.width, image.height),
                                     (int((at.x - screen[0]) * scale), int((at.y - screen[1]) * scale)))
            except Exception:
                log.debug("the mouse pointer could not be drawn", exc_info=True)
            return image
        except Exception:
            log.debug("could not take the screen", exc_info=True)
            return None

    def get_browser_history_paths(self) -> Dict[str, Path]:
        home = Path.home()
        candidates = {
            "Chrome": home / "Library/Application Support/Google/Chrome/Default/History",
            "Edge": home / "Library/Application Support/Microsoft Edge/Default/History",
            "Brave": home / "Library/Application Support/BraveSoftware/Brave-Browser/Default/History",
            "Safari": home / "Library/Safari/History.db",
        }
        firefox_root = home / "Library/Application Support/Firefox/Profiles"
        try:
            if firefox_root.exists():
                for profile in firefox_root.iterdir():
                    db = profile / "places.sqlite"
                    if db.exists():
                        candidates["Firefox"] = db
                        break
        except OSError:
            # Capability discovery runs during startup. A denied or removed
            # profile is an unavailable source, not a failed application.
            log.debug("Firefox history directory is unavailable", exc_info=True)
        available = {}
        for name, path in candidates.items():
            try:
                if path.exists():
                    available[name] = path
            except OSError:
                log.debug("%s history path is unavailable", name, exc_info=True)
        return available

    def files_the_user_opened(self, since: float) -> Dict[str, float]:
        """Spotlight keeps ``kMDItemLastUsedDate``; LaunchServices sets it.

        The cleanest of the three: the attribute moves when the desktop hands
        a document to an application on the user's behalf, and a program
        reading the file does not move it. Spotlight is asked which files
        have one inside the window, and then what it says.
        """
        from .recent_files import macos_recent

        return macos_recent(since)


class MacNotificationProvider(PlatformNotificationProvider):
    def __init__(self) -> None:
        self._osascript = which("osascript")

    @property
    def available(self) -> bool:
        return self._osascript is not None

    def send_notification(self, title: str, message: str) -> bool:
        if not self._osascript:
            return False
        safe_title = title.replace('"', "'")
        safe_message = message.replace('"', "'")
        script = f'display notification "{safe_message}" with title "{safe_title}"'
        try:
            completed = children.run_short(
                [self._osascript, "-e", script], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=10
            )
            return completed.returncode == 0
        except Exception:
            return False


class MacSandbox(IsolatedSandbox):
    """Seatbelt (``sandbox-exec``): writes only in the folders given, the
    secrets unreadable, the network closed - see runtime/isolation.py."""


class MacPlatform(Platform):
    name = "macos"

    def __init__(self) -> None:
        super().__init__()
        self.activity = MacActivityProvider()
        self.notifications = MacNotificationProvider()
        self.processes = PsutilProcessProvider()
        self.sandbox = MacSandbox()

    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            active_application=self.activity.available,
            active_window_title=self.activity.available,
            filesystem_events=True,
            browser_history=bool(self.activity.get_browser_history_paths()),
            process_isolation=self.sandbox.isolation_name == "seatbelt",
            native_notifications=self.notifications.available,
            process_info=psutil is not None,
            window_text=self.activity._text_reader().available(),
        )
