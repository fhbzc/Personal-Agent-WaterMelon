"""Reading the text out of the window in front, on Windows (section 19.2).

Every accessible application publishes what it is showing, so that a screen
reader can say it. The same tree answers a question the agent could not
answer any other way: not *that* a window was in front, but *what was in it*.

Two routes, and which one is used matters more than it sounds. Asking a
document-shaped element for its text is one call; walking every descendant
and asking each for its name is one call per element, and the cost follows
the count rather than the amount of text. Measured on one machine:

- a terminal showing 19,000 characters has **22 elements** and answers in
  **32 ms**
- a browser showing a busy page has **8,880 elements** and takes **1,827 ms**
  walked, or **294 ms** asked for its documents

So documents are asked first and the walk is the fallback, capped. A file
manager is the case that needs the walk: its file list is a hundred names and
no text at all.

A WINDOW HOLDING A LONG LIST OF THE OLD KIND IS READ WITHIN BOUNDS (the user,
2026-10-30). A Win32 list - a file list, a list box, a tree - has no
answers of its own: Windows asks it item by item, each question answered by
the application's own interface thread. Bitvise's file browser, a list of
794 files, was asked with FindAll and never answered: stopped after 45
seconds, its window stood still for a whole minute (measured). So before a
window is read its Win32 lists are counted, one message each
(`has_a_long_list`); one of more than LONG_LIST items and the window is read
by one walk, in the order it shows things, of at most WALK_AT_MOST elements
for at most READ_SECONDS, each with what is asked of it fetched in the same
call (a cache request), never going into a part not on the screen
(`_ask_bounded`). Every other window is read as before: that walk, tried on
all of them, found a fraction of what a page, Explorer or WeChat showed -
each step a question of its own, where FindAll is answered in one.

A PROGRAM SEEN STANDING STILL WHILE IT IS READ IS READ WITHIN BOUNDS FROM
THEN ON (the user, 2026-11-01: Bitvise still stood still now and then).
Bitvise's file browser with lists of 73 and 10 items - no long list - still
took 14 to 22 seconds to read, each pass over its 625 elements holding its
window still for two to nearly four seconds (measured). So while a window is
read the ordinary way it is watched (`_Watch`): its thread is asked to
answer (WM_NULL, which does nothing) every 50 ms from a thread of its own.
One that does not answer within STILL_SECONDS has the rest of that reading
done within bounds, and a program seen so in STILL_READINGS readings in a
row is read within bounds for STILL_DAYS from then on, remembered in the
agent's own folder (`remember_in`) - in a row, and for a while, so that a
browser busy with a heavy page now and then is never taken for one: one
ordinary reading between and the count starts again, and a program taken
wrongly is asked again within a week (the user, 2026-11-01). A window
already not answering before it is read is busy of its own accord: read
within bounds that once, and not counted. Every other program is read exactly as before.

WHAT IS IN VIEW, FOR THE LISTENER (the user, 2026-12-02: "改成读屏幕上看得到的文字 我觉得这个是
合理的，不然你每个网页读的不都是整个内容了吗"). A document's text pattern answers with the WHOLE document
from its top - a long page read every few seconds as all of it, the part the user is at lost in the
rest. The listener asks for what is in view (`read(..., visible=True)`): the text pattern's visible
ranges (GetVisibleRanges), each joined to the one before as it is where they touch, on a new line
where they do not. Probed on Firefox (2026-12-02, counts only): a 13,225-character page gave 2,754
in view in 149 ranges, 123 of them touching the one before, in 59 ms, and the part in view follows
the scroll. A window whose pattern cannot say what is in view is read whole, as before - but a page of
Edge's or Chrome's that is slow to say it, or too long to ask, is read by OCR instead (SLOW_IN_VIEW_PROGRAMS);
everything else that reads a window (the chat's look at the screen, a trigger's) still reads it whole.

Nothing here decides what is worth recording or keeps anything. It reads, and
hands back what it read.
"""

from __future__ import annotations

import collections
import ctypes
import logging
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

log = logging.getLogger(__name__)


def _a_browser(program: str) -> bool:
    """A browser, as the screen's listener knows them (listener/providers/screen.py is_a_browser) - read late, as that
    module reads this one."""
    try:
        from ..listener.providers.screen import is_a_browser
    except Exception:                                   # pragma: no cover - the listener not there
        return False
    return is_a_browser(program)


def _the_extension_reads(application: str, title: str) -> bool:
    """A browser's page the extension said lately what is in view of (common/web_covered.py)."""
    if not _a_browser(application):
        return False
    try:
        from ..common import web_covered
        return web_covered.covers(title)
    except Exception:                                   # pragma: no cover
        return False


#: A VIDEO'S PAGE BY ITS WINDOW'S TITLE, never read off the screen (the user, 2026-12-04: "B 站视频页不让读屏读文字" -
#: "这个可以"; "弹幕是肯定不要读的"): its danmaku, its player and what is recommended beside it change every few seconds and
#: say nothing. Its words come from the extension (title, uploader, description - capture.js VIDEO_SITES), or its title
#: alone; a picture of it is the screenshot's rule's to take. Only titles no other page of the site has.
VIDEO_PAGE_TITLES = (
    re.compile(r"_哔哩哔哩_bilibili\s*$"),          # Bilibili's video pages: "<title>_哔哩哔哩_bilibili"
)
#: What a browser puts after a page's title in its window's ("... - Google Chrome - <profile>", "... — Mozilla Firefox").
BROWSER_SUFFIX = re.compile(r"\s+[-–—]\s+(Google Chrome|Mozilla Firefox|Microsoft\W{0,2}Edge|Brave|Opera|Vivaldi|Arc)\b.*$")


def a_video_page(application: str, title: str) -> bool:
    """A browser window showing a video's page (VIDEO_PAGE_TITLES) - read by its title alone."""
    if not _a_browser(application):
        return False
    bare = BROWSER_SUFFIX.sub("", str(title or ""))
    return any(one.search(bare) for one in VIDEO_PAGE_TITLES)


#: A BROWSER'S OWN SMALL WINDOW (the user, 2026-12-04: "这里，这种extension的信息是什么，这个可以不读吗" - "记下来，可以的";
#: "继续做"): the extensions menu ("Pin X", "More options for X"), downloads, bookmarks, a profile's menu - the same
#: button names every time; its title alone says it was opened. Known by a title without the browser's name after it,
#: in a window the browser's own owns or one too small to hold a page - an installed web app's window (no name after
#: its title either) is neither, and is read as a page is. Only browsers that put their name after a page's title.
NAMED_BROWSERS = ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe")
POPUP_MOST = (700, 640)            # (width, height) in pixels: smaller than both, too small to hold a page


