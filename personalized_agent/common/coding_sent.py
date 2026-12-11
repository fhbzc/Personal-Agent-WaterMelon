"""WHAT THE AGENT ITSELF SENT INTO A CODING SESSION (agent/coding_sessions.py; the user, 2026-12-06: "可以" to marking it):
a coding assistant's record cannot tell words typed by the user from words this application sent into the same session
- run in the background (`claude --resume <id> -p`), or typed into its terminal by screen control. Each is kept here,
with its session and when, so whoever reads a record (the listener's assistant provider, learning's records) takes the
lines that match for the agent's, never for the user's.

Kept in a small file of the application's data (`set_folder`, at the start) - the listener reads it in its own pass -
for SENT_DAYS, at most SENT_MOST.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

SENT_DAYS, SENT_MOST = 30, 500
#: A record's text and what was sent count as the same when one holds the other and the shorter is at least this long
#: (a terminal may wrap or trim what was typed; the record may add a reminder after it).
SAME_LEAST = 20

_lock = threading.Lock()
_folder: List[Optional[Path]] = [None]
_kept: List[Dict[str, Any]] = []
_read_at: List[float] = [0.0]


def set_folder(folder: Any) -> None:
    """Where the list is kept (the application's data folder)."""
    with _lock:
        _folder[0] = Path(folder) if folder else None
        _read_at[0] = 0.0


def _file() -> Optional[Path]:
    return _folder[0] / "coding_sent.json" if _folder[0] is not None else None


def _words(text: Any) -> str:
    return " ".join(str(text or "").split())


def _load() -> None:
    path = _file()
    if path is None:
        return
    try:
        stamp = path.stat().st_mtime
    except OSError:
        return
    if stamp <= _read_at[0]:
        return
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        _kept[:] = [one for one in kept if isinstance(one, dict)] if isinstance(kept, list) else []
        _read_at[0] = stamp
    except (OSError, ValueError):
        log.debug("the list of what was sent into coding sessions could not be read", exc_info=True)


def record(tool: str, session_id: str, text: str, how: str, clock: Any = time.time) -> None:
    """One text sent into a session (`how`: "background" or "screen")."""
    now = float(clock())
    with _lock:
        _load()
        _kept.append({"tool": str(tool), "session": str(session_id), "text": _words(text)[:4000], "how": how, "at": now})
        _kept[:] = [one for one in _kept if now - float(one.get("at") or 0) < SENT_DAYS * 86400][-SENT_MOST:]
        path = _file()
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(_kept, ensure_ascii=False), encoding="utf-8")
            _read_at[0] = path.stat().st_mtime
        except OSError:
            log.info("what was sent into a coding session could not be kept", exc_info=True)


def was_sent(session_id: Any, text: Any) -> bool:
    """Whether a user's line of this session's record is what the agent sent into it."""
    said = _words(text)
    if not said:
        return False
    session = str(session_id or "")
    with _lock:
        _load()
        for one in _kept:
            if session and one.get("session") and str(one["session"]) not in session and session not in str(one["session"]):
                continue
            sent = str(one.get("text") or "")
            if not sent:
                continue
            if sent == said:
                return True
            shorter, longer = (sent, said) if len(sent) <= len(said) else (said, sent)
            if len(shorter) >= SAME_LEAST and shorter in longer:
                return True
    return False


def forget_all() -> None:
    """For a test: nothing kept in memory."""
    with _lock:
        _kept.clear()
        _read_at[0] = 0.0


__all__ = ["record", "was_sent", "set_folder", "forget_all", "SENT_DAYS", "SENT_MOST"]
