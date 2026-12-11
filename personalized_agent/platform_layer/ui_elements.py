"""THE WINDOW IN FRONT AS ITS ELEMENTS, NOT AS A PICTURE (the user, 2026-11-29: "不只是CLI, 很多东西他都应该可以直接edit";
"所有模型的操作都是在焦点屏幕上完成的，而且打字要一个个出来，这样人可以实时monitor").

What the agent can act on in the window in front - its buttons, boxes, menus, links, tabs, list rows - each with its
kind, its name, its value (never a password box's) and where it is on the screen, from the system's own accessibility
tree: UI Automation on Windows (the reader's client, platform_layer/window_text.py), the Accessibility API on a Mac.
A few hundred words where a picture is a thousand and more, and no pixel guessed: the agent's hands then move to the
element and click it, and type into it letter by letter, on the screen, as the user watches (agent/screen_control.py).

Places are given as shares of WHERE THE AGENT WORKS (platform_layer/displays.py `area`: Windows the whole desktop, a
Mac the screen the window in front is on) - what its pictures span and its hands take - read on Windows per-monitor DPI
aware, in physical pixels as the pictures are; with the screens' layout, so that a step after it can tell they changed.
Each element also says which it is among those like it (`nth`), to be found again just before a step on it.
"""
from __future__ import annotations

import logging
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

#: At most so many elements listed, walked for at most so long.
MOST, WALK_MOST, WALK_SECONDS = 150, 4000, 2.5

# UI Automation: the kinds of element kept, by their control type ids, with a short name each.
_KINDS = {50000: "button", 50002: "checkbox", 50003: "combobox", 50004: "edit", 50005: "link", 50007: "listitem",
          50011: "menuitem", 50013: "radio", 50015: "slider", 50016: "spinner", 50019: "tab", 50024: "treeitem",
          50029: "dataitem", 50030: "document", 50031: "splitbutton", 50010: "menubar_item"}
_CONTROL_TYPE, _NAME, _BOX, _ENABLED, _FOCUSED, _OFFSCREEN, _PASSWORD, _VALUE, _HAS_VALUE = (
    30003, 30005, 30001, 30010, 30008, 30022, 30019, 30045, 30043)
_ASKED = (_CONTROL_TYPE, _NAME, _BOX, _ENABLED, _FOCUSED, _OFFSCREEN, _PASSWORD, _VALUE, _HAS_VALUE)

# The Accessibility API's roles kept, a Mac's.
_MAC_KINDS = {"AXButton": "button", "AXCheckBox": "checkbox", "AXRadioButton": "radio", "AXPopUpButton": "combobox",
              "AXComboBox": "combobox", "AXTextField": "edit", "AXTextArea": "edit", "AXSearchField": "edit",
              "AXLink": "link", "AXMenuItem": "menuitem", "AXMenuBarItem": "menubar_item", "AXTab": "tab",
              "AXRow": "listitem", "AXCell": "listitem", "AXSlider": "slider", "AXIncrementor": "spinner",
              "AXDisclosureTriangle": "button", "AXMenuButton": "button"}


def _share(box: Tuple[float, float, float, float], screen: Tuple[float, float, float, float]) -> Dict[str, Any]:
    """Its middle as shares of the area; and whether it is in the area at all."""
    left, top, wide, high = screen
    mx, my = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    inside = left <= mx < left + wide and top <= my < top + high
    return {"x": round(min(1.0, max(0.0, (mx - left) / max(1.0, wide))), 4),
            "y": round(min(1.0, max(0.0, (my - top) / max(1.0, high))), 4), "inside": inside,
            "cx": round(mx, 1), "cy": round(my, 1)}