def _owned_or_small(handle: int) -> bool:
    try:
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        if user32.GetWindow(wintypes.HWND(int(handle)), 4):              # GW_OWNER: a window of another's
            return True
        box = wintypes.RECT()
        if not user32.GetWindowRect(wintypes.HWND(int(handle)), ctypes.byref(box)):
            return False
        return box.right - box.left < POPUP_MOST[0] and box.bottom - box.top < POPUP_MOST[1]
    except Exception:
        return False


def a_browser_popup(handle: int, application: str, title: str) -> bool:
    """A browser's own small window (NAMED_BROWSERS) - read by its title alone."""
    if (application or "").strip().lower() not in NAMED_BROWSERS or not (title or "").strip():
        return False
    if BROWSER_SUFFIX.search(title):
        return False
    return _owned_or_small(handle)


def is_wechat_application(application: str) -> bool:
    return (application or '').strip().lower() in {
        'wechat', 'weixin', '微信', 'wechat.exe', 'weixin.exe'}


#: A DOCUMENT OF WECHAT'S IS ASKED FOR ITS WHOLE TEXT, NEVER FOR WHAT IS IN VIEW (the user, 2026-12-06: "一起改"): an
#: article's page in WeChat or its own browser took 1.8 s to say which of its ranges were in view once scrolled to its
#: comments - 30 ranges, each read in a few ms after - and once 63 s, WeChat not answering the whole time; asked for its
#: whole text, as before 2026-12-02 (524f917), no reading of one took more than 0.6 s (11-28..12-02). Moments are no
#: document: each post is an element's name, read by the walk as before.
WHOLE_TEXT_PROGRAMS = frozenset({"wechatappex", "wechatappex.exe"})


#: A PAGE OF EDGE'S OR CHROME'S SLOW TO SAY WHAT IS IN VIEW (the user, 2026-12-17, a 2 MB local page that stuttered
#: while scrolled): asking which of its ranges were in view took 4-6 s a reading, every ten seconds, the browser
#: stuttering meanwhile; its whole text came in a fraction of that. It was then read whole; NOW BY OCR (the user,
#: 2026-12-22: "读控件慢就走ocr, 之前读完整代码的删掉"): a 280,000-character page took 6.6 s, another 73 s, to be asked
#: once. Once asking took SLOW_IN_VIEW_SECONDS or more - or could not be answered (a broken answer, more ranges than
#: RANGES_AT_MOST) - that page, by its window's title, is not asked again till the agent starts again: what is in view
#: is read from a picture of its window, later (listener/providers/page_ocr.py), its whole text kept as before. At most
#: SLOW_IN_VIEW_PAGES pages so remembered, the oldest let go.
#:
#: A PAGE'S TEXT AT MOST PAGE_TEXT_AT_MOST CHARACTERS, A LONGER ONE ASKED ONCE (the user, 2026-12-22: "每页最多要前5万字";
#: "超过页面也就留这5w字就行"): measured on a page of its own, Chrome stood still 0.22 s each time a 2,000,000-character
#: page's whole text was asked, 0.1 s for 280,000 - every reading, every five seconds; its first 50,000 or fewer came in
#: a few hundredths. A page of Edge's or Chrome's is asked for that many at most: fewer came, it is the whole page, read
#: as before; that many came, the page is longer - those are its text, kept (BIG_PAGES_KEPT pages, by title) and never
#: asked again till the agent starts again, and what is in view of it is read from its picture. Notepad's text and
#: Word's came in hundredths of a second at 2,000,000 characters: asked as before.
SLOW_IN_VIEW_PROGRAMS = frozenset({"msedge.exe", "chrome.exe"})
SLOW_IN_VIEW_SECONDS = 1.0
SLOW_IN_VIEW_PAGES = 200
PAGE_TEXT_AT_MOST = 50_000
BIG_PAGES_KEPT = 20


def whole_text_only(application: str) -> bool:
    """Whether this program's documents are asked for their whole text alone (WHOLE_TEXT_PROGRAMS)."""
    return is_wechat_application(application) or (application or "").strip().lower() in WHOLE_TEXT_PROGRAMS




@dataclass
class WindowText:
    """What one window was showing, and what it cost to find out."""

    application: str = ""
    title: str = ""
    text: str = ""
    how: str = ""
    elements: int = 0
    milliseconds: float = 0.0
    handle: int = 0
    #: Which process owns the window. The one reliable way to recognise the
    #: agent's own window, whatever it has been titled.
    pid: int = 0
    capture_scope: str = ""
    wechat_capture: dict = field(default_factory=dict)
    #: WECHAT'S WORDS TO COME (listener/providers/deferred_ocr.py): set on a
    #: reading whose picture was taken and whose words are recognised later -
    #: `finish()` gives the reading with them, or None. And when the picture
    #: was taken, which is the reading's moment.
    finish: Any = None
    captured_at: str = ""
    #: WHAT IS IN VIEW TO BE READ FROM A PICTURE (SLOW_IN_VIEW_PROGRAMS; the user, 2026-12-22): a page slow to say it.
    #: `text` has no part of the page then; `whole` has all of it.
    ocr_wanted: bool = False
    #: THE WHOLE DOCUMENT, when only what is in view was asked for (`text`; module docstring): kept apart by
    #: the listener as before (the user, 2026-11-29: "要改存整页全文"). "" when it is no more than `text`.
    whole: str = ""
    #: WHERE A READING'S TIME WENT (the user, 2026-12-06: WeChat's Moments stuttered while scrolled, each reading
    #: 0.7-1.6 s though read within bounds - "先做3", measured before anything is changed): milliseconds per part of
    #: the reading, and how many texts were asked one by one. Said in a Debugger build's log of a slow reading
    #: (listener/providers/screen.py `_slow_read_said`); never kept with the reading (`to_dict`).
    phases: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"application": self.application, "title": self.title,
                "text": self.text, "how": self.how, "elements": self.elements,
                "milliseconds": round(self.milliseconds, 1)}


#: Control types worth asking for text, cheapest and most likely first.
#: Numbers rather than names because they are stable parts of the API and
#: the constants module is generated at runtime.
_DOCUMENT = 50030
_EDIT = 50004
_TEXT = 50020

#: Scope for FindAll. Descendants is 4 - **not** 2, which is Children and
#: which silently returns a handful of shell elements and no content at all.
_DESCENDANTS = 4

_CHILDREN = 2
_LIST_ITEM = 50007

_CONTROL_TYPE_PROPERTY = 30003
_AUTOMATION_ID_PROPERTY = 30011
_NAME_PROPERTY = 30005
_BOUNDING_RECTANGLE_PROPERTY = 30001
#: The end of the id of WeChat's label naming the conversation in front.
WECHAT_NAME_ID = "current_chat_name_label"
#: So many of WeChat's texts looked through for it, at most - a long panel beside the chat holds hundreds.
WECHAT_TEXTS_AT_MOST = 2000
_IS_PASSWORD_PROPERTY = 30019

