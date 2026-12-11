"""THE ACHIEVEMENTS (the user, 2026-12-03: "再加一个panel，是成就系统 ... 一个是类似steam的，你和agent做的一些事，或者解锁什么
新功能，会解锁成就（变亮），并且会弹框"): what the user and the agent did together, and the features they opened, each an
achievement lit once it is met - and told once, as a small popup in the side panel.

  * WHAT THERE IS (`ACHIEVEMENTS`): shipped with the app, each with its name, what it asks, its icon, its category,
    whether it is hidden ("???" till met) and, counted, its target - a progress bar till then;
  * HOW IT IS KNOWN (`MEASURES`): by code alone, from what the app keeps already (the database, the Play world's files,
    the settings) - no model, no token. Each measure gives how many there are and, where it can be known, WHEN each was
    reached: an achievement met is dated by when it really happened;
  * WHEN: after each heartbeat and as the application starts (`look_in_background`);
  * KEPT in `achievements` (migrations/m0015_achievements.py): id, when met, what showed it, whether it was found
    already met (`backfilled`), when its popup was shown;
  * FOUND ALREADY MET (a data folder with history, or an achievement new in this version): kept as "backfilled", dated
    where it can be - NEVER popped one by one: one summary popup at most ("12 achievements unlocked from your time
    together so far"); one met from here on pops once (`pending`, `mark_seen`).
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from . import together

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS achievements (
    id           TEXT PRIMARY KEY,
    unlocked_at  TEXT NOT NULL,
    evidence     TEXT NOT NULL DEFAULT '{}',
    backfilled   INTEGER NOT NULL DEFAULT 0,
    found_at     TEXT NOT NULL DEFAULT '',
    seen_at      TEXT
);
"""
#: The achievements looked at before (kv): one not among them - the first look of all, or one new in a version - is
#: found already met, never popped by itself.
KNOWN_KEY = "achievements.known"

CATEGORIES = [
    {"id": "together", "name": "Together"},
    {"id": "talking", "name": "Talking"},
    {"id": "work", "name": "Trusting it with work"},
    {"id": "matters", "name": "Matters"},
    {"id": "features", "name": "Unlocking features"},
]

