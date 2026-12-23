"""THE SYSTEM'S OWN NOTIFICATIONS, WHILE THE SIDE PANEL IS PUT AWAY (the user, 2026-12-18: "notification的弹出，能不能用
类似openai dot的方式，用系统消息弹出（无论是windows还是mac都一样)"; "系统消息弹出是在sidebar collapose的时候， 所有notifictaion都是
系统消息弹出"; the plan agreed - "都做"):
1. the side panel put away, every notification - the report's card and the summaries too - pops as the system's own; shown,
   it pops in the chat as before (ui/desktop.py `_show_next_bubble`, ui/popups.py `show_report`);
2. its title and a line or two; pressed, the side panel opens at its card in the notifications (`open_note`);
3. no buttons yet - its card's, in the side panel;
4. the achievements' popup stays as it is;
5. quiet hours, a meeting, the agent at the screen: none popped, as before.

WINDOWS: a toast from an identity of its own (APP_ID) - not the shell that showed it. The identity is no more than a name
kept in the user's own part of the registry, with what is shown for it (its name and picture): nothing asked of anyone,
nothing paid (the user, 2026-12-18: "这个要交钱吗"). Pressed, the toast opens LINK_SCHEME's link - a link only this
application answers, kept there beside it: the application started again with OPEN_FLAG, which hands the card to the one
running (__main__._open_note) and ends. Both written at each start (`register`, the paths may have moved), taken out by the
uninstaller (build/windows/installer.iss) and `unregister`.

A MAC: the system's own notifications (UserNotifications), from the application's bundle - its identity is the bundle's
(version.APP_ID); the first one asks the user whether it may. Pressed, the application itself is told (`_MacDelegate`).
Run from the sources, not as the bundle: none - the dot on the side panel's tab as before.

The names may change later (the user, 2026-12-18: "名字什么之后都可以改的吧"): the shown name at once; another identity is
a new application to Windows (its settings there made again) - the old one's keys taken out (`OLD_APP_IDS`)."""

from __future__ import annotations

import logging
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List

log = logging.getLogger(__name__)

#: Windows: the application's own identity (an AppUserModelID - "maker.product", ours to name).
APP_ID = "WaterMelon.PersonalAgent"
#: Identities given up for another: their keys taken out at the start.
OLD_APP_IDS: tuple = ()
#: The link a pressed notification opens - answered by this application alone.
LINK_SCHEME = "watermelon-agent"
#: Started again with this and a link: the card handed to the one running, nothing else done.
OPEN_FLAG = "--open-note"
#: At most so long a line of its words.
TITLE_MOST, BODY_MOST = 120, 220
#: A notification's id, as the application makes them - nothing else is taken from a link.
_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


# -- what it says ------------------------------------------------------------------------------------------------------
def _one_line(value: Any) -> str:
    return " ".join(str(value or "").split())


def _clip(value: Any, most: int) -> str:
    text = _one_line(value)
    return text if len(text) <= most else text[:most - 1] + "…"


def link_of(notification_id: str) -> str:
    """The link that opens this notification's card."""
    return f"{LINK_SCHEME}:note/{notification_id}"


def note_of(link: Any) -> str:
    """The notification's id in a link of ours - "" for anything else."""
    text = str(link or "").strip().strip('"')
    prefix = f"{LINK_SCHEME}:note/"
    if not text.lower().startswith(prefix):
        return ""
    ident = text[len(prefix):].strip("/")
    return ident if _ID.match(ident) else ""