#: Whether the element is in the tree but not being shown.
#:
#: A browser keeps every open tab in the tree, so asking a window for its
#: documents returns all of them. Measured on one machine: twelve tabs and
#: 64,000 characters, of which the user was looking at one - the other eleven
#: included a mail inbox that happened to be open behind it. Reading those is
#: not what was asked for and not what anybody would expect.
_IS_OFFSCREEN_PROPERTY = 30022

#: What each element visited is asked, fetched with it in one call: its
#: name, whether it has text or a value to give, and the value.
_NAME_PROPERTY = 30005
_HAS_TEXT_PATTERN = 30040
_HAS_VALUE_PATTERN = 30043
_VALUE_PROPERTY = 30045
_CACHED = (_CONTROL_TYPE_PROPERTY, _NAME_PROPERTY, _IS_OFFSCREEN_PROPERTY,
           _IS_PASSWORD_PROPERTY, _HAS_TEXT_PATTERN, _HAS_VALUE_PATTERN, _VALUE_PROPERTY)

#: Stands in for an image or another embedded object. A busy page returns
#: these by the hundred and not one of them is text.
_PLACEHOLDER = "\ufffc"

#: How long a window may take to answer while it is read (module docstring);
#: in how many readings IN A ROW a program must have been seen standing still
#: before it is read within bounds - two, so that a page busy once with its
#: own work does not lose its reading - and for how many days after.
#: WECHAT'S CHAT NAME, READ AGAIN (the user, 2026-11-05: "等 0.5 秒重读一次 ... 0.5秒读不到，再0.5秒再读").
#: As a chat changes its name's label is 0x0 for under 0.4 s (measured 2026-11-05), and a reading
#: is made just then, because what is on the screen has changed: 84 readings of 3,300 were
#: lost so, one with a contact's answer in it. What the label says then is not trusted:
#: it may be the chat being left.
WECHAT_NAME_WAITS = (0.5, 0.5)
STILL_SECONDS = 0.3
STILL_READINGS = 2
STILL_DAYS = 7


