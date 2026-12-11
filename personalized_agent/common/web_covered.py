"""PAGES THE BROWSER EXTENSION IS READING IN VIEW (the user, 2026-12-02: "extension读可见内容是不是更准").

The extension (capture.js, 0.0.13) says with each capture the text of the page that is on the screen (`view`), and
again as the user scrolls. A browser window showing such a page is then not read off the screen as well: its
title is kept, its words come from the extension - read the same page twice, the reading of the screen holds the
browser's own bars and menus besides, and sees text typed in a box, which the extension never reads.

Only a page the extension has said what is in view of, recently: any other - one it cannot read (the browser's own
pages, a PDF), its first seconds before the extension's first look, an extension older than 0.0.13 - is read off
the screen as before. Kept in memory only: the titles of the pages, and when.
"""

from __future__ import annotations

import threading
import time
from typing import Dict, Optional

from .titles import normalise_title

#: How long after the extension last said what was in view of a page its window is left to it. It says again on
#: every change and scroll; a page left still longer than this is read off the screen again (nothing new on it is
#: kept twice - the listener keeps only what changed).
COVERED_SECONDS = 1800.0
#: Titles shorter than this say too little to be matched to a window.
LEAST_TITLE = 3
#: How many pages are remembered.
MOST_PAGES = 500

_lock = threading.Lock()
_pages: Dict[str, float] = {}
#: How many characters the extension said were in view of each page, last - the screenshot's measure of how much of
#: the window is text, its window not read off the screen (the user, 2026-12-04: "扩展认领的页面，把扩展报来的'屏幕上显示
#: 的内容'的字数当成这页的字数" - "这个就行").
_characters: Dict[str, int] = {}
#: The pages no picture is taken of (`heard`'s `picture`).
_no_picture: set = set()


def _bare(title: str) -> str:
    return " ".join(normalise_title(str(title or "")).split()).casefold()


def heard(title: str, when: float = 0.0, characters: Optional[int] = None, picture: bool = True) -> None:
    """The extension said what is in view of the page with this title - `characters` of it; `picture` False: a page
    no picture is taken of (a platform's home or feed - capture.js VIDEO_SITES)."""
    bare = _bare(title)
    if len(bare) < LEAST_TITLE:
        return
    with _lock:
        _pages[bare] = when or time.time()
        if characters is not None:
            _characters[bare] = max(0, int(characters))
        if picture:
            _no_picture.discard(bare)
        else:
            _no_picture.add(bare)
        if len(_pages) > MOST_PAGES:
            for one in sorted(_pages, key=_pages.get)[:len(_pages) - MOST_PAGES]:
                _pages.pop(one, None)
                _characters.pop(one, None)
                _no_picture.discard(one)


def no_picture(window_title: str, now: float = 0.0) -> bool:
    """Whether the page this window shows is one the extension said to take no picture of (the user, 2026-12-04:
    "平台首页不读细节" - a feed's thumbnails are its details too)."""
    bare = _bare(window_title)
    if not bare:
        return False
    now = now or time.time()
    with _lock:
        return any(now - when <= COVERED_SECONDS and bare.startswith(title) and title in _no_picture
                   for title, when in _pages.items())


def characters(window_title: str, now: float = 0.0) -> Optional[int]:
    """How many characters the extension last said were in view of the page this window shows (`covers`) - None
    when it covers no page of it, or said no count."""
    bare = _bare(window_title)
    if not bare:
        return None
    now = now or time.time()
    with _lock:
        for title, when in _pages.items():
            if now - when <= COVERED_SECONDS and bare.startswith(title) and title in _characters:
                return _characters[title]
    return None


def covers(window_title: str, now: float = 0.0) -> bool:
    """Whether a browser window with this title shows a page the extension is reading in view: its title begins with
    the page's ("Ferry times - Mozilla Firefox" for "Ferry times"), heard within COVERED_SECONDS."""
    bare = _bare(window_title)
    if not bare:
        return False
    now = now or time.time()
    with _lock:
        for title, when in _pages.items():
            if now - when <= COVERED_SECONDS and bare.startswith(title):
                return True
    return False


def forget() -> None:
    with _lock:
        _pages.clear()
        _characters.clear()
        _no_picture.clear()
