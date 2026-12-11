"""THE RECOMMENDATIONS' RULES, WRITTEN INTO THEIR STEP'S md (the user, 2026-12-03: "这些规则目前都相当于是.md的rule, 用户可以
在chat里改之类的"): what is worth recommending, what each kind of screen is offered, what is sent, when, and how often -
the user's own rules, read by the minute's look and by the large model that writes a recommendation
(heartbeat/judgment/look.py, recommend.py), changed in the chat like every step's md (agent/chat_writes.py).

An md with nothing in it is written as these; one with rules of its own has these put before them - the version before
kept (common/step_notes.py `write_md`). Run again, it finds them there and changes nothing.
"""

from __future__ import annotations

from typing import Any, Dict

PHASE = "data"
SUMMARY = "The recommendations' rules written into their step's md, for the user to change in the chat."

#: How the rules are known to be there already.
MARK = "<!-- the user's rules for recommendations, 2026-12-03 -->"

RULES = MARK + """
# Recommendations - the user's rules (2026-12-03; change them in the chat)

## What is worth recommending
What the user would likely search for themselves next - judged by what the screen's CONTENT is about and how it bears
on what they are doing (their things going on), never by a window's title alone.
- Stuck (an error, a question they are asking, a setting that will not work): the fix, the official documentation.
- Deciding (where to submit, which tool, whether to go): the key facts - deadlines, comparisons, past years.
- Reading (a paper, a long article): newer work, the original source, a different view.
- Arranging (a meeting, a trip, an event): the official page, times, places.
- For fun (a video, a game, music, a show): interesting related content - the original, the score or lyrics' source,
  reviews, official news, more by the same people.
A coding agent's terminal or an editor is work like any other: judged by what is in it.

## What is sent
Only a real page, found and read, that the user has not opened and was not recommended before, and that adds something
to what is on the screen - said in a line. Nothing good found: nothing sent. No cap on how many a day.

## When
Told at once while the user is still on what it was found for; once they have moved on, kept for the next report's
"Recommended for you".

## How often
About one at most in 30 minutes of steady work, to begin with; more often when the user opens them, less often when
several in a row went unopened or were answered "Not interested"; never again of a kind answered "No more of this kind".
"""


def run(ctx: Any) -> Dict[str, Any]:
    # NO LONGER WRITTEN (2026-12-03, "你就两份md，每次只更新初始md就行"): these are the application's default rules now,
    # resources/step_rules/recommendation.md, read with every call; m0014 takes back out what this wrote before.
    return {"written": False, "note": "superseded: the defaults are resources/step_rules/recommendation.md"}


def _written_before(ctx: Any) -> Dict[str, Any]:
    """(What this did before 2026-12-03 - kept to read, never run.)"""
    if ctx.data_dir is None:
        return {"written": False, "note": "no data folder here"}
    from ..common.step_notes import StepNotes, steps_root
    notes = StepNotes("recommendation", steps_root(ctx.data_dir))
    before = notes.md()
    if MARK in before:
        return {"written": False, "note": "the rules are there already"}
    text = RULES if not before.strip() else RULES + "\n" + before
    notes.write_md(text, "the user's rules for recommendations (2026-12-03), to be changed in the chat")
    return {"written": True, "kept_before": bool(before.strip())}
