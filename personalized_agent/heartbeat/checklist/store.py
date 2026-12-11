"""What the heartbeat does, every time (section 35).

Four steps, fixed. They cannot be added to, removed, reordered or edited -
not by the user and not by the agent - because each one produces something a
later step or another part of the application depends on, and the order is the
reasoning:

1. **Work out what is going on** and write it to the state calendar. Nothing
   later can be decided without it.
2. **Work out who the user is** and write it to the graph. This is the only
   thing the agent accumulates that makes it this user's agent.
3. **Decide what to do for them**, which is what schedules work.
4. **Judge the states that are running or have run out** - finished, worth
   extending, or no longer worth carrying.

The checklist used to be editable, by both the user and the agent. That was
the wrong shape for it: a heartbeat whose steps can be rewritten by the thing
running them can quietly stop doing the one thing it exists for, and there is
no sign of it having happened. What the agent may change is the *content* of
what it knows - the states, the graph - never the procedure that produces it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

#: The one step whose output format matters to the rest of the application:
#: everything downstream reads the state calendar.
STATE_INSTRUCTIONS = """Write what is going on as states on the calendar.

A state is shown, never executed: the scheduler is what runs things.

Every state says where it came from: what the user told you, or what you
inferred from their activity."""


@dataclass(frozen=True)
class ChecklistItem:
    """One step of the heartbeat. Fixed, and therefore not a stored row."""

    id: str
    position: int
    text: str
    detail: str = ""
    enabled: bool = True
    origin: str = "system"

    @property
    def founding(self) -> bool:
        return True

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "position": self.position, "text": self.text,
                "detail": self.detail, "enabled": True, "origin": self.origin,
                "founding": True, "editable": False}


STEPS: List[ChecklistItem] = [
    ChecklistItem("step_state", 0,
                  "Analyze the user's current state.",
                  STATE_INSTRUCTIONS),
    # Step 2 was who the user is - paused, and its place given to the people
    # around them (heartbeat/connections/people.py): the user's decision.
    ChecklistItem("step_people", 1,
                  "Keep the contacts from the people in the states: who they are "
                  "and how they stand to the user."),
    # Who the user is was step 2 - taken out (the user, 2026-11-10): learned from their lessons.
    ChecklistItem("step_notify", 2,
                  "Determine which notifications need to be added and which "
                  "need to be disabled."),
]

#: Kept for the code that reads step text.
DEFAULT_ITEMS = [step.text for step in STEPS]


class ChecklistStore:
    """The steps of one review. Read only - nothing here writes."""

    def __init__(self, db: Any = None) -> None:
        self.db = db

    def items(self, enabled_only: bool = False,
              include_retired: bool = False) -> List[ChecklistItem]:
        return list(STEPS)

    def snapshot(self) -> List[ChecklistItem]:
        """Section 35 - the view one execution works from."""
        return list(STEPS)

    def retired(self) -> List[ChecklistItem]:
        return []


__all__ = ["ChecklistItem", "ChecklistStore", "STEPS", "DEFAULT_ITEMS",
           "STATE_INSTRUCTIONS"]
