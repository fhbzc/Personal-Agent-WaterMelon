"""FAST SAMPLING: the windows read often, and how often (the user, 2026-10-26).

Chats, mail and social media change while the user is in them, and what
passes on their screens - a message arriving, a thread scrolled through -
is gone in seconds. Such a window, in front, is LOOKED AT every 3 seconds
(the user, 2026-10-26: every second was too often): a small picture of it,
and its fingerprint. Only when the picture changed is
the window READ - its text, or, a WeChat window on a Mac, its messages - so
the cost follows how much changes, not how many seconds pass. Measured on
the machine it was built on (2026-10-26): a look at a 2560x1356 window,
about 0.12 s; a read of WeChat's window, about 0.42 s, two thirds of it
spent inside WeChat answering.

The looks slow down while nothing changes - every 5 s after 30 s the same -
and are back to every 3 s at typing or at a change.
A read still under way is never overlapped: the next look waits for it. And
there are bounds: reads that took more than a share of one core over the
last half minute (25%, the setting) slow it to every 5 s until they are
under it again; on battery, never more often than every 5 s.

WHICH WINDOWS: the applications in `listener_fast_applications` (by name -
"Weixin.exe" and "WeChat" alike), and any window whose title holds one of
`listener_fast_titles` - a web mail or a chat or a social site in a browser,
known by the title its page gives the tab; any page whose title says it is
an inbox, too. Every other window is read as before, every 5 seconds
(screen.ScreenProvider.READ_EVERY_SECONDS).
"""
from __future__ import annotations

import collections
import re
import time
from typing import Any, Deque, List, Optional, Tuple

#: Chat, mail and social applications, by name - lower case, without
#: ".exe" or ".app" (`_name`).
FAST_APPLICATIONS = (
    # Chat, in China
    "weixin", "wechat", "微信", "wxwork", "企业微信", "wecom", "qq", "qqnt", "dingtalk", "钉钉",
    "feishu", "飞书", "lark",
    # Chat, elsewhere
    "slack", "ms-teams", "teams", "microsoft teams", "discord", "telegram", "telegram desktop",
    "whatsapp", "whatsapp root", "whatsapp.root", "signal", "line", "kakaotalk", "messenger",
    "messages", "信息", "skype", "viber", "wire", "threema", "element", "mattermost",
    "rocket.chat", "zalo", "chatwork", "beeper", "ferdium", "rambox", "franz", "tim",
    # Mail
    "outlook", "olk", "thunderbird", "mail", "邮件", "foxmail", "mailmaster", "网易邮箱大师",
    "spark", "spark desktop", "airmail", "mimestream", "postbox", "em client", "mailbird",
)

#: Words in a window's title that say it is a chat, mail or social page -
#: matched without regard to case. A browser's tab says what page it holds.
FAST_TITLES = (
    # Web mail
    "gmail", "outlook", "qq邮箱", "qq mail", "网易邮箱", "163邮箱", "126邮箱", "yeah.net",
    "新浪邮箱", "sina mail", "139邮箱", "阿里邮箱", "腾讯企业邮", "yahoo mail", "icloud mail",
    "proton mail", "protonmail", "zoho mail", "fastmail", "tutanota", "tuta mail", "gmx",
    "mail.com", "aol mail", "yandex mail", "mail.ru", "hey.com", "superhuman",
    "inbox", "收件箱", "收信", "webmail",
    # Chat on the web
    "slack", "discord", "telegram", "whatsapp", "messenger", "microsoft teams", "飞书", "钉钉",
    "微信网页版", "wechat web", "google chat", "chat.google.com", "messages for web", "skype",
    "mattermost", "rocket.chat", "zalo", "chatwork", "viber",
    # Social media
    "/ x", "twitter", "微博", "weibo", "小红书", "xiaohongshu", "rednote", "知乎", "facebook",
    "instagram", "linkedin", "reddit", "bluesky", "mastodon",
)

