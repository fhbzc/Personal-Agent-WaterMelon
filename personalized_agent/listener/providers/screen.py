"""What the window in front was showing (section 19.2).

Every other provider records that something happened: a file changed, a page
was visited, an application came to the front. None of them records *what was
in it*, and the difference is the difference between "you had Firefox open
for two hours" and "you spent two hours reading about X".

It also answers, for free, the question section 19 spends its length on.
Whether a file change was the user's doing or a program's is hard because the
filesystem does not say who. What is on the screen in front of somebody is
theirs by definition - an assistant reading a thousand files in the
background appears in no window at all.

It is on by default, which puts the weight on everything that narrows it.
Each of these is load-bearing:

- **Only the window in front**, and only while somebody is at the keyboard.
  A machine left alone still has a window in front of it
- **Never a password field.** The platform marks them and a marked element
  is skipped wherever it appears
- **Never a window on the excluded list**, matched against the application
  and the title both. That list matters more than any other in the Listener:
  a filename recorded by mistake is a filename, and a window recorded by
  mistake is everything that was in it
- **Only what changed.** The same page read twice is one record and then
  nothing, because nothing happened the second time
- **One switch turns it off**, and it is the first one to reach for.
"""

from __future__ import annotations

import collections
import hashlib
import copy
import logging
import re
import threading
import time
import types
from typing import Any, Dict, List, Optional, Tuple

from ...common.events.models import ListenerEvent, iso, new_id, parse_iso, utcnow
from ...common import web_covered
from ...common.titles import same_title
from ...platform_layer import get_platform
from ...platform_layer.base import attention_clock
from ...platform_layer.window_text import is_wechat_application
from ...version import names_the_agent, own_process
from ..core.provider import ListenerProvider, NotOnThisMachine, PluginManifest
from ..core.manager import STOPPING_GRACE_SECONDS
from . import fast_reading

log = logging.getLogger(__name__)

#: Programs a command line runs in. A coding assistant draws a banner when it starts -
#: its name, the model and the folder it was started in - and the terminal's title is
#: then the session's name, with no folder in it. The banner is on screen for a few
#: seconds, and a reading every few seconds misses it often; so a terminal is read again
#: the moment its title changes (PR #6, the user, 2026-11-03: "可以采纳").
TERMINAL_PROGRAMS = ("terminal", "powershell", "pwsh", "cmd", "conhost", "wezterm",
                     "alacritty", "iterm", "konsole", "mintty")
#: Browsers: a new title is a new page, and a new page is written at once (below).
BROWSER_PROGRAMS = ("chrome", "firefox", "msedge.exe", "microsoft edge", "brave", "opera",
                    "vivaldi", "safari", "chromium", "arc")


def is_a_browser(application: str) -> bool:
    program = str(application or "").lower()
    return "webview" not in program and any(name in program for name in BROWSER_PROGRAMS)


#: A program drawing a spinner or a star before a title is saying it is busy. The
#: assistant redraws it every second while it works, which is not a new title.
_LEADING_MARK = re.compile(r"^[^\w\u4e00-\u9fff]+")
#: At most this many extra readings a minute: a title that will not keep still is not
#: worth a core.
MOST_EXTRA_READINGS_A_MINUTE = 12
#: What is in view, kept with a reading whose whole page is kept apart - at most so much (a page's view: ~2,800).
MOST_IN_VIEW = 12000


#: ONLY WHAT CHANGED, TO THE SENTENCE (the user, 2026-12-02: "只留变化", no cap). What is new is found line by
#: line; a long line - a page's paragraph, a browser document read as one run - is compared in its sentences, so
#: one sentence changed in it is one sentence kept, not the whole of it again. A line shorter than this is one piece.
SEGMENT_FROM = 200
_SENTENCE_ENDS = re.compile(r"(?<=[.!?;])\s+|(?<=[\u3002\uff01\uff1f\uff1b])\s*")
_CLAUSE_ENDS = re.compile(r"(?<=[,:])\s+|(?<=[\uff0c\u3001\uff1a])\s*")
#: AND A PIECE STILL LONG, AT ITS GAPS (the user, 2026-12-04: "没标点的长行切得更细 ... 做"): a page read as one run with
#: no sentence marks - a video page's bar, its player, its title and its list in one line - is parted where two or more
#: spaces stand between its parts, so a player's clock changing in it is that part alone, not the whole run again.
_GAPS = re.compile(r"\s{2,}")
#: A PIECE THAT ONLY TICKED (the user, 2026-12-04: "只有数字，其它得一模一样才算不变" - "可以的"): its digits aside, the same
#: as a piece the window showed in its last reading and shows no longer - a player's "00:41" now "00:46", "25人正在看"
#: now "27人正在看". Gone from where it was is what tells a clock from a new message: "3点开会" then "5点开会" in a chat
#: are both still on the screen, and the second is new. IN A BROWSER ONLY (2026-12-04: "only web pages"): a number
#: changed in place in a sheet or a document is the user's own work, and every value of it is kept.
_DIGITS = re.compile(r"\d+")
#: NOT AN ONLINE SHEET OR DOCUMENT, THOUGH IN A BROWSER (the user, 2026-12-04: "这个可以的" - "可以让 agent 把这些在线文档的网址
#: 或标题排除在这条规则之外"): a window whose title names one of these editors keeps every value changed in it.
ONLINE_EDITORS = re.compile(
    r"Google (Sheets|Docs|Slides|表格|文档|幻灯片)|腾讯文档|Tencent Docs|飞书|Feishu|Lark|钉钉文档|石墨文档|Shimo|金山文档|WPS"
    r"|Notion|Airtable|Overleaf|Confluence|Quip|Coda|Smartsheet|Zoho (Sheet|Writer)|Excel( for the web| Online)?\b"
    r"|Word( for the web| Online)\b|PowerPoint( for the web| Online)\b|OneDrive|SharePoint|Office 365|Microsoft 365"
    r"|iCloud (Numbers|Pages)|Dropbox Paper", re.I)


def _ticks_here(reading: Any) -> bool:
    """A window where only digits changed is taken for ticking: a browser's, not an online sheet's or document's."""
    return is_a_browser(getattr(reading, "application", "")) and not ONLINE_EDITORS.search(str(getattr(reading, "title", "") or ""))


def _digits_aside(piece: str) -> str:
    return _DIGITS.sub("#", piece)
#: Where pieces of one line were left out (seen before), the line says so.
LEFT_OUT = "\u2026"
#: NO REGULAR CUT (the user, 2026-12-02: "上限字数截断...统一删掉"): what is in view and new is kept whole; this is
#: only a safety bound against a runaway window, far above a sitting's text (`listener_screen_max_chars`).
SAFETY_BOUND = 40000


