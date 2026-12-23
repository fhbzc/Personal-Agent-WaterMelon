"""Windows specific implementations of the platform interfaces."""

from __future__ import annotations

import logging
import os
import subprocess
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..common import children
from .base import (
    ActiveWindow,
    Platform,
    PlatformActivityProvider,
    PlatformCapabilities,
    PlatformNotificationProvider,
    PsutilProcessProvider,
    IsolatedSandbox,
)

log = logging.getLogger(__name__)

try:
    import psutil
except Exception:  # pragma: no cover
    psutil = None


class WindowsActivityProvider(PlatformActivityProvider):
    #: A window can be asked what it draws (`user_window_image`, `itself_only`).
    draws_windows = True

    def __init__(self) -> None:
        self._user32 = None
        self._kernel32 = None
        try:
            import ctypes

            self._ctypes = ctypes
            self._user32 = ctypes.windll.user32
            self._kernel32 = ctypes.windll.kernel32
        except Exception:  # pragma: no cover - non windows
            self._ctypes = None

    @property
    def available(self) -> bool:
        return self._user32 is not None

    def watch_front(self, told: Any) -> Optional[Any]:
        """Windows' own word that another window came to the front (EVENT_SYSTEM_FOREGROUND), on a
        thread of its own, as such a hook needs. Out of context: nothing is put into any other
        program, and no key or pointer is seen."""
        if self._ctypes is None:
            return None
        import threading
        from ctypes import wintypes
        ctypes = self._ctypes
        front, out_of_context, quit_message = 0x0003, 0x0000, 0x0012
        ready = threading.Event()
        state: Dict[str, Any] = {}

        def run() -> None:
            user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
            callback_type = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                                               wintypes.LONG, wintypes.LONG, wintypes.DWORD,
                                               wintypes.DWORD)
            user32.SetWinEventHook.restype = wintypes.HANDLE
            user32.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE,
                                               callback_type, wintypes.DWORD, wintypes.DWORD,
                                               wintypes.DWORD]
            user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                           wintypes.UINT, wintypes.UINT]
            user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                            wintypes.UINT, wintypes.UINT, wintypes.UINT]

            def on_front(*_said: Any) -> None:
                try:
                    told()
                except Exception:
                    log.debug("what was to hear of the window in front failed", exc_info=True)

            callback = callback_type(on_front)
            hook = user32.SetWinEventHook(front, front, None, callback, 0, 0, out_of_context)
            message = wintypes.MSG()
            user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)    # its queue, to be told to end
            state.update(thread=kernel32.GetCurrentThreadId(), hook=bool(hook))
            ready.set()
            if not hook:
                return
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                pass
            user32.UnhookWinEvent(hook)

        thread = threading.Thread(target=run, name="window-front", daemon=True)
        thread.start()
        if not ready.wait(5) or not state.get("hook"):
            return None

        def stop() -> None:
            user32 = ctypes.WinDLL("user32")
            user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM,
                                                  wintypes.LPARAM]
            user32.PostThreadMessageW(state["thread"], quit_message, 0, 0)
            thread.join(2)
        return stop

    def get_active_window(self) -> ActiveWindow:
        if not self.available:
            return ActiveWindow()
        ctypes = self._ctypes
        try:
            hwnd = self._user32.GetForegroundWindow()
            if not hwnd:
                return ActiveWindow()
            length = self._user32.GetWindowTextLengthW(hwnd)
            buffer = ctypes.create_unicode_buffer(length + 1)
            self._user32.GetWindowTextW(hwnd, buffer, length + 1)
            title = buffer.value or None

            pid = ctypes.c_ulong()
            self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pid_value = int(pid.value) or None

            app_name = None
            exe = None
            if pid_value and psutil is not None:
                try:
                    proc = psutil.Process(pid_value)
                    app_name = proc.name()
                    try:
                        exe = proc.exe()
                    except Exception:
                        exe = None
                except Exception:
                    app_name = None
            return ActiveWindow(application=app_name, title=title, pid=pid_value, executable=exe)
        except Exception:
            log.debug("failed to read foreground window", exc_info=True)
            return ActiveWindow()

    def get_active_application(self) -> Optional[str]:
        return self.get_active_window().application

    def front_window_image(self) -> Optional[Any]:
        """The window in front, cut from the screen at its frame.

        The frame is the compositor's (DWMWA_EXTENDED_FRAME_BOUNDS), in the
        physical pixels the grab is in; GetWindowRect would include the
        invisible resize border and, in a process that is not DPI aware,
        be scaled.
        """
        if not self.available:
            return None
        try:
            from PIL import ImageGrab
        except Exception:
            return None
        ctypes = self._ctypes
        try:
            from ctypes import wintypes
            hwnd = self._user32.GetForegroundWindow()
            if not hwnd or self._user32.IsIconic(hwnd):
                return None
            rect = wintypes.RECT()
            dwm = ctypes.windll.dwmapi
            if dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(rect),
                                         ctypes.sizeof(rect)) != 0:
                if not self._user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    return None
            box = (rect.left, rect.top, rect.right, rect.bottom)
            if box[2] - box[0] < 120 or box[3] - box[1] < 90:
                return None
            return ImageGrab.grab(bbox=box, all_screens=True)
        except Exception:
            log.debug("could not take the window in front", exc_info=True)
            return None

    def window_image(self, handle: int) -> Optional[Any]:
        """WHAT ONE WINDOW DRAWS, by its handle (listener/providers/page_ocr.py: a page read by OCR): at its frame,
        never what stands over it - the agent's avatar, a bubble. None where it cannot draw itself."""
        if not self.available or not handle:
            return None
        ctypes = self._ctypes
        try:
            from ctypes import wintypes
            hwnd = wintypes.HWND(int(handle))
            if self._user32.IsIconic(hwnd):
                return None
            rect = wintypes.RECT()
            if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)) != 0:
                return None
            box = (rect.left, rect.top, rect.right, rect.bottom)
            if box[2] - box[0] < 120 or box[3] - box[1] < 90:
                return None
            return self._window_itself(hwnd, box)
        except Exception:
            log.debug("could not take a picture of the window", exc_info=True)
            return None

    def _window_itself(self, hwnd: Any, box: tuple) -> Optional[Any]:
        """WHAT THE WINDOW DRAWS, NOT WHAT IS ON THE SCREEN THERE (the user, 2026-11-04: the chat
        or the Delegate work box must not be in the picture): read off the screen, whatever
        stands over it was in it - the avatar, its buttons, a bubble still open. None
        where the window gives nothing, and the screen is read as before."""
        ctypes = self._ctypes
        try:
            from ctypes import wintypes

            from PIL import Image
            user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
            handle = ctypes.c_void_p
            user32.GetDC.restype = handle
            user32.GetDC.argtypes = [handle]
            user32.ReleaseDC.argtypes = [handle, handle]
            user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            user32.PrintWindow.argtypes = [wintypes.HWND, handle, wintypes.UINT]
            gdi32.CreateCompatibleDC.restype = handle
            gdi32.CreateCompatibleDC.argtypes = [handle]
            gdi32.CreateCompatibleBitmap.restype = handle
            gdi32.CreateCompatibleBitmap.argtypes = [handle, ctypes.c_int, ctypes.c_int]
            gdi32.SelectObject.restype = handle
            gdi32.SelectObject.argtypes = [handle, handle]
            gdi32.DeleteObject.argtypes = [handle]
            gdi32.DeleteDC.argtypes = [handle]
            gdi32.GetDIBits.argtypes = [handle, handle, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                                        ctypes.c_void_p, wintypes.UINT]
            # In real pixels, as `box` is: on a screen scaled up the system would otherwise
            # tell this thread a smaller window than it draws.
            user32.SetThreadDpiAwarenessContext.restype = handle
            user32.SetThreadDpiAwarenessContext.argtypes = [handle]
            was = user32.SetThreadDpiAwarenessContext(handle(-4))   # per monitor
            rect = wintypes.RECT()
            found = user32.GetWindowRect(hwnd, ctypes.byref(rect))
            if was:
                user32.SetThreadDpiAwarenessContext(was)
            if not found:
                return None
            width, height = rect.right - rect.left, rect.bottom - rect.top
            if width <= 0 or height <= 0:
                return None

            class Header(ctypes.Structure):
                _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG),
                            ("height", wintypes.LONG), ("planes", wintypes.WORD),
                            ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
                            ("image_size", wintypes.DWORD), ("x_ppm", wintypes.LONG),
                            ("y_ppm", wintypes.LONG), ("used", wintypes.DWORD),
                            ("important", wintypes.DWORD)]
            screen = user32.GetDC(None)
            memory = gdi32.CreateCompatibleDC(screen)
            bitmap = gdi32.CreateCompatibleBitmap(screen, width, height)
            old = gdi32.SelectObject(memory, bitmap)
            try:
                if not user32.PrintWindow(hwnd, memory, 2):      # PW_RENDERFULLCONTENT
                    return None
                header = Header(ctypes.sizeof(Header), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
                pixels = ctypes.create_string_buffer(width * height * 4)
                if not gdi32.GetDIBits(memory, bitmap, 0, height, pixels, ctypes.byref(header), 0):
                    return None
            finally:
                gdi32.SelectObject(memory, old)
                gdi32.DeleteObject(bitmap)
                gdi32.DeleteDC(memory)
                user32.ReleaseDC(None, screen)
            image = Image.frombuffer("RGB", (width, height), pixels.raw, "raw", "BGRX", 0, 1)
            image = image.crop((box[0] - rect.left, box[1] - rect.top,
                                box[2] - rect.left, box[3] - rect.top))
            return image if image.convert("L").getextrema()[1] >= 16 else None
        except Exception:
            log.debug("the window could not draw itself", exc_info=True)
            return None

    def user_window_image(self, itself_only: bool = False, title: str = "") -> Optional[Any]:
        """`itself_only`: never what is on the screen there, which what opened since
        could cover. The topmost real window that is not this application's: pressed on the
        avatar, the avatar is in front, and the window meant is the one under it.
        Down the windows in their order; the desktop reached, there is none.
        `title`: the window the user was last in, which is the one meant whatever stands over
        it (the user, 2026-11-06: a browser's "you are sharing your screen" bar was taken
        instead of the call under it). Not found, the topmost."""
        if not self.available:
            return None
        ctypes = self._ctypes
        try:
            from ctypes import wintypes

            from PIL import ImageGrab
            user32 = ctypes.WinDLL("user32")     # its own: the types below stay here
            dwm = ctypes.WinDLL("dwmapi")
            for name in ("GetTopWindow", "GetWindow"):
                getattr(user32, name).restype = wintypes.HWND
            user32.GetTopWindow.argtypes = [wintypes.HWND]
            user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
            user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.IsWindowVisible.argtypes = [wintypes.HWND]
            user32.IsIconic.argtypes = [wintypes.HWND]
            user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
            user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
            user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            found: List[Tuple[Any, Any, str]] = []
            hwnd = user32.GetTopWindow(None)
            while hwnd:
                box = self._a_users_window(user32, dwm, hwnd, wintypes)
                if box == "desktop":
                    break
                if box:
                    name = ctypes.create_unicode_buffer(1024)
                    user32.GetWindowTextW(hwnd, name, 1024)
                    found.append((hwnd, box, name.value))
                    if not title or name.value == title:
                        break
                hwnd = user32.GetWindow(hwnd, 2)         # GW_HWNDNEXT
            meant = self.the_window_meant(found, title)
            if meant is None:
                return None
            drawn = self._window_itself(meant[0], meant[1])
            if drawn is not None or itself_only:
                return drawn
            return ImageGrab.grab(bbox=meant[1], all_screens=True)
        except Exception:
            log.debug("could not take the user's window", exc_info=True)
        return None

    # -- THE WHOLE SCREEN (the user, 2026-11-08: "能给整个屏幕吗") ----------------------------------
    def screen_windows(self) -> List[Dict[str, Any]]:
        """Every window drawn on the screen, from the top down: its frame in real pixels, its
        program, its title, whether it is this application's and whether it hides what is under
        it (`opaque`: not a layered or a see-through one - a sharing bar, an overlay)."""
        if not self.available:
            return []
        ctypes = self._ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32")
        dwm = ctypes.WinDLL("dwmapi")
        for name in ("GetTopWindow", "GetWindow"):
            getattr(user32, name).restype = wintypes.HWND
        user32.GetTopWindow.argtypes = [wintypes.HWND]
        user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        names: Dict[int, str] = {}
        out: List[Dict[str, Any]] = []
        hwnd = user32.GetTopWindow(None)
        while hwnd:
            try:
                if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
                    cloaked = wintypes.DWORD()
                    dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
                    rect = wintypes.RECT()
                    if not cloaked.value and dwm.DwmGetWindowAttribute(
                            hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)) == 0 \
                            and rect.right > rect.left and rect.bottom > rect.top:
                        pid = wintypes.DWORD()
                        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                        if pid.value not in names:
                            try:
                                names[pid.value] = psutil.Process(pid.value).name() if psutil else ""
                            except Exception:
                                names[pid.value] = ""
                        title = ctypes.create_unicode_buffer(1024)
                        user32.GetWindowTextW(hwnd, title, 1024)
                        kind = ctypes.create_unicode_buffer(64)
                        user32.GetClassNameW(hwnd, kind, 64)
                        extra = user32.GetWindowLongW(hwnd, -20)
                        out.append({"hwnd": hwnd, "box": (rect.left, rect.top, rect.right, rect.bottom),
                                    "application": names[pid.value], "title": title.value,
                                    "class": kind.value, "pid": pid.value,
                                    "ours": pid.value == os.getpid() or pid.value in OTHER_OWN_PROCESSES,
                                    "opaque": not extra & (0x80000 | 0x20)})  # LAYERED, TRANSPARENT
            except Exception:
                log.debug("a window on the screen could not be read", exc_info=True)
            hwnd = user32.GetWindow(hwnd, 2)         # GW_HWNDNEXT
        return out

    def _monitor_of(self, hwnd: Any) -> Optional[tuple]:
        """The screen a window is on, in real pixels."""
        ctypes = self._ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32")
        handle = ctypes.c_void_p

        class Info(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                        ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
        user32.MonitorFromWindow.restype = handle
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.GetMonitorInfoW.argtypes = [handle, ctypes.c_void_p]
        user32.SetThreadDpiAwarenessContext.restype = handle
        user32.SetThreadDpiAwarenessContext.argtypes = [handle]
        was = user32.SetThreadDpiAwarenessContext(handle(-4))       # per monitor: real pixels
        try:
            monitor = user32.MonitorFromWindow(hwnd, 1)              # MONITOR_DEFAULTTOPRIMARY
            info = Info()
            info.size = ctypes.sizeof(Info)
            if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                return None
            box = info.monitor
            return (box.left, box.top, box.right, box.bottom)
        finally:
            if was:
                user32.SetThreadDpiAwarenessContext(was)

    def user_screen_image(self, title: str = "",
                          hidden: Optional[Any] = None) -> Optional[Any]:
        """THE WHOLE SCREEN THE USER'S WINDOW IS ON, as it is now - this application's own windows
        and every window `hidden(application, title)` says is never read painted over where they
        show (`blank_windows`). None where it cannot be taken."""
        if not self.available:
            return None
        pointer = self._pointer()                # where the mouse was as it was pressed
        try:
            from PIL import ImageGrab
            windows = self.screen_windows()
            users = [one for one in windows if not one["ours"] and one["title"]
                     and one["class"] not in ("Progman", "WorkerW", "Shell_TrayWnd",
                                              "Shell_SecondaryTrayWnd")
                     and one["box"][2] - one["box"][0] >= 120 and one["box"][3] - one["box"][1] >= 90]
            meant = next((one for one in users if title and one["title"] == title),
                         users[0] if users else None)
            screen = self._monitor_of(meant["hwnd"] if meant else None)
            if screen is None:
                return None
            screen = without_the_strip(tuple(screen))
            # THROUGH ITS OWN WINDOWS (the user, 2026-11-08: "有一团灰色是我的chat窗口，能不能越过chat窗口
            # 截屏"): each left out of the picture a moment, what is behind it taken - nothing
            # changes on the screen. One the system would not leave out is painted over still.
            mine = [one for one in windows if one["ours"]]
            # The pointer where it was off the agent's own windows and the pinned panel's strip - on them it is
            # nothing of the user's (the panel typed in, the avatar pressed).
            strips = [one for one in (said() for said in list(SIDE_STRIP)) if one]
            pointer = pointer_elsewhere(pointer, [tuple(one["box"]) for one in mine] + strips)
            left_out = self._leave_out_of_pictures([one["hwnd"] for one in mine], True)
            # THE SIDE PANEL TOO, BY ITS OWN PROCESS (the user, 2026-11-16: "只是自己截图看不到，其它是可以的"):
            # out of this picture only - the user's own screenshots and a shared screen have it.
            asked = []
            for pid, leave_out in list(OTHER_OWN_PROCESSES.items()):
                try:
                    if leave_out(True):
                        asked.append(leave_out)
                        left_out += [one["hwnd"] for one in mine if one.get("pid") == pid]
                except Exception:
                    log.debug("the side panel could not be left out of the picture", exc_info=True)
            try:
                if left_out:
                    time.sleep(LEFT_OUT_SETTLE)  # the next frame drawn without them
                # ONE COME UP MEANWHILE - the chat opening as it is pressed (the user, 2026-11-08: the
                # first picture had the chat in it): looked for again just before, left out too.
                for _again in range(2):
                    windows = self.screen_windows()
                    new = [one["hwnd"] for one in windows
                           if one["ours"] and one["hwnd"] not in left_out]
                    if not new:
                        break
                    more = self._leave_out_of_pictures(new, True)
                    left_out += more
                    if more:
                        time.sleep(LEFT_OUT_SETTLE)
                image = ImageGrab.grab(bbox=screen, all_screens=True)
                for _again in range(2):
                    # One come up while it was taken: left out, and taken again.
                    windows = self.screen_windows()
                    new = [one["hwnd"] for one in windows
                           if one["ours"] and one["hwnd"] not in left_out]
                    more = self._leave_out_of_pictures(new, True) if new else []
                    if not more:
                        break
                    left_out += more
                    time.sleep(LEFT_OUT_SETTLE)
                    image = ImageGrab.grab(bbox=screen, all_screens=True)
            finally:
                self._leave_out_of_pictures(left_out, False)
                for leave_out in asked:              # back in every other picture
                    try:
                        leave_out(False)
                    except Exception:
                        log.debug("the side panel could not be put back in pictures", exc_info=True)
            shown = [dict(one, ours=False, left_out=True) if one["hwnd"] in left_out else one
                     for one in windows]
            image = blank_windows(image, screen, shown, hidden)
            return draw_pointer(image, screen, pointer)
        except Exception:
            log.debug("could not take the screen", exc_info=True)
            return None

    def _pointer(self) -> Optional[Tuple[int, int]]:
        """Where the mouse pointer is, in the screen's own units - None where it cannot be asked."""
        try:
            from ctypes import wintypes
            point = wintypes.POINT()
            if self._ctypes.WinDLL("user32").GetCursorPos(self._ctypes.byref(point)):
                return int(point.x), int(point.y)
        except Exception:
            log.debug("the mouse pointer could not be found", exc_info=True)
        return None

    def _leave_out_of_pictures(self, hwnds: List[Any], out: bool) -> List[Any]:
        """This application's windows left out of what the screen is taken as (WDA_EXCLUDEFROMCAPTURE,
        Windows 10 2004 and later) - or, `out` false, put back. The ones it was done to."""
        if not hwnds:
            return []
        try:
            from ctypes import wintypes
            user32 = self._ctypes.WinDLL("user32")
            user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
            user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
        except Exception:                        # pragma: no cover - painted over, then
            return []
        done = []
        for hwnd in hwnds:
            try:
                if user32.SetWindowDisplayAffinity(hwnd, 0x11 if out else 0x0):
                    done.append(hwnd)
            except Exception:
                log.debug("a window could not be left out of the picture", exc_info=True)
        return done

    @staticmethod
    def the_window_meant(found: List[Tuple[Any, Any, str]], title: str) -> Optional[Tuple[Any, Any]]:
        """Of the windows from the top down (handle, frame, title): the one of that title, else
        the topmost."""
        if not found:
            return None
        one = next((window for window in found if title and window[2] == title), found[0])
        return one[0], one[1]

    def _a_users_window(self, user32: Any, dwm: Any, hwnd: Any, wintypes: Any) -> Any:
        """Its frame, if it is one of the user's; "desktop" at the desktop itself."""
        ctypes = self._ctypes
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, name, 64)
        if name.value in ("Progman", "WorkerW"):
            return "desktop"
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        tool = user32.GetWindowLongW(hwnd, -20) & 0x80       # WS_EX_TOOLWINDOW
        if (pid.value == os.getpid() or tool or not user32.IsWindowVisible(hwnd)
                or user32.IsIconic(hwnd) or not user32.GetWindowTextLengthW(hwnd)
                or name.value in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd")):
            return None
        cloaked = wintypes.DWORD()               # on another desktop, or a suspended app
        dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        rect = wintypes.RECT()
        if cloaked.value or dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect),
                                                      ctypes.sizeof(rect)) != 0:
            return None
        if rect.right - rect.left < 120 or rect.bottom - rect.top < 90:
            return None
        return (rect.left, rect.top, rect.right, rect.bottom)

    def count_windows(self) -> Optional[int]:
        """The windows on the taskbar: visible, titled, owned by no other window, not a tool
        window, and not hidden by the shell (other desktops, suspended store apps)."""
        if self._user32 is None:
            return None
        import ctypes
        from ctypes import wintypes
        user32 = self._user32
        found = [0]
        GWL_EXSTYLE, WS_EX_TOOLWINDOW, GW_OWNER, DWMWA_CLOAKED = -20, 0x80, 4, 14

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _):
            try:
                if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, GW_OWNER):
                    return True
                if user32.GetWindowTextLengthW(hwnd) == 0:
                    return True
                if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
                    return True
                cloaked = wintypes.DWORD(0)
                if ctypes.windll.dwmapi.DwmGetWindowAttribute(
                        hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked),
                        ctypes.sizeof(cloaked)) == 0 and cloaked.value:
                    return True
                found[0] += 1
            except Exception:
                pass
            return True
        try:
            user32.EnumWindows(each, 0)
        except Exception:
            log.debug("could not count the windows", exc_info=True)
            return None
        return found[0]

    def what_holds_the_screen(self) -> str:
        """Windows' own word (SHQueryUserNotificationState): a slide show, or a
        film or game over the whole screen."""
        if self._ctypes is None:
            return ""
        state = self._ctypes.c_int(0)
        try:
            shell = self._ctypes.windll.shell32
            if shell.SHQueryUserNotificationState(self._ctypes.byref(state)) != 0:
                return ""
        except (AttributeError, OSError):
            return ""
        return {2: "fullscreen", 3: "fullscreen", 4: "presentation"}.get(state.value, "")

    def media_playing_in_front(self, window: ActiveWindow) -> Optional[bool]:
        """The program in front making sound, from Windows' audio sessions - a video being
        watched (windows_audio.py)."""
        from .windows_audio import front_is_making_sound
        return front_is_making_sound(window.executable or window.application)

    def microphone_users(self) -> list:
        """From what Windows keeps for its own microphone indicator - only read:
        a program started on it and not stopped has it now."""
        try:
            import winreg
        except ImportError:
            return []
        root = (r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager"
                r"\ConsentStore\microphone")
        found = set()
        for path in (root, root + r"\NonPackaged"):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                    for n in range(winreg.QueryInfoKey(key)[0]):
                        name = winreg.EnumKey(key, n)
                        try:
                            with winreg.OpenKey(key, name) as one:
                                started = winreg.QueryValueEx(one, "LastUsedTimeStart")[0]
                                stopped = winreg.QueryValueEx(one, "LastUsedTimeStop")[0]
                        except OSError:
                            continue
                        if started and not stopped:
                            # A path with # for its slashes, or a packaged app's name.
                            found.add(name.rsplit("#", 1)[-1].split("_")[0].lower()
                                      .removesuffix(".exe"))
            except OSError:
                continue
        return sorted(found)

    def seconds_since_input(self) -> Optional[float]:
        """From GetLastInputInfo, which is what Windows itself uses for idle."""
        if self._user32 is None or self._kernel32 is None:
            return None
        import ctypes

        class LastInput(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_ulong)]

        info = LastInput()
        info.cbSize = ctypes.sizeof(LastInput)
        try:
            if not self._user32.GetLastInputInfo(ctypes.byref(info)):
                return None
            now = self._kernel32.GetTickCount64()
        except Exception:                # pragma: no cover - defensive
            return None
        # Both are milliseconds since boot; GetLastInputInfo's field is 32
        # bits and wraps after 49 days, so a negative difference means it
        # wrapped and the honest answer is that we cannot say.
        elapsed = (now - info.dwTime) / 1000.0
        return elapsed if elapsed >= 0 else None

    def get_browser_history_paths(self) -> Dict[str, Path]:
        local = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        roaming = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
        candidates = {
            "Chrome": local / "Google/Chrome/User Data/Default/History",
            "Edge": local / "Microsoft/Edge/User Data/Default/History",
            "Brave": local / "BraveSoftware/Brave-Browser/User Data/Default/History",
            "Vivaldi": local / "Vivaldi/User Data/Default/History",
        }
        firefox_root = roaming / "Mozilla/Firefox/Profiles"
        if firefox_root.exists():
            for profile in firefox_root.iterdir():
                db = profile / "places.sqlite"
                if db.exists():
                    candidates["Firefox"] = db
                    break
        return {name: path for name, path in candidates.items() if path.exists()}

    #: The listener may ask for only what is in view of a document (window_text.py; the user, 2026-12-02).
    reads_what_is_in_view = True

    def text_in_front_allowed(self, allowed: Any) -> Optional[Any]:
        """THE WINDOW IN FRONT, ASKED ABOUT BEFORE IT IS READ (as on macOS and Linux; the user,
        2026-12-02: "读之前先拿到最前面窗口的进程号，是自己的窗口就不读" - "可以"): the listener's
        `allowed` - its own windows, the ones not to read - answered from the window's application,
        title and process alone; only one it allows is read, what is in view of it
        (`reads_what_is_in_view`). The agent's own panel in front was read whole, four to six
        seconds each time, every click in it waiting meanwhile (measured), and let go after."""
        from .window_text import text_in_front as read

        try:
            return read(visible=True, allowed=allowed)
        except Exception as exc:                 # pragma: no cover - COM
            self._window_text_error = str(exc)[:200]
            return None

    def text_in_front(self, visible: bool = False) -> Optional[Any]:
        """What the window in front is showing, through UI Automation.

        Measured on one machine: a terminal answers in 88 ms with 18,000
        characters, a browser in 334 ms with the one tab that is visible -
        the eleven open behind it are in the tree too and are left there.
        `visible`: of a document only what is in view (window_text.py).
        """
        from .window_text import text_in_front as read

        try:
            return read(visible=visible)
        except Exception as exc:                 # pragma: no cover - COM
            self._window_text_error = str(exc)[:200]
            return None

    @property
    def window_text_error(self) -> str:
        if getattr(self, "_window_text_error", ""):
            return self._window_text_error
        from .window_text import reader

        return reader().last_error

    def files_the_user_opened(self, since: float) -> Dict[str, float]:
        """Explorer writes a shortcut for every file the user opens.

        In one folder, named after the file and stamped with the time, with
        the path it points at inside it. Measured on one machine: reading
        three files with ``open()`` added nothing to it at all, while the
        files the user had opened that evening were each there to the second.

        It does not cover everything - an editor that does not register what
        it opens leaves no entry, and neither does a command line - which is
        why this is read as evidence *for* and never against.
        """
        from .recent_files import windows_recent

        return windows_recent(since)