class _Watch:
    """Whether a window stands still while it is read: its thread asked to
    answer (WM_NULL) every EVERY seconds, from a thread of its own, for as
    long as the reading goes on."""

    EVERY = 0.05

    def __init__(self, handle: int) -> None:
        self.handle = int(handle)
        self.still = threading.Event()
        self._done = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def answers(self) -> bool:
        """Whether the window answers within STILL_SECONDS now."""
        if sys.platform != "win32":
            return True
        result = ctypes.c_size_t()
        began = time.perf_counter()
        # SMTO_ABORTIFHUNG: a window Windows already takes as hung is not waited on.
        said = ctypes.windll.user32.SendMessageTimeoutW(
            ctypes.c_void_p(self.handle), 0, 0, 0, 0x0002, int(STILL_SECONDS * 1000),
            ctypes.byref(result))
        return bool(said) and time.perf_counter() - began <= STILL_SECONDS

    def __enter__(self) -> "_Watch":
        self._thread = threading.Thread(target=self._loop, name="window-watch", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self._done.set()

    def _loop(self) -> None:
        while not self._done.is_set():
            if not self.answers():
                if not self._done.is_set():
                    self.still.set()
                return
            self._done.wait(self.EVERY)


class WindowTextReader:
    """A UI Automation client, kept alive between readings.

    Created on its own thread in the multi-threaded apartment. Both halves of
    that matter: COM decides a thread's apartment the first time anything
    initialises it, and a cross-process UI Automation call from a
    single-threaded apartment with no message pump returns an empty element
    rather than failing - which looks exactly like an application that
    exposes nothing.
    """

    #: How many elements a reading visits, whatever the window holds. A page
    #: with nine thousand is not going to be read this way whatever the
    #: limit is; the cap is there so that meeting one costs a fixed amount -
    #: and VISITED, not only read: a FindAll visited them all (module
    #: docstring).
    WALK_AT_MOST = 400

    #: And for how long, at most: an application slow to answer is asked
    #: no more once this has passed - what was found by then is the reading.
    READ_SECONDS = 0.5

    #: Enough text to have found the content, past which the cheaper route
    #: has clearly worked and the walk is not worth trying.
    ENOUGH = 200

    def __init__(self) -> None:
        self._asked = threading.local()
        self.last_error: str = ""
        self._automation: Any = None
        self._uia: Any = None
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._started = False
        self._cache: Any = None
        #: Programs seen standing still while read (module docstring): how
        #: many readings saw it, and those read within bounds from then on.
        self._seen_still: Dict[str, int] = {}
        #: Each with when it was seen so - over STILL_DAYS ago and it is
        #: asked again, the agent running all that time or not.
        self._still_since: Dict[str, datetime] = {}
        self._remembered_in: Optional[Path] = None
        #: Pages slow to say what is in view (SLOW_IN_VIEW_PROGRAMS): (program, page) - read by OCR from then on, till
        #: the agent starts again.
        self._slow_in_view: Dict[tuple, float] = {}
        #: Pages longer than PAGE_TEXT_AT_MOST: (program, page) -> their first PAGE_TEXT_AT_MOST characters, asked once.
        self._big_pages: "collections.OrderedDict[tuple, str]" = collections.OrderedDict()

    @property
    def stands_still(self) -> Set[str]:
        """The programs read within bounds now: seen standing still in the
        last STILL_DAYS."""
        since = datetime.now(timezone.utc) - timedelta(days=STILL_DAYS)
        return {program for program, when in self._still_since.items() if when >= since}

    # -- programs that stand still while read ---------------------------------
    def remember_in(self, path: Path) -> None:
        """Keep the programs that stand still while read in `path` - the
        agent's own folder - and take back those kept there before."""
        import json

        self._remembered_in = Path(path)
        try:
            kept = json.loads(self._remembered_in.read_text(encoding="utf-8"))
            for program, when in dict(kept.get("programs") or {}).items():
                try:
                    seen = datetime.fromisoformat(str(when))
                except (TypeError, ValueError):
                    continue
                if seen.tzinfo is None:
                    seen = seen.replace(tzinfo=timezone.utc)
                self._still_since[str(program).lower()] = seen
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    def _answered(self, program: str) -> None:
        """A reading of `program` in which its window answered throughout:
        the count of readings in a row that saw it stand still starts again."""
        self._seen_still.pop((program or "").lower(), None)

    def _stood_still(self, program: str) -> None:
        """A reading of `program` saw its window stand still."""
        program = (program or "").lower()
        if not program or program in self.stands_still:
            return
        self._seen_still[program] = self._seen_still.get(program, 0) + 1
        if self._seen_still[program] < STILL_READINGS:
            return
        now = datetime.now(timezone.utc)
        self._still_since[program] = now
        self._seen_still.pop(program, None)
        log.info("%s stands still while its windows are read: read within bounds for %d days",
                 program, STILL_DAYS)
        if self._remembered_in is None:
            return
        import json

        try:
            try:
                kept = json.loads(self._remembered_in.read_text(encoding="utf-8"))
                programs = dict(kept.get("programs") or {})
            except (OSError, ValueError, AttributeError):
                programs = {}
            programs[program] = now.isoformat(timespec="seconds")
            self._remembered_in.parent.mkdir(parents=True, exist_ok=True)
            self._remembered_in.write_text(json.dumps({"programs": programs}, indent=1),
                                           encoding="utf-8")
        except OSError:                              # pragma: no cover - kept for this run
            log.debug("could not keep the programs that stand still", exc_info=True)

    # -- availability -------------------------------------------------------
    @property
    def available(self) -> bool:
        if sys.platform != "win32":
            return False
        self._start()
        self._ready.wait(timeout=10)
        return self._automation is not None

    def _start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
        threading.Thread(target=self._be_a_client, name="uia-client",
                         daemon=True).start()

    #: How often UI Automation is made again, letting go of what it kept (seconds).
    FRESH_EVERY = 1800

    def _be_a_client(self) -> None:
        """Hold the client open on this thread for as long as the agent runs.

        Creating one per reading would mean initialising COM, loading the
        type library and building a proxy every few seconds, and would lose
        the cache the automation object keeps about the applications it has
        already talked to.
        """
        try:
            # Chosen before comtypes is imported anywhere on this thread: it
            # initialises COM on import and reads this to pick the apartment.
            sys.coinit_flags = 0                  # COINIT_MULTITHREADED
            import comtypes.client

            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as uia

            self._uia = uia
            self._automation = comtypes.client.CreateObject(
                uia.CUIAutomation, interface=uia.IUIAutomation)
        except Exception as exc:
            self.last_error = f"UI Automation is unavailable: {exc}"[:200]
            log.info("window text reading is not available: %s", exc)
        finally:
            self._ready.set()
        # The object lives as long as this thread's apartment does - MADE AGAIN NOW AND THEN (the user, 2026-11-20:
        # memory outside Python - "这3个要改"): UI Automation keeps what it learned of every window and program it has
        # talked to, for good; a fresh one every FRESH_EVERY seconds lets that go (the first reading after it a little
        # slower, as at the start).
        while True:
            time.sleep(self.FRESH_EVERY)
            if self._automation is None:
                continue
            try:
                fresh = comtypes.client.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
                self._automation, self._cache = fresh, None
                import gc
                gc.collect()                         # the old one's elements and proxies let go of now
            except Exception:
                log.debug("UI Automation could not be made again; the one there is kept", exc_info=True)

    # -- reading ------------------------------------------------------------
    def read(self, handle: int, program: str = "", visible: bool = False, page: str = "") -> Optional[WindowText]:
        """Everything that window will say about what it is showing.
        `program` - its executable's name - is what is remembered when it
        stands still while read (module docstring). `visible`: only what is
        in view of a document (module docstring) - the listener's reading.
        `page`: the window's title, by which a page slow to say what is in
        view is known again (SLOW_IN_VIEW_PROGRAMS)."""
        if not self.available or not handle:
            return None
        key = ((program or "").strip().lower(), BROWSER_SUFFIX.sub("", page or "").strip())
        self._asked.page = key if key[0] in SLOW_IN_VIEW_PROGRAMS and key[1] else None
        kept = self._big_pages.get(key) if self._asked.page is not None else None
        if kept is not None:
            # A LONG PAGE ALREADY KEPT (PAGE_TEXT_AT_MOST): nothing asked of the browser - not even where its documents
            # are, which on a 2,000,000-character page held Chrome still 0.3-0.4 s a reading (2026-12-22, measured).
            self._big_pages.move_to_end(key)
            self._asked.page = None
            got = WindowText(handle=int(handle), text="" if visible else kept, how="kept", elements=0,
                             milliseconds=0.0)
            if visible:
                got.whole, got.ocr_wanted = kept, True
            return got
        self._asked.visible = bool(visible) and not whole_text_only(program)
        self._asked.ocr = False
        self._asked.big_given = False
        self._asked.wholes = []
        self._asked.phases = {}
        try:
            got = self._read(handle, program)
            if got is not None and visible:
                whole = self._tidied(self._asked.wholes)
                got.whole = whole if len(whole) > len(got.text or "") else ""
            if got is not None:
                got.phases = dict(self._asked.phases)
                got.ocr_wanted = bool(visible and self._asked.ocr)
            return got
        finally:
            self._asked.visible = False
            self._asked.ocr = False
            self._asked.big_given = False
            self._asked.page = None
            self._asked.wholes = []
            self._asked.phases = {}

    def _timed(self, part: str, began: float) -> None:
        """The milliseconds since `began` added to this reading's `part` (`WindowText.phases`)."""
        phases = getattr(self._asked, "phases", None)
        if phases is not None:
            phases[part] = phases.get(part, 0.0) + (time.perf_counter() - began) * 1000

    def _route(self, route: str) -> None:
        phases = getattr(self._asked, "phases", None)
        if phases is not None:
            phases["route"] = route

    def _read(self, handle: int, program: str) -> Optional[WindowText]:
        began = time.perf_counter()
        got = WindowText(handle=int(handle))
        try:
            element = self._automation.ElementFromHandle(handle)
        except Exception as exc:
            self.last_error = str(exc)[:200]
            return None
        # A BROWSER: ITS PAGE'S DOCUMENT TEXT AND NOTHING MORE (the user, 2026-12-04: "浏览器里文字很少的页面...不再走整窗口
        # 遍历...可以的"): a game, a video or a drawing on a canvas has little text, and walking the window for more took
        # six to nine seconds a reading, every five - the browser kept answering the whole time, and slowed. Little text
        # found is little text kept.
        if _a_browser(program):
            self._route("browser")
            watch = _Watch(handle)
            if not watch.answers():
                body, how, elements = "", "nothing", 0          # busy of its own accord: not asked now
            else:
                with watch:
                    body, how, elements = self._ask_a_browser(element, watch.still.is_set)
        # A window holding a long list of the old kind, or of a program seen
        # standing still while read, is walked within bounds; any other is
        # asked as it always was, watched (module docstring).
        elif (program or "").lower() in self.stands_still:
            self._route("within bounds, seen standing still")
            body, how, elements = self._ask_bounded(element)
        elif has_a_long_list(handle):
            self._route("within bounds, a long list")
            body, how, elements = self._ask_bounded(element)
        else:
            watch = _Watch(handle)
            if not watch.answers():
                self._route("within bounds, busy before")
                body, how, elements = self._ask_bounded(element)   # busy of its own accord
            else:
                self._route("as always")
                with watch:
                    body, how, elements = self._ask_the_window(element, watch.still.is_set)
                if watch.still.is_set():
                    self._route("as always, stood still")
                    self._stood_still(program)
                else:
                    self._answered(program)
        got.text, got.how, got.elements = body, how, elements
        got.milliseconds = (time.perf_counter() - began) * 1000
        return got

    def wechat_frame(self, handle: int) -> Optional[tuple]:
        """WeChat's conversation in front, message by message: the window's
        picture, then its message list's items and the conversation's name
        from Automation (`wechat_items.py`). None when the window has no
        message list - an older WeChat, or a page that is not a chat - and
        the window is read as any other.

        Asked in physical pixels, the picture's: this thread is made DPI
        aware for the asking, and put back after (measured 2026-10-26: not
        aware, Automation answered in pixels scaled by 1.75).
        """
        if not self.available or not handle:
            return None
        user32 = ctypes.windll.user32
        try:
            before = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            before = None
        try:
            found = self._wechat_frame(handle)
            for pause in WECHAT_NAME_WAITS:
                if found is None or found[1].get("layout_reason") != "chat_header_not_readable":
                    break
                time.sleep(pause)
                # Only of the window in front: the picture is of the screen, and says whose
                # each message is.
                if int(user32.GetForegroundWindow() or 0) != int(handle):
                    break
                again = self._wechat_frame(handle)
                if again is None:
                    break
                found = again
            return found
        except Exception as exc:
            self.last_error = f"WeChat's messages could not be read: {exc}"[:200]
            return None
        finally:
            if before:
                user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))

    def _wechat_frame(self, handle: int) -> Optional[tuple]:
        from ctypes import wintypes
        from PIL import ImageGrab

        from .wechat_items import parse_wechat_items

        frame = wintypes.RECT()
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(
                wintypes.HWND(handle), 9, ctypes.byref(frame), ctypes.sizeof(frame)) != 0:
            return None
        origin = (frame.left, frame.top)
        # The picture first: what Automation then says is checked against it.
        picture = ImageGrab.grab(bbox=(frame.left, frame.top, frame.right, frame.bottom),
                                 all_screens=True)
        element = self._automation.ElementFromHandle(handle)

        def box(found: Any) -> tuple:
            r = found.CurrentBoundingRectangle
            return (r.left - origin[0], r.top - origin[1], r.right - r.left, r.bottom - r.top)

        chat = element.FindFirst(_DESCENDANTS, self._automation.CreatePropertyCondition(
            _AUTOMATION_ID_PROPERTY, "chat_message_list"))
        if not chat:
            return None
        items = []
        listed = chat.FindAll(_CHILDREN, self._automation.CreatePropertyCondition(
            _CONTROL_TYPE_PROPERTY, _LIST_ITEM))
        for index in range(min(listed.Length, 200)):
            item = listed.GetElement(index)
            if self._is_hidden(item) or self._is_a_password(item):
                continue
            items.append({"text": item.CurrentName or "", "box": box(item)})
        headers = self._wechat_headers(element, origin)
        capture = parse_wechat_items(picture, box(chat), items, headers)
        text = "\n".join(item["text"].strip() for item in items if item["text"].strip())
        # The picture too: the senders' names in a group are read from it (wechat_names.py).
        return text, capture, len(items), picture

    def _wechat_headers(self, element: Any, origin: tuple) -> List[Dict[str, Any]]:
        """The conversation's name label(s) - among ALL the window's texts, not the first 40 (measured
        2026-11-14: a panel open right of the chat put 39 texts ahead of it in the window's order, the
        name the 41st - unread, so every message's sender and the chat itself went unknown, 80% of
        readings at one window size). Their id, name and place fetched in one call; the input box
        never asked."""
        condition = self._automation.CreatePropertyCondition(_CONTROL_TYPE_PROPERTY, _TEXT)
        headers: List[Dict[str, Any]] = []

        def keep(ident: str, name: str, rect: Any) -> None:
            # Its id is a path ending in this.
            if (ident or "").endswith(WECHAT_NAME_ID):
                headers.append({"text": name or "", "box": (rect.left - origin[0], rect.top - origin[1],
                                                            rect.right - rect.left, rect.bottom - rect.top)})
        try:
            request = self._automation.CreateCacheRequest()
            for prop in (_AUTOMATION_ID_PROPERTY, _NAME_PROPERTY, _BOUNDING_RECTANGLE_PROPERTY):
                request.AddProperty(prop)
            texts = element.FindAllBuildCache(_DESCENDANTS, condition, request)
            for index in range(min(texts.Length, WECHAT_TEXTS_AT_MOST)):
                label = texts.GetElement(index)
                keep(label.CachedAutomationId, label.CachedName, label.CachedBoundingRectangle)
            return headers
        except Exception:
            log.debug("WeChat's texts could not be fetched at once: asked one by one", exc_info=True)
        headers = []
        texts = element.FindAll(_DESCENDANTS, condition)
        for index in range(min(texts.Length, WECHAT_TEXTS_AT_MOST)):
            label = texts.GetElement(index)
            keep(label.CurrentAutomationId, label.CurrentName, label.CurrentBoundingRectangle)
        return headers

    def _ask_the_window(self, element: Any,
                        still: Callable[[], bool] = lambda: False) -> tuple:
        """The window asked the ordinary way; once `still` says it has stood
        still, the rest within bounds (module docstring)."""
        began = time.perf_counter()
        body = self._text_of(element)
        self._timed("its own text", began)
        if len(body.strip()) >= self.ENOUGH:
            return body, "window", 1
        for control, label in ((_DOCUMENT, "document"), (_EDIT, "edit"),
                               (_TEXT, "text")):
            if still():
                return self._rest_bounded(element, body)
            began = time.perf_counter()
            found, count = self._of_type(element, control, still)
            self._timed(f"each {label}", began)
            if len(found.strip()) > len(body.strip()):
                body, how, elements = found, f"{label}", count
                if len(body.strip()) >= self.ENOUGH:
                    return body, how, elements
        if len(body.strip()) >= self.ENOUGH:
            return body, "pattern", 1
        if still():
            return self._rest_bounded(element, body)
        began = time.perf_counter()
        walked, count = self._walk(element, still)
        self._timed("the walk", began)
        if len(walked.strip()) > len(body.strip()):
            return walked, "walk", count
        return body, "pattern" if body.strip() else "nothing", 1

    def _ask_a_browser(self, element: Any, still: Callable[[], bool] = lambda: False) -> tuple:
        """A browser's window: its own text, else its pages' documents - never a walk of the window (`_read`)."""
        body = self._text_of(element)
        if len(body.strip()) >= self.ENOUGH or still():
            return body, "window" if body.strip() else "nothing", 1
        found, count = self._of_type(element, _DOCUMENT, still)
        if len(found.strip()) > len(body.strip()):
            return found, "document", count
        return body, "pattern" if body.strip() else "nothing", 1

    def _rest_bounded(self, element: Any, body: str) -> tuple:
        """The rest of a reading within bounds - what was found before, if it is more."""
        bounded = self._ask_bounded(element)
        if len(bounded[0].strip()) >= len(body.strip()):
            return bounded
        return body, "pattern" if body.strip() else "nothing", 1

    def _of_type(self, element: Any, control: int,
                 still: Callable[[], bool] = lambda: False) -> tuple:
        """The text of every document-shaped element inside this window."""
        try:
            condition = self._automation.CreatePropertyCondition(
                _CONTROL_TYPE_PROPERTY, control)
            began = time.perf_counter()
            found = element.FindAll(_DESCENDANTS, condition)
            self._timed("of which FindAll", began)
        except Exception:
            return "", 0
        pieces: List[str] = []
        for index in range(min(found.Length, 40)):
            if still():
                break
            try:
                child = found.GetElement(index)
                if self._is_a_password(child) or self._is_hidden(child):
                    continue
                pieces.append(self._text_of(child))
            except Exception:
                continue
        return self._tidied(pieces), found.Length

    def _walk(self, element: Any, still: Callable[[], bool] = lambda: False) -> tuple:
        """Every descendant's name, for windows that expose no text at all.

        A file manager is the case: its list of files is a hundred names and
        not one text pattern between them.
        """
        try:
            began = time.perf_counter()
            found = element.FindAll(_DESCENDANTS,
                                    self._automation.CreateTrueCondition())
            self._timed("of which FindAll", began)
        except Exception:
            return "", 0
        pieces: List[str] = []
        for index in range(min(found.Length, self.WALK_AT_MOST)):
            if still():
                break
            try:
                child = found.GetElement(index)
                if self._is_a_password(child) or self._is_hidden(child):
                    continue
                pieces.append(self._text_of(child) or (child.CurrentName or ""))
            except Exception:
                continue
        return self._tidied(pieces), found.Length

    def _ask_bounded(self, element: Any) -> tuple:
        """The window's own text; else, from one bounded walk (`_visit`),
        its documents, edits or texts - the first kind with enough - else
        every name the walk met. A file manager is the case for the names:
        its list of files is a hundred names and not one text pattern
        between them."""
        began = time.perf_counter()
        body = self._text_of(element)
        self._timed("its own text", began)
        if len(body.strip()) >= self.ENOUGH:
            return body, "window", 1
        began = time.perf_counter()
        visited = self._visit(element)
        self._timed("the bounded walk", began)
        shown = [one for one in visited
                 if not self._cached(one, _IS_PASSWORD_PROPERTY)
                 and not self._cached(one, _IS_OFFSCREEN_PROPERTY)]
        # EACH ELEMENT'S TEXT ASKED ONCE A READING (the user, 2026-12-06: "一起改"): a document asked among the documents
        # was asked again among all the walk met - a WeChat article's page, 0.9 s each time, twice a reading.
        said: Dict[int, str] = {}

        def text_once(one: Any) -> str:
            if id(one) not in said:
                said[id(one)] = self._cached_text(one)
            return said[id(one)]
        for control, label in ((_DOCUMENT, "document"), (_EDIT, "edit"),
                               (_TEXT, "text")):
            of_type = [one for one in shown
                       if self._cached(one, _CONTROL_TYPE_PROPERTY) == control][:40]
            began = time.perf_counter()
            found = self._tidied([text_once(one) for one in of_type])
            self._timed(f"texts of each {label}", began)
            if len(found.strip()) > len(body.strip()):
                body = found
                if len(body.strip()) >= self.ENOUGH:
                    return body, label, len(of_type)
        began = time.perf_counter()
        walked = self._tidied([text_once(one)
                               or str(self._cached(one, _NAME_PROPERTY) or "")
                               for one in shown])
        self._timed("texts of all it met", began)
        if len(walked.strip()) > len(body.strip()):
            return walked, "walk", len(visited)
        return body, "pattern" if body.strip() else "nothing", 1

    def _visit(self, root: Any) -> List[Any]:
        """The elements under `root`, in the order the window shows them -
        AT MOST WALK_AT_MOST, for at most READ_SECONDS - each fetched with
        what is asked of it (`_CACHED`). A part not on the screen is not
        gone into: a tab behind the one shown, rows scrolled away."""
        try:
            if self._cache is None:
                cache = self._automation.CreateCacheRequest()
                for one in _CACHED:
                    cache.AddProperty(one)
                self._cache = cache
            walker = self._automation.ControlViewWalker
            first = walker.GetFirstChildElementBuildCache(root, self._cache)
        except Exception:
            return []
        deadline = time.monotonic() + self.READ_SECONDS
        visited: List[Any] = []
        waiting = [first] if first else []
        while waiting and len(visited) < self.WALK_AT_MOST and time.monotonic() < deadline:
            element = waiting.pop()
            visited.append(element)
            try:
                after = walker.GetNextSiblingElementBuildCache(element, self._cache)
            except Exception:
                after = None
            if after:
                waiting.append(after)
            if self._cached(element, _IS_OFFSCREEN_PROPERTY):
                continue
            try:
                inside = walker.GetFirstChildElementBuildCache(element, self._cache)
            except Exception:
                inside = None
            if inside:
                waiting.append(inside)          # taken first: what is inside comes next
        return visited

    @staticmethod
    def _cached(element: Any, which: int) -> Any:
        """A property fetched with the element (`_CACHED`); None if not."""
        try:
            return element.GetCachedPropertyValue(which)
        except Exception:
            return None

    def _cached_text(self, element: Any) -> str:
        """Its text - asked only of an element that has a text to give - or
        its value, fetched with it."""
        if self._cached(element, _HAS_TEXT_PATTERN):
            said = self._text_of(element)
            if said:
                return said
        if self._cached(element, _HAS_VALUE_PATTERN):
            return str(self._cached(element, _VALUE_PROPERTY) or "")
        return ""

    def _text_of(self, element: Any) -> str:
        phases = getattr(self._asked, "phases", None)
        if phases is not None:
            phases["texts asked"] = phases.get("texts asked", 0) + 1
        for pattern_id, interface in (
                (10014, "IUIAutomationTextPattern"),
                (10002, "IUIAutomationValuePattern")):
            try:
                pattern = element.GetCurrentPattern(pattern_id)
                if not pattern:
                    continue
                typed = pattern.QueryInterface(getattr(self._uia, interface))
                if pattern_id == 10014:
                    page = getattr(self._asked, "page", None)
                    if page is None:
                        whole = typed.DocumentRange.GetText(-1) or ""
                    elif page in self._big_pages:
                        # Asked once (PAGE_TEXT_AT_MOST) - and given once a reading, not again for each of its documents.
                        whole = "" if getattr(self._asked, "big_given", False) else self._big_pages[page]
                        self._asked.big_given = True
                        self._big_pages.move_to_end(page)
                    else:
                        whole = typed.DocumentRange.GetText(PAGE_TEXT_AT_MOST) or ""
                        if len(whole) >= PAGE_TEXT_AT_MOST:
                            self._big_pages[page] = whole
                            self._asked.big_given = True
                            while len(self._big_pages) > BIG_PAGES_KEPT:
                                self._big_pages.popitem(last=False)
                            self._slow_page(None, f"is longer than {PAGE_TEXT_AT_MOST:,} characters (its first kept, "
                                                  f"not asked again)")
                    if getattr(self._asked, "visible", False):
                        if page is not None and page in self._slow_in_view:
                            # NOT ASKED AGAIN, READ BY OCR (SLOW_IN_VIEW_PROGRAMS): its whole kept apart, as below.
                            self._asked.wholes.append(whole)
                            self._asked.ocr = True
                            return ""
                        began = time.perf_counter()
                        shown = self._in_view(typed)
                        self._timed("of which what is in view", began)
                        if shown is not None:
                            self._asked.wholes.append(whole)        # kept apart (`WindowText.whole`)
                            return shown
                        if page is not None:
                            # Asked and not answered: by OCR, this reading too.
                            self._slow_page(None, "could not say what is in view")
                            self._asked.wholes.append(whole)
                            self._asked.ocr = True
                            return ""
                    return whole
                return typed.CurrentValue or ""
            except Exception:
                continue
        return ""

    #: More visible ranges than this and the document is read whole: a performance guard, each
    #: range is a question of its own (149 took 59 ms on Firefox).
    RANGES_AT_MOST = 2000

    def _in_view(self, pattern: Any) -> Optional[str]:
        """The text of a document that is in view (module docstring): its visible ranges, joined
        where they touch, a new line where they do not. None when the pattern cannot say."""
        try:
            # Where its time goes, a part each (`WindowText.phases`; the user, 2026-12-06: a WeChat article's in view took
            # 63 s - "你这个可以先加。我要弄清楚情况"): asking which ranges are in view, how many, reading them one by one.
            began = time.perf_counter()
            ranges = pattern.GetVisibleRanges()
            count = int(ranges.Length)
            self._timed("of which asking which ranges are in view", began)
            phases = getattr(self._asked, "phases", None)
            if phases is not None:
                phases["ranges in view"] = phases.get("ranges in view", 0) + count
            if count > self.RANGES_AT_MOST:
                return None
            reading = time.perf_counter()
            try:
                return self._ranges_joined(ranges, count)
            finally:
                self._timed("of which reading each range", reading)
                # SLOW IN ALL, ASKING AND READING THE RANGES (2026-12-22, measured: a page asked in 0.3 s whose sixty
                # ranges took 0.8 s more to read was asked every reading).
                self._slow_page(time.perf_counter() - began)
        except Exception:
            return None

    def _slow_page(self, took: Optional[float], why: str = "") -> None:
        """A page of Edge's or Chrome's that took SLOW_IN_VIEW_SECONDS or more to say which of its ranges are in view -
        or (`took` None) `why` it is not asked: read by OCR from the next reading on (SLOW_IN_VIEW_PROGRAMS)."""
        page = getattr(self._asked, "page", None)
        if page is None or (took is not None and took < SLOW_IN_VIEW_SECONDS):
            return
        if page not in self._slow_in_view:
            log.info("a page of %s %s: what is in view read by OCR from now on", page[0],
                     why or f"took {took:.1f} s to say what is in view")
        self._slow_in_view[page] = time.time()
        while len(self._slow_in_view) > SLOW_IN_VIEW_PAGES:
            self._slow_in_view.pop(min(self._slow_in_view, key=self._slow_in_view.get))

    def _ranges_joined(self, ranges: Any, count: int) -> str:
        """The ranges' texts, joined where they touch, a new line where they do not (`_in_view`)."""
        pieces: List[str] = []
        before = None
        for index in range(count):
            one = ranges.GetElement(index)
            text = one.GetText(-1) or ""
            if before is not None and pieces:
                try:
                    touching = before.CompareEndpoints(1, one, 0) == 0      # its end, this start
                except Exception:
                    touching = False
                if not touching and not pieces[-1].endswith((chr(10), chr(13))):
                    pieces.append(chr(10))
            pieces.append(text)
            before = one
        return "".join(pieces)

    @staticmethod
    def _tidied(pieces: List[str]) -> str:
        """The same text without the parts that are not text.

        Placeholders standing in for images, and lines repeated exactly - a
        list control commonly reports one label once per column.
        """
        kept: List[str] = []
        seen = set()
        for piece in pieces:
            line = (piece or "").replace(_PLACEHOLDER, " ").strip()
            if not line or line in seen:
                continue
            seen.add(line)
            kept.append(line)
        return "\n".join(kept)

    @staticmethod
    def _is_hidden(element: Any) -> bool:
        """In the tree, but not on the screen.

        A browser tab open behind the one being read is the case this exists
        for, and it is the difference between recording what the user is
        looking at and recording everything they have open.
        """
        try:
            return bool(element.GetCurrentPropertyValue(_IS_OFFSCREEN_PROPERTY))
        except Exception:
            return False

    @staticmethod
    def _is_a_password(element: Any) -> bool:
        """A password box says so, and is never read.

        The one piece of the tree that must not be recorded even when
        everything else is, and the only one the platform labels for us.
        """
        try:
            return bool(element.GetCurrentPropertyValue(_IS_PASSWORD_PROPERTY))
        except Exception:
            return False