def segments(line: str) -> List[str]:
    """A line in the pieces it is compared in: itself when short, else its sentences, and a sentence that is
    still long in its clauses (SEGMENT_FROM)."""
    line = line.strip()
    if len(line) < SEGMENT_FROM:
        return [line] if line else []
    out: List[str] = []
    for sentence in _SENTENCE_ENDS.split(line):
        sentence = sentence.strip()
        if not sentence:
            continue
        parts = ([one.strip() for one in _CLAUSE_ENDS.split(sentence) if one.strip()]
                 if len(sentence) > 2 * SEGMENT_FROM else [sentence])
        for part in parts:
            if len(part) > SEGMENT_FROM:
                out.extend(one.strip() for one in _GAPS.split(part) if one.strip())
            else:
                out.append(part)
    return out or [line]


def pieces_of(text: str, worth: int) -> List[Tuple[int, int, int, str]]:
    """Every piece of a reading: (its line, its place in the line, how many the line has, the piece)."""
    out = []
    lines = [line.strip() for line in (text or "").splitlines()]
    for number, line in enumerate(one for one in lines if len(one) >= worth):
        parts = segments(line)
        out.extend((number, place, len(parts), part) for place, part in enumerate(parts))
    return out


def put_together(kept: List[Tuple[int, int, int, str]]) -> str:
    """The pieces kept, back in their lines: next to each other as they were, LEFT_OUT where some between
    them, before or after them, were left out."""
    lines: List[str] = []
    words: List[str] = []
    line, last, of = None, -1, 0
    for number, place, count, part in kept:
        if number != line:
            if line is not None:
                lines.append(" ".join(words) + (f" {LEFT_OUT}" if last < of - 1 else ""))
            words, line, last, of = [], number, -1, count
            if place > 0:
                words.append(LEFT_OUT)
        elif place > last + 1:
            words.append(LEFT_OUT)
        words.append(part)
        last = place
    if line is not None:
        lines.append(" ".join(words) + (f" {LEFT_OUT}" if last < of - 1 else ""))
    return "\n".join(lines)


def a_new_title_in_a_terminal(before: Optional[Tuple[str, str]], application: str,
                              title: str) -> Tuple[bool, Tuple[str, str]]:
    """(whether a terminal has just shown a different title, and the title as kept) -
    compared without the spinner or star the assistant draws before it."""
    program = str(application or "").lower()
    kept = (program, _LEADING_MARK.sub("", str(title or "")).strip().lower())
    if not any(name in program for name in TERMINAL_PROGRAMS):
        return False, kept
    return before is not None and before != kept, kept


def _taken_at(reading: Any) -> Dict[str, Any]:
    """A reading whose words came later is of the moment its picture was
    taken (deferred_ocr.py); any other, of now."""
    when = parse_iso(getattr(reading, "captured_at", "") or "")
    return {"timestamp": when} if when is not None else {}


