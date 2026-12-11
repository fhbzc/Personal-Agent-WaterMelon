"""M0008 AGAIN, ITS TYPES TOO (the user, 2026-11-29: "扩大 m0008 的判断条件"): a thing a coding agent's session made,
typed so ("coding agent implementation") but named otherwise ("Do the timezone unification yourself ..."), was left open
by m0008 - which looked at the title alone - and asked about as overdue. m0008 now looks at the type too; where it has
run already, this runs it once more. Where it has not, m0008 closes them and this finds nothing.
"""

from __future__ import annotations

from typing import Any, Dict

from .m0008_coding_agent_asks_closed import run as _run

PHASE = "app"
SUMMARY = "The open things a coding agent's session made, typed so but named otherwise, closed as m0008 closes them."


def run(ctx: Any) -> Dict[str, Any]:
    return _run(ctx)
