"""WHAT IS IN FRONT OF THE USER, for a message from the chat bubble (the user,
2026-11-04: opened by a click, the chat sees the front screen - its address,
its file name, its title).

Read from what the listener has already recorded, so what the listener may not
see is not seen here, on every system alike. Clicking the avatar or writing in
the bubble makes this application the front one: the window meant is the last
that was not ours.

Told to the model with the turn, and kept out of the conversation: what is
written down is what the user said. The bubble says what goes with a message, and
it can be taken off; the model is told the message may have nothing to do with it
(the user, 2026-11-04).
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List

from ..runtime.documents import shows_credentials

log = logging.getLogger(__name__)

#: How much of what the screen last showed goes with a message.
MOST_TEXT = 4000

FRONT_NOTE = """

[What the user has in front of them now, read by this application - not said by them. Their message may have nothing to do with it. Use it only where it plainly bears on what they say ("this", "here", "the page"); otherwise answer as if it were not there, and do not mention it.
{lines}]"""


def _rows(db: Any, kind: str, limit: int) -> List[Dict[str, Any]]:
    rows = []
    for row in db.query("SELECT application, data, timestamp FROM raw_events WHERE event_type = ? "
                        "ORDER BY timestamp DESC LIMIT ?", (kind, limit)):
        try:
            rows.append({**dict(row), "data": json.loads(row["data"] or "{}")})
        except ValueError:
            continue
    return rows


def _ours(data: Dict[str, Any]) -> bool:
    """A window of this application's in a process of its own - the side panel's, in WebView2 (the user,
    2026-11-16: "chat现在截图的时候，忽视/穿透 sidebar") - known by the name every one of its titles ends in."""
    from ..version import APP_NAME
    return str(data.get("window_title") or "").rstrip().endswith(APP_NAME)


def front_now(db: Any, config: Any, most: int = MOST_TEXT) -> Dict[str, str]:
    """The last window that was not this application's: "application",
    "title", and where they can be told "address", "file" and "text" - its
    whole reading, at most `most` characters of it."""
    if db is None or not config.get("listener_enabled", True):
        return {}
    # NOTHING OF THE SCREEN in private mode (the user, 2026-11-12: "整个chat不会输出屏幕内容"); a privacy folder's file or
    # a private page stops only its own window (the user, 2026-12-12: "你只block对私密网页或者文件的读取，其它都正常").
    from ..common.privacy_folders import why_not_read, window_not_to_read
    if why_not_read(config):
        return {}
    window = next((one for one in _rows(db, "application.focused", 40)
                   if one["data"].get("pid") != os.getpid() and not _ours(one["data"])), None)
    if window is None:
        return {}
    title = str(window["data"].get("window_title") or "")
    if window_not_to_read(window["application"] or "", title, config):
        return {}
    said = {"application": str(window["application"] or ""), "title": title}
    # ITS PROGRAM, to find the window again (agent/two_speed.py look_at_screen: its elements, 2026-11-29) - never said.
    if window["data"].get("pid"):
        said["pid"] = str(window["data"]["pid"])
    # A PAGE'S ADDRESS, BY ITS WINDOW'S TITLE (heartbeat/activity/page_addresses.py; the user, 2026-11-29: "有extension的
    # 输入就用这个，没有用现在这个标题->网址"): the browser extension's word on the tab in front, else every page the
    # history saw, by its title - a tab open for days too (only the last 50 visits were looked at till then).
    # A file is known to be this window's by its name in its title.
    try:
        from ..heartbeat.activity.page_addresses import address_for
        found = address_for(db, title, said["application"] or "?")
    except Exception:
        log.debug("the page's address could not be looked up", exc_info=True)
        found = {}
    if found.get("url"):
        said["address"] = found["url"]
    for one in _rows(db, "filesystem.opened", 200):
        path = str(one["data"].get("path") or "")
        name = re.split(r"[\\/]", path)[-1]
        if name and name in title:
            said["file"] = path
            break
    found = _reading_of(db, window, title)
    if found is not None:
        if found["data"].get("handle"):
            said["handle"] = str(found["data"]["handle"])        # its window, to find again - never said
        text = _shown(_whole(db, found["data"]).strip(), _in_view(found["data"]), most)
        if text and not shows_credentials(text):
            said["text"] = text
    return said


def _in_view(data: Dict[str, Any]) -> str:
    """What was in view at the window's last reading (listener/providers/screen.py "in_view"); before it was kept,
    what was new in it - read where the user was."""
    return str(data.get("in_view") or data.get("text") or "").strip()


def _shown(whole: str, in_view: str, most: int) -> str:
    """THE PART ON THE SCREEN, NOT THE PAGE'S TOP (the user, 2026-12-03: "是屏幕在显示的部分，不是从头开始"): the whole
    window when it fits; longer, what is in view first, then each of the page's sections with its start
    (common/long_text.py `shown`, nothing kept from here)."""
    if len(whole) <= most:
        return whole
    try:
        from ..common.long_text import shown
        return str(shown(whole, most, None, focus="visible", visible=in_view or whole[:most],
                         readable=False).get("text") or "")[:most]
    except Exception:
        log.debug("a long window could not be shown in parts", exc_info=True)
        return (in_view or whole)[:most]


#: A title's own marks of a moment, before its words - a coding agent's spinner in its terminal's title ("✳ ", "◑ ").
_MARKS = re.compile(r"^[^\w(\[\"'“《【]+")
#: The screen's readings looked through for the window in front.
READINGS_LOOKED = 80


def _bare(title: Any) -> str:
    return _MARKS.sub("", str(title or "")).strip()


def _reading_of(db: Any, window: Dict[str, Any], title: str) -> Any:
    """THE WINDOW'S LAST READING (the user, 2026-12-03: "屏幕一直是存全部内容"): found by its title without the marks a
    moment puts before it, else - its title changed since it came to the front - the program's own reading since then;
    then that window's latest, by its handle, whatever its title says now. Not only one made since it came to the front:
    a window that did not change is read once, before."""
    rows = _rows(db, "screen.text", READINGS_LOOKED)
    bare = _bare(title)
    program = str(window.get("application") or "").lower()
    found = next((one for one in rows if bare and _bare(one["data"].get("window_title")) == bare), None)
    if found is None:
        found = next((one for one in rows if one["timestamp"] >= window["timestamp"] and program
                      and str(one.get("application") or one["data"].get("application") or "").lower() == program),
                     None)
    if found is None:
        return None
    handle = found["data"].get("handle")
    if handle:
        found = next((one for one in rows if one["data"].get("handle") == handle), found)
    return found


def _whole(db: Any, data: Dict[str, Any]) -> str:
    """A reading's words: THE WHOLE WINDOW as it was read (`full`, common/long_text.py) - its `text` is what was new in
    it, for the heartbeat - else its text, which was the whole."""
    if data.get("full"):
        try:
            from ..common.long_text import kept
            whole = str((kept(db, str(data["full"])) or {}).get("text") or "")
            if whole:
                return whole
        except Exception:
            log.debug("a window's whole reading could not be read", exc_info=True)
    return str(data.get("text") or "")


def shown_line(said: Dict[str, str]) -> str:
    """What the user is shown goes with their message: the window, and the page
    or the file in it."""
    name = said.get("title") or said.get("application") or ""
    place = said.get("address") or re.split(r"[\\/]", said.get("file") or "")[-1]
    if place and place not in name:
        name = f"{name} ({place})" if name else place
    return name


def front_note(db: Any, config: Any) -> str:
    """The same, as words to put after the message; "" when nothing is known."""
    try:
        said = front_now(db, config)
    except Exception:                  # a message goes, whatever this could not read
        log.info("what is in front of the user could not be read", exc_info=True)
        return ""
    return note_of(said)


def note_of(said: Dict[str, str]) -> str:
    """What `front_now` read, as words to put after the message."""
    if not said:
        return ""
    names = (("application", "Program"), ("title", "Window title"), ("address", "Web address"),
             ("file", "File"), ("text", "On the screen"),
             ("picture_words", "Words read in a picture of the screen"),
             ("pointer", "The mouse pointer in the picture of the screen"))
    return FRONT_NOTE.format(lines="\n".join(f"{name}: {said[key]}" for key, name in names
                                             if said.get(key)))


__all__ = ["front_now", "front_note", "note_of", "shown_line", "MOST_TEXT"]
