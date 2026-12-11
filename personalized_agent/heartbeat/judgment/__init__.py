"""THE JUDGMENT SYSTEM (the user, 2026-11-22: the redesign's section 6 - "every 60s (skip when the screen did not change)
ONE small-model call judges heads-up / recommendation / spam risk"): a look at the user's screen about once a minute.

    look.py       the look: when (code), the one small-model call judging the three, the heads-up and the scam warning
                  said at once, the keyword fallback, the dedupe
    recommend.py  a recommendation flagged by the look, written by the large model - the screen read again, the web
                  searched live (the app's web tools, held to its WebGuard)

Each of the three keeps its own md and history doc (common/step_notes.py "heads_up", "recommendation", "scam"); no
lessons anywhere. Its tokens are its own module ("judgment", common/modules.py), with its own switch.
"""

from .look import Judgment, STATE_KEY, TASK_LOOK
from .recommend import TASK_RECOMMEND

__all__ = ["Judgment", "STATE_KEY", "TASK_LOOK", "TASK_RECOMMEND"]