#: Win32 lists, and the message that asks each how many items it holds.
_LIST_COUNTS = (("SysListView32", 0x1004),      # LVM_GETITEMCOUNT
                ("SysTreeView32", 0x1105),      # TVM_GETCOUNT
                ("ListBox", 0x018B),            # LB_GETCOUNT
                ("ComboLBox", 0x018B))
#: More items than this in one of them, and the window is read within bounds.
LONG_LIST = 300


def has_a_long_list(handle: int) -> bool:
    """Whether the window holds a Win32 list of more than LONG_LIST items
    (module docstring) - each list asked once, and one that does not answer
    at once taken as long."""
    if sys.platform != "win32" or not handle:
        return False
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = [False]

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(child, _param):
        name = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(child, name, 128)
        for kind, message in _LIST_COUNTS:
            if kind in name.value and user32.IsWindowVisible(child):
                count = ctypes.c_size_t()
                # SMTO_ABORTIFHUNG | SMTO_BLOCK, a fifth of a second at most.
                # A list that does not answer one question in that time is
                # taken as long: asked item by item it would be worse
                # (measured on Bitvise's file browser, busy).
                if not user32.SendMessageTimeoutW(child, message, 0, 0, 0x0003, 200,
                                                  ctypes.byref(count)) \
                        or int(count.value) > LONG_LIST:
                    found[0] = True
                    return False
        return True
    try:
        user32.EnumChildWindows(wintypes.HWND(handle), each, 0)
    except Exception:                                # pragma: no cover
        return False
    return found[0]


