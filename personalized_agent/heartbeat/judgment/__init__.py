"""THE JUDGMENT SYSTEM (the user, 2026-11-22: the redesign's section 6 - "every 60s (skip when the screen did not change)
ONE small-model call judges heads-up / recommendation / spam risk"): a look at the user's screen about once a minute.

    look.py       the look: when (code), the one small-model call judging the three, the heads-up and the scam warning
                  said at once, the keyword fallback, the dedupe
    agent_chat.py a chat the look said to start, written by the large model - the screen read again, the web
                  searched live when it needs to (the app's web tools, recommend.py, held to its WebGuard); its tokens
                  are the "agent_chat" module's (the user, 2026-12-14: in a recommendation's place)

    chat_notes.py the large model's own notes for the chats it starts - one thing a file, an index (the user,
                  2026-12-15: "就和chat一样，可以维持多个.md")

The look keeps ONE md and history doc - when to speak up (common/step_notes.py "glance"); the chat its rules ("agent_chat":
the user's own) and its notes; no lessons anywhere. The look's tokens are its own module ("judgment",
common/modules.py), with its own switch.
"""

from .look import Judgment, STATE_KEY, TASK_LOOK
from .agent_chat import TASK_CHAT
from .recommend import TASK_RECOMMEND

__all__ = ["Judgment", "STATE_KEY", "TASK_LOOK", "TASK_CHAT", "TASK_RECOMMEND"]
