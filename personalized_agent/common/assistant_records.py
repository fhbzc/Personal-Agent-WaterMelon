"""WHEN A CODING ASSISTANT'S OWN RECORD WAS LAST WRITTEN (the user, 2026-12-04: "认出是 Claude Code 的终端...并且它的记录在这段
时间里有更新，就不读屏，只记窗口标题，内容全从记录来" - "这两个都行"; "继续做").

The assistant provider (listener/providers/assistant.py) says here, as it reads them, when each assistant's record of
a session the user had with it was last written - only a session it may read what was said in (Settings > Privacy),
never the agent's own. The reading of the screen asks before it reads a terminal of that assistant's: written lately,
the terminal is its title alone, what was said there coming from the record whole. Kept in memory only.
"""

from __future__ import annotations

import threading
import time
from typing import Dict

#: How lately its record must have been written for its terminal to be left to it - the heartbeat's round and more.
FRESH_SECONDS = 1800.0

_lock = threading.Lock()
_written: Dict[str, float] = {}


def heard(tool: str, when: float) -> None:
    """Its record (`tool`: "claude_code", "codex") was written at `when` (seconds since the epoch)."""
    if not tool or not when:
        return
    with _lock:
        if when > _written.get(tool, 0.0):
            _written[tool] = float(when)


def fresh(tool: str, now: float = 0.0, within: float = FRESH_SECONDS) -> bool:
    """Whether its record was written within `within` seconds."""
    with _lock:
        when = _written.get(tool or "", 0.0)
    return bool(when) and (now or time.time()) - when <= within


def forget() -> None:
    with _lock:
        _written.clear()