# ---------------------------------------------------------------------------
# The window in front
# ---------------------------------------------------------------------------
def front_window() -> tuple:
    """Handle, title and process id of whatever is in front."""
    if sys.platform != "win32":
        return 0, "", 0
    user32 = ctypes.windll.user32
    handle = user32.GetForegroundWindow()
    if not handle:
        return 0, "", 0
    length = user32.GetWindowTextLengthW(handle)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(handle, buffer, length + 1)
    pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    return int(handle), buffer.value, int(pid.value)


#: A GAME IN FRONT: ITS TITLE, NOTHING READ (the user, 2026-12-04: "有可能用户真的打开游戏了，也要面向游戏的优化。比如就读个窗口
#: 就行了"): a game draws itself and says nothing to the accessibility interface worth reading, and asking it every five
#: seconds costs it frames. Known by its engine's window class or by where it is installed - a game in a browser is
#: a page like any other ("浏览器游戏不用按照游戏模式来"), read as a browser's page is (`_ask_a_browser`).
GAME_WINDOW_CLASSES = ("UnityWndClass", "UnrealWindow", "LaunchUnrealUWindowsClient", "SDL_app", "GLFW30", "Valve001",
                       "CryENGINE", "LWJGL", "Godot_Engine", "GameMaker", "SFML_Window", "GxWindowClass", "RiotWindowClass",
                       "TankWindowClass", "OgreD3D11Wnd", "Respawn001")
