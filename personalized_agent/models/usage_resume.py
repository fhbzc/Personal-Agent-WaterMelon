"""WHAT A TOKEN PAUSE HELD, RESUMED ONCE THE ROOM COMES BACK (the user, 2026-11-23: "你之前pause了之后，有token了要resume之前
pause的activity").

While the subscription's room is short (models/usage_budget.py: SAVE holds the optional calls, PAUSE the background ones
too, BLOCKED all but the foreground), each call refused is recorded by its task and class (`UsageBudget.note_held`).
Once a minute the budget looks (`look`): what the level no longer holds is taken out of the record and told on the
bus, "usage.resumed". Here it is RESUMED NOW, NOT AT ITS NEXT TURN (the state heartbeat's 12 hours, the learning's,
a once-a-day thing marked done): each held task to the feature it belongs to (`feature_of`), and each feature, once a
drop, by ITS OWN "now" path - set by the application (app.py `_resumers`) - one after another on a thread of its own,
the most pressing first (ORDER), never all at once. Before each the level is read again: a feature whose calls the
level holds again (a fresh pause) is not resumed - its tasks go back in the record, for the next time the room comes
back. No new model call is made here: each feature asks what it would have asked.

What is LEFT TO ITS OWN CLOCK is in LEFT, with why (said in the log when it was held).
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

#: THE FEATURES RESUMED, MOST PRESSING FIRST - each with the name the side panel's token line says (the interface's
#: words, api/web/lang/zh.json).
FEATURES: Dict[str, str] = {
    "project_pictures": "Project pictures",
    "work_stage": "Work sessions",
    "notification_model": "Notification model",
    "society_checker": "Society checker",
    "connections": "Contacts",
    "chat": "Main chat",
    "learning": "Learning from your work and feedback",
    "morning_recommendations": "Morning recommendations",
    "question_agent": "Question agent",
    "play_world": "Play",
}
ORDER = tuple(FEATURES)
#: A feature set going behind another's round (the project pictures' round sets the work stage going: heartbeat/
#: pictures/service.py `after_round`) - not resumed again when that one was.
BEHIND = {"work_stage": "project_pictures"}

#: A held task's feature, by the task itself first.
BY_TASK: Dict[str, str] = {
    "connections": "connections",
    "chat_after_answer": "chat", "chat_steps_fold": "chat", "chat_steps_promote": "chat",
    "judgment_morning_news": "morning_recommendations",
}
#: Then by the start of its task.
BY_PREFIX: Tuple[Tuple[str, str], ...] = (("play_world", "play_world"),
                                          ("question_agent", "question_agent"), ("project_picture", "project_pictures"),
                                          ("work_s", "work_stage"))
#: Then by its class (common/modules.py CLASSES).
BY_CLASS: Dict[str, str] = {
    "project_picture": "project_pictures", "work_scheduler": "work_stage", "work_sessions": "work_stage",
    "notification_model": "notification_model", "society_checker": "society_checker", "learning": "learning",
    "question_agent": "question_agent", "play_world": "play_world",
}

#: LEFT TO THEIR OWN CLOCK, AND WHY (by task, then class).
LEFT: Dict[str, str] = {
    "heartbeat:": "the agent heartbeat reads on from where it last read at its next turn (minutes away) - nothing "
                  "skipped - and only its own timer may start it (section 37)",
    "heartbeat_notify": "the agent heartbeat's own step: at its next turn, from where it last read",
    "heartbeat_trigger": "an instant trigger answers a moment on the screen, which has passed",
    "trigger": "an instant trigger answers a moment on the screen, which has passed",
    "todo_check": "looked over at the agent heartbeat's next turn",
    "todo_check_words": "looked over at the agent heartbeat's next turn",
    "after_todo": "made when a to-do leaves the list - that moment has passed",
    "check a reminder is still so": "a reminder is read again at its own time",
    "judgment_look": "the judgment system looks at the screen again each minute; what was on it then has passed",
    "judgment_recheck": "never lost: a held heads-up the model cannot look at again is told as it is",
    "judgment_recommendation": "flagged by a look at a screen that has passed",
    # THE NEW REFLECTION (agent/reflection/run.py, 2026-12-20): each step kept as it is done.
    "reflection_scenes": "the day's reflection goes on after a later heartbeat, from the step it stopped at",
    "reflection_week_scenes": "the day's reflection goes on after a later heartbeat, from the step it stopped at",
    "reflection_week": "the day's reflection goes on after a later heartbeat, from the step it stopped at",
    "reflection_day": "the day's reflection goes on after a later heartbeat, from the step it stopped at",
    "reflection_people": "the day's reflection goes on after a later heartbeat: only the people not written yet",
    "reflection_bring_up": "the day's reflection goes on after a later heartbeat, from the step it stopped at",
    "reflection_sort": "done again after a later heartbeat, from where it last read",
    "reflection_sort_settle": "left; the hours' things stand as first told",
    "reflection_find": "done again after a later heartbeat, from where it last read",
    "reflection_edit": "its lessons kept for the next reflection, which reads them again",
    "work_cold_start": "the work began without it; its next session begins with it",
    "reflection_plan": "the reflection done again after a later heartbeat, from where it last read",
    "search_tuning": "the reflection done again after a later heartbeat, from where it last read",
    "search_tuning_apply": "the plan's changes of the searches lost; the next reflection reads the searches again",
    # THE RANDOM WANDER (the old reflection's wander.py, deleted 2026-12-20; the user, 2026-12-16: "之后继续补完N-K"): what was had is kept.
    "reflection_wander_pick": "the reflection goes on after a later heartbeat, from the step it stopped at",
    "reflection_wander_translate": "the reflection goes on after a later heartbeat, from the step it stopped at",
    "reflection_wander_small": "the reflection goes on after a later heartbeat: only the batches not read yet",
    "reflection_wander_review": "the reflection goes on after a later heartbeat, from the step it stopped at",
    "agent_chat_open": "a moment that has passed; the next good one is looked for",
    "notify_model_summary": "never lost: a held summary's facts are listed by code and told as ever",
    "chat_digest": "DROPPED: the chat's learning moves its mark on when its call is held - what it would have learned "
                   "then is not learned again",
    "chat_picture_summary": "the picture is kept without its summary and can still be seen again",
    "information_queue": "retired: its own minute's clock judges again what it held",
    "agenda": "the day's plan is deleted; a briefing is for the moment the user turned to something, which has passed",
    "connections": "the Agents Society's replies are important - held only at a limit - and answered as messages come",
    "agent_heartbeat": "on the agent heartbeat's next turn",
    "manual_work": "the user's own work: started again by them",
    "manual_scheduled": "a scheduled task runs at its own next time",
    "manual_lessons": "the user's own: started again by them",
    "experience_manual": "the user's own: started again by them",
    "manual_other": "the user's own: started again by them",
    "manual_chat": "the main chat's own",
    "judgment": "the judgment system looks again each minute",
    "other": "taken out of the application: nothing runs it",
}

#: How long the queue waits for the application to have started (a record left from before a restart is looked at in
#: the first minute - the features begin with the application).
READY_SECONDS = 300.0


def feature_of(task: str, module: str = "") -> str:
    """The feature a held task is resumed by - "" when it is left to its own clock (LEFT)."""
    task = str(task or "")
    if task in BY_TASK:
        return BY_TASK[task]
    if task.startswith("heartbeat:"):
        return ""
    if not module:
        from ..common import modules
        module = modules.module_of(task)
    module = str(module or "")
    # What the user started (their work, schedules, lessons) and what was taken out: never resumed from here.
    if module == "other" or module.startswith("manual") or module == "experience_manual":
        return ""
    for start, feature in BY_PREFIX:
        if task.startswith(start):
            return feature
    if task.startswith(("learning", "lessons_")) or task in ("experience", "notification_lessons"):
        return "learning"
    return BY_CLASS.get(module, "")


def why_left(task: str, module: str = "") -> str:
    """Why a held task is left to its own clock."""
    task = str(task or "")
    if task in LEFT:
        return LEFT[task]
    if task.startswith("heartbeat:"):
        return LEFT["heartbeat:"]
    return LEFT.get(str(module or ""), "it runs again at its own next turn")


def plan_of(held: Dict[str, Dict[str, Any]]) -> Tuple[List[Tuple[str, Dict[str, Dict[str, Any]]]], Dict[str, str]]:
    """The held tasks by feature, in ORDER - [(feature, {task: its record})] - and those left: {task: why}."""
    by: Dict[str, Dict[str, Dict[str, Any]]] = {}
    left: Dict[str, str] = {}
    for task, one in sorted((held or {}).items()):
        module = str((one or {}).get("module") or "")
        feature = feature_of(task, module)
        if feature:
            by.setdefault(feature, {})[task] = dict(one or {})
        else:
            left[task] = why_left(task, module)
    return [(feature, by[feature]) for feature in ORDER if feature in by], left


class ResumeQueue:
    """The features to resume, one at a time. `resumers`: {feature: callable(held tasks) -> what it said}; a feature
    with none is left to its own clock. `ready()`: whether the application has started."""

    def __init__(self, budget: Any, resumers: Dict[str, Callable[[Dict[str, Dict[str, Any]]], Any]],
                 ready: Callable[[], bool] = lambda: True) -> None:
        self.budget = budget
        self.resumers = dict(resumers or {})
        self.ready = ready
        self._lock = threading.Lock()
        self._queue: List[Tuple[str, Dict[str, Dict[str, Any]]]] = []
        self._going = False
        self._thread: Optional[threading.Thread] = None
        #: What the last resumes did: [{"feature", "tasks", "said" | "error" | "held_again"}] - the newest last.
        self.done: List[Dict[str, Any]] = []
        #: Run the queue on a thread of its own (False in a test: at once, on the caller's).
        self.threaded = True

    # -- told -----------------------------------------------------------------------------------------------------
    def resumed(self, said: Dict[str, Any]) -> List[str]:
        """"usage.resumed" (models/usage_budget.py `look`): its features queued - each once - and begun. The features
        queued."""
        plan, left = plan_of(dict((said or {}).get("held") or {}))
        for task, why in left.items():
            log.info("held while the room was short, left to its own clock: %s - %s", task, why)
        queued: List[str] = []
        with self._lock:
            waiting = {feature for feature, _tasks in self._queue}
            for feature, tasks in plan:
                if feature not in self.resumers:
                    log.info("held while the room was short, no way to resume it now: %s (%s)", feature,
                             ", ".join(sorted(tasks)))
                    continue
                if feature in waiting:                 # queued already: once a drop, its tasks with it
                    for one, kept in self._queue:
                        if one == feature:
                            kept.update(tasks)
                    continue
                self._queue.append((feature, dict(tasks)))
                queued.append(feature)
            self._queue.sort(key=lambda item: ORDER.index(item[0]) if item[0] in ORDER else len(ORDER))
            going = self._going
            if queued:
                self._going = True
        if not queued:
            return []
        names = list(dict.fromkeys(FEATURES.get(feature, feature) for feature in queued))
        try:
            self.budget.mark_resumed(names)
        except Exception:                              # pragma: no cover - the token line only
            log.debug("what is resumed could not be kept for the token line", exc_info=True)
        log.info("resuming what the room's hold held: %s", ", ".join(queued))
        if not going:
            if self.threaded:
                self._thread = threading.Thread(target=self._run, name="usage-resume", daemon=True)
                self._thread.start()
            else:
                self._run()
        return queued

    # -- one at a time --------------------------------------------------------------------------------------------
    def _run(self) -> None:
        began = time.monotonic()
        while not self._ready() and time.monotonic() - began < READY_SECONDS:
            time.sleep(2.0)
        ran: Dict[str, Any] = {}
        while True:
            with self._lock:
                if not self._queue:
                    self._going = False
                    return
                feature, tasks = self._queue.pop(0)
            try:
                self._one(feature, tasks, ran)
            except Exception:                          # pragma: no cover - the rest still go
                log.warning("a resume after the room's hold failed", exc_info=True)

    def _ready(self) -> bool:
        try:
            return bool(self.ready())
        except Exception:
            return True

    def _one(self, feature: str, tasks: Dict[str, Dict[str, Any]], ran: Dict[str, Any]) -> None:
        from .usage_budget import HELD_AT, tier_of
        # THE LEVEL READ AGAIN BEFORE EACH: held again (a fresh pause), it waits for the next time the room is back.
        try:
            level = self.budget.level()
        except Exception:
            level = "normal"
        holds = HELD_AT.get(level, ())
        if any(tier_of(task) in holds for task in tasks):
            self.budget.hold_again(tasks)
            log.info("not resumed - the room is short again (%s): %s", level, feature)
            self.done.append({"feature": feature, "tasks": sorted(tasks), "held_again": level})
            return
        after = BEHIND.get(feature)
        if after and after in ran and not _stopped(ran[after]):
            log.info("resumed behind %s's round: %s", after, feature)
            self.done.append({"feature": feature, "tasks": sorted(tasks), "said": {"behind": after}})
            return
        try:
            said = self.resumers[feature](tasks)
        except Exception as exc:
            log.warning("%s could not be resumed after the room's hold", feature, exc_info=True)
            self.done.append({"feature": feature, "tasks": sorted(tasks), "error": str(exc)[:300]})
            return
        ran[feature] = said
        log.info("resumed after the room's hold: %s (%s)", feature, ", ".join(sorted(tasks)))
        self.done.append({"feature": feature, "tasks": sorted(tasks), "said": said})
        del self.done[:-50]


def _stopped(said: Any) -> bool:
    """A round that did not go (skipped, blocked, failed) sets nothing going behind it."""
    return not isinstance(said, dict) or bool(said.get("skipped") or said.get("blocked") or said.get("error"))


__all__ = ["ResumeQueue", "FEATURES", "ORDER", "LEFT", "feature_of", "why_left", "plan_of"]