def words_of(payload: Dict[str, Any]) -> Dict[str, str]:
    """A notification as the system shows it: its title, and a line or two - the report's, a line a section."""
    meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    title = _clip(payload.get("title") or payload.get("message"), TITLE_MOST)
    report = meta.get("daily_report") if isinstance(meta.get("daily_report"), dict) else {}
    lines = [f"{_one_line(one.get('title'))}: {len(one.get('items') or [])}"
             for one in report.get("sections") or []
             if isinstance(one, dict) and one.get("title") and one.get("items")] if not report.get("link_only") else []
    if not lines:
        # A DRAWING IS NOT FOR THE SYSTEM'S NOTIFICATION (a ```svg block - heartbeat/judgment/agent_chat.py): its words
        # alone; the drawing is seen when it is opened.
        words = re.sub(r"```[^\n]*\n.*?```", "", str(payload.get("message") or ""), flags=re.S)
        lines = [_one_line(one) for one in words.splitlines() if _one_line(one)]
        # its title said again as its first line: not twice
        if lines and lines[0] == _one_line(payload.get("title")):
            lines = lines[1:]
        lines = lines[:2]
    body = "\n".join(_clip(one, BODY_MOST // 2) for one in lines[:3])
    return {"title": title or "WaterMelon", "body": body}


def _xml(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def toast_xml(title: str, body: str, link: str) -> str:
    """Windows: the toast - pressed, its link opened (the application started with it)."""
    lines = "".join(f"<text>{_xml(one)}</text>" for one in [title, *str(body or "").splitlines()][:3] if one)
    return (f'<toast activationType="protocol" launch="{_xml(link)}">'
            f'<visual><binding template="ToastGeneric">{lines}</binding></visual></toast>')


# -- Windows -----------------------------------------------------------------------------------------------------------
_SHOW = (
    "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
    "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
    "$x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml($env:PA_TOAST);"
    "$t = [Windows.UI.Notifications.ToastNotification]::new($x);"
    "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:PA_APP_ID).Show($t);"
)


def open_command(data_root: str = "") -> str:
    """What a pressed notification's link starts: this application, with OPEN_FLAG, the link and the data folder of
    the agent that showed it. Packaged - its own program; from the sources - Python without a window, the sources
    found where they are."""
    root_args = [OPEN_FLAG, "%1", *(["--root", data_root] if data_root else [])]
    if getattr(sys, "frozen", False):
        return " ".join([f'"{sys.executable}"', *(f'"{one}"' if one != OPEN_FLAG else one for one in root_args)])
    here = Path(sys.executable)
    quiet = here.with_name("pythonw.exe")
    runner = quiet if quiet.exists() else here
    sources = str(Path(__file__).resolve().parents[2])
    passed = [OPEN_FLAG, "sys.argv[1]", *(["--root", data_root] if data_root else [])]
    listed = ", ".join(one if one == "sys.argv[1]" else repr(one) for one in passed)
    code = (f"import sys; sys.path.insert(0, {sources!r}); from personalized_agent.__main__ import main; "
            f"sys.exit(main([{listed}]))")
    return f'"{runner}" -c "{code}" "%1"'


def _picture() -> str:
    try:
        from ..common.paths import resource_root
        found = Path(resource_root()) / "api" / "web" / "watermelon-logo.png"
        return str(found) if found.is_file() else ""
    except Exception:
        return ""


def registry_values(command: str, name: str, picture: str) -> List[tuple]:
    """(key under HKCU, value name, value) - the identity and the link, as written."""
    ident = f"Software\\Classes\\AppUserModelId\\{APP_ID}"
    link = f"Software\\Classes\\{LINK_SCHEME}"
    return [(ident, "DisplayName", name), *([(ident, "IconUri", picture)] if picture else []),
            (link, "", f"URL:{name}"), (link, "URL Protocol", ""),
            (link + "\\shell\\open\\command", "", command)]


def register(data_root: str = "", winreg: Any = None) -> bool:
    """Windows: the identity and the link written in the user's own part of the registry (HKCU) - again at each start,
    the application may have moved; the old identities' taken out. Whether it was."""
    if sys.platform != "win32" and winreg is None:
        return False
    try:
        if winreg is None:
            import winreg as winreg_module
            winreg = winreg_module
        from ..version import APP_NAME
        for old in OLD_APP_IDS:
            _delete_tree(winreg, f"Software\\Classes\\AppUserModelId\\{old}")
        for key, value_name, value in registry_values(open_command(data_root), APP_NAME, _picture()):
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
                winreg.SetValueEx(handle, value_name, 0, winreg.REG_SZ, value)
        return True
    except Exception:
        log.info("the system's notifications could not be set up", exc_info=True)
        return False


def _delete_tree(winreg: Any, key: str) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | winreg.KEY_WRITE) as handle:
            tried = set()
            while True:
                try:
                    child = winreg.EnumKey(handle, 0)
                except OSError:
                    break
                if child in tried:                  # it would not go: left, not tried for ever
                    break
                tried.add(child)
                _delete_tree(winreg, f"{key}\\{child}")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    except OSError:
        pass


def unregister(winreg: Any = None) -> None:
    """Windows: the identity and the link taken out of the registry."""
    if sys.platform != "win32" and winreg is None:
        return
    if winreg is None:
        import winreg as winreg_module
        winreg = winreg_module
    for key in (f"Software\\Classes\\AppUserModelId\\{APP_ID}", f"Software\\Classes\\{LINK_SCHEME}"):
        _delete_tree(winreg, key)


def declare() -> None:
    """Windows: this process is APP_ID - what it shows is its own."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_ID))
    except Exception:
        log.debug("the application's identity could not be declared", exc_info=True)


class _Windows:
    def __init__(self, data_root: str = "") -> None:
        from .base import which
        self.powershell = which("powershell.exe") or which("pwsh.exe")
        self.ready = bool(self.powershell) and register(data_root)
        if self.ready:
            declare()

    def show(self, title: str, body: str, link: str) -> bool:
        from ..common import children
        env = dict(os.environ, PA_TOAST=toast_xml(title, body, link), PA_APP_ID=APP_ID)
        done = children.run_short([self.powershell, "-NoProfile", "-NonInteractive", "-Command", _SHOW], env=env,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
        if done.returncode != 0:
            log.info("the system's notification was not shown: %s", (done.stderr or "")[:300])
            return False
        return True


# -- a Mac -------------------------------------------------------------------------------------------------------------
def _in_a_bundle() -> bool:
    try:
        from Foundation import NSBundle
        bundle = NSBundle.mainBundle()
        return bool(bundle.bundleIdentifier()) and str(bundle.bundlePath()).endswith(".app")
    except Exception:
        return False


#: A Mac: who is told of a pressed one (`_Mac`), and the delegate's class - made once (Objective-C keeps a class's name).
_mac_pressed: List[Callable[[str], None]] = []
_mac_delegate_class: List[Any] = []


def _delegate_class(un: Any) -> Any:
    if _mac_delegate_class:
        return _mac_delegate_class[0]
    from Foundation import NSObject

    class WaterMelonNoticeDelegate(NSObject):
        def userNotificationCenter_didReceiveNotificationResponse_withCompletionHandler_(self, _center, response, done):
            try:
                info = response.notification().request().content().userInfo() or {}
                for pressed in list(_mac_pressed):
                    pressed(str(info.get("note") or ""))
            except Exception:
                log.info("a pressed notification could not be opened", exc_info=True)
            if done is not None:
                done()

        def userNotificationCenter_willPresentNotification_withCompletionHandler_(self, _center, _note, done):
            if done is not None:
                done(un.UNNotificationPresentationOptionBanner | un.UNNotificationPresentationOptionSound)

    _mac_delegate_class.append(WaterMelonNoticeDelegate)
    return WaterMelonNoticeDelegate


class _Mac:
    def __init__(self, pressed: Callable[[str], None]) -> None:
        self.ready = False
        if not _in_a_bundle():
            log.info("the system's notifications: not run as the application's bundle - none on this Mac")
            return
        try:
            import UserNotifications as un
        except Exception:
            log.info("the system's notifications: UserNotifications is not here", exc_info=True)
            return
        self.un = un
        self.center = un.UNUserNotificationCenter.currentNotificationCenter()
        _mac_pressed[:] = [pressed]
        self.delegate = _delegate_class(un).alloc().init()
        self.center.setDelegate_(self.delegate)
        self.center.requestAuthorizationWithOptions_completionHandler_(
            un.UNAuthorizationOptionAlert | un.UNAuthorizationOptionSound,
            lambda granted, error: log.info("the system's notifications allowed: %s%s", bool(granted),
                                            f" ({error})" if error else ""))
        self.ready = True

    def show(self, title: str, body: str, link: str) -> bool:
        un = self.un
        content = un.UNMutableNotificationContent.alloc().init()
        content.setTitle_(title)
        content.setBody_(body)
        content.setUserInfo_({"note": note_of(link)})
        request = un.UNNotificationRequest.requestWithIdentifier_content_trigger_(note_of(link) or link, content, None)
        self.center.addNotificationRequest_withCompletionHandler_(
            request, lambda error: error and log.info("the system's notification was not shown: %s", error))
        return True


# -- the one for this computer -----------------------------------------------------------------------------------------
class SystemNotices:
    """The system's notifications here - `ready` whether they can be shown. `pressed(notification_id)`: a Mac's pressed
    one (on Windows the link does it). Shown off the caller's thread: PowerShell takes a second."""

    def __init__(self, pressed: Callable[[str], None], data_root: str = "") -> None:
        self.way: Any = None
        try:
            if sys.platform == "win32":
                self.way = _Windows(data_root)
            elif sys.platform == "darwin":
                self.way = _Mac(pressed)
        except Exception:
            log.info("the system's notifications could not be set up", exc_info=True)
            self.way = None
        self.ready = bool(self.way is not None and getattr(self.way, "ready", False))

    def show(self, payload: Dict[str, Any]) -> bool:
        """This notification popped by the system - whether it was set going."""
        ident = str(payload.get("id") or "")
        if not self.ready or not _ID.match(ident):
            return False
        said = words_of(payload)

        def go() -> None:
            try:
                self.way.show(said["title"], said["body"], link_of(ident))
            except Exception:
                log.info("the system's notification could not be shown", exc_info=True)
        threading.Thread(target=go, name="system-notice", daemon=True).start()
        return True


__all__ = ["APP_ID", "LINK_SCHEME", "OPEN_FLAG", "SystemNotices", "link_of", "note_of", "words_of", "toast_xml",
           "register", "unregister", "registry_values", "open_command", "declare"]