class WindowsNotificationProvider(PlatformNotificationProvider):
    """Toast notification through the WinRT API exposed to PowerShell."""

    _SCRIPT = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications,"
        " ContentType = WindowsRuntime] > $null;"
        "$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
        "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
        "$n = $t.GetElementsByTagName('text');"
        "$n.Item(0).AppendChild($t.CreateTextNode($env:PA_TITLE)) > $null;"
        "$n.Item(1).AppendChild($t.CreateTextNode($env:PA_BODY)) > $null;"
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($t);"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
        "$env:PA_APP).Show($toast);"
    )

    def __init__(self) -> None:
        self._powershell = None
        for candidate in ("powershell.exe", "pwsh.exe"):
            from .base import which

            found = which(candidate)
            if found:
                self._powershell = found
                break
        self._working = self._powershell is not None

    @property
    def available(self) -> bool:
        return self._working

    def send_notification(self, title: str, message: str) -> bool:
        if not self._powershell:
            return False
        from ..version import APP_NAME
        # Shown as who it is from.
        env = dict(os.environ, PA_TITLE=title, PA_BODY=message, PA_APP=APP_NAME)
        try:
            completed = children.run_short(
                [self._powershell, "-NoProfile", "-NonInteractive", "-Command", self._SCRIPT],
                env=env,
                capture_output=True,
                text=True, encoding="utf-8", errors="replace",
                timeout=15,
            )
            if completed.returncode != 0:
                self._working = False
                log.debug("toast notification failed: %s", completed.stderr[:200])
                return False
            return True
        except Exception:
            self._working = False
            log.debug("toast notification raised", exc_info=True)
            return False


