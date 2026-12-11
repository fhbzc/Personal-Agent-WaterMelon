"""EVERY TOOL FAILURE OF A WORK SESSION'S RUN AND OF THE SMALL BATCH, WRITTEN DOWN (the user, 2026-11-24: a card said a
"write tool timed out" and nobody could find why).

A failure is a tool that raised, timed out, was refused (not run - the sandbox's boundary, a tool not offered, the
run stopped or out of room) or answered with an error. Each is

- written to the application's log (log.warning) with the run (or batch) it was in, the tool, the NAMES of its
  arguments - never their values, which may hold the user's content - the error's type and message, and how long
  it took; and
- kept with the run's record: a "tool_failures" list (its plan, so the run's row and its hand-off report carry it;
  the small batch's record and each of its reports), the latest MOST_KEPT of them, each numbered so the dropped
  ones are counted.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger(__name__)

#: How many are kept with one record - the latest; each says its number, so the count of all is kept too.
MOST_KEPT = 30
MESSAGE_CHARS = 300
ARGUMENT_KEYS = 20

KINDS = ("exception", "timeout", "refused", "error")
_TYPE = re.compile(r"^\s*([A-Z][A-Za-z0-9_.]*(?:Error|Exception|Violation|Timeout|Expired|Exit|Interrupt))\s*:\s*")
_REFUSED = ("not run", "no tool", "unknown tool", "no more tools", "all the room for tools", "not permitted",
            "refused", "stopped: you were stopped", "is not offered")
_TIMED_OUT = ("timed out", "timeout", "did not answer within")
_lock = threading.Lock()


def _clip(text: Any, most: int = MESSAGE_CHARS) -> str:
    return " ".join(str(text or "").split())[:most]


def error_of(said: Any) -> Optional[Dict[str, str]]:
    """{"kind", "type", "message"} when a tool's answer says it failed - an "error" in it, or "timed_out" - else
    None."""
    if not isinstance(said, dict):
        return None
    error = said.get("error")
    if error == "security_violation":
        return {"kind": "refused", "type": "SecurityViolation", "message": _clip(said.get("message") or error)}
    if error:
        text = str(error)
        found = _TYPE.match(text)
        rest = text[found.end():] if found else text
        kind = "error"
        if any(one in text.lower() for one in _TIMED_OUT) or (found and "Timeout" in found.group(1)):
            kind = "timeout"
        elif not found and any(rest.lower().lstrip().startswith(one) for one in _REFUSED):
            kind = "refused"
        return {"kind": kind, "type": found.group(1) if found else "", "message": _clip(rest)}
    if said.get("timed_out"):
        return {"kind": "timeout", "type": "", "message": _clip(said.get("status") or said.get("stderr")
                                                                 or "the tool timed out")}
    return None


def note(kept: Optional[List[Dict[str, Any]]], *, where: str, run: str, tool: str, arguments: Any, kind: str,
         error_type: str, message: str, seconds: float) -> Dict[str, Any]:
    """One failure written to the log and kept (in `kept`, the latest MOST_KEPT)."""
    keys = sorted(str(one) for one in arguments)[:ARGUMENT_KEYS] if isinstance(arguments, dict) else []
    entry = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "where": str(where or ""), "run": str(run or ""),
             "tool": str(tool or ""), "argument_keys": keys, "kind": kind if kind in KINDS else "error",
             "type": str(error_type or ""), "message": _clip(message), "seconds": round(float(seconds or 0.0), 2)}
    with _lock:
        if kept is not None:
            entry["n"] = (int(kept[-1].get("n") or len(kept)) + 1) if kept else 1
            kept.append(entry)
            del kept[:-MOST_KEPT]
    log.warning("a tool failed in %s %s: %s (arguments: %s) - %s%s%s, after %.2fs", entry["where"],
                entry["run"] or "-", entry["tool"], ", ".join(keys) or "none", entry["kind"],
                f" {entry['type']}" if entry["type"] else "", f": {entry['message']}" if entry["message"] else "",
                entry["seconds"])
    return entry


def watched(kept: Optional[List[Dict[str, Any]]], where: str, run: str, tool: str, arguments: Any,
            do: Callable[[], Any]) -> Any:
    """`do()` - the tool's call - timed, and a failure of it noted: raised (noted, then raised on), or an answer
    that says it failed."""
    began = time.monotonic()
    try:
        said = do()
    except Exception as exc:
        timed_out = isinstance(exc, TimeoutError) or any(one in str(exc).lower() for one in _TIMED_OUT)
        note(kept, where=where, run=run, tool=tool, arguments=arguments,
             kind="timeout" if timed_out else "exception", error_type=type(exc).__name__, message=str(exc),
             seconds=time.monotonic() - began)
        raise
    failed = error_of(said)
    if failed is not None:
        note(kept, where=where, run=run, tool=tool, arguments=arguments, kind=failed["kind"],
             error_type=failed["type"], message=failed["message"], seconds=time.monotonic() - began)
    return said


def refused(kept: Optional[List[Dict[str, Any]]], where: str, run: str, tool: str, arguments: Any,
            said: Dict[str, Any]) -> Dict[str, Any]:
    """A tool not run - refused before it began: noted, and its answer given back."""
    failed = error_of(said) or {"type": "", "message": ""}
    note(kept, where=where, run=run, tool=tool, arguments=arguments, kind="refused", error_type=failed["type"],
         message=failed["message"], seconds=0.0)
    return said


__all__ = ["MOST_KEPT", "KINDS", "error_of", "note", "watched", "refused"]