GAME_FOLDERS = re.compile(r"[\\/](steamapps|epic games|riot games|gog galaxy[\\/]games|wegameapps|battle\.net|xboxgames"
                          r"|hoyoplay|mihoyo|genshin impact|star rail|blizzard|ea games|ubisoft game launcher[\\/]games"
                          r"|minecraft)[\\/]", re.I)


def a_game_in_front(handle: int, pid: int, application: str, title: str) -> bool:
    """Whether the window in front is an installed game (GAME_WINDOW_CLASSES, GAME_FOLDERS) - never a browser."""
    if _a_browser(application):
        return False
    if sys.platform == "win32" and handle:
        try:
            buffer = ctypes.create_unicode_buffer(256)
            ctypes.windll.user32.GetClassNameW(int(handle), buffer, 256)
            if buffer.value in GAME_WINDOW_CLASSES:
                return True
        except Exception:
            pass
    try:
        import psutil
        return bool(GAME_FOLDERS.search(psutil.Process(pid).exe() or ""))
    except Exception:
        return False


_reader: Optional[WindowTextReader] = None
_reader_lock = threading.Lock()


def reader() -> WindowTextReader:
    """The one client, shared. Building one per reading loses its cache."""
    global _reader
    with _reader_lock:
        if _reader is None:
            _reader = WindowTextReader()
    return _reader


