"""WHAT A PIECE OF WORK SAYS IT WOULD DO ON ITS OWN, once the user approves (the user, 2026-11-10: "how to do by agent
itself 是另外一个要写的，我要看看agent决定怎么干"): the part of what it hands over headed OWN_PLAN_HEADING - as the work's
tools tell it to write it (agent/work/tools.py) and its final checks read it (agent/work/runner.py).

MOVED HERE from heartbeat/agenda/execute.py when the old daily agenda was deleted (the user, 2026-11-23: "好的").
"""

from __future__ import annotations

#: The part of what the agent hands over that says what it would do on its own.
OWN_PLAN_HEADING = "WHAT I WOULD DO ON MY OWN"


def own_plan(text: str, most: int = 3000) -> str:
    """HOW THE AGENT WOULD DO IT ITSELF (the user, 2026-11-10: "how to do by agent itself 是另外一个要写的，
    我要看看agent决定怎么干"): the part of what it handed over headed so - up to the next part in
    capitals, or the end - or "" when it wrote none."""
    import re
    text = str(text or "")
    # THE HEADING ITSELF, at the start of a line - not the words in a sentence ("the guide has the
    # WHAT I WOULD DO ON MY OWN list. I wouldn't..." had been taken for it, 2026-11-12).
    found = None
    for found in re.finditer(r"(?im)^[ \t>*#_\-'\"]*" + re.escape(OWN_PLAN_HEADING)
                             + r"[ \t*_'\":]*(?:\(.*\))?[ \t*_:]*$", text):
        pass                                      # the last one: what it would do, as it said last
    if found is None:
        return ""
    rest = text[found.end():].lstrip(" *#:\n\r\t-'\"")
    following = re.search(r"\n\s*(?:#+\s*|\*\*)?[A-Z][A-Z ,'-]{8,}(?:\*\*)?:?\s*\n", rest)
    if following:
        rest = rest[:following.start()]
    return rest.strip()[:most]


__all__ = ["OWN_PLAN_HEADING", "own_plan"]