class WindowsSandbox(IsolatedSandbox):
    """An AppContainer: the child can open only what an ACL names it in -
    its own folders to write, the interpreter and the folders it reads to
    read - and has no network unless it is the package installer. See
    runtime/isolation.py; the in-process guard (runtime/guard.py) runs
    inside as well. Where an AppContainer cannot be started, the capability
    map says so instead of pretending.
    """

    isolation = "windows-subprocess"



def _can_read_windows() -> bool:
    """Whether this build can read the contents of a window at all."""
    try:
        from .window_text import reader

        return bool(reader().available)
    except Exception:              # pragma: no cover - optional dependency
        return False


class WindowsPlatform(Platform):
    name = "windows"

    def __init__(self) -> None:
        super().__init__()
        self.activity = WindowsActivityProvider()
        self.notifications = WindowsNotificationProvider()
        self.processes = PsutilProcessProvider()
        self.sandbox = WindowsSandbox()

    def capabilities(self) -> PlatformCapabilities:
        return PlatformCapabilities(
            active_application=getattr(self.activity, "available", False),
            active_window_title=getattr(self.activity, "available", False),
            filesystem_events=True,
            browser_history=bool(self.activity.get_browser_history_paths()),
            process_isolation=self.sandbox.isolation_name == "appcontainer",
            native_notifications=getattr(self.notifications, "available", False),
            process_info=psutil is not None,
            # Asked rather than assumed: it needs comtypes, which is an
            # optional dependency, and a first call that has to build the
            # UI Automation client (section 19.2).
            window_text=_can_read_windows(),
        )


