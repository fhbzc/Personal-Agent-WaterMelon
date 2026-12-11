"""ONE CLOCK FOR WHAT IS KEPT: every moment stored is UTC (the user, 2026-11-28: "这些东西的input时间 ... 都是可以用代码做，
记录时区什么的保证正确").

A moment kept with the user's offset ("12:24:20-06:00") beside one kept in UTC ("18:00:00+00:00") is compared as text
by SQLite - 12:24 before 18:00 - six hours wrong. So whatever writes a moment writes it through `utc_text`: one with an
offset is turned to UTC (nothing is lost - the offset said exactly which moment it was); one with none is read as UTC,
or as this computer's own time where the writer says so; a date alone stays a date; anything else is kept as it was.
What the user's wall said is kept beside it where it matters (a state's `metadata.local`).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Optional

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse(value: Any, naive_is_local: bool = False) -> Optional[datetime]:
    """A moment from a datetime or ISO text, aware - one with no offset read as UTC (or this computer's time) -
    None for what is not one (a date alone included)."""
    if isinstance(value, datetime):
        moment = value
    else:
        text = str(value or "").strip()
        if not text or _DATE.match(text):
            return None
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if moment.tzinfo is None:
        moment = moment.astimezone() if naive_is_local else moment.replace(tzinfo=timezone.utc)
    return moment


def utc_text(value: Any, naive_is_local: bool = False) -> Any:
    """THE MOMENT AS IT IS KEPT: ISO text in UTC. A date alone, an empty value, or text that is not a moment is
    given back as it was - never lost."""
    if value is None or isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat() if isinstance(value, date) else value
    moment = parse(value, naive_is_local)
    if moment is None:
        return value
    return moment.astimezone(timezone.utc).isoformat()


def is_utc_text(value: Any) -> bool:
    text = str(value or "")
    return text.endswith("+00:00") or text.endswith("Z")


def zone_mark(moment: datetime) -> str:
    """The offset of the user's clock at that moment, short: "UTC-6", "UTC+5:30", "UTC" - its summer time included."""
    offset = moment.astimezone().utcoffset()
    minutes = int(offset.total_seconds() // 60) if offset is not None else 0
    if not minutes:
        return "UTC"
    sign, minutes = ("+" if minutes > 0 else "-"), abs(minutes)
    return f"UTC{sign}{minutes // 60}" + (f":{minutes % 60:02d}" if minutes % 60 else "")


def shown(value: Any, naive_is_local: bool = False, mark: bool = True, seconds: bool = False) -> str:
    """A TIME AS EVERY MODEL IS SHOWN IT (the user, 2026-11-28: one way, the user's clock and its zone): "2026-11-28
    12:00 (UTC-6)". A date alone stays a date; what is no moment is given as it was - never lost; nothing, "".
    `mark=False` where the zone is said once for the whole of what is shown."""
    if value is None or value == "":
        return ""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    moment = parse(value, naive_is_local)
    if moment is None:
        return str(value)
    there = moment.astimezone()
    text = there.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")
    return f"{text} ({zone_mark(there)})" if mark else text


def now_shown(mark: bool = True) -> str:
    """Now, as `shown`."""
    return shown(datetime.now(timezone.utc), mark=mark)


__all__ = ["parse", "utc_text", "is_utc_text", "zone_mark", "shown", "now_shown"]
