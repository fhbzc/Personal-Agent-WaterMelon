"""WHAT THE USER DID, WRITTEN DOWN (table `lesson_evidence`): each answer to a notification or a question,
each change to the calendar or the contacts, each approval reply, each move of a list's groups - with
their reason when they gave one, exactly what it was (`content`), and what they were doing at the time
(moment.py).

Kept and read; nothing is learned from it here. The lessons engine that once learned rules from it
(engine.py, its retrieval and its prompts) was deleted (the user, 2026-12-21: "好的，删吧"; 2026-12-08:
"lessons应该是被完全弃用了"). What reads it now: the chat digest's look at what the user did (app.py
`_digest_actions`) and learning/from_lessons.py.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

log = logging.getLogger(__name__)

#: How much one record counts: an action alone, and one with the user's reason.
WEIGHT_ACTION = 1.0
WEIGHT_REASON = 2.0
#: The most of exactly what it was that is kept with one record.
MOST_CONTENT = 12000


class UserActions:
    """The user's own actions, each kept as one row of `lesson_evidence`."""

    def __init__(self, db: Any) -> None:
        self.db = db

    #: What the user is doing now, for a record made now (set by the application).
    moment_now: Any = None

    def record(self, kind: str, source_id: str, summary: str, action: str = "",
               reason: str = "", at: str = "", weight: Optional[float] = None,
               content: str = "", moment: Optional[Dict[str, Any]] = None) -> str:
        """One thing the user did, kept. `content`: exactly what it was - what was shown, why it was
        made. `moment`: what the user was doing when it was shown (moment.py); else now, unless this
        is from another time, or the work's."""
        from ...common.events.models import new_id
        from .moment import line_of
        if moment is None and not at and kind != "work" and self.moment_now is not None:
            try:
                moment = self.moment_now()
            except Exception:
                log.debug("what the user was doing could not be read", exc_info=True)
        said_of_it = line_of(moment)
        if said_of_it:
            summary = f"{str(summary or '')[:3800]} {said_of_it}"
        reason = " ".join(str(reason or "").split())[:1000]
        if weight is None:
            weight = WEIGHT_REASON if reason else WEIGHT_ACTION
        ident = new_id("evi")
        self.db.execute(
            "INSERT INTO lesson_evidence (id, kind, source_id, at, action, summary, reason, "
            "weight, features, processed_at, outcome_of, content, moment) VALUES (?, ?, ?, ?, ?, "
            "?, ?, ?, NULL, NULL, '', ?, ?)",
            (ident, kind, str(source_id or ""), at or datetime.now(timezone.utc).isoformat(),
             str(action or "")[:40], str(summary or "")[:4000], reason, float(weight),
             str(content or "")[:MOST_CONTENT], json.dumps(moment or {}, ensure_ascii=False)))
        return ident

    def the_user_did(self, action: str, said: str, source_id: str = "") -> str:
        """WHAT THE USER DID TO HOW THEIR WORK IS NAMED OR GROUPED (the user, 2026-11-04): a task or
        project named or deleted, a list's groups moved, a card answered."""
        return self.record("general", source_id, said, action=action)


__all__ = ["UserActions", "WEIGHT_ACTION", "WEIGHT_REASON", "MOST_CONTENT"]