#: The looks at their fastest, and on battery at their fastest.
FASTEST_SECONDS = 3.0
BATTERY_SECONDS = 5.0
#: The looks and their slowing down: (seconds unchanged, seconds between).
SLOWER = ((30.0, 5.0),)
#: Typing in the last this many seconds is the user at work in the window.
TYPING_SECONDS = 5.0
#: READ ONCE IT STANDS STILL (the user, 2026-12-06: "可以的，加到to do" - "一起改"): a window whose picture changed is read
#: only once it has stood SETTLE_SECONDS unchanged, looked at that often meanwhile - a page scrolled through is not read
#: under the user's hand (WeChat's Moments stuttered, read every 3-4 s while scrolled, its every reading answered by
#: WeChat's own thread). What is scrolled past without a pause is not read: the user took that. One still changing after
#: LONGEST_UNSETTLED_SECONDS - a video, an animation - is read then all the same; typing in it is read as before.
SETTLE_SECONDS = 1.0
LONGEST_UNSETTLED_SECONDS = 10.0
#: Over budget, or on battery: never more often than these.
OVER_BUDGET_SECONDS = 5.0
#: The half minute the budget is counted over.
BUDGET_WINDOW_SECONDS = 30.0
#: A WINDOW'S PICTURE IN SMALL SQUARES (the user, 2026-12-02: "可以，做细"): its grey picture as GRID squares, each the
#: mean of what is in it. The 64-bit difference hash this replaced took a page scrolled by three lines, and a new chat
#: message at the bottom, for the same picture (measured on drawn pages) - so a message that came while the user did
#: not type waited for something bigger to change before it was read.
GRID = (64, 40)
#: Two pictures differ when at least CHANGED_SQUARES squares moved more than SQUARE_MOVED grey levels (of 255) - one or
#: two are a blinking cursor - or any one square moved more than SQUARE_JUMPED (a small coloured bubble, a new icon).
SQUARE_MOVED, CHANGED_SQUARES, SQUARE_JUMPED = 6, 3, 40


def _name(application: str) -> str:
    name = (application or "").strip().lower()
    return re.sub(r"\.(exe|app)$", "", name)


def _listed(value: Any, default: Tuple[str, ...]) -> List[str]:
    if value is None or value == "":
        return list(default)
    items = value if isinstance(value, (list, tuple)) else re.split(r"[\n,;]", str(value))
    return [str(one).strip().lower() for one in items if str(one).strip()]


def applications(config: Any) -> List[str]:
    return [_name(one) for one in _listed(config.get("listener_fast_applications", None),
                                          FAST_APPLICATIONS)]


def titles(config: Any) -> List[str]:
    return _listed(config.get("listener_fast_titles", None), FAST_TITLES)


def wanted(config: Any, application: str, title: str) -> bool:
    """Whether the window in front is one read often."""
    if not bool(config.get("listener_fast_enabled", True)):
        return False
    if _name(application) in applications(config):
        return True
    said = (title or "").casefold()
    return bool(said) and any(word.casefold() in said for word in titles(config))


def talks(config: Any, application: str) -> bool:
    """A chat or mail PROGRAM, by its name - the lists above, and any the
    settings add (one taken off them is read less often, still a chat)."""
    return _name(application) in set(applications(config)) | set(FAST_APPLICATIONS)


def is_conversation(config: Any, application: str, title: str) -> bool:
    """A chat, mail or social window - whether or not it is read often: one
    whose title says WHICH conversation is in front (Slack's "Ada Quist
    (DM) - Tea House - Slack"), so a new title is another one."""
    if talks(config, application):
        return True
    said = (title or "").casefold()
    return bool(said) and any(word.casefold() in said
                              for word in set(titles(config)) | set(FAST_TITLES))


def _on_battery() -> bool:
    try:
        import psutil
        battery = psutil.sensors_battery()
    except Exception:
        return False
    return battery is not None and battery.power_plugged is False


def fingerprint(image: Any) -> Optional[bytes]:
    """The picture as GRID small squares of grey, each the mean of what is in it (the window's size aside)."""
    if image is None:
        return None
    try:
        from PIL import Image
        return image.convert("L").resize(GRID, Image.BOX).tobytes()
    except Exception:
        return None


def same_picture(one: Optional[bytes], other: Optional[bytes]) -> bool:
    if one is None or other is None or len(one) != len(other):
        return False
    moved = 0
    for a, b in zip(one, other):
        apart = abs(a - b)
        if apart > SQUARE_JUMPED:
            return False
        if apart > SQUARE_MOVED:
            moved += 1
            if moved >= CHANGED_SQUARES:
                return False
    return True