#: EVERY ACHIEVEMENT: id, name, description, icon (drawn by achievements.js), category, measure (`MEASURES`), target,
#: tier (1 bronze, 2 silver, 3 gold - the rim of its badge), hidden ("???" till met).
ACHIEVEMENTS: List[Dict[str, Any]] = [
    # -- together ---------------------------------------------------------------------------------------------------
    {"id": "together_7", "name": "A week in the patch", "description": "Seven days together.",
     "icon": "sprout", "category": "together", "measure": "days_together", "target": 7, "tier": 1},
    {"id": "together_30", "name": "A month of seasons", "description": "Thirty days together.",
     "icon": "calendar", "category": "together", "measure": "days_together", "target": 30, "tier": 1},
    {"id": "together_100", "name": "One hundred sunrises", "description": "A hundred days together.",
     "icon": "sun", "category": "together", "measure": "days_together", "target": 100, "tier": 2},
    {"id": "together_365", "name": "A whole year", "description": "A year together.",
     "icon": "crown", "category": "together", "measure": "days_together", "target": 365, "tier": 3},
    {"id": "hours_100", "name": "A hundred hours", "description": "100 hours at the computer with it running.",
     "icon": "clock", "category": "together", "measure": "hours_together", "target": 100, "tier": 2},
    {"id": "night_owl", "name": "Night owl", "description": "Wrote to it between midnight and four in the morning.",
     "icon": "moon", "category": "together", "measure": "night_messages", "target": 1, "tier": 1, "hidden": True},
    {"id": "together_14", "name": "Two weeks in", "description": "Fourteen days together.",
     "icon": "sprout", "category": "together", "measure": "days_together", "target": 14, "tier": 1},
    {"id": "together_200", "name": "Two hundred days", "description": "Two hundred days together.",
     "icon": "sun", "category": "together", "measure": "days_together", "target": 200, "tier": 2},
    {"id": "hours_10", "name": "Settling in", "description": "10 hours at the computer with it running.",
     "icon": "clock", "category": "together", "measure": "hours_together", "target": 10, "tier": 1},
    {"id": "hours_500", "name": "Five hundred hours", "description": "500 hours at the computer with it running.",
     "icon": "clock", "category": "together", "measure": "hours_together", "target": 500, "tier": 3},
    {"id": "hours_1000", "name": "A thousand hours", "description": "1000 hours at the computer with it running.",
     "icon": "crown", "category": "together", "measure": "hours_together", "target": 1000, "tier": 3, "hidden": True},
    {"id": "night_owl_10", "name": "Midnight regular", "description": "Wrote to it after midnight on ten nights.",
     "icon": "moon", "category": "together", "measure": "night_messages", "target": 10, "tier": 2, "hidden": True},
    {"id": "early_bird", "name": "Early bird", "description": "Wrote to it between five and seven in the morning.",
     "icon": "sun", "category": "together", "measure": "early_messages", "target": 1, "tier": 1, "hidden": True},
    # -- talking ----------------------------------------------------------------------------------------------------
    {"id": "first_words", "name": "First words", "description": "Sent it your first message.",
     "icon": "chat", "category": "talking", "measure": "messages", "target": 1, "tier": 1},
    {"id": "messages_100", "name": "Chatterbox", "description": "100 messages to it.",
     "icon": "chats", "category": "talking", "measure": "messages", "target": 100, "tier": 2},
    {"id": "messages_1000", "name": "Old friends", "description": "1000 messages to it.",
     "icon": "heart", "category": "talking", "measure": "messages", "target": 1000, "tier": 3},
    {"id": "first_answer", "name": "Your call", "description": "Answered an approval, a question or a request.",
     "icon": "check", "category": "talking", "measure": "answers", "target": 1, "tier": 1},
    {"id": "answers_50", "name": "Trusted voice", "description": "Answered it 50 times.",
     "icon": "star", "category": "talking", "measure": "answers", "target": 50, "tier": 2},
    {"id": "talk_about", "name": "Let's talk about this", "description": "Talked with it about a card or a notification.",
     "icon": "speech", "category": "talking", "measure": "chat_about", "target": 1, "tier": 1},
    {"id": "first_picture", "name": "Show, don't tell", "description": "Sent it a file or a picture.",
     "icon": "image", "category": "talking", "measure": "pictures", "target": 1, "tier": 1},
    {"id": "sketch", "name": "Sketch it out", "description": "Sent it a drawing from the small screen.",
     "icon": "pencil", "category": "talking", "measure": "board", "target": 1, "tier": 1},
    {"id": "first_report", "name": "Morning paper", "description": "Received your first daily report.",
     "icon": "paper", "category": "talking", "measure": "daily_reports", "target": 1, "tier": 1},
    {"id": "messages_10", "name": "Getting to know you", "description": "10 messages to it.",
     "icon": "chat", "category": "talking", "measure": "messages", "target": 10, "tier": 1},
    {"id": "messages_500", "name": "Kindred spirits", "description": "500 messages to it.",
     "icon": "chats", "category": "talking", "measure": "messages", "target": 500, "tier": 2},
    {"id": "answers_10", "name": "Making the calls", "description": "Answered it 10 times.",
     "icon": "check", "category": "talking", "measure": "answers", "target": 10, "tier": 1},
    {"id": "answers_200", "name": "Steady hand", "description": "Answered it 200 times.",
     "icon": "star", "category": "talking", "measure": "answers", "target": 200, "tier": 3},
    {"id": "talk_about_10", "name": "Talking it through", "description": "Talked with it about cards or notifications 10 times.",
     "icon": "speech", "category": "talking", "measure": "chat_about", "target": 10, "tier": 2},
    {"id": "pictures_10", "name": "Picture book", "description": "Sent it 10 files or pictures.",
     "icon": "image", "category": "talking", "measure": "pictures", "target": 10, "tier": 2},
    {"id": "sketch_5", "name": "Sketchbook", "description": "Sent it 5 drawings from the small screen.",
     "icon": "pencil", "category": "talking", "measure": "board", "target": 5, "tier": 2},
    {"id": "reports_7", "name": "A week of mornings", "description": "7 daily reports received.",
     "icon": "paper", "category": "talking", "measure": "daily_reports", "target": 7, "tier": 1},
    {"id": "reports_30", "name": "Regular reader", "description": "30 daily reports received.",
     "icon": "paper", "category": "talking", "measure": "daily_reports", "target": 30, "tier": 2},
    # -- work ---------------------------------------------------------------------------------------------------------
    {"id": "first_work", "name": "First job done", "description": "It finished its first work for you.",
     "icon": "tools", "category": "work", "measure": "works_done", "target": 1, "tier": 1},
    {"id": "works_10", "name": "Busy hands", "description": "10 works finished for you.",
     "icon": "hammer", "category": "work", "measure": "works_done", "target": 10, "tier": 2},
    {"id": "works_100", "name": "Workhorse", "description": "100 works finished for you.",
     "icon": "trophy", "category": "work", "measure": "works_done", "target": 100, "tier": 3},
    {"id": "chat_work", "name": "Handed over", "description": "Gave it a work from the chat.",
     "icon": "hand", "category": "work", "measure": "chat_works", "target": 1, "tier": 1},
    {"id": "screen_control", "name": "Hands on the wheel", "description": "Let it control the screen for the first time.",
     "icon": "cursor", "category": "work", "measure": "screen_control", "target": 1, "tier": 1},
    {"id": "first_account", "name": "Keys entrusted", "description": "Gave it an account to use.",
     "icon": "key", "category": "work", "measure": "accounts", "target": 1, "tier": 1},
    {"id": "works_50", "name": "Well oiled", "description": "50 works finished for you.",
     "icon": "hammer", "category": "work", "measure": "works_done", "target": 50, "tier": 2},
    {"id": "works_500", "name": "Master builder", "description": "500 works finished for you.",
     "icon": "trophy", "category": "work", "measure": "works_done", "target": 500, "tier": 3, "hidden": True},
    {"id": "chat_work_10", "name": "Go-to helper", "description": "Gave it 10 works from the chat.",
     "icon": "hand", "category": "work", "measure": "chat_works", "target": 10, "tier": 2},
    {"id": "screen_control_10", "name": "Steady on the wheel", "description": "Let it control the screen 10 times.",
     "icon": "cursor", "category": "work", "measure": "screen_control", "target": 10, "tier": 2},
    # -- matters ------------------------------------------------------------------------------------------------------
    {"id": "first_matter", "name": "Seen through", "description": "A matter done with its help.",
     "icon": "flag", "category": "matters", "measure": "things_done", "target": 1, "tier": 1},
    {"id": "matters_10", "name": "Ten off the list", "description": "10 matters done with its help.",
     "icon": "list", "category": "matters", "measure": "things_done", "target": 10, "tier": 2},
    {"id": "matters_50", "name": "Clean slate", "description": "50 matters done with its help.",
     "icon": "broom", "category": "matters", "measure": "things_done", "target": 50, "tier": 3},
    {"id": "matters_taken_100", "name": "It keeps track", "description": "It took on 100 matters.",
     "icon": "basket", "category": "matters", "measure": "things_taken", "target": 100, "tier": 2},
    {"id": "share_60", "name": "Team day", "description": "A day the agent's share was over 60%.",
     "icon": "handshake", "category": "matters", "measure": "share_days_60", "target": 1, "tier": 2},
    {"id": "streak_7", "name": "In step", "description": "7 days in a row with the agent's share over 30%.",
     "icon": "flame", "category": "matters", "measure": "share_streak_30", "target": 7, "tier": 3},
    {"id": "matters_100", "name": "Nothing slips", "description": "100 matters done with its help.",
     "icon": "broom", "category": "matters", "measure": "things_done", "target": 100, "tier": 3},
    {"id": "matters_taken_10", "name": "On its radar", "description": "It took on 10 matters.",
     "icon": "basket", "category": "matters", "measure": "things_taken", "target": 10, "tier": 1},
    {"id": "matters_taken_500", "name": "Keeper of it all", "description": "It took on 500 matters.",
     "icon": "basket", "category": "matters", "measure": "things_taken", "target": 500, "tier": 3},
    {"id": "share_60_10", "name": "Team weeks", "description": "10 days the agent's share was over 60%.",
     "icon": "handshake", "category": "matters", "measure": "share_days_60", "target": 10, "tier": 3},
    {"id": "streak_3", "name": "Finding a rhythm", "description": "3 days in a row with the agent's share over 30%.",
     "icon": "flame", "category": "matters", "measure": "share_streak_30", "target": 3, "tier": 1},
    {"id": "streak_30", "name": "Hand in hand", "description": "30 days in a row with the agent's share over 30%.",
     "icon": "flame", "category": "matters", "measure": "share_streak_30", "target": 30, "tier": 3, "hidden": True},
    # -- features -----------------------------------------------------------------------------------------------------
    {"id": "play_world", "name": "Into the Play world", "description": "Opened Play for the first time.",
     "icon": "house", "category": "features", "measure": "play_world", "target": 1, "tier": 1},
    {"id": "play_outside", "name": "Beyond the door", "description": "Play opened its first land outside the home.",
     "icon": "door", "category": "features", "measure": "play_outside", "target": 1, "tier": 2, "hidden": True},
    {"id": "keepsake_1", "name": "First keepsake", "description": "A keepsake of your days was made in Play.",
     "icon": "gem", "category": "features", "measure": "keepsakes", "target": 1, "tier": 1},
    {"id": "keepsake_100", "name": "Treasure chest", "description": "100 keepsakes in Play.",
     "icon": "chest", "category": "features", "measure": "keepsakes", "target": 100, "tier": 3, "hidden": True},
    {"id": "extension", "name": "Browser companion", "description": "Connected the browser extension.",
     "icon": "puzzle", "category": "features", "measure": "extension", "target": 1, "tier": 1},
    {"id": "model_1", "name": "A mind to think with", "description": "Set up a model for it.",
     "icon": "spark", "category": "features", "measure": "models", "target": 1, "tier": 1},
    {"id": "model_2", "name": "Second opinion", "description": "Two models set up, one to fall back on.",
     "icon": "scales", "category": "features", "measure": "models", "target": 2, "tier": 2},
    {"id": "society", "name": "Joined the Society", "description": "Connected to the Agents Society.",
     "icon": "globe", "category": "features", "measure": "society_joined", "target": 1, "tier": 1},
    {"id": "society_friend", "name": "A friend in the Society", "description": "A contact added in the Society.",
     "icon": "people", "category": "features", "measure": "society_friends", "target": 1, "tier": 1},
    {"id": "society_letter", "name": "Letter sent", "description": "Your agent sent a message in the Society.",
     "icon": "letter", "category": "features", "measure": "society_sent", "target": 1, "tier": 1},
    {"id": "collection", "name": "Collector", "description": "Saved something to your collection.",
     "icon": "bookmark", "category": "features", "measure": "collection", "target": 1, "tier": 1},
    {"id": "new_look", "name": "New look", "description": "Chose another avatar.",
     "icon": "palette", "category": "features", "measure": "avatar", "target": 1, "tier": 1},
    {"id": "keepsake_10", "name": "A little shelf", "description": "10 keepsakes in Play.",
     "icon": "gem", "category": "features", "measure": "keepsakes", "target": 10, "tier": 2},
    {"id": "great_piece", "name": "A great piece", "description": "Play made a great piece of your days.",
     "icon": "chest", "category": "features", "measure": "great_pieces", "target": 1, "tier": 2},
    {"id": "society_friends_5", "name": "Circle of friends", "description": "5 contacts added in the Society.",
     "icon": "people", "category": "features", "measure": "society_friends", "target": 5, "tier": 2},
    {"id": "society_letter_10", "name": "Pen pal", "description": "Your agent sent 10 messages in the Society.",
     "icon": "letter", "category": "features", "measure": "society_sent", "target": 10, "tier": 2},
]