#: How long the screen is left to be drawn again without this application's windows, in seconds.
LEFT_OUT_SETTLE = 0.12
#: THE APPLICATION'S OTHER PROCESSES - the side panel's host (panel_host.py): by process id, the way to have its
#: windows left out of the agent's picture a moment (`leave_out(out) -> done`), which only that process may do.
#: Their windows are the application's own: never taken for the user's.
OTHER_OWN_PROCESSES: Dict[int, Callable[[bool], bool]] = {}
#: THE SIDE PANEL'S STRIP OF THE SCREEN WHILE IT IS PINNED (dock.py; set by the desktop): (left, top, right, bottom),
#: or None - the picture of the screen is of what is left of it.
SIDE_STRIP: List[Callable[[], Optional[Tuple[int, int, int, int]]]] = []
#: WHERE THE POINTER HAS LATELY BEEN (desktop.py, as the avatar follows it): each place it moved to, the newest last.
POINTER_TRAIL: "deque[Tuple[int, int]]" = deque(maxlen=600)


def pointer_elsewhere(now: Optional[Tuple[int, int]],
                      boxes: List[Tuple[int, int, int, int]]) -> Optional[Tuple[int, int]]:
    """WHERE THE USER'S POINTER WAS, NOT ON THE AGENT'S OWN WINDOWS (the user, 2026-11-17: "你之前的鼠标位置现在chat里没有
    了" - a message sent from the side panel had the pointer on the panel, left out of the picture, so none was
    said): where it is now if that is off them; else the last place it was off them (POINTER_TRAIL); else None."""
    def off(point: Tuple[int, int]) -> bool:
        return not any(box[0] <= point[0] < box[2] and box[1] <= point[1] < box[3] for box in boxes)
    if now is not None and off(now):
        return now
    for point in reversed(list(POINTER_TRAIL)):
        if off(point):
            return point
    return None


def without_the_strip(screen: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    """THE PICTURE OF THE SCREEN, THE PINNED SIDE PANEL'S STRIP LEFT OFF (the user, 2026-11-17: "pin的时候，左边就是整个
    屏幕，如果是unpin的，那就是完整屏幕截屏"): the screen to the strip's left when the strip is down its right edge -
    what is under the panel there is not the user's (the desktop behind it); else the whole screen."""
    for said in list(SIDE_STRIP):
        try:
            strip = said()
        except Exception:
            strip = None
        if not strip:
            continue
        left, top, right, bottom = strip
        if screen[0] < left < screen[2] and right >= screen[2] - 2 and top < screen[3] and bottom > screen[1]:
            return (screen[0], screen[1], left, screen[3])
    return screen


# Shared with the Mac's and Linux's (screen_picture.py).
from .screen_picture import BLANKED, blank_windows, draw_pointer  # noqa: E402,F401