class Pace:
    """How often to look at a window read often, and whether to read it now."""

    def __init__(self, config: Any) -> None:
        self.config = config
        self.window: Any = None
        self.print: Optional[bytes] = None
        self.changed_at = 0.0
        self.reads: Deque[Tuple[float, float]] = collections.deque()
        self.looks = 0
        self.looks_unchanged = 0
        self.held_by_budget = 0
        #: Since when a change waits to be read, once the picture stands still (SETTLE_SECONDS); None: none waits.
        self.unread_since: Optional[float] = None
        #: Whether the last look had a picture: without one, no standing still can be seen - read as before.
        self.saw = False
        #: Whether the last look was of another window than the one before: come to the front, read at once.
        self.new_window = False
        self.held_unsettled = 0

    def _setting(self, key: str, default: float, low: float, high: float) -> float:
        try:
            return max(low, min(high, float(self.config.get(key, default))))
        except (TypeError, ValueError):
            return default

    def fastest(self) -> float:
        return self._setting("listener_fast_interval_seconds", FASTEST_SECONDS, FASTEST_SECONDS, 15.0)

    def budget_share(self) -> float:
        return self._setting("listener_fast_cpu_percent", 25.0, 5.0, 100.0) / 100.0

    def battery_floor(self) -> float:
        return self._setting("listener_fast_battery_seconds", BATTERY_SECONDS, FASTEST_SECONDS, 30.0)

    def spent(self, now: float) -> float:
        """Seconds reading took over the last half minute."""
        while self.reads and self.reads[0][0] < now - BUDGET_WINDOW_SECONDS:
            self.reads.popleft()
        return sum(took for _at, took in self.reads)

    def over_budget(self, now: float) -> bool:
        return self.spent(now) > self.budget_share() * BUDGET_WINDOW_SECONDS

    def looked(self, window: Any, picture: Optional[bytes], now: float) -> bool:
        """A look taken: whether the window changed since the last - a new
        window, or a different picture (or none to compare)."""
        self.looks += 1
        self.saw = picture is not None
        self.new_window = window != self.window
        changed = (window != self.window or picture is None
                   or not same_picture(picture, self.print))
        if changed:
            self.window, self.print, self.changed_at = window, picture, now
        else:
            self.looks_unchanged += 1
        return changed

    def read_now(self, changed: bool, typing: bool, now: float) -> bool:
        """Whether to read the window now: it changed and has stood still
        since (SETTLE_SECONDS: this look's picture the last one's), or kept
        changing LONGEST_UNSETTLED_SECONDS, or it has just come to the front,
        or the user is typing in it - and the reads are within their budget."""
        if changed and self.unread_since is None:
            self.unread_since = now
        waiting = self.unread_since is not None
        if not (changed or typing or waiting):
            return False
        if not typing and self.saw and not self.new_window:
            if changed and now - self.unread_since < LONGEST_UNSETTLED_SECONDS:
                self.held_unsettled += 1
                return False
        if self.over_budget(now):
            self.held_by_budget += 1
            return False
        self.unread_since = None
        return True

    def took(self, now: float, seconds: float) -> None:
        self.reads.append((now, max(0.0, seconds)))

    def interval(self, typing: bool, now: float) -> float:
        """Seconds to the next look."""
        between = self.fastest()
        if self.unread_since is not None and self.saw and not typing:
            # A change waiting for the picture to stand still: looked at again soon (a look is a picture, not a reading).
            between = SETTLE_SECONDS
        elif not typing:
            unchanged = now - self.changed_at if self.changed_at else 0.0
            for after, slower in SLOWER:
                if unchanged >= after:
                    between = max(between, slower)
                    break
        if self.over_budget(now):
            between = max(between, OVER_BUDGET_SECONDS)
        if _on_battery():
            between = max(between, self.battery_floor())
        return between

    def forget(self) -> None:
        self.window, self.print, self.changed_at = None, None, 0.0
        self.unread_since = None

    def status(self, now: Optional[float] = None) -> dict:
        now = time.monotonic() if now is None else now
        return {"fastest_seconds": self.fastest(), "slower": [list(one) for one in SLOWER],
                "cpu_budget_percent": round(self.budget_share() * 100),
                "battery_floor_seconds": self.battery_floor(),
                "on_battery": _on_battery(),
                "reading_seconds_last_30s": round(self.spent(now), 2),
                "over_budget": self.over_budget(now), "looks": self.looks,
                "looks_unchanged": self.looks_unchanged,
                "held_by_budget": self.held_by_budget,
                "settle_seconds": SETTLE_SECONDS, "held_while_changing": self.held_unsettled}
