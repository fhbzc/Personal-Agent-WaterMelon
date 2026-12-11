"""QUIET, BUILT IN - CODE, NO MODEL (the user, 2026-11-22, the redesign's section 7: "quiet during meetings/deep work
(code)"; the outline: "single delivery outlet (dedupe, quiet in meetings)").

While one of these holds, nothing the delivery tells pops: it waits, and goes out when it is over (outlet.py `look`) -
but an urgent safety warning, a scam, which goes at once (the brief of 2026-11-23, item 6; not over the user's own "No
notifications"). In this order, the first that holds is the one named:

  No notifications   the user's own button (the user, 2026-11-13: "点击之后所有notification都不会弹，但是其它功能正常") -
                     over everything, a scam warning too;
  While presenting   slides being shown (the activity signals' "presenting", heartbeat/activity/screen_now.py);
  In a meeting       a meeting or a call (the signals' "in_meeting": its window, a call program on the microphone, a
                     browser on a meeting's own address);
  Deep work          a deep block running, given as `deep_work` - NOTHING GIVES IT NOW: the day's plan whose deep blocks
                     it was was deleted (the user, 2026-11-23: "好的"); the hook is kept.

THESE ALONE, ALWAYS ON: the user's switches and names for the two built-in silences, and the silences they asked for in
the chat, were kept in the Monitor's table and went with it (the user, 2026-11-23: "monitor删掉" - its tables are no
longer read; what they hold stays in the database).
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Optional, Tuple

log = logging.getLogger(__name__)

#: The user's own silence: its setting (Settings > Notifications, and the Monitor's old button) and its name.
NO_NOTIFICATIONS = "monitor_no_notifications"
NO_NOTIFICATIONS_NAME = "No notifications"
#: THE BUILT-IN SILENCES: (key, name, the signal that holds it).
BUILT_IN: Tuple[Tuple[str, str, str], ...] = (("presenting", "While presenting", "presenting"),
                                              ("meeting", "In a meeting", "in_meeting"))


def _named(call: Optional[Callable[[], Any]], what: str) -> str:
    if call is None:
        return ""
    try:
        return str(call() or "")
    except Exception:
        log.debug("%s could not be read for the quiet", what, exc_info=True)
        return ""


def quiet_now(config: Any, signals: Dict[str, Any], deep_work: Optional[Callable[[], Any]] = None) -> str:
    """The silence that holds now, by its name - "" when none does."""
    if config is not None and config.get(NO_NOTIFICATIONS, False):
        return NO_NOTIFICATIONS_NAME
    signals = signals or {}
    for _key, name, signal in BUILT_IN:
        if signals.get(signal) is True:
            return name
    return _named(deep_work, "the day's deep work")


__all__ = ["quiet_now", "BUILT_IN", "NO_NOTIFICATIONS", "NO_NOTIFICATIONS_NAME"]