def text_in_front(visible: bool = False, allowed: Optional[Callable[[Any], bool]] = None) -> Optional[WindowText]:
    """What the window in front is showing, or nothing if it will not say. `visible`: of a
    document only what is in view (module docstring) - the listener's reading. `allowed`: asked
    of the window - its application, title, process and handle - BEFORE a word of it is read;
    None when it says no (the user, 2026-12-02: the agent's own panel in front was read whole,
    four to six seconds each time, before it was known to be its own and let go - every click in
    it waiting meanwhile: "读之前先拿到最前面窗口的进程号，是自己的窗口就不读" - "可以")."""
    handle, title, pid = front_window()
    if not handle:
        return None
    try:
        import psutil

        application = psutil.Process(pid).name()
    except Exception:
        application = ""
    if allowed is not None and not allowed(WindowText(application=application, title=title,
                                                      pid=pid, handle=int(handle))):
        return None
    got = None
    tried_as_a_chat = None
    if a_game_in_front(handle, pid, application, title):
        got = WindowText(handle=int(handle), text="", how="game", elements=0, milliseconds=0.0)
    elif a_video_page(application, title):
        got = WindowText(handle=int(handle), text="", how="video", elements=0, milliseconds=0.0)
    elif a_browser_popup(handle, application, title):
        got = WindowText(handle=int(handle), text="", how="popup", elements=0, milliseconds=0.0)
    elif _the_extension_reads(application, title):
        # A PAGE THE BROWSER'S EXTENSION SAYS WHAT IS IN VIEW OF (common/web_covered.py): its title, the window not
        # asked at all (the user, 2026-12-04: "改成先判断...就直接不读屏，只记标题" - "可以的") - asked first and let go
        # after, the browser paid for a reading nobody kept.
        got = WindowText(handle=int(handle), text="", how="extension", elements=0, milliseconds=0.0)
    elif is_wechat_application(application):
        # WeChat: its messages one by one, whose each is (wechat_items.py).
        began = time.perf_counter()
        found = reader().wechat_frame(handle)
        # Its picture and its search for a chat's message list, before a page that is no chat is read as any other:
        # not in the reading's milliseconds, said apart (`WindowText.phases`).
        tried_as_a_chat = (time.perf_counter() - began) * 1000
        if found is not None:
            text, capture, elements, picture = found
            got = WindowText(handle=int(handle), text=text, how="windows_wechat_messages",
                             elements=elements, capture_scope="visible_text_only",
                             wechat_capture=capture,
                             milliseconds=(time.perf_counter() - began) * 1000)
            got = _senders_named(got, picture)
    if got is None:
        got = reader().read(handle, application, visible=visible, page=title)
    if got is None:
        return None
    if tried_as_a_chat is not None and got.how != "windows_wechat_messages" \
            and isinstance(getattr(got, "phases", None), dict):
        got.phases["tried as a chat first"] = tried_as_a_chat
    got.title = title
    got.pid = pid
    got.application = application
    return got


def _senders_named(got: "WindowText", picture: Any) -> "WindowText":
    """WHO SAID EACH MESSAGE IN A GROUP (wechat_names.py): named at once by the avatars named before; when someone's
    name is still to be read from the picture, the reading waits for it, read by RapidOCR on the waiting room's
    thread (listener/providers/deferred_ocr.py) - never on this one: RapidOCR's first reading of a process is
    seconds (measured 2026-12-22: 9-14 s)."""
    from dataclasses import replace

    from . import rapid_ocr
    from .wechat_names import mark_and_kind, read_names, to_read
    capture = got.wechat_capture or {}
    try:
        waiting = to_read(capture) if picture is not None and rapid_ocr.available() else []
        if not waiting:
            mark_and_kind(capture)
            return got
    except Exception:
        log.debug("WeChat's senders could not be named", exc_info=True)
        return got

    def finish() -> "WindowText":
        took = time.perf_counter()
        try:
            read_names(picture, capture)
        except Exception:
            log.debug("WeChat's senders could not be read", exc_info=True)
            mark_and_kind(capture)
        return replace(got, finish=None, milliseconds=got.milliseconds + (time.perf_counter() - took) * 1000)

    got.captured_at = got.captured_at or datetime.now(timezone.utc).isoformat()
    got.finish = finish
    return got


__all__ = ["WindowText", "WindowTextReader", "front_window", "text_in_front",
           "reader"]
