"""A FORM ON THE PAGE IN FRONT, FROM THE CHAT (the user, 2026-11-23: "你给我个方案（包括要支持在线填报之类的）";
"Multi-page Next: 可以的").

The chat's agent asks the browser extension, through the extension's folder: an ASK left here (`ask`), taken by the
line the extension keeps open to its host (native_host.py, `take_ask` - one browser's line takes it), handed to the
page in front (fill.js), its ANSWER kept here for the agent (`answered`, `wait`).

  form-read  what the form asks: each box's label, type, options, whether it is required, its hint; page N of M.
  form-fill  its boxes filled as the agent drafted them; with "next", Next/Continue pressed between its pages -
             NEVER the final submit, send, pay or delete (fill.js holds it, by code); never a password, a card or
             an id number.
  text-edit  (0.0.12, edit.js) a passage in the one box of the page that holds it - an email draft, a comment box -
             changed as if typed there; nothing sent.

Nothing but the agent on this computer leaves an ask: the folder is the application's own."""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

#: An ask not taken within this long is let go of: no browser with the extension is open.
ASK_SECONDS = 30.0
WHATS = ("form-read", "form-fill", "text-edit")


def _where(data_dir: Any) -> Path:
    from .browser_extension import folder
    return folder(Path(data_dir)) / "asks"


def ask(data_dir: Any, what: str, order: Optional[Dict[str, Any]] = None) -> str:
    """An ask left for the page in front - its id."""
    if what not in WHATS:
        raise ValueError(f"not an ask of the extension's: {what}")
    where = _where(data_dir)
    where.mkdir(parents=True, exist_ok=True)
    ident = uuid.uuid4().hex[:16]
    partial = where / f"{ident}.part"
    partial.write_text(json.dumps({"id": ident, "what": what, "order": order or {}, "at": time.time()},
                                  ensure_ascii=False), encoding="utf-8")
    os.replace(partial, where / f"{ident}.ask")
    return ident


def take_ask(data_dir: Any) -> Optional[Dict[str, Any]]:
    """The oldest ask still good, taken - by this line alone (a rename only one can make)."""
    where = _where(data_dir)
    if not where.is_dir():
        return None
    for path in sorted(where.glob("*.ask"), key=lambda one: one.stat().st_mtime if one.exists() else 0):
        taken = path.with_suffix(".taken")
        try:
            os.replace(path, taken)
        except OSError:
            continue                                   # another browser's line took it
        try:
            said = json.loads(taken.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            said = {}
        taken.unlink(missing_ok=True)
        if isinstance(said, dict) and said.get("what") in WHATS and time.time() - float(said.get("at") or 0) <= ASK_SECONDS:
            return said
    return None


def answered(data_dir: Any, ident: str, answer: Any) -> bool:
    """The extension's answer to an ask, kept for the agent waiting on it."""
    if not ident or not str(ident).isalnum():
        return False
    where = _where(data_dir)
    where.mkdir(parents=True, exist_ok=True)
    partial = where / f"{ident}.part"
    partial.write_text(json.dumps(answer if isinstance(answer, dict) else {"answer": answer}, ensure_ascii=False)[:2_000_000],
                       encoding="utf-8")
    os.replace(partial, where / f"{ident}.answer")
    return True


def wait(data_dir: Any, ident: str, seconds: float = 20.0, step: float = 0.25) -> Optional[Dict[str, Any]]:
    """The answer, once the extension gave it - None when none came in time (no browser with it open), and the ask
    let go of."""
    where = _where(data_dir)
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        path = where / f"{ident}.answer"
        if path.exists():
            try:
                said = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                said = {}
            path.unlink(missing_ok=True)
            return said if isinstance(said, dict) else {}
        time.sleep(step)
    (where / f"{ident}.ask").unlink(missing_ok=True)
    return None


__all__ = ["ask", "take_ask", "answered", "wait", "ASK_SECONDS"]