class ScreenProvider(ListenerProvider):
    provider_id = "screen"
    category = "screen"

    #: How many windows' contents are remembered for comparison. Enough for
    #: everything somebody has open; the oldest goes first.
    REMEMBERED = 40

    #: A line has to be this long to count as something that was read. Single
    #: words are buttons and labels, and a window full of them says nothing
    #: about what the user was doing.
    WORTH_A_LINE = 3

    #: How long a window keeps its place after the user leaves it. Coming
    #: back to a page after an hour and reading further is a new sitting;
    #: switching to another window and straight back is not.
    SAME_SITTING_SECONDS = 1800.0

    #: How much new text is worth an event of its own.
    #:
    #: Every other provider records something that happened once - a file
    #: changed, a window came to the front - and one event is the natural
    #: unit. Reading is not like that: it is continuous, and sampling it
    #: every few seconds turns one person reading one page into a hundred
    #: events, each a few lines, each needing a model to say what it was.
    #:
    #: Measured on one machine: 133 readings over eleven minutes produced 98
    #: events, about 535 an hour, against a data heartbeat that reads forty
    #: model-needing events a round. Gathered into sittings the same reading
    #: is a handful of events with the same words in them.
    ENOUGH_TO_REPORT = 1200

    #: How long a sitting is held before it is reported anyway.
    #:
    #: Somebody reading slowly, or watching something, would otherwise never
    #: reach the size above, and their afternoon would arrive in one lump
    #: when they finally switched windows.
    HOLD_AT_MOST_SECONDS = 180.0

    #: How often the window in front is asked after - its application and
    #: title alone, a fraction of a millisecond - so a window read often
    #: (fast_reading.py) is known within a second of coming to the front.
    FOCUS_CHECK_SECONDS = 1.0

    def __init__(self, config: Any, platform: Any = None, bus: Any = None) -> None:
        super().__init__()
        self.config = config
        self.platform = platform or get_platform()
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.bus = bus
        self._wake = threading.Event()
        self._unsubscribe = None
        self._front_application = ''
        self._front_title = ''
        self._was_fast = False
        self._typing = False
        self._next_read_at = 0.0
        self._last_read_started_at = None
        #: FAST SAMPLING (fast_reading.py): how often a window read often is
        #: looked at, and whether it is read.
        self._pace = fast_reading.Pace(config)
        self._wechat_visit = None
        #: WeChat's pictures waiting for their words (deferred_ocr.py), and
        #: readings taken in one at a time.
        self._later: Any = None
        self._taking = threading.RLock()
        #: PAGES READ BY OCR (page_ocr.py): their pictures waiting, the visit in front ((page, visit) or None), and
        #: each visit's sitting - what its pictures said, not yet written.
        self._pictured: Any = None
        self._ocr_visit: Optional[Tuple[tuple, str]] = None
        self._ocr_sittings: Dict[str, dict] = {}
        self._ocr_no_picture = 0
        self._seen: "collections.OrderedDict[int, Tuple[float, set, set]]" = \
            collections.OrderedDict()
        #: What has been read in the window in front and not yet reported:
        #: (handle, application, title, [lines], first seen at).
        self._gathering: Optional[dict] = None
        #: The page (window, and a browser's title) whose first reading was last written at once.
        self._first_told: Optional[tuple] = None
        self._readings = 0
        self._recorded = 0
        self._gathered = 0
        self._unchanged = 0
        self._skipped = 0
        self._ourselves = 0
        #: EACH SLOW READING, AND WHAT IT COST (the user, 2026-12-02: Society > Connections "很卡，好几秒的那种" - "改B":
        #: measured first; the agent's own panel was read four to six seconds at a time - no longer read since; then
        #: "可以加" for every other window): a reading slower than SLOW_READ_SAID_MS said in the log - the program's name,
        #: how long, how many elements, how it was read, never a word of what it showed - at most once in
        #: SLOW_READ_SAID_EVERY seconds, the slow ones since counted in.
        self._slow_reads: List[Tuple[Any, ...]] = []
        self._slow_said_at = 0.0
        self._milliseconds = 0.0
        #: Per application: each line it has shown, and the different pages
        #: (window and title) it was shown on - see `_furniture`.
        self._shown_on: Dict[str, "collections.OrderedDict[str, set]"] = {}
        self._furniture_dropped = 0
        #: Per page (application and title): fingerprints of the lines already
        #: recorded there - see `_without_the_furniture`.
        self._kept_on: "collections.OrderedDict[str, set]" = collections.OrderedDict()
        self._repeats_dropped = 0

    # -- lifecycle ----------------------------------------------------------
    def start(self) -> None:
        if not self._can_read():
            raise NotOnThisMachine(
                "this platform cannot read the contents of a window: "
                + (self._why_not() or "no accessibility interface"))
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._next_read_at = 0.0
        self._last_read_started_at = None
        self._was_fast = False
        self._pace.forget()
        if self.bus is not None and self._unsubscribe is None:
            self._unsubscribe = self.bus.subscribe('listener.application.focused', self._focus_changed)
        self._thread = threading.Thread(target=self._loop, name="listener-screen",
                                        daemon=True)
        self._thread.start()
        folder = self._pictures_folder()
        if folder is not None and folder.is_dir() and any(folder.glob("*.png")):
            self._pictures()          # what still waited when the agent closed, read now

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        if self._thread:
            self._thread.join(timeout=STOPPING_GRACE_SECONDS)
            self._thread = None
        if self._later is not None:
            # The pictures were never kept: what still waits goes with them.
            self._later.stop()
            self._later = None
        if self._pictured is not None:
            # Pages' pictures still waiting kept on disk, read when the agent starts again; what was read written.
            self._pictured.stop()
            self._pictured = None
        self._ocr_visit = None
        with self._taking:
            for visit in list(self._ocr_sittings):
                self._report_ocr(visit)
        # Whatever was being gathered is what the user was reading when the
        # agent was closed, which is the part of their day most likely to
        # matter to them.
        self.flush_what_is_gathered()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                delay = self._tick()
            except Exception as exc:       # one unreadable window is not fatal
                self.record_error(str(exc)[:200])
                delay = self._interval()
            self._wake.wait(delay)

    def _front(self) -> Any:
        """The window in front - its application, title and process - asked
        cheaply: no reading, no picture."""
        ask = getattr(self.platform.activity, 'get_active_window', None)
        if callable(ask):
            try:
                return ask()
            except Exception:
                return None
        return None

    def _tick(self) -> float:
        """One turn of the loop: which window is in front, and - a window
        read often - a look at it, read when it changed; any other window
        read at the ordinary interval."""
        requested = self._wake.is_set()
        self._wake.clear()
        now = time.monotonic()
        front = self._front()
        if front is not None:
            self._front_application = front.application or ''
            self._front_title = front.title or ''
        peek = getattr(self.platform.activity, 'peek_foreground_application', None)
        if callable(peek):
            self._front_application = peek() or self._front_application
            if front is None and self._front_application:
                # The application alone, where that is all that is asked.
                front = types.SimpleNamespace(application=self._front_application,
                                              title=self._front_title, pid=None)
        fast = (front is not None and self._allowed_front(front)
                and fast_reading.wanted(self.config, self._front_application, self._front_title))
        if not fast:
            if self._was_fast:
                self._pace.forget()
                self._wechat_visit = None
                # Back from a window read often: the ordinary interval from now.
                self._next_read_at = now + self._interval()
            self._was_fast = False
            if (self._a_terminal_just_changed(front, now)
                    or requested and self._last_read_started_at is None
                    or now >= self._next_read_at):
                self._last_read_started_at = now
                try:
                    self._look()
                finally:
                    self._next_read_at = now + self._interval()
            return max(0.1, min(self._next_read_at - time.monotonic(), self.FOCUS_CHECK_SECONDS))
        if not self._was_fast:
            self._pace.forget()
        self._was_fast = True
        # Only how long since a key was pressed - never which key.
        self._typing = self._recent_keyboard_input()
        picture = None
        image_of = getattr(self.platform.activity, 'front_window_image', None)
        # THE WINDOW IN FRONT ALONE: not in private mode, nor of a private window itself (2026-12-12).
        from ...common.privacy_folders import why_not_read, window_not_to_read
        if callable(image_of) and not why_not_read(self.config) and not window_not_to_read(
                self._front_application or "", self._front_title or "", self.config):
            try:
                picture = fast_reading.fingerprint(image_of())
            except Exception:
                picture = None
        changed = self._pace.looked(
            (self._front_application, self._front_title, getattr(front, 'pid', None)),
            picture, now)
        if self._pace.read_now(changed or requested, self._typing, now):
            self._last_read_started_at = now
            began = time.monotonic()
            try:
                self._look()
            finally:
                # Never overlapped: the next look is counted from the end.
                self._pace.took(now, time.monotonic() - began)
        return self._pace.interval(self._typing, time.monotonic())

    def _a_terminal_just_changed(self, front: Any, now: float) -> bool:
        """Whether to read now, between readings: a terminal's title changed."""
        if front is None or not bool(self.config.get("listener_screen_enabled", False)):
            return False
        try:
            changed, self._watched = a_new_title_in_a_terminal(
                getattr(self, "_watched", None), front.application, front.title)
        except Exception:
            return False
        if not changed:
            return False
        extra = getattr(self, "_extra", None)
        if extra is None:
            extra = self._extra = collections.deque()
        while extra and now - extra[0] > 60.0:
            extra.popleft()
        if len(extra) >= MOST_EXTRA_READINGS_A_MINUTE:
            return False
        extra.append(now)
        return True

    def _focus_changed(self, _topic, payload) -> None:
        self._front_application = payload.get('application') or ''
        if not is_wechat_application(self._front_application):
            self._wechat_visit = None
        # A window come to the front is looked at now - and, read often,
        # read if it changed.
        self._wake.set()

    def settings_changed(self) -> None:
        self._wake.set()

    #: EVERY 5 SECONDS, NOT A SETTING (the user, 2026-12-02: "默认值改成5秒。不要作为用户设置（删掉这个），就写死"): what
    #: is in view is what is kept, so a page scrolled past between two looks is a page not kept. A reading takes
    #: 0.1-0.3 s (median, 2026-11-25..12-02), and only what is new of it is kept.
    READ_EVERY_SECONDS = 5.0

    def _interval(self) -> float:
        if self._was_fast:
            return self._pace.interval(self._typing, time.monotonic())
        # Other windows keep this interval and their sittings.
        return self.READ_EVERY_SECONDS

    def _recent_keyboard_input(self) -> bool:
        if (not self.config.get('listener_enabled', True)
                or not self.config.get('listener_screen_enabled', True)):
            return False
        ask = getattr(self.platform.activity, 'seconds_since_keyboard_input', None)
        if not callable(ask):
            return False
        try:
            age = ask()
            return age is not None and 0 <= float(age) <= fast_reading.TYPING_SECONDS
        except Exception:
            return False

    # -- the reading --------------------------------------------------------
    def _look(self) -> None:
        from ...common.privacy_folders import recording
        if (not bool(self.config.get("listener_screen_enabled", True))
                or not recording(self.config)):
            self._gathering = None
            self._pace.forget()
            self._end_ocr_visit()
            return
        if not self._somebody_is_here():
            # Not read while away: what changed meanwhile is read on return.
            self._pace.forget()
            self._end_ocr_visit()
            return
        reading = self._read_the_front()
        if reading is None:
            # Failed/blocked/skipped reads are not proof of a quiet window.
            self._pace.forget()
            return
        self._front_application = reading.application or ''
        self._readings += 1
        self._milliseconds += reading.milliseconds
        if self._is_the_agent_itself(reading):
            self._ourselves += 1
            self._slow_read_said(reading, "the agent's own window")
            return
        self._slow_read_said(reading, reading.application or "")
        if self._excluded(reading.application, reading.title):
            self._skipped += 1
            return
        if callable(getattr(reading, 'finish', None)):
            # WECHAT'S PICTURE NOW, ITS WORDS LATER (deferred_ocr.py): taken
            # in when they are recognised - the time spent reading is the
            # picture's alone.
            self._waiting_room().put(reading)
            return
        if getattr(reading, "ocr_wanted", False):
            # A PAGE SLOW TO SAY WHAT IS IN VIEW: ITS PICTURE NOW, ITS WORDS LATER (page_ocr.py).
            self._picture_the_page(reading)
            return
        self._end_ocr_visit()
        self._take(reading)

    def _take(self, reading: Any) -> None:
        """What a reading says, taken in: WeChat's messages written at once,
        any other window gathered into its sitting. One at a time - a
        reading whose words came later is taken in from another thread."""
        with self._taking:
            structured = getattr(reading, 'wechat_capture', None)
            if is_wechat_application(reading.application) and structured:
                peer_name = str(structured.get('peer_name') or '')
                if self._excluded(reading.application, peer_name):
                    self._skipped += 1
                    return
                self.flush_what_is_gathered()
                if self._wechat_visit is None:
                    self._wechat_visit = new_id('wechat_visit')
                capture = copy.deepcopy(structured)
                remaining = len(self._trimmed('x' * 16000))
                kept = []
                for message in reversed(capture.get('messages') or []):
                    text = str(message.get('text') or '')
                    if remaining <= 0:
                        capture['content_truncated'] = True
                        break
                    if len(text) > remaining:
                        message['text'] = text[-remaining:]
                        message['text_truncated'] = True
                        capture['content_truncated'] = True
                    kept.append(message)
                    remaining -= min(len(text),remaining)
                capture['messages'] = list(reversed(kept))
                unresolved = str(capture.get('unresolved_text') or '')
                if len(unresolved) > remaining:
                    capture['content_truncated'] = True
                capture['unresolved_text'] = unresolved[-remaining:] if remaining else ''
                capture['scope_id'] = f'{self._wechat_visit}:{reading.pid}:{reading.handle}'
                self._recorded += 1
                self.emit(ListenerEvent(event_type='screen.text', source=self.provider_id,
                    application=reading.application, data={
                        'application': reading.application, 'window_title': reading.title,
                        'handle': int(reading.handle or 0), 'text': reading.text,
                        'characters': len(reading.text), 'readings': 1, 'over_seconds': 0,
                        'how': reading.how, 'milliseconds': round(reading.milliseconds, 1),
                        'capture_scope': reading.capture_scope, 'wechat_capture': capture},
                    metadata={'platform': getattr(self.platform, 'name', '')},
                    **_taken_at(reading)))
                return
            # How much of this window was text - the screenshot provider's
            # measure of what reading it missed.
            from .screenshot import note_text
            said = sum(len(line.strip()) for line in (reading.text or "").splitlines()
                       if len(line.strip()) >= self.WORTH_A_LINE)
            if getattr(reading, "how", "") in ("extension", "video"):
                # NOT READ HERE, READ BY THE EXTENSION (the user, 2026-12-04: "扩展认领的页面，把扩展报来的'屏幕上显示的
                # 内容'的字数当成这页的字数" - "这个就行"): its count of what is in view, not the nothing read here - a
                # page full of words is not photographed for having none.
                counted = web_covered.characters(reading.title or "")
                said = counted if counted is not None else said
            note_text(reading.application or "", reading.title or "", said)
            from ...heartbeat.activity.coding_terminal import assistant_in_terminal, without_commands_and_typing
            assistant = assistant_in_terminal(reading.application or "", reading.title or "", reading.text or "")
            if assistant:
                from ...common import assistant_records
                if assistant_records.fresh(assistant):
                    # A CODING ASSISTANT'S TERMINAL, ITS RECORD WRITTEN (common/assistant_records.py; the user,
                    # 2026-12-04: "只记窗口标题，内容全从记录来"): what was said there comes whole from the record.
                    self._unchanged += 1
                    self._report_if_it_is_time(reading)
                    return
                # Its record not written lately: read, without its commands' previews and what is typed unsent.
                reading.text = without_commands_and_typing(reading.text or "")
            if is_a_browser(reading.application) and web_covered.covers(reading.title):
                # A PAGE THE EXTENSION READS IN VIEW (common/web_covered.py; the user, 2026-12-02): its words come
                # from there - its window here is when it was in front, and its title.
                self._unchanged += 1
                self._report_if_it_is_time(reading)
                return
            fresh = self._without_the_furniture(reading, self._what_is_new(reading))
            if not fresh:
                self._unchanged += 1
                # Still the same window: a sitting that has gone quiet but has
                # not ended is reported once it has been held long enough.
                self._report_if_it_is_time(reading)
                return
            self._gathered += 1
            self._gather(reading, fresh)
            if is_wechat_application(reading.application):
                # Short chat visits cannot wait for the ordinary three-minute
                # buffer. Deduplication still happens before immediate emission.
                self.flush_what_is_gathered()
            elif self._a_new_page(reading):
                # THE FIRST READING OF A NEW PAGE, written at once (the user, 2026-11-24: a video's
                # page reached the minute's look only after the three-minute hold, so it was judged
                # on its title alone - "可以的"). What is read on it after is gathered as before.
                self.flush_what_is_gathered()
            else:
                self._report_if_it_is_time(reading)

    def _page_of(self, reading: Any) -> tuple:
        """A page: the window, and in a browser its title too (a new tab or a new page)."""
        if is_a_browser(reading.application):
            return (reading.handle, _LEADING_MARK.sub("", str(reading.title or "")).strip())
        return (reading.handle,)

    def _a_new_page(self, reading: Any) -> bool:
        page = self._page_of(reading)
        if page == self._first_told:
            return False
        self._first_told = page
        return True

    # -- WeChat's words, later (deferred_ocr.py) ------------------------------
    def _waiting_room(self) -> Any:
        if self._later is None:
            from .deferred_ocr import DeferredOcr
            self._later = DeferredOcr(self._recognised)
        return self._later

    def _recognised(self, done: Any, waiting: Any, dropped: bool) -> None:
        """A picture's words come - or, let go for room, the reading said to
        be unread rather than lost without a word."""
        if done is None and dropped:
            from ...platform_layer.window_text import WindowText
            done = WindowText(
                application=waiting.application, title=waiting.title, pid=waiting.pid,
                handle=waiting.handle, text="", how=waiting.how,
                capture_scope=waiting.capture_scope, captured_at=waiting.captured_at,
                wechat_capture={'schema_version': '1.0', 'source': 'wechat_screen_ocr',
                                'layout_status': 'unrecognized',
                                'layout_reason': 'ocr_queue_full', 'peer_name': None,
                                'conversation_type': 'unknown', 'messages': [],
                                'unresolved_text': '', 'captured_at': waiting.captured_at})
        if done is not None:
            self._take(done)

    # -- pages read by OCR (page_ocr.py) ------------------------------------
    def _pictures_folder(self) -> Any:
        data_dir = getattr(self.config, "data_dir", None)
        if not data_dir:
            return None          # a test's settings: in memory only
        from pathlib import Path
        return Path(data_dir) / "cache" / "page_ocr"

    def _pictures(self) -> Any:
        if self._pictured is None:
            from .page_ocr import PageOcr
            self._pictured = PageOcr(self._ocr_read, folder=self._pictures_folder())
        return self._pictured

    def _end_ocr_visit(self) -> None:
        visit, self._ocr_visit = self._ocr_visit, None
        if visit is not None and self._pictured is not None:
            self._pictured.end_visit(visit[1])

    def _picture_the_page(self, reading: Any) -> None:
        """A reading of a page whose words are to be read from its picture (window_text.py `ocr_wanted`): its window
        drawn by itself, put to wait - its whole text kept with its visit."""
        from ...common.privacy_folders import why_not_read, window_not_to_read
        from .screenshot import note_text
        from .page_ocr import visit_key
        whole = str(getattr(reading, "whole", "") or "")
        # A page full of words: not photographed for the screenshot provider's want of them.
        note_text(reading.application or "", reading.title or "", len(whole))
        page = self._page_of(reading)
        if self._ocr_visit is None or self._ocr_visit[0] != page:
            self._end_ocr_visit()
            self.flush_what_is_gathered()          # the sitting of the window before ends
            self._ocr_visit = (page, visit_key(reading.handle, str(page[-1])))
        visit = self._ocr_visit[1]
        image_of = getattr(self.platform.activity, "window_image", None)
        image = None
        if callable(image_of) and not why_not_read(self.config) and not window_not_to_read(
                reading.application or "", reading.title or "", self.config):
            try:
                image = image_of(reading.handle)
            except Exception:
                log.debug("the page's window could not be pictured", exc_info=True)
        with self._taking:
            sitting = self._ocr_sittings.get(visit)
            if sitting is None:
                sitting = self._ocr_sittings[visit] = self._a_sitting(
                    {"handle": reading.handle, "application": reading.application, "title": reading.title,
                     "capture_scope": getattr(reading, "capture_scope", "")})
            sitting["whole"] = whole
            sitting["title"] = reading.title
            sitting["milliseconds"] += reading.milliseconds
        if image is None:
            self._ocr_no_picture += 1
            return
        self._pictures().put(visit, image, {
            "handle": int(reading.handle or 0), "application": reading.application or "",
            "title": reading.title or "", "capture_scope": getattr(reading, "capture_scope", ""),
            "captured_at": iso(utcnow())})

    @staticmethod
    def _a_sitting(meta: Dict[str, Any]) -> dict:
        return {"handle": int(meta.get("handle") or 0), "application": str(meta.get("application") or ""),
                "title": str(meta.get("title") or ""), "capture_scope": str(meta.get("capture_scope") or ""),
                "lines": [], "seen": set(), "since": None, "since_at": 0.0, "readings": 0,
                "milliseconds": 0.0, "whole": "", "in_view": "", "held": 0}

    def _ocr_read(self, visit: str, meta: Optional[Dict[str, Any]], lines: Optional[List[str]]) -> None:
        """A picture of a visit read (`lines`, None when it could not be) - or (`meta` None) the visit over and
        nothing of it waiting: written. On the pictures' own thread."""
        from .deferred_ocr import _hold
        with self._taking:
            if meta is None:
                self._report_ocr(visit)
                self._ocr_sittings.pop(visit, None)
                return
            sitting = self._ocr_sittings.get(visit)
            if sitting is None:              # left from before the agent started again
                sitting = self._ocr_sittings[visit] = self._a_sitting(meta)
            sitting["readings"] += 1
            if not lines:
                return
            text = "\n".join(lines)
            sitting["in_view"] = text
            shown = types.SimpleNamespace(application=sitting["application"], title=sitting["title"],
                                          handle=sitting["handle"], text=text)
            # WHAT THIS PICTURE ADDS TO THE VISIT: its pieces not read on it already (A+B, then B+C: C).
            pieces = [one for one in pieces_of(text, self.WORTH_A_LINE) if one[3] not in sitting["seen"]]
            sitting["seen"].update(one[3] for one in pieces)
            fresh = self._without_the_furniture(shown, pieces) if pieces else ""
            if not fresh:
                self._unchanged += 1
            else:
                self._gathered += 1
                if sitting["since"] is None:
                    sitting["since"] = str(meta.get("captured_at") or "") or iso(utcnow())
                    sitting["since_at"] = time.time()
                    sitting["held"] = sitting["held"] or id(sitting)
                    _hold(sitting["held"], parse_iso(sitting["since"]) or utcnow())
                sitting["lines"].append(fresh)
            gathered = sum(len(line) for line in sitting["lines"])
            if sitting["lines"] and (gathered >= self.ENOUGH_TO_REPORT
                                     or time.time() - sitting["since_at"] >= self.HOLD_AT_MOST_SECONDS):
                self._report_ocr(visit)

    def _report_ocr(self, visit: str) -> None:
        """What a visit's pictures said, written as one sitting of the moment its first was taken."""
        from .deferred_ocr import _release
        sitting = self._ocr_sittings.get(visit)
        if sitting is None:
            return
        lines, sitting["lines"] = sitting["lines"], []
        since, sitting["since"] = sitting["since"], None
        if sitting["held"]:
            _release(sitting["held"])
            sitting["held"] = 0
        body = self._trimmed("\n".join(lines))
        if not body.strip():
            return
        whole = str(sitting.get("whole") or "")
        whole = whole if len(whole) > len(body) else ""
        in_view = str(sitting.get("in_view") or "")[:MOST_IN_VIEW]
        in_view = in_view if whole and in_view.strip() and in_view.strip() != body.strip() else ""
        self._recorded += 1
        when = parse_iso(since or "")
        self.emit(ListenerEvent(
            event_type="screen.text", source=self.provider_id,
            application=sitting["application"] or None,
            data={"application": sitting["application"], "window_title": sitting["title"],
                  "handle": int(sitting.get("handle") or 0), "text": body, "characters": len(body),
                  "readings": sitting["readings"],
                  "over_seconds": round(max(0.0, time.time() - (sitting["since_at"] or time.time())), 1),
                  "how": "ocr", "milliseconds": round(sitting["milliseconds"], 1),
                  "capture_scope": sitting.get("capture_scope", ""),
                  **({"full_text": whole} if whole else {}),
                  **({"in_view": in_view} if in_view else {})},
            metadata={"platform": getattr(self.platform, "name", "")},
            **({"timestamp": when} if when is not None else {})))
        sitting["readings"] = 0
        sitting["milliseconds"] = 0.0

    # -- gathering ---------------------------------------------------------
    def _gather(self, reading: Any, fresh: str) -> None:
        """Add what was just read to the sitting in progress.

        A different window ends the sitting before it starts a new one:
        switching away is the clearest signal that a stretch of reading is
        over, and the record reads as one stretch per window rather than as
        an interleaving of two.
        """
        held = self._gathering
        # A CONVERSATION CHANGED IN THE SAME WINDOW ends the sitting too: a
        # chat program shows every conversation in one window, its title
        # saying which (the user, 2026-11-03: a Slack message to one person
        # was kept under the title of the conversation read after it, and
        # taken as never sent). A program whose title never says which
        # (WhatsApp, Telegram, Signal, Feishu, DingTalk, QQ) is not guessed
        # at from its contents - that splits one conversation and loses whom
        # it is with; each needs its own reading of the chat's header, as
        # WeChat has.
        chat_changed = (held is not None
                        and (held["title"], held["how"]) != (reading.title, reading.how)
                        and (is_wechat_application(held["application"])
                             or is_wechat_application(reading.application)
                             or fast_reading.is_conversation(self.config, held["application"],
                                                             held["title"])
                             or fast_reading.is_conversation(self.config, reading.application,
                                                             reading.title)))
        # A NEW PAGE IN A BROWSER ends the sitting too, so that page's first reading is written at
        # once (`_a_new_page`; the user, 2026-11-24) rather than gathered under the page before.
        page_changed = (held is not None and is_a_browser(reading.application)
                        and not same_title(held["title"], reading.title))
        if held is not None and (held["handle"] != reading.handle or chat_changed
                                 or page_changed):
            self._report(held)
            held = None
        if held is None:
            held = {"handle": reading.handle,
                    "application": reading.application,
                    "title": reading.title,
                    "lines": [],
                    "since": time.time(),
                    "readings": 0,
                    "milliseconds": 0.0,
                    "how": reading.how}
            held['capture_scope'] = getattr(reading, 'capture_scope', '')
            self._gathering = held
        held["lines"].append(fresh)
        # THE WHOLE OF WHAT THE WINDOW HELD, its latest reading (the user, 2026-11-29: "屏幕文字源头改成存全文、只在交给模型时
        # 截断"; "要改存整页全文"): the sitting's own text stays what was new, cut to its end; the whole page goes with it
        # once it is longer than that cut, kept apart (common/long_text.py, by data_manage/storage/raw_store.py) for
        # what reads it in parts.
        # Read in view (platform_layer/window_text.py; 2026-12-02), the whole document comes with it.
        held["whole"] = str(getattr(reading, "whole", "") or reading.text or "")
        # WHAT IS IN VIEW NOW, its latest reading (the user, 2026-12-03: "是屏幕在显示的部分，不是从头开始"): what a
        # model given the screen is shown first - the whole page is long, the user is at one part of it.
        # Only a reading in view has one apart from its whole (`whole` set).
        held["in_view"] = str(reading.text or "") if getattr(reading, "whole", "") else ""
        held["readings"] += 1
        held["milliseconds"] += reading.milliseconds
        # A chat's title changes separate conversations (above). Other
        # applications keep one sitting and retain the newest window title.
        held["title"] = reading.title

    def _report_if_it_is_time(self, reading: Any) -> None:
        held = self._gathering
        if held is None:
            return
        gathered = sum(len(line) for line in held["lines"])
        if (gathered >= self.ENOUGH_TO_REPORT
                or time.time() - held["since"] >= self.HOLD_AT_MOST_SECONDS):
            self._report(held)

    def flush_what_is_gathered(self) -> None:
        """End the sitting in progress now, rather than when it would end.

        Reading is continuous, so a sitting normally ends when the user
        switches windows, when enough has been gathered, or when it has been
        held too long. Shutting down is a fourth reason, and a test asking
        what one reading produced is a fifth.
        """
        held = self._gathering
        if held is not None:
            self._report(held)

    def _report(self, held: dict) -> None:
        """Send one sitting, and forget it."""
        if self._gathering is held:
            self._gathering = None
        body = self._trimmed("\n".join(held["lines"]))
        if not body.strip():
            return
        whole = str(held.get("whole") or "")
        whole = whole if len(whole) > len(body) else ""
        in_view = str(held.get("in_view") or "")[:MOST_IN_VIEW]
        in_view = in_view if whole and in_view.strip() and in_view.strip() != body.strip() else ""
        self._recorded += 1
        self.emit(ListenerEvent(
            event_type="screen.text",
            source=self.provider_id,
            application=held["application"] or None,
            data={
                "application": held["application"],
                "window_title": held["title"],
                # Which window it was: the same while it is open, whatever
                # its title says (a terminal's changes with its work).
                "handle": int(held.get("handle") or 0),
                "text": body,
                "characters": len(body),
                "readings": held["readings"],
                "over_seconds": round(max(0.0, time.time() - held["since"]), 1),
                "how": held["how"],
                "milliseconds": round(held["milliseconds"], 1),
                "capture_scope": held.get('capture_scope', ''),
                **({"full_text": whole} if whole else {}),
                **({"in_view": in_view} if in_view else {}),
            },
            metadata={"platform": getattr(self.platform, "name", "")},
        ))

    def _read_the_front(self) -> Any:
        activity = getattr(self.platform, "activity", None)
        guarded = getattr(activity, "text_in_front_allowed", None)
        if guarded is not None:
            return guarded(self._allowed_front)
        read = getattr(activity, "text_in_front", None)
        if read is None:
            return None
        if getattr(activity, "reads_what_is_in_view", False):
            # WHAT IS IN VIEW, not the whole document from its top (platform_layer/window_text.py;
            # the user, 2026-12-02).
            return read(visible=True)
        return read()

    def _allowed_front(self, front: Any) -> bool:
        from ..core.privacy import PrivacyFilter
        privacy = PrivacyFilter(self.config)
        from ...common.privacy_folders import window_not_to_read
        return (privacy.category_enabled("screen")
                and privacy.application_allowed(front.application)
                and not self._excluded(front.application, front.title)
                and not self._is_the_agent_itself(front)
                # Showing a file in a privacy folder, or a private web page: not read (the user,
                # 2026-11-12).
                and not window_not_to_read(front.application, front.title, self.config))

    def _somebody_is_here(self) -> bool:
        """The same question the filesystem provider asks, for the same reason.

        A machine left alone still has a window in front of it, and reading
        the same idle screen every five seconds all night is not a record of
        anybody's day.
        """
        activity = getattr(self.platform, "activity", None)
        # A video playing in front is somebody watching it (base.seconds_since_attention).
        ask = attention_clock(activity)
        if ask is None:
            return True
        try:
            idle = ask()
        except Exception:
            return True
        if idle is None:
            return True
        try:
            window = float(self.config.get("listener_presence_seconds", 300))
        except (TypeError, ValueError):
            window = 300.0
        return idle <= window

    SLOW_READ_SAID_MS, SLOW_READ_SAID_EVERY = 500.0, 10.0

    def _slow_read_said(self, reading: Any, program: str) -> None:
        """A reading slower than SLOW_READ_SAID_MS, in the log: which program, how long, how many elements, how it was
        read - the slow ones since the last line counted in, each program's longest (never its title or its words)."""
        took = float(getattr(reading, "milliseconds", 0) or 0)
        if took >= self.SLOW_READ_SAID_MS:
            phases = getattr(reading, "phases", None)
            self._slow_reads.append((took, int(getattr(reading, "elements", 0) or 0),
                                     str(getattr(reading, "how", "") or "?"), program or "?",
                                     dict(phases) if isinstance(phases, dict) else {}))
        now = time.monotonic()
        if not self._slow_reads or now - self._slow_said_at < self.SLOW_READ_SAID_EVERY:
            return
        reads, self._slow_reads, self._slow_said_at = self._slow_reads, [], now
        longest: Dict[str, Tuple[Any, ...]] = {}
        for one in reads:
            if one[0] > longest.get(one[3], (0.0,))[0]:
                longest[one[3]] = one
        where = self._where_the_time_went if self._debugger_built() else (lambda _one: "")
        log.info("slow screen reading: %d read(s) of %d ms or more since the last said, %.1f s in all - %s",
                 len(reads), self.SLOW_READ_SAID_MS, sum(one[0] for one in reads) / 1000,
                 "; ".join(f"{name}: {len([r for r in reads if r[3] == name])} read(s), the longest {one[0]:.0f} ms "
                           f"({one[1]} elements, {one[2]}{where(one)})"
                           for name, one in sorted(longest.items(), key=lambda kv: -kv[1][0])))

    @staticmethod
    def _debugger_built() -> bool:
        from ...build_flags import debugger_available
        try:
            return bool(debugger_available())
        except Exception:
            return False

    @staticmethod
    def _where_the_time_went(one: Tuple[Any, ...]) -> str:
        """WHERE THE LONGEST READING'S TIME WENT, IN A DEBUGGER BUILD ONLY (the user, 2026-12-06: WeChat's Moments
        stuttered while scrolled, its readings within bounds taking 0.7-1.6 s - "先做3"): its route, then each part's
        milliseconds (platform_layer/window_text.py `WindowText.phases`) - never a title or a word."""
        phases = dict(one[4]) if len(one) > 4 and isinstance(one[4], dict) else {}
        if not phases:
            return ""
        route = phases.pop("route", "")
        asked = phases.pop("texts asked", 0)
        ranges = phases.pop("ranges in view", None)
        parts = [f"{part} {float(ms):.0f} ms" for part, ms in phases.items()]
        if asked:
            parts.append(f"{int(asked)} texts asked one by one")
        if ranges is not None:
            parts.append(f"{int(ranges)} ranges in view")
        return "; " + ", ".join(([str(route)] if route else []) + parts)

    # -- what is worth keeping ---------------------------------------------
    def _is_the_agent_itself(self, reading: Any) -> bool:
        """The agent's own window, which is the agent looking at itself.

        Section 19 already says the agent does not hear its own writing, for
        a reason that applies here twice over: a record of the user's day
        that is mostly the agent's own interface is a record of nothing, and
        an agent reading back its own summaries would compound them.

        Two faces to recognise. Its own desktop window is the certain case -
        the process is this one, whatever the window has been titled, and a
        character with a name the user chose cannot be matched any other way.
        Its interface in a browser is a tab like any other, and the name in
        the title bar is what there is to go on.
        """
        # ITS SIDE PANEL TOO, IN ITS OWN PROCESS (the user, 2026-11-27: "所有侧边栏agent都不会读（也不会记录）" - its
        # drawer, read back as the screen, was where the chat found a work's card).
        if own_process(reading.pid):
            return True
        return names_the_agent(reading.application, reading.title)

    def _excluded(self, application: str, title: str) -> bool:
        """Windows the user has said not to read.

        The list matters more here than anywhere else in the Listener: a
        password manager, a banking page or a private conversation is exactly
        the thing that must never be written down, and unlike a filename its
        contents cannot be un-seen once they are in the record.
        """
        haystack = f"{application} {title}".lower()
        for pattern in self.config.lines("listener_screen_excluded_applications"):
            wanted = pattern.strip().lower()
            if wanted and wanted in haystack:
                return True
        return False

    def _what_is_new(self, reading: Any) -> List[Tuple[int, int, int, str]]:
        """The pieces (`segments`) that were not there last time this window was read.

        Without this the same page read every five seconds is the same
        thousand words written down every five seconds. Measured on one
        machine, a browser showing one tab returns 1,617 characters and
        almost all of it is identical from one reading to the next; what
        changed is what happened.
        """
        pieces = pieces_of(reading.text, self.WORTH_A_LINE)
        if not pieces:
            return []
        now = time.time()
        known = self._seen.get(reading.handle)
        if known is not None and now - known[0] > self.SAME_SITTING_SECONDS:
            known = None
        already = known[1] if known else set()
        everything = {one[3] for one in pieces}
        # What ticked: shown last time, gone now, back with only its digits changed (_DIGITS). IN A BROWSER ONLY (the user,
        # 2026-12-04: "这个规定只对网页消息生效"): in a sheet or a document a number changed in place is the user's work.
        gone = {_digits_aside(one) for one in (known[2] if known and len(known) > 2 else set()) - everything
                if _DIGITS.search(one)} if _ticks_here(reading) else set()
        fresh = [one for one in pieces if one[3] not in already
                 and not (gone and _DIGITS.search(one[3]) and _digits_aside(one[3]) in gone)]
        remembered = (already | everything) if known else everything
        self._seen[reading.handle] = (now, remembered, everything)
        self._seen.move_to_end(reading.handle)
        while len(self._seen) > self.REMEMBERED:
            self._seen.popitem(last=False)
        return fresh

    #: On how many different pages of one application a line has to appear
    #: before it is taken for part of the application rather than the page.
    FURNITURE_AFTER = 3
    #: How many lines each application's memory holds.
    FURNITURE_REMEMBERED = 4000
    #: How many pages' recorded lines are remembered, most recent kept.
    PAGES_REMEMBERED = 600

    def _without_the_furniture(self, reading: Any, fresh: List[Tuple[int, int, int, str]]) -> str:
        """What was new on the page, without what is on every page.

        The 4,000 characters kept from a sitting were partly spent on the
        application rather than the page: measured on one machine, a fifth
        of everything read in a browser was lines repeated from page to page
        - the browser's own right-click menu ("Inspect", "Select All", "Take
        Screenshot"), its toolbar ("Back", "Forward", "Reload"), the
        extensions, a site's navigation.

        The rule needs no list of such words. Within one window only lines
        not seen there before are kept already, so a conversation's earlier
        messages are never written twice; what survives that and still
        repeats is what turns up on DIFFERENT pages. A paragraph, a message,
        an email lives on one page. A line found on three different pages of
        the same application belongs to the application, and from then on
        it is not spent on.
        """
        lines = [one[3] for one in pieces_of(reading.text, self.WORTH_A_LINE)]
        application = str(reading.application or "")
        page = f"{reading.handle}:{reading.title or ''}"
        shown = self._shown_on.setdefault(application, collections.OrderedDict())
        for line in set(lines):
            pages = shown.get(line)
            if pages is None:
                pages = set()
                shown[line] = pages
            else:
                shown.move_to_end(line)
            if len(pages) < self.FURNITURE_AFTER:
                pages.add(page)
        while len(shown) > self.FURNITURE_REMEMBERED:
            shown.popitem(last=False)
        if not fresh:
            return ""
        # AND NOT WHAT THIS PAGE HAS ALREADY HAD RECORDED. Lines seen in a
        # window are remembered only for one sitting, so coming back to a
        # page later wrote down everything still on it a second time:
        # measured, fourteen per cent of all that was read, and half of a
        # WeChat chat - every message still on screen, again, each time the
        # chat was opened. Remembered by page rather than by window, so a
        # browser tab's text is not confused with the next tab's.
        where = f"{application}\n{reading.title or ''}"
        recorded = self._kept_on.get(where)
        if recorded is None:
            recorded = set()
            self._kept_on[where] = recorded
        else:
            self._kept_on.move_to_end(where)
        while len(self._kept_on) > self.PAGES_REMEMBERED:
            self._kept_on.popitem(last=False)
        kept = []
        for one in fresh:
            bare = one[3]
            if len(shown.get(bare, ())) >= self.FURNITURE_AFTER:
                self._furniture_dropped += 1
                continue
            mark = hash(bare)
            if bare and mark in recorded:
                self._repeats_dropped += 1
                continue
            if bare:
                recorded.add(mark)
            kept.append(one)
        return put_together(kept)

    def _trimmed(self, body: str) -> str:
        try:
            most = int(self.config.get("listener_screen_max_chars", SAFETY_BOUND))
        except (TypeError, ValueError):
            most = SAFETY_BOUND
        most = max(200, most)
        if len(body) <= most:
            return body
        # The end rather than the beginning: what a window shows last is what
        # the user has just got to.
        return body[-most:]

    # -- interface ----------------------------------------------------------
    def _can_read(self) -> bool:
        capabilities = self.platform.capabilities()
        return bool(getattr(capabilities, "extra", {}).get("window_text")
                    or getattr(capabilities, "window_text", False))

    def _why_not(self) -> str:
        activity = getattr(self.platform, "activity", None)
        return str(getattr(activity, "window_text_error", "") or "")

    def get_status(self) -> Dict[str, Any]:
        running = bool(self._thread and self._thread.is_alive())
        average = (self._milliseconds / self._readings) if self._readings else 0.0
        return {
            "running": running,
            "enabled": bool(self.config.get("listener_screen_enabled", True)),
            "readings": self._readings,
            "recorded": self._recorded,
            "unchanged": self._unchanged,
            "gathered": self._gathered,
            "gathering_now": bool(self._gathering),
            "skipped": self._skipped,
            "our_own_windows": self._ourselves,
            "windows_remembered": len(self._seen),
            "furniture_lines_dropped": self._furniture_dropped,
            "repeated_lines_dropped": self._repeats_dropped,
            "average_milliseconds": round(average, 1),
            "effective_interval_seconds": round(self._interval(), 1),
            # FAST SAMPLING: whether the window in front is one read often,
            # and how it is paced.
            "fast": dict(self._pace.status(), in_front=self._was_fast,
                         typing=self._typing),
            "wechat_immediate_write": True,
            # WeChat's pictures waiting for their words (deferred_ocr.py).
            "wechat_words_later": (self._later.status() if self._later is not None
                                   else {"waiting": 0}),
            # Pages slow to say what is in view, read from their pictures (page_ocr.py).
            "pages_read_by_ocr": dict(self._pictured.status() if self._pictured is not None
                                      else {"waiting": 0}, not_pictured=self._ocr_no_picture),
            "focus_check_seconds": self.FOCUS_CHECK_SECONDS,
            "last_error": self._why_not() or self.last_error,
            "reader": (self.platform.activity.window_text_status()
                       if hasattr(self.platform.activity, "window_text_status") else {}),
        }

    def supported_event_types(self) -> List[str]:
        return ["screen.text"]

    def get_capabilities(self) -> Dict[str, Any]:
        return {"realtime": False, "reads_window_contents": True,
                "skips_password_fields": True}

    def manifest(self) -> PluginManifest:
        return PluginManifest(
            plugin_id=self.provider_id,
            version="1.0.0",
            supported_platforms=["windows", "macos"],
            supported_event_types=self.supported_event_types(),
            required_permissions=["accessibility"],
            configuration_schema={
                "listener_screen_enabled": "bool",
                "listener_screen_max_chars": "int",
                "listener_screen_excluded_applications": "multiline",
            },
            description="Reads the text of the window in front, when asked to.",
        )
