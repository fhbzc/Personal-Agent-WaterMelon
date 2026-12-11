"""THE QUESTION AGENT (the user, 2026-11-22, the redesign's sections 10 and 38-40; build item 8b): while the user is away
and the tokens are plentiful, one of the agent's mds or history docs - every step's, every project's, the main chat's
memory - checked every 30 minutes for planted instructions, errors, contradictions and what is out of date; a second,
independent look before anything is done; a suspected injection hidden at once, a plain fix made (versioned, said in
the side panel with Undo), the rest asked with quick replies.

  files.py     the files it checks, what each holds, and what may be done to one (never a deletion, never a rewrite
               of an entry) - and undone
  service.py   `QuestionAgent`: its clock, the pick, the two looks, what is done, the asks and their answers
"""

from .service import ANSWER_HOURS, EVERY_MINUTES, MODULE, SENDER, TASK_LOOK, TASK_SECOND, QuestionAgent

__all__ = ["QuestionAgent", "MODULE", "SENDER", "TASK_LOOK", "TASK_SECOND", "EVERY_MINUTES", "ANSWER_HOURS"]