def _numbered(found: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Each one's place among those of its kind and name (`nth`) - how it is found again."""
    seen: Dict[Tuple[str, str], int] = {}
    for one in found:
        key = (one["kind"], one["name"])
        one["nth"] = seen.get(key, 0)
        seen[key] = one["nth"] + 1
    return found


def _windows_named(pid: int, title: str) -> int:
    """A top-level window shown, of this program and title - its handle; 0 when there is none."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found: List[int] = []
    PROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def each(handle, _data):
        if not user32.IsWindowVisible(handle):
            return True
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if int(owner.value) != int(pid):
            return True
        length = user32.GetWindowTextLengthW(handle)
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(handle, buffer, length + 1)
        if not title or buffer.value == title:
            found.append(int(handle))
            return False
        return True
    user32.EnumWindows(PROC(each), 0)
    return found[0] if found else 0


def _windows_box(handle: int) -> Optional[Tuple[float, float, float, float]]:
    import ctypes
    from ctypes import wintypes
    rect = wintypes.RECT()
    if not ctypes.windll.user32.GetWindowRect(handle, ctypes.byref(rect)):
        return None
    return float(rect.left), float(rect.top), float(rect.right - rect.left), float(rect.bottom - rect.top)


def _windows(most: int, screen: Tuple[float, float, float, float], handle: int = 0) -> Dict[str, Any]:
    from .window_text import front_window, reader
    if handle:
        import ctypes
        length = ctypes.windll.user32.GetWindowTextLengthW(handle)
        buffer = ctypes.create_unicode_buffer(length + 1)
        ctypes.windll.user32.GetWindowTextW(handle, buffer, length + 1)
        title = buffer.value
    else:
        handle, title, _pid = front_window()
    if not handle:
        return {"error": "no window is in front"}
    got = reader()
    if not got.available:
        return {"error": "UI Automation is not available here"}
    automation = got._automation
    try:
        cache = automation.CreateCacheRequest()
        for one in _ASKED:
            cache.AddProperty(one)
        walker = automation.ControlViewWalker
        root = automation.ElementFromHandle(handle)
        first = walker.GetFirstChildElementBuildCache(root, cache)
    except Exception as err:
        return {"error": f"its elements could not be asked: {err}"}

    def value(element: Any, which: int) -> Any:
        try:
            return element.GetCachedPropertyValue(which)
        except Exception:
            return None
    found: List[Dict[str, Any]] = []
    waiting, walked = ([first] if first else []), 0
    deadline = time.monotonic() + WALK_SECONDS
    while waiting and walked < WALK_MOST and len(found) < most and time.monotonic() < deadline:
        element = waiting.pop()
        walked += 1
        try:
            after = walker.GetNextSiblingElementBuildCache(element, cache)
        except Exception:
            after = None
        if after:
            waiting.append(after)
        if value(element, _OFFSCREEN):
            continue
        try:
            inside = walker.GetFirstChildElementBuildCache(element, cache)
        except Exception:
            inside = None
        if inside:
            waiting.append(inside)
        kind = _KINDS.get(int(value(element, _CONTROL_TYPE) or 0))
        box = value(element, _BOX)
        try:
            box = tuple(float(one) for one in box) if box is not None else None
        except Exception:
            box = None
        if not kind or not box or len(box) != 4:
            continue
        # UI Automation gives (left, top, width, height) as a list of four.
        left, top, wide, high = box
        if wide < 2 or high < 2:
            continue
        name = " ".join(str(value(element, _NAME) or "").split())[:120]
        said = "" if value(element, _PASSWORD) else (
            " ".join(str(value(element, _VALUE) or "").split())[:160] if value(element, _HAS_VALUE) else "")
        if not name and not said and kind not in ("edit", "document"):
            continue
        found.append({"kind": kind, "name": name, "value": said, "focused": bool(value(element, _FOCUSED)),
                      "enabled": value(element, _ENABLED) is not False, "password": bool(value(element, _PASSWORD)),
                      **_share((left, top, left + wide, top + high), screen)})
    return {"window": title, "elements": _numbered(found), "complete": not waiting,
            "window_box": _windows_box(handle)}


def _mac(most: int, screen: Tuple[float, float, float, float], pid: int = 0, title: str = "") -> Dict[str, Any]:
    try:
        from AppKit import NSWorkspace
        import ApplicationServices as AS
        import Quartz as Q
    except Exception as err:
        return {"error": f"the Accessibility API is not available here: {err}"}
    front = NSWorkspace.sharedWorkspace().frontmostApplication()
    if front is None and not pid:
        return {"error": "no window is in front"}
    app = AS.AXUIElementCreateApplication(int(pid) if pid else front.processIdentifier())

    def attr(element: Any, name: str) -> Any:
        err, said = AS.AXUIElementCopyAttributeValue(element, name, None)
        return said if err == 0 else None
    window = None
    if title:
        window = next((one for one in list(attr(app, "AXWindows") or []) if str(attr(one, "AXTitle") or "") == title),
                      None)
    window = window or attr(app, "AXFocusedWindow")
    if window is None:
        return {"error": "the window in front gives no elements (Accessibility permission?)"}
    found: List[Dict[str, Any]] = []
    waiting, walked = [window], 0
    deadline = time.monotonic() + WALK_SECONDS
    while waiting and walked < WALK_MOST and len(found) < most and time.monotonic() < deadline:
        element = waiting.pop(0)
        walked += 1
        waiting.extend(list(attr(element, "AXChildren") or []))
        kind = _MAC_KINDS.get(str(attr(element, "AXRole") or ""))
        if not kind:
            continue
        where, size = attr(element, "AXPosition"), attr(element, "AXSize")
        try:
            point, extent = AS.AXValueGetValue(where, AS.kAXValueCGPointType, None)[1], \
                AS.AXValueGetValue(size, AS.kAXValueCGSizeType, None)[1]
            left, top, wide, high = point.x, point.y, extent.width, extent.height
        except Exception:
            continue
        if wide < 2 or high < 2:
            continue
        secure = str(attr(element, "AXSubrole") or "") == "AXSecureTextField"
        name = " ".join(str(attr(element, "AXTitle") or attr(element, "AXDescription") or "").split())[:120]
        raw = attr(element, "AXValue")
        said = "" if secure or not isinstance(raw, str) else " ".join(raw.split())[:160]
        if not name and not said and kind != "edit":
            continue
        found.append({"kind": kind, "name": name, "value": said, "focused": bool(attr(element, "AXFocused")),
                      "enabled": attr(element, "AXEnabled") is not False, "password": secure,
                      **_share((left, top, left + wide, top + high), screen)})
    box = None
    try:
        point = AS.AXValueGetValue(attr(window, "AXPosition"), AS.kAXValueCGPointType, None)[1]
        extent = AS.AXValueGetValue(attr(window, "AXSize"), AS.kAXValueCGSizeType, None)[1]
        box = (float(point.x), float(point.y), float(extent.width), float(extent.height))
    except Exception:
        box = None
    return {"window": str(attr(window, "AXTitle") or (front.localizedName() if front is not None else "") or ""),
            "elements": _numbered(found), "complete": not waiting, "window_box": box}


def in_front(most: int = MOST, where: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The elements of the window in front - {"window", "elements": [{kind, name, nth, value, focused, enabled, password,
    x, y, inside}], "complete", "area"} - or {"error"}. `where`: the area (displays.py `area`), read now when not
    given; places are shares of it."""
    from . import displays
    try:
        where = where or displays.area()
        if sys.platform == "win32":
            with displays.physical():
                said = _windows(most, where["box"])
        elif sys.platform == "darwin":
            said = _mac(most, where["box"])
        else:
            return {"error": "only on Windows and the Mac"}
    except Exception as err:
        log.info("the window's elements could not be read", exc_info=True)
        return {"error": f"its elements could not be read: {err}"}
    if "error" not in said:
        said["area"] = where
    return said


def of_window(handle: int = 0, pid: int = 0, title: str = "", most: int = 60) -> Dict[str, Any]:
    """THE ELEMENTS OF A WINDOW NAMED - the user's, behind this application's own (the chat's look at their screen,
    agent/two_speed.py): by its handle (Windows), else its program and title. Each with where it is IN THE WINDOW
    ("wx", "wy": shares of it across and down) - {"window", "elements"} or {"error"}."""
    from . import displays
    try:
        where = displays.area()
        if sys.platform == "win32":
            handle = int(handle or 0) or (_windows_named(int(pid), title) if pid else 0)
            if not handle:
                return {"error": "the window could not be found"}
            with displays.physical():
                said = _windows(most, where["box"], handle=handle)
        elif sys.platform == "darwin":
            if not pid:
                return {"error": "the window could not be found"}
            said = _mac(most, where["box"], pid=int(pid), title=title)
        else:
            return {"error": "only on Windows and the Mac"}
    except Exception as err:
        log.info("a window's elements could not be read", exc_info=True)
        return {"error": f"its elements could not be read: {err}"}
    box = said.get("window_box")
    if box and "error" not in said:
        left, top, wide, high = box
        for one in said["elements"]:
            one["wx"] = round(min(1.0, max(0.0, (one["cx"] - left) / max(1.0, wide))), 2)
            one["wy"] = round(min(1.0, max(0.0, (one["cy"] - top) / max(1.0, high))), 2)
    return said


def said_of(said: Dict[str, Any], most: int = 60) -> str:
    """A window's elements in words, for a model: one a line - its kind, name, value, state, and where in the window."""
    lines = []
    for one in (said.get("elements") or [])[:most]:
        line = f'{one["kind"]}'
        if one.get("name"):
            line += f' "{one["name"]}"'
        if one.get("value") and one.get("value") != one.get("name"):
            line += f' = "{one["value"]}"'
        flags = [flag for flag, on in (("focused", one.get("focused")), ("disabled", one.get("enabled") is False),
                                       ("password box", one.get("password"))) if on]
        if flags:
            line += f" ({', '.join(flags)})"
        if one.get("wx") is not None:
            line += f" - {int(one['wx'] * 100)}% across, {int(one['wy'] * 100)}% down the window"
        lines.append(line)
    return "\n".join(lines)


__all__ = ["in_front", "of_window", "said_of", "MOST"]
