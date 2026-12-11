"""THE WORK STAGE (the user, 2026-11-22, the redesign: "state heartbeat -> project pictures -> work stage ->
deliverable reports -> notification model"; build item 2a).

    scheduler.py  THE WORK SCHEDULER - one call after each project-picture round: every open to-do classed (the
                  user's own / small / a work session / not worth it or not the agent's / unsure) and ranked; its own
                  md and history doc; `agent: hands-off` and the md's classes enforced by code
    allocator.py  THE ALLOCATOR - code: which sessions go now, by urgency and the computer's room; the
                  subscription's room kept
    sessions.py   THE WORK SESSIONS - one per project worked, logically persistent: carried on while fresh, closed
                  after 30 minutes idle with its state written to the project's context, begun again from it
    engine.py     their engine: the existing work runner (agent/work/runner.py), the quick way, in the project's own
                  folder; the user's folders read only
    small.py      THE SMALL ITEMS - all of a round's merged into one fresh call, a result for each
    handoff.py    THE HAND-OFF QUEUE - deliverable reports and to-dos for the notification model (item 3), its read
                  API; until it exists, each report brought to the side panel
    stage.py      the round and the minute's look, and what the Work view shows

ITEM 2b:
    reviewer.py   THE REVIEWER - a fresh call of the session's own model at each outside step and at the final
                  deliverable: privacy, the user's rules, the goal; a secretary's question asked of the user's click;
                  three fails at one checkpoint -> stopped, a work instruction, "not done, for the user"
    waits.py      WAITING TASKS - set by the session, skipped meanwhile, an arrival seen in code wakes it, a timeout
                  followed up, then asked once, then a weak no
    design.py     THE DESIGN LOOP - examples, a spec, render and look, at most 4 redesign rounds, versions kept
    feedback.py   THE USER'S EDITS - each deliverable snapshot at hand-over, the user's edit found cheaply and kept
                  as a before/after pair for the example library, no call (the feedback router cut, 2026-11-23)
    references.py THE REFERENCE STEP - every work task (a session's run, each small item) finds and judges at least
                  one reference, the library's first, then online; only one judged "fits" is used (its form, never its
                  content) and an online one that fits kept as an "online find"; a hand-over refused till then
                  (the user, 2026-11-23)
"""

from .handoff import HandOff
from .stage import WorkStage

__all__ = ["WorkStage", "HandOff"]
