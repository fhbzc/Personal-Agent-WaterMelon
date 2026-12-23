"""Each piece of work as a tree of cards, with its attempts inside them.

A unit is a project - all of its tasks, in one tree - or a task in no
project. Its tree: the ROOT is the work's goal; under it the DELIVERABLES
the user would recognise; under those the PARTS, each one output with one
check. A card says what is true when it is done, how that is judged and why
the card above needs it. A STAGE is an attempt inside a card - its input,
one decision and who made it, its output, the verdict - so retries and
dropped routes stay in the card they were attempts at.

What is left here is which tasks a unit's stages are kept under (`unit_task_ids`). (THE TREE AS A RUN OF WORK READ
AND GREW IT - StageWriter: its root, its cards, the cards it opened and added, the stages its rounds wrote - went with
the thorough way, its only writer, 2026-12-16: "thorough 可以都删掉".)

THE WRITING OF STAGES FROM THE USER'S STATES AND FROM A FOLDER THE USER MADE A
PROJECT OF WENT (the user, 2026-12-15: "你检查一下能不能删", after "我现在没有work
页面了，删掉"): nothing called it any more - its prompt, its batches, its
folder reading and what only they used went with it.
"""

from __future__ import annotations

from typing import Any, Dict, List

# (_split_paths, _with_copies and what found paths and commits in a reference - and _as_json, read by the writer's
# own call alone - went with the pinning down of references, 2026-12-15: "删掉吧，work 运行也别读这个了".)


def unit_task_ids(unit: Dict[str, Any]) -> List[str]:
    """The task ids a unit's stages are kept under: its tasks', or - for a
    folder the user added, which has no tasks of the listener's - its own."""
    ids = [task.id for task in unit.get("tasks") or []]
    return ids or [str(unit["id"])]