#: A popup's words for what was found already met (the side panel's, notes.js).
SUMMARY_KIND = "summary"
#: The avatar the app starts with (common/config/schema.py "character").
DEFAULT_AVATAR = "watermelon"
#: What a work of the debugger is called (not the user's work: agent/together.py the same).
DEBUG_UNITS = "dbg%"
#: A small screen's drawing, as side-board.js names it when it goes with a message.
BOARD_NAMES = ("whiteboard.png", "screen-drawn-on.png", "picture-drawn-on.png")
BOARD_WORDS = "from the small screen (small screen picture"

_lock = threading.Lock()


def definitions() -> List[Dict[str, Any]]:
    """Every achievement, as shipped - hidden False where not said."""
    return [{**one, "hidden": bool(one.get("hidden"))} for one in ACHIEVEMENTS]


# -- reading -------------------------------------------------------------------------------------------------------
_rows = together._rows
_one = together._one


def _moment(raw: Any) -> Optional[datetime]:
    """A kept moment, in UTC - an ISO time, a day, or seconds since 1970."""
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)) or (isinstance(raw, str) and raw.replace(".", "", 1).isdigit()):
        try:
            return datetime.fromtimestamp(float(raw), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(raw).strip().strip('"')
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            at = datetime.combine(date.fromisoformat(text[:10]), datetime.min.time())
        except ValueError:
            return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at.astimezone(timezone.utc)


def _dated(values: Iterable[Any]) -> Tuple[int, List[datetime]]:
    """How many, and the moments in order (those with none left out of the dates, counted all the same)."""
    values = list(values)
    moments = sorted(at for at in (_moment(one) for one in values) if at is not None)
    return len(values), moments


def _column(db: Any, sql: str, args: tuple = ()) -> List[Any]:
    out = []
    for row in _rows(db, sql, args):
        try:
            out.append(row[0])
        except (KeyError, IndexError, TypeError):
            out.append(next(iter(dict(row).values()), None))
    return out


def _json(text: Any) -> Any:
    try:
        return json.loads(text) if isinstance(text, str) and text else None
    except ValueError:
        return None


class Sources:
    """What the measures read: the database, the data folder (the Play world's files), the settings - and, read once
    for all, the Overview's counts (agent/together.py)."""

    def __init__(self, db: Any, data_dir: Optional[Path] = None, config: Any = None,
                 now: Optional[datetime] = None, counts: Optional[Dict[str, Any]] = None) -> None:
        self.db, self.data_dir, self.config = db, Path(data_dir) if data_dir else None, config
        self.now = now or datetime.now(timezone.utc)
        # The Overview's counts when the page has them already (api/routes.py, kept a while): not counted again.
        self._counts: Optional[Dict[str, Any]] = counts if isinstance(counts, dict) else None

    def setting(self, key: str, default: Any = None) -> Any:
        if self.config is None:
            return default
        try:
            return self.config.get(key, default)
        except TypeError:
            return self.config.get(key) if hasattr(self.config, "get") else default

    def counts(self) -> Dict[str, Any]:
        if self._counts is None:
            try:
                self._counts = together.counts(self.db, self.now)
            except Exception:
                log.debug("the achievements could not read the overview's counts", exc_info=True)
                self._counts = {}
        return self._counts

    def play_file(self, name: str) -> Any:
        if self.data_dir is None:
            return None
        try:
            return json.loads((self.data_dir / "playworld" / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None


# -- the measures: (how many, the moments each was reached, in order) ----------------------------------------------
def _days_together(src: Sources) -> Tuple[int, List[datetime]]:
    said = src.counts().get("together") or {}
    since = _moment(said.get("since"))
    days = int(said.get("days") or 0)
    if since is None or days <= 0:
        return 0, []
    # THE N-TH DAY TOGETHER: since's day and N-1 after it, at its start on the computer's clock.
    start = datetime.combine(date.fromisoformat(str(said["since"])[:10]), datetime.min.time()).astimezone()
    return days, [(start + timedelta(days=back)).astimezone(timezone.utc) for back in range(days)]


def _hours_together(src: Sources) -> Tuple[int, List[datetime]]:
    """The time at the computer with it running, only while the user was there - as the Overview counts it."""
    minutes, reached = 0.0, []
    for row in sorted(_rows(src.db, "SELECT start_at, minutes, idle_share, main FROM activity_windows"),
                      key=lambda one: str(one["start_at"] or "")):
        if str(row["main"] or "") == together.AWAY:
            continue
        try:
            idle = min(1.0, max(0.0, float(row["idle_share"] or 0.0)))
        except (TypeError, ValueError):
            idle = 0.0
        minutes += float(row["minutes"] or 0) * (1.0 - idle)
        at = _moment(row["start_at"])
        while at is not None and len(reached) < int(minutes // 60):
            reached.append(at)
    return int(minutes // 60), reached


def _user_messages(src: Sources) -> List[Any]:
    return _rows(src.db, "SELECT created_at, content, metadata FROM messages WHERE role = 'user'")


def _messages(src: Sources) -> Tuple[int, List[datetime]]:
    return _dated(_column(src.db, "SELECT created_at FROM messages WHERE role = 'user'"))


def _night_messages(src: Sources) -> Tuple[int, List[datetime]]:
    night = []
    for value in _column(src.db, "SELECT created_at FROM messages WHERE role = 'user'"):
        at = _moment(value)
        if at is not None and at.astimezone().hour < 4:
            night.append(at)
    return _dated(night)


def _early_messages(src: Sources) -> Tuple[int, List[datetime]]:
    """The user's messages between five and seven in the morning, their own clock."""
    early = []
    for value in _column(src.db, "SELECT created_at FROM messages WHERE role = 'user'"):
        at = _moment(value)
        if at is not None and 5 <= at.astimezone().hour < 7:
            early.append(at)
    return _dated(early)


def _answers(src: Sources) -> Tuple[int, List[datetime]]:
    marks = ",".join("?" * len(together.ANSWERED_HELD))
    found = _column(src.db, f"SELECT decided_at FROM approvals_held WHERE status IN ({marks})", together.ANSWERED_HELD)
    marks = ",".join("?" * len(together.ANSWERED_ACTIONS))
    found += _column(src.db, f"SELECT COALESCE(answered_at, used_at, created_at) FROM action_requests "
                             f"WHERE status IN ({marks})", together.ANSWERED_ACTIONS)
    found += _column(src.db, "SELECT created_at FROM messages WHERE role = 'user' "
                             "AND json_extract(metadata, '$.origin') = 'notification_answer'")
    return _dated(found)


def _chat_about(src: Sources) -> Tuple[int, List[datetime]]:
    return _dated(_column(src.db, "SELECT created_at FROM messages WHERE role = 'user' AND json_valid(metadata) "
                                  "AND json_extract(metadata, '$.about') IS NOT NULL"))


def _attachments(row: Any) -> List[Dict[str, Any]]:
    said = _json(row["metadata"]) or {}
    return [one for one in (said.get("attachments") or []) if isinstance(one, dict)] if isinstance(said, dict) else []


def _pictures(src: Sources) -> Tuple[int, List[datetime]]:
    return _dated(row["created_at"] for row in _user_messages(src)
                  if any(str(one.get("name") or "") not in BOARD_NAMES for one in _attachments(row)))


def _board(src: Sources) -> Tuple[int, List[datetime]]:
    return _dated(row["created_at"] for row in _user_messages(src)
                  if BOARD_WORDS in str(row["content"] or "")
                  or any(str(one.get("name") or "") in BOARD_NAMES for one in _attachments(row)))


def _daily_reports(src: Sources) -> Tuple[int, List[datetime]]:
    return _dated(_column(src.db, "SELECT created_at FROM messages WHERE json_valid(metadata) "
                                  "AND json_extract(metadata, '$.daily_report') IS NOT NULL"))


def _works_done(src: Sources) -> Tuple[int, List[datetime]]:
    return _dated(_column(src.db, "SELECT COALESCE(NULLIF(ended_at, ''), NULLIF(updated_at, ''), started_at) "
                                  "FROM work_runs WHERE status = 'done' AND unit_id NOT LIKE ?", (DEBUG_UNITS,)))


def _chat_works(src: Sources) -> Tuple[int, List[datetime]]:
    return _dated(_column(src.db, "SELECT created_at FROM chat_works"))


def _screen_control(src: Sources) -> Tuple[int, List[datetime]]:
    """The agent's steps on the screen, as the chat keeps them (agent/screen_control.py: kind "screen_control")."""
    return _dated(_column(src.db, "SELECT created_at FROM messages WHERE json_valid(metadata) "
                                  "AND json_extract(metadata, '$.kind') = 'screen_control'"))


def _accounts(src: Sources) -> Tuple[int, List[datetime]]:
    return _dated(_column(src.db, "SELECT created_at FROM accounts WHERE added_by = 'user'"))


def _things_done(src: Sources) -> Tuple[int, List[datetime]]:
    return _dated(_column(src.db, "SELECT COALESCE(NULLIF(closed_at, ''), updated_at) FROM things "
                                  "WHERE status = 'done'"))


def _things_taken(src: Sources) -> Tuple[int, List[datetime]]:
    return _dated(_column(src.db, "SELECT created_at FROM things"))


def _daily(src: Sources) -> List[Dict[str, Any]]:
    return list(((src.counts().get("time") or {}).get("daily")) or [])


def _day_end(day: str) -> Optional[datetime]:
    try:
        return datetime.combine(date.fromisoformat(day), datetime.max.time().replace(microsecond=0)).astimezone() \
            .astimezone(timezone.utc)
    except ValueError:
        return None


def _share_days_60(src: Sources) -> Tuple[int, List[datetime]]:
    """The days the agent's share, weighed as the Overview weighs it, was over 60% (the last 30 days are read)."""
    days = [one["day"] for one in _daily(src) if one.get("rate") is not None and float(one["rate"]) > 0.6]
    return len(days), [at for at in (_day_end(day) for day in days) if at is not None]


def _share_streak_30(src: Sources) -> Tuple[int, List[datetime]]:
    """The longest run of days in a row with its share over 30% - and the day each length was first reached."""
    run, longest, reached = 0, 0, []
    for one in _daily(src):
        run = run + 1 if one.get("rate") is not None and float(one["rate"]) > 0.3 else 0
        if run > longest:
            longest = run
            at = _day_end(str(one.get("day") or ""))
            if at is not None:
                reached.append(at)
    return longest, reached


def _play_world(src: Sources) -> Tuple[int, List[datetime]]:
    world = src.play_file("world.json")
    if not isinstance(world, dict) or not world.get("born"):
        return 0, []
    return _dated([world["born"]])


def _play_outside(src: Sources) -> Tuple[int, List[datetime]]:
    world = src.play_file("world.json")
    if not isinstance(world, dict) or not world.get("outside_opened"):
        return 0, []
    return _dated([world["outside_opened"]])


def _keepsakes(src: Sources) -> Tuple[int, List[datetime]]:
    """The Play world's keepsakes (agent/playkeepsakes.py's library), each by when it was made."""
    library = src.play_file("keepsakes.json")
    kept = (library or {}).get("keepsakes") if isinstance(library, dict) else None
    return _dated(one.get("made") for one in (kept or {}).values() if isinstance(one, dict))


def _great_pieces(src: Sources) -> Tuple[int, List[datetime]]:
    """The Play world's great pieces: its keepsakes made large."""
    library = src.play_file("keepsakes.json")
    kept = (library or {}).get("keepsakes") if isinstance(library, dict) else None
    return _dated(one.get("made") for one in (kept or {}).values()
                  if isinstance(one, dict) and one.get("size") == "large")


def _extension(src: Sources) -> Tuple[int, List[datetime]]:
    """The browser extension heard from: a page it read (web_records) or a page's address it gave."""
    first = _column(src.db, "SELECT MIN(first_at) FROM web_records")
    first += _column(src.db, "SELECT MIN(at) FROM page_addresses WHERE source = 'extension'")
    moments = sorted(at for at in (_moment(one) for one in first) if at is not None)
    return (1, moments[:1]) if moments else (0, [])


def _models(src: Sources) -> Tuple[int, List[datetime]]:
    """The models set up (Settings > Models): the chain, or the one chosen - the first dated by the first call made."""
    chain = src.setting("model_chain") or []
    named = {(str(one.get("provider") or ""), str(one.get("model") or "")) for one in chain if isinstance(one, dict)
             and (one.get("model") or one.get("provider"))} if isinstance(chain, list) else set()
    count = len(named) or (1 if src.setting("primary_model") or src.setting("primary_provider") else 0)
    first = _moment(_one(src.db, "SELECT MIN(created_at) FROM model_calls"))
    return count, ([first] if count and first is not None else [])


def _society_joined(src: Sources) -> Tuple[int, List[datetime]]:
    at = _one(src.db, "SELECT value FROM society_state WHERE key = 'connected_at'")
    said = _json(at) if at else None
    if not said:
        return 0, []
    return _dated([said])


def _society_friends(src: Sources) -> Tuple[int, List[datetime]]:
    first: Dict[str, Optional[datetime]] = {}
    for row in _rows(src.db, "SELECT peer_id, added_at FROM society_site_contacts"):
        first.setdefault(str(row["peer_id"]), _moment(row["added_at"]))
    for row in _rows(src.db, "SELECT peer_id, first_at FROM society_contacts"):
        at, had = _moment(row["first_at"]), first.get(str(row["peer_id"]))
        first[str(row["peer_id"])] = min((one for one in (at, had) if one is not None), default=None)
    return len(first), sorted(at for at in first.values() if at is not None)


def _society_sent(src: Sources) -> Tuple[int, List[datetime]]:
    return _dated(_column(src.db, "SELECT COALESCE(NULLIF(sent_at, ''), created_at) FROM society_messages "
                                  "WHERE direction = 'out' AND status = 'sent'"))


def _collection(src: Sources) -> Tuple[int, List[datetime]]:
    return _dated(_column(src.db, "SELECT collected_at FROM rec_collection"))


def _avatar(src: Sources) -> Tuple[int, List[datetime]]:
    chosen = str(src.setting("character") or DEFAULT_AVATAR)
    return (1, []) if chosen != DEFAULT_AVATAR else (0, [])


MEASURES: Dict[str, Callable[[Sources], Tuple[int, List[datetime]]]] = {
    "days_together": _days_together, "hours_together": _hours_together, "night_messages": _night_messages,
    "early_messages": _early_messages, "great_pieces": _great_pieces,
    "messages": _messages, "answers": _answers, "chat_about": _chat_about, "pictures": _pictures, "board": _board,
    "daily_reports": _daily_reports, "works_done": _works_done, "chat_works": _chat_works,
    "screen_control": _screen_control, "accounts": _accounts, "things_done": _things_done,
    "things_taken": _things_taken, "share_days_60": _share_days_60, "share_streak_30": _share_streak_30,
    "play_world": _play_world, "play_outside": _play_outside, "keepsakes": _keepsakes, "extension": _extension,
    "models": _models, "society_joined": _society_joined, "society_friends": _society_friends,
    "society_sent": _society_sent, "collection": _collection, "avatar": _avatar,
}


def measure(src: Sources) -> Dict[str, Tuple[int, List[datetime]]]:
    """Every measure an achievement asks for - one that cannot be read counts nothing."""
    out = {}
    for name in sorted({one["measure"] for one in ACHIEVEMENTS}):
        try:
            out[name] = MEASURES[name](src)
        except Exception:
            log.debug("the achievements could not measure %s", name, exc_info=True)
            out[name] = (0, [])
    return out


# -- kept ----------------------------------------------------------------------------------------------------------
def ensure(db: Any) -> None:
    with db.write() as conn:
        conn.executescript(SCHEMA)
        conn.execute("CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL)")


def unlocked(db: Any) -> Dict[str, Dict[str, Any]]:
    out = {}
    for row in _rows(db, "SELECT id, unlocked_at, evidence, backfilled, found_at, seen_at FROM achievements"):
        out[str(row["id"])] = {"unlocked_at": row["unlocked_at"], "evidence": _json(row["evidence"]) or {},
                               "backfilled": bool(row["backfilled"]), "found_at": row["found_at"],
                               "seen_at": row["seen_at"]}
    return out


def _known(db: Any) -> set:
    said = _json(_one(db, "SELECT value FROM kv WHERE key = ?", (KNOWN_KEY,)))
    return set(said) if isinstance(said, list) else set()


def _iso(at: datetime) -> str:
    return at.astimezone(timezone.utc).isoformat(timespec="seconds")


def check(db: Any, data_dir: Optional[Path] = None, config: Any = None,
          now: Optional[datetime] = None) -> Dict[str, List[str]]:
    """EVERY ACHIEVEMENT LOOKED AT; each met and not kept yet, kept - dated by when it was reached where that is known.
    One never looked at before (the first look of all, or new in this version) is kept as found already met
    ("backfilled"); one met since the last look, as new - to pop. What was kept: {"new": [ids], "backfilled": [ids]}."""
    with _lock:
        ensure(db)
        src = Sources(db, data_dir, config, now)
        found = measure(src)
        had, known = unlocked(db), _known(db)
        out: Dict[str, List[str]] = {"new": [], "backfilled": []}
        stamp = _iso(src.now)
        rows = []
        for one in ACHIEVEMENTS:
            if one["id"] in had:
                continue
            count, moments = found.get(one["measure"], (0, []))
            target = int(one.get("target") or 1)
            if count < target:
                continue
            backfilled = one["id"] not in known
            dated = len(moments) >= target
            # WHEN IT WAS REACHED: the target-th moment - not after now, a clock aside; else now.
            at = min(moments[target - 1], src.now) if dated else src.now
            evidence = {"count": count, "target": target, "dated": dated}
            rows.append((one["id"], _iso(at), json.dumps(evidence), int(backfilled), stamp))
            out["backfilled" if backfilled else "new"].append(one["id"])
        with db.write() as conn:
            conn.executemany("INSERT OR IGNORE INTO achievements (id, unlocked_at, evidence, backfilled, found_at) "
                             "VALUES (?, ?, ?, ?, ?)", rows)
            conn.execute("INSERT OR REPLACE INTO kv (key, value) VALUES (?, ?)",
                         (KNOWN_KEY, json.dumps(sorted(one["id"] for one in ACHIEVEMENTS))))
        if rows:
            log.info("achievements unlocked: %d new, %d found already met", len(out["new"]), len(out["backfilled"]))
        return out


def listing(db: Any, data_dir: Optional[Path] = None, config: Any = None,
            now: Optional[datetime] = None, counts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """THE PAGE (achievements.js): every achievement - met or not, its progress where counted, a hidden one not met
    without its name and words. `counts`: the Overview's, when the caller has them."""
    ensure(db)
    found = measure(Sources(db, data_dir, config, now, counts=counts))
    had = unlocked(db)
    out = []
    for one in definitions():
        count = found.get(one["measure"], (0, []))[0]
        kept = had.get(one["id"])
        item = {key: one[key] for key in ("id", "icon", "category", "target", "tier", "hidden")}
        item.update(unlocked=bool(kept), progress=min(int(count), int(one["target"])))
        if kept:
            item.update(name=one["name"], description=one["description"], unlocked_at=kept["unlocked_at"],
                        backfilled=kept["backfilled"], dated=bool((kept["evidence"] or {}).get("dated", True)))
        elif one["hidden"]:
            item.update(name="???", description="", progress=0)
        else:
            item.update(name=one["name"], description=one["description"])
        out.append(item)
    return {"achievements": out, "categories": [dict(one) for one in CATEGORIES],
            "unlocked": sum(1 for one in out if one["unlocked"]), "total": len(out)}


def pending(db: Any) -> List[Dict[str, Any]]:
    """WHAT THE SIDE PANEL IS TO POP: each met since the last look, alone; those found already met, ONE summary."""
    ensure(db)
    by_id = {one["id"]: one for one in ACHIEVEMENTS}
    rows = [row for row in _rows(db, "SELECT id, unlocked_at, backfilled FROM achievements WHERE seen_at IS NULL "
                                     "ORDER BY unlocked_at") if str(row["id"]) in by_id]
    out = []
    earlier = [str(row["id"]) for row in rows if row["backfilled"]]
    if earlier:
        out.append({"kind": SUMMARY_KIND, "ids": earlier, "count": len(earlier)})
    for row in rows:
        if row["backfilled"]:
            continue
        one = by_id[str(row["id"])]
        out.append({"kind": "one", "ids": [one["id"]], "id": one["id"], "name": one["name"],
                    "description": one["description"], "icon": one["icon"], "category": one["category"],
                    "tier": one.get("tier", 1), "unlocked_at": row["unlocked_at"]})
    return out


def mark_seen(db: Any, ids: Iterable[str], now: Optional[datetime] = None) -> int:
    """Their popup shown: never again."""
    ids = [str(one) for one in ids if one]
    if not ids:
        return 0
    ensure(db)
    stamp = _iso(now or datetime.now(timezone.utc))
    with db.write() as conn:
        marks = ",".join("?" * len(ids))
        cursor = conn.execute(f"UPDATE achievements SET seen_at = ? WHERE seen_at IS NULL AND id IN ({marks})",
                              (stamp, *ids))
        return int(cursor.rowcount or 0)


def look(app: Any) -> Dict[str, List[str]]:
    """Looked at for the application: what was kept told to the side panel ("achievements")."""
    said = check(app.db, Path(app.paths.data_dir), app.config)
    if said["new"] or said["backfilled"]:
        events = getattr(app, "side_events", None)
        if events is not None:
            events.tell("achievements", new=len(said["new"]), backfilled=len(said["backfilled"]))
        # POPPED AT THE TOP RIGHT OF THE SCREEN by the desktop (ui/popups.py), where there is one.
        shower = getattr(app, "show_achievements", None)
        if callable(shower):
            shower()
    return said


def look_in_background(app: Any) -> None:
    """After a heartbeat, and as the application starts: looked at on a thread of its own."""
    def run() -> None:
        try:
            look(app)
        except Exception:
            log.warning("the achievements could not be looked at", exc_info=True)
    threading.Thread(target=run, name="achievements", daemon=True).start()


__all__ = ["ACHIEVEMENTS", "CATEGORIES", "definitions", "measure", "check", "listing", "pending", "mark_seen",
           "look", "look_in_background", "Sources"]
