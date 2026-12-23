"""THE DEFAULT RULES TAKEN BACK OUT OF THE USER'S OWN md (the user, 2026-12-03: "每个md有2个，一个是我自己用的这个，一个是
initial md ... 我自己在chat里说的一些是我自己的md,不会给别人同步"; "你就两份md，每次只更新初始md就行").

m0010 (the recommendations' rules) and m0011 (a thing's notifications, an unanswered question) wrote the application's
own rules INTO the user's md, before what was there. They are the application's defaults now - resources/step_rules/,
read as they are with every call (common/step_notes.py `default_rules`), never copied - so each block they wrote is
taken out again, the version before kept (`write_md`):

  * the block as it was written, at the top: taken out, what the user had after it kept;
  * the block changed since (by the user in the chat, or by learning): left where it is - it is the user's own now,
    and over the defaults where the two differ. Said in what this returns.

Run again, it finds none and changes nothing.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

PHASE = "data"
SUMMARY = "The default rules m0010 and m0011 wrote into the user's own md, taken back out (they are the app's own now)."

WHY = ("the application's default rules, written here by an update (2026-12-03), taken out: they are kept apart now "
       "(resources/step_rules) and read with every call - this md holds only the user's own")


def _blocks() -> List[Tuple[str, str, str]]:
    from . import m0010_recommendation_rules as m10
    from . import m0011_thing_notification_rules as m11
    return [("recommendation", m10.MARK, m10.RULES), ("work_scheduler", m11.MARK, m11.WORK_RULES),
            ("notification_model", m11.MARK, m11.NOTIFY_RULES)]


def run(ctx: Any) -> Dict[str, Any]:
    if getattr(ctx, "data_dir", None) is None:
        return {"taken_out": [], "note": "no data folder here"}
    from ..common.step_notes import StepNotes, step_of, steps_root
    taken, kept = [], []
    for step, mark, block in _blocks():
        if step_of(step) is None:
            continue                             # a step gone since (the recommendation's, 2026-12-15: m0019)
        notes = StepNotes(step, steps_root(ctx.data_dir))
        text = notes.md()
        if mark not in text:
            continue
        if text.startswith(block):
            notes.write_md(text[len(block):].lstrip("\n"), WHY)
            taken.append(step)
        else:
            kept.append(step)                    # changed since: the user's own now
    return {"taken_out": taken, "changed_so_kept": kept}
