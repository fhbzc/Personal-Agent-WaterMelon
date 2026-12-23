"""THE SUBSCRIPTION'S ROOM, KEPT (the user, 2026-11-22: "如果用户是用cli subscription, 能不能获知用户的plan是怎么样的，然后智能
adjust token用量" - "订阅用量方案开始做" - "不要让用户自己选套餐，不是根据5h, weekly limit dynamical adjust吗").

NO PLAN ASKED, NO ROOM GUESSED. Claude Code says it on every call (its stream's `rate_limit_event`, read from the
client itself 2026-11-22): `rate_limit_info.unifiedWindows` - for `five_hour` and `seven_day` (and the per-model
weekly ones), how much of the window is used (`utilization`, 0-1) and when it resets (`resetsAt`, epoch seconds), with
its status (allowed / allowed_warning / rejected); and, at a limit, its sentence "You've hit your session limit ·
resets 3:45pm". That share is the whole of the plan's use - the user's own Claude Code too - so it is what is paced by.
Each window's last word holds till that window resets (no call of the app's: nothing of the app's added to it).

The room kept by levels, calls by how much they matter:
- FOREGROUND (the user is waiting: the chat, a work they asked for - and whatever they started from the chat, every
  call of it: `tier_of` from_chat, the user, 2026-11-23) always goes;
- IMPORTANT (deadlines, the plan, checks, approvals, replies to people) goes until a limit is hit;
- BACKGROUND (the rest) is held from PAUSE; OPTIONAL background (Play's art, the newspaper, briefings, linking,
  taking work on, co-play, reading) already from SAVE.
PAUSE at the share the app may use - all but what the user keeps for themselves ("keep for me"); SAVE ONLY BY THE
PACE - a window used faster than its time goes (on as it is, it would reach PAUSE before it resets) - or the client's
own warning (the user, 2026-12-01: three quarters of the share used with hours left was said "used fast" - "去掉第 2 条
... 可以的"); BLOCKED until the reset after a limit is hit. Nothing said yet by the client: nothing held. A held
call is refused as a limit is (RATE_LIMITED, temporary): whatever asked tries again at its next turn - after the
reset, that is the catching up.

AND RESUMED ONCE THE ROOM COMES BACK (the user, 2026-11-23: "你之前pause了之后，有token了要resume之前pause的activity"): each
call held is recorded (`note_held`, HELD_KEY); once a minute (`look`, on the activity clock) what the level no longer
holds is taken out of the record and told ("usage.resumed") - each feature then resumed by its own "now" path, one
after another (models/usage_resume.py), not at its next turn hours away.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterator, List, Optional

log = logging.getLogger(__name__)

#: The one the app keeps (set by the app); the provider tells it what it sees.
BUDGET: Optional["UsageBudget"] = None

#: THE ROOM KEPT PER PROVIDER (the user, 2026-11-23: "要注意要有对应的小模型，token plan extraction, 基于token plan的限制等等"):
#: each provider whose plan is read keeps its own windows, and the level is that of the provider the calls go to (the
#: list's first - `UsageBudget.current`). Claude Code's are kept where they always were ("usage.windows",
#: "usage.blocked_until"); another's under its own name ("usage.windows.antigravity"). A NEW ONE (Kimi Code CLI, Qwen
#: Code) is added here and gives its own plan reader: what it reads told with `seen_windows(provider, {"5h": {"share",
#: "resets", "status"}, "7d": ...})`, a limit it meets with `seen_limit_hit(detail, provider)` - nothing else changes.
CLAUDE = "claude_code"
#: KIMI CODE, QWEN CODE AND CODEX'S WINDOWS TOO (the user, 2026-11-23: "你这些都加上" - "另外你gpt codex什么的也有token低的
#: extraction吧"), each read by its own reader; DEEPSEEK'S AND MOONSHOT'S BALANCE (their APIs say it to the key): a
#: balance low is a limit too (`seen_balance`) - "save" below BALANCE_LOW, "blocked" when none is left.
PLAN_KEPT = ("claude_code", "antigravity", "kimi_code", "qwen_code", "codex", "deepseek", "moonshot")
#: A balance below this (in its own currency) saves; one the service says is spent blocks. A balance's word stands
#: BALANCE_STANDS seconds - then it is read again, or no longer paced by.
BALANCE_LOW, BALANCE_STANDS = 2.0, 3600.0


def _key(base: str, provider: str) -> str:
    """Where a provider's room is kept in the kv: Claude Code's as before, another's under its name."""
    return base if provider == CLAUDE else f"{base}.{provider}"

KEEP_FOR_ME = 30                     # percent kept for the user's own use, by default
WINDOW_SECONDS = {"5h": 5 * 3600, "7d": 7 * 24 * 3600}
#: The pace is read only once this much of a window has gone - at its start, one call is most of what was used.
PACE_FROM = 0.2
#: THE LEAST KEPT FOR THE USER as a window runs out (`standing` - their share, made smaller with the time left).
KEEP_FLOOR = 0.05
SUMS_FOR = 60                        # the app's own use read again after this many seconds

FOREGROUND = {"agent_instruction", "instruction_chat", "instruction_screen", "screen_steps", "chat_command", "chat_browser", "chat_fast", "search_query", "chat_goes_on", "chat_followup", "chat_history_summary", "work_run", "work_draft",
              "work_society_send", "event_thread", "diagnostic", "model_check", "agent_follow_up"}
IMPORTANT = {"agenda_triage", "check a deadline's thing is done already", "check a reminder is still so",
             "heartbeat_notify", "heartbeat_trigger", "trigger", "approvals_done", "agent_check", "agent_follow_up_plan",
             "after_todo", "todo_check", "society_reply", "society_group_reply",
             "society_calendar_answer", "society_calendar_act", "society_group_write", "society_who_is_it", "society_rewrite", "reply_person",
             "know what the user waits for", "look for the answer the user waits for", "scheduled_task",
             "task_completion", "verification", "report_events", "report_progress", "report_merge", "report_order", "approval_letter_summary",
             "report_grouped", "agenda_plan", "agenda_review",
             # THE PROJECT PICTURES (heartbeat/pictures/; the user, 2026-11-22): the picture and its history's summary
             # - what the work stands on, held only at a limit. Its words are written in the display language, with no
             # call to translate them (2026-11-23): "project_picture_translate" stays for its old calls' tier.
             "project_picture", "project_picture_translate", "project_context_summary",
             # THE MORNING AND EVENING SUMMARIES (agent/notify_model/summaries.py; the user, 2026-11-22, the redesign's
             # section 7: built in, "tier important") - one small call each at most.
             "notify_model_summary",
             # THE JUDGMENT SYSTEM'S LOOK (heartbeat/judgment/; the user, 2026-11-22: "judgment system 60s small model
             # (important)"): a heads-up and a scam warning come of it - held only at a limit.
             "judgment_look",
             # ITS HELD HEADS-UPS LOOKED AT AGAIN after a heartbeat (2026-11-29) - one small call, only when one is held.
             "judgment_recheck",
             # THE WORK STAGE (agent/work_stage/; the user, 2026-11-22): the work scheduler, and an URGENT work
             # session's run - held only at a limit. The other sessions' runs ("work_session") and the round's small
             # batch ("work_small_batch") are background: held from PAUSE (the small batch waits from SAVE, by the
             # allocator).
             "work_scheduler", "work_session_urgent",
             # v4-light (agent/things/): the work step in the scheduler's place - important, as it was.
             "work_step",
             # A SESSION'S REVIEWER, AS ITS SESSION (agent/work_stage/reviewer.py, item 2b): an urgent one's important;
             # the other's ("work_session_reviewer") background, as its run.
             "work_session_urgent_reviewer",
             # THE NOTIFICATION MODEL (agent/notify_model/; the user, 2026-11-22: "notification model + daily report
             # (important)"): its batch, the report's check, the outlet's "the same thing?", a to-do's evidence.
             "notify_model", "notify_model_check", "notify_model_same", "notify_done_check",
             # THE SOCIETY CHECKER'S URGENCY LOOK (society/checker.py; the user, 2026-11-22: "Society checker (urgent
             # important / summary background)"): a message's time today must not wait - held only at a limit.
             "society_checker_urgency"}
#: BACKGROUND, WHATEVER ITS NAME HOLDS (OPTIONAL_PARTS would take "recommend" for optional): the large model's
#: recommendation the judgment system's look flags (the user, 2026-11-22) - held from PAUSE.
BACKGROUND = {"judgment_recommendation", "instruction_update",
              # THE SOCIETY CHECKER'S MATCH AND ITS 12-HOUR SUMMARY (society/checker.py): background, held from PAUSE.
              "society_checker_match", "society_checker_summary",
              # THE MAIN CHAT'S POST-ANSWER CALL AND ITS BACKGROUND SUMMARY (agent/chat_writes.py, item 7b; the user,
              # 2026-11-22): background - a held post-answer call is caught up by the next summary.
              "chat_after_answer", "chat_steps_fold", "chat_steps_promote",
              # THE CHAT'S SUMMARY POINT (agent/chat_digest.py `_point`; the user, 2026-11-24: "1-4都做") - a mark for
              # the user's eyes only, made while quiet: held from PAUSE, made at a later look.
              "chat_summary_point",
              # THE EXAMPLE LIBRARY'S TAGS (learning/examples.py, item 9; the user, 2026-11-22: "learning (background)") -
              # held from PAUSE, though its name holds "learning".
              "learning_examples",
              # ITS GROUPS (learning/examples.py `regroup`, 2026-12-13) - background as the tagging it follows.
              "learning_example_groups",
              # THE SMALL BATCH'S REFERENCE FOLLOW-UP (agent/work_stage/references.py; the user, 2026-11-23): as the
              # small batch it follows - background.
              "work_small_reference",
              # PLAY'S KEEPSAKES (agent/playkeepsakes.py; the user, 2026-11-24: "They run as background work") - held from
              # PAUSE, though their names hold "play"; tagged with their size ("...:large"), their own tier all the same.
              "play_world_keepsake_conceive", "play_world_keepsake_find", "play_world_keepsake_paint",
              "play_world_keepsake_pixels",
              "play_world_keepsake_look",
              # THE REFLECTION AND THE AGENT'S CHATS (the user, 2026-12-14) - background: held from
              # PAUSE; a reflection held is done at a later heartbeat, a chat held is not started, a work's cold start
              # held lets the work begin as it would have.
              # THE NEW REFLECTION (agent/reflection/run.py, 2026-12-20): a step held is done at a later heartbeat.
              "reflection_scenes", "reflection_week_scenes", "reflection_week", "reflection_day", "reflection_people",
              "reflection_bring_up",
              "reflection_sort", "reflection_sort_settle", "reflection_find", "reflection_edit", "reflection_plan",
              "work_cold_start", "agent_chat_open",
              "search_tuning", "search_tuning_apply",
              # ITS RANDOM WANDER (the old reflection's wander.py, deleted 2026-12-20; the user, 2026-12-16: "v5就行") - held as the rest; a run
              # held goes on later from where it stopped.
              "reflection_wander_pick", "reflection_wander_translate", "reflection_wander_small",
              "reflection_wander_review"}
#: The heartbeat's steps ("heartbeat:step_state", "heartbeat:step_monitor", ...) and the state heartbeat's calls.
HEARTBEAT_PARTS = ("heartbeat:", "heartbeat_", "state_heartbeat")
OPTIONAL_PARTS = ("play", "newspaper", "reading", "co_play", "heads_up", "brief", "hang activity", "take on",
                  "recommend", "connections", "lessons", "english", "interests", "learning", "reserve",
                  # THE QUESTION AGENT'S TWO LOOKS (agent/question_agent/; the user, 2026-11-22, the redesign's section
                  # 39: "question agent (optional)") - and it asks only while the room is normal anyway.
                  "question_agent",
                  # THE GROWTH'S DAILY EVALUATION (agent/growth.py, 2026-12-03): nice to have - held from SAVE, tried
                  # again after a later heartbeat.
                  "growth")
#: The tiers held at each level (`check`); the foreground never is.
HELD_AT = {"normal": (), "save": ("optional",), "pause": ("background", "optional"),
           "blocked": ("important", "background", "optional")}
#: What a held call is refused with (`check`; common/logging/setup.py HELD_WORDS).
HELD = "held to keep the subscription's room"
#: WHAT WAS HELD, KEPT TILL THE ROOM COMES BACK (the user, 2026-11-23: "你之前pause了之后，有token了要resume之前pause的
#: activity"): each task a call was refused for - its class (common/modules.py), its tier, the level then, when first
#: and last held and how often - in the kv, one small JSON; written at most once a minute a task, at most HELD_MOST
#: tasks. `look` (once a minute, on the activity clock) finds what may go again; models/usage_resume.py resumes it.
HELD_KEY, RESUMED_KEY = "usage.held", "usage.resumed"
HELD_WRITE_SECONDS, HELD_MOST, LOOK_SECONDS = 60.0, 100, 60.0
#: How long the side panel's token line says what is resumed (notes.js sideUsageBar).
RESUMED_SHOWN_SECONDS = 5 * 60
_LEVEL_ORDER = ("normal", "save", "pause", "blocked")
#: WHICH TOKENS ARE SHORT, IN WORDS (the user, 2026-11-22: "也要让他知道是token不够而不是没有subscription") - each an entry
#: of the interface's tables (api/web/lang/zh.json), said in the display language.
WINDOW_WORDS = {"5h": "the 5-hour limit is used up", "7d": "the weekly limit is used up",
                "": "the usage limit is reached", "hold": "paused to keep the subscription's room",
                # AN API'S BALANCE (DeepSeek, Moonshot; the user, 2026-11-23).
                "balance": "the account's balance is running out"}


#: THE CHAT'S OWN BACKGROUND, WHAT THE USER DID NOT ASK FOR (the user, 2026-11-23): its post-answer write and its
#: summary's folds and promotions (agent/chat_writes.py), the chat digest, a picture's summary -
#: background even where they would be made on the chat's own thread.
CHAT_OWN_BACKGROUND = {"chat_after_answer", "chat_steps_fold", "chat_steps_promote", "chat_digest",
                       "chat_picture_summary", "chat_summary_point"}
#: The classes of what the user starts (common/modules.py CLASSES "manual") that the chat starts at their word - a
#: work handed over from the chat, its lessons, its stages, a diagnostic: in the bar's lists (`waits`) as from the
#: chat, foreground. Scheduled tasks run by their own clock.
CHAT_STARTS = ("manual_work", "manual_lessons", "experience_manual", "manual_other")


def tier_of(task: str, from_chat: bool = False) -> str:
    """How much a call matters. `from_chat`: made for something the user started from the chat (common/observability/
    started.py started_from_chat) - FOREGROUND, whatever its task (the user, 2026-11-23: "是的，通过chat启动的事情，都算
    前台"): a work run handed over from the chat, its every call - its final checks and its reviewer too -, a summary
    document asked for; never held at save or pause, only a real limit stops it, as the chat itself. The chat's own
    background (CHAT_OWN_BACKGROUND) stays as it is."""
    task = str(task or "")
    if task in FOREGROUND or (from_chat and task not in CHAT_OWN_BACKGROUND):
        return "foreground"
    # A task named "..._review" that is background by name (the reflection's wander's "reflection_wander_review", the
    # user, 2026-12-16: "v5就行") is not an outside reviewer's check: background as the rest of its run.
    if task in IMPORTANT or (task.endswith("_review") and task not in BACKGROUND):
        return "important"
    # EVERY STEP OF THE HEARTBEAT, AND THE STATE HEARTBEAT (the user, 2026-11-22: "heartbeat 的每步都是重要（包括
    # stateheartbeat)"): what the rest stands on - the states, the people, the reminders and what is done - goes on
    # while the room is short; held only at a limit.
    if task.startswith(HEARTBEAT_PARTS):
        return "important"
    if task in BACKGROUND or task.split(":", 1)[0] in BACKGROUND:     # a call tagged with its cause, its task's
        return "background"
    lowered = task.lower()
    return "optional" if any(part in lowered for part in OPTIONAL_PARTS) else "background"


# -- THE CHAT FIRST (the user, 2026-11-24: "为什么这个也花了10秒" - "1+2=?" answered by the quick voice in 9.5 s, beside
# the full agent, the judgment look, Play's keepsake paint and how the user talks, all at once; 2.4 s quiet). While a chat
# turn is in flight - from the message sent till its answer is out (agent/two_speed.py) - a call that is not foreground
# (`tier_of`: important, background, optional - Play, the heartbeat's judgment, summaries, learning ...) does not START:
# it waits (`ChatFirst.wait`, models/manager.py) till no turn is in flight, at most CHAT_FIRST_SECONDS. A call already
# running is never stopped; the foreground - the chat itself, the full agent begun beside the quick voice, whatever the
# user started from the chat - is never held, nor anything made on a thread that serves the chat (`started.chat_now`):
# the turn could otherwise wait on its own call.
#: The longest a call waits for the chat (the user, 2026-11-24: "at most ~60 s").
CHAT_FIRST_SECONDS = 60.0
#: A turn marked in flight longer than this no longer holds anything (one never marked done, by a fault).
CHAT_TURN_STALE_SECONDS = 300.0
_serving = threading.local()


@contextmanager
def serving_chat() -> Iterator[None]:
    """The calls made on this thread meanwhile serve a chat turn (agent/two_speed.py): never held for it."""
    before = getattr(_serving, "on", False)
    _serving.on = True
    try:
        yield
    finally:
        _serving.on = before


def chat_holds(task: str, from_chat: bool = False) -> bool:
    """Whether a call of `task` waits while the chat answers: not foreground, and not made on a thread serving it."""
    if tier_of(task, from_chat) == "foreground" or getattr(_serving, "on", False):
        return False
    try:
        from ..common.observability.started import chat_now
        if chat_now():
            return False
    except Exception:                      # pragma: no cover - then by its tier alone
        pass
    return True


class ChatFirst:
    """The chat turns in flight of one application (its ModelManager's `chat_first`), and the calls that wait for them."""

    def __init__(self) -> None:
        self._turns: Dict[str, float] = {}
        self._changed = threading.Condition()

    def begun(self, turn: str) -> None:
        """A chat turn in flight (the user's message sent): what is not foreground waits from now (`wait`)."""
        with self._changed:
            self._turns[str(turn)] = time.monotonic()

    def done(self, turn: str) -> None:
        """The chat turn's answer is out (or it ended): what waited for it goes, once no other turn is in flight."""
        with self._changed:
            if self._turns.pop(str(turn), None) is not None:
                self._changed.notify_all()

    def _going(self, now: float) -> bool:
        return any(now - began < CHAT_TURN_STALE_SECONDS for began in self._turns.values())

    def in_flight(self, now: Optional[float] = None) -> bool:
        """Whether a chat turn is in flight now - one marked longer than CHAT_TURN_STALE_SECONDS ago no longer counts."""
        with self._changed:
            return self._going(time.monotonic() if now is None else now)

    def wait(self, task: str, from_chat: bool = False, most: Optional[float] = None) -> float:
        """A call about to start: held while a chat turn is in flight (`chat_holds`), at most `most` seconds
        (CHAT_FIRST_SECONDS). The seconds it waited (0.0 when it was not held)."""
        if not chat_holds(task, from_chat) or not self.in_flight():
            return 0.0
        most = CHAT_FIRST_SECONDS if most is None else float(most)
        began = time.monotonic()
        with self._changed:
            while True:
                now = time.monotonic()
                left = most - (now - began)
                if left <= 0 or not self._going(now):
                    break
                self._changed.wait(min(left, 1.0))
        waited = time.monotonic() - began
        log.info("a %s call (%s) waited %.1f s for the chat's answer", tier_of(task, from_chat), task, waited)
        return waited


def seen_rate_limit(info: Dict[str, Any]) -> None:
    if BUDGET is not None:
        BUDGET.rate_limit(info)


def seen_limit_hit(detail: str, provider: str = CLAUDE) -> None:
    if BUDGET is not None:
        BUDGET.limit_hit(detail, provider=provider)


def seen_windows(provider: str, windows: Dict[str, Dict[str, Any]], credits: str = "") -> None:
    """A provider's plan as its own reader read it (`PLAN_KEPT`): {"5h" / "7d": {"share" 0-1, "resets" epoch seconds or
    None, "status"}}, and its credits as said."""
    if BUDGET is not None:
        BUDGET.seen_windows(provider, windows, credits=credits)


def seen_balance(provider: str, amount: float, currency: str = "", available: bool = True) -> None:
    """An API's balance as its own reader read it (`PLAN_KEPT`; DeepSeek's, Moonshot's): low - a limit; none - closed."""
    if BUDGET is not None:
        BUDGET.seen_balance(provider, amount, currency=currency, available=available)


def note_held(task: str) -> None:
    """What would have called a model and did not, for the room's hold (Play's growth asks first - agent/playworld.py):
    kept as a refused call is, to be resumed once the room comes back (the user, 2026-11-23) - only while the room's
    level holds it (a limit the client met is not the room's: nothing kept)."""
    if BUDGET is not None:
        try:
            BUDGET.check(task)
        except Exception:                  # pragma: no cover - a record, never in the way
            log.debug("a held task could not be noted", exc_info=True)


def token_pause(availability: Any) -> Optional[Dict[str, Any]]:
    """NOT ENOUGH TOKENS, TOLD APART (the user, 2026-11-22: "token不够的时候和没有subscription处理的情况应该分开（包括play什么的
    暂停，也要让他知道是token不够而不是没有subscription)"): for a refusal that is a usage window used up, a rate limit or
    the room kept here (RATE_LIMITED) - {"held": the room's own hold, "level", "window": "5h" / "7d" / "" not said,
    "back": when it should come back (a datetime, None not known)}; None for any other refusal."""
    state = getattr(availability, "state", None)
    if str(getattr(state, "value", state) or "") != "rate_limited":
        return None
    reason = str(getattr(availability, "reason", "") or "")
    lowered = reason.lower()
    standing = BUDGET.standing() if BUDGET is not None else {"level": "normal", "window": "", "back": None}
    if HELD in lowered:
        found = re.search(r"\((save|pause|blocked)\)", lowered)
        return {"held": True, "level": found.group(1) if found else standing["level"],
                "window": standing["window"], "back": standing["back"], "why": standing.get("why", "")}
    window = ("7d" if "week" in lowered else
              "5h" if any(one in lowered for one in ("session limit", "5-hour", "five-hour", "5 hour", "5h limit"))
              else standing["window"] if standing["level"] == "blocked" else "")
    back = None
    try:                                   # as the client said it: "resets 11:50pm (Europe/Lisbon)", "Try again at 3 PM"
        from ..agent.work.runner import limit_resets_at
        status = str(getattr(availability, "rate_limit_status", "") or "")
        at = limit_resets_at(reason) or (limit_resets_at(f"resets {status}") if status else None)
        back = datetime.fromtimestamp(at, timezone.utc) if at else None
    except Exception:                      # pragma: no cover - read as best it can be
        log.debug("when the limit resets could not be read", exc_info=True)
    if back is None and "resets" in lowered:
        back = _reset_time(reason.lower().split("resets", 1)[1], datetime.now(timezone.utc))
    if back is None and standing["level"] == "blocked":
        back = standing["back"]
    return {"held": False, "level": "blocked", "window": window, "back": back}


def window_words(pause: Dict[str, Any]) -> str:
    """Which tokens are short, as WINDOW_WORDS says it: the room's hold (save, pause) as such; else the window."""
    if pause.get("held") and pause.get("level") in ("save", "pause"):
        return WINDOW_WORDS["hold"]
    return WINDOW_WORDS.get(str(pause.get("window") or ""), WINDOW_WORDS[""])


_DAYS = {"en": ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"), "zh": ("周一", "周二", "周三", "周四", "周五", "周六", "周日")}


def said_time(at: Optional[datetime], code: str = "en", now: Optional[datetime] = None) -> str:
    """When, on this computer's clock: "15:45" today, "Mon 15:45" this week, "11-30 15:45" later; "" not known."""
    if at is None:
        return ""
    local, today = at.astimezone(), (now or datetime.now(timezone.utc)).astimezone()
    clock = local.strftime("%H:%M")
    if local.date() == today.date():
        return clock
    if timedelta(0) < local - today < timedelta(days=6):
        return f"{_DAYS.get(code, _DAYS['en'])[local.weekday()]} {clock}"
    return f"{local.strftime('%m-%d')} {clock}"


def _share(value: Any) -> Optional[float]:
    """The client's utilization, 0-1 (a percent read as one)."""
    try:
        used = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, used / 100.0 if used > 1.0 else used)


def _window_of(kind: str) -> str:
    kind = str(kind or "")
    return "5h" if kind in ("five_hour", "") else ("7d" if kind.startswith("seven_day") and "overage" not in kind
                                                   else "")


def _reset_after(text: str, now: datetime) -> Optional[datetime]:
    """"in 2h 5m", "in 3 hours", "in 40 minutes", "in 2 days" - from now; None when the words give no such time."""
    found = re.search(r"\bin\s+((?:\d+(?:\.\d+)?\s*(?:d|days?|h|hrs?|hours?|m|mins?|minutes?)\b[\s,and]*)+)",
                      str(text or ""), re.I)
    if not found:
        return None
    seconds = 0.0
    for amount, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([a-z]+)", found.group(1), re.I):
        unit = unit.lower()
        seconds += float(amount) * (86400 if unit.startswith("d") else 3600 if unit.startswith("h") else 60)
    return now + timedelta(seconds=seconds) if seconds else None


def _reset_time(text: str, now: datetime) -> Optional[datetime]:
    """"3:45pm", "Mon 12:00am", "11:50pm (Europe/Lisbon)" - the next such time on this computer's clock."""
    found = re.search(r"(?:(mon|tue|wed|thu|fri|sat|sun)\w*\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", str(text or ""), re.I)
    if not found:
        return None
    day, hour, minute, half = found.group(1), int(found.group(2)), int(found.group(3) or 0), (found.group(4) or "").lower()
    if half == "pm" and hour < 12:
        hour += 12
    if half == "am" and hour == 12:
        hour = 0
    local = now.astimezone()
    at = local.replace(hour=hour % 24, minute=minute, second=0, microsecond=0)
    if day:
        wanted = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].index(day.lower()[:3])
        at += timedelta(days=(wanted - at.weekday()) % 7)
    if at <= local:
        at += timedelta(days=7 if day else 1)
    return at.astimezone(timezone.utc)


class UsageBudget:
    def __init__(self, db: Any, config: Any) -> None:
        self.db, self.config = db, config
        self._lock = threading.Lock()
        self._sums: Dict[str, Dict[str, Any]] = {}
        #: Each provider's windows (`PLAN_KEPT`), read from the kv when first asked of.
        self._by_provider: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self._windows = self._loaded(CLAUDE)
        #: Which provider the calls go to now - the list's first (set by the application); None: Claude Code's, as
        #: before the room was kept per provider.
        self.provider_of: Optional[Any] = None
        # WHAT WAS HELD (HELD_KEY; the user, 2026-11-23): the kv is the record - a run's own process writes to it too -;
        # here only what was held since this process last wrote each task, and when it did.
        self._held_since: Dict[str, Dict[str, Any]] = {}
        self._held_written: Dict[str, float] = {}
        self._looked = 0.0
        self._last_level = ""
        #: Told when what was held may go again (the application's bus: "usage.resumed") - `look`.
        self.publish: Optional[Any] = None

    # -- kept ------------------------------------------------------------------------------------------------------
    def _kv(self, key: str) -> str:
        try:
            row = self.db.query_one("SELECT value FROM kv WHERE key = ?", (key,))
        except Exception:
            return ""
        return str(row["value"]) if row is not None else ""

    def _set(self, key: str, value: str) -> None:
        try:
            self.db.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                            (key, value))
        except Exception:
            log.debug("the usage could not be kept", exc_info=True)

    def _loaded(self, provider: str) -> Dict[str, Dict[str, Any]]:
        try:
            kept = json.loads(self._kv(_key("usage.windows", provider)) or "{}")
            windows = {key: dict(value) for key, value in kept.items() if isinstance(value, dict)} \
                if isinstance(kept, dict) else {}
        except ValueError:
            windows = {}
        self._by_provider[provider] = windows
        return windows

    def _of(self, provider: str) -> Dict[str, Dict[str, Any]]:
        """A provider's windows, as kept (under the lock)."""
        if provider == CLAUDE:
            return self._windows
        found = self._by_provider.get(provider)
        return found if found is not None else self._loaded(provider)

    def current(self) -> str:
        """THE PROVIDER THE CALLS GO TO (the user, 2026-11-23): the list's first, as the application says it, where its
        plan is read (`PLAN_KEPT`); any other - an API, Codex, the stand-in - Claude Code's room, as it always was."""
        try:
            said = str(self.provider_of() or "") if callable(self.provider_of) else ""
        except Exception:                          # pragma: no cover - the list unreadable: as before
            said = ""
        return said if said in PLAN_KEPT else CLAUDE

    @staticmethod
    def applies(provider: str) -> bool:
        """Whether this provider's plan is read and kept (`PLAN_KEPT`)."""
        return str(provider or "") in PLAN_KEPT

    @property
    def protecting(self) -> bool:
        """SMART TOKEN PROTECTION ON (the user, 2026-12-01: "setting里加个按钮是否开启智能token保护，默认是开启"): off, the room
        is never saved nor paused - only a real limit stops a call."""
        return bool(self.config.get("usage_protection", True))

    @property
    def keep_for_me(self) -> int:
        try:
            return max(0, min(90, int(self.config.get("usage_keep_for_me", KEEP_FOR_ME))))
        except (TypeError, ValueError):
            return KEEP_FOR_ME

    # -- what is seen ----------------------------------------------------------------------------------------------
    def _seen(self, window: str, share: Optional[float], resets: Any, status: str, now: float,
              provider: str = CLAUDE) -> None:
        if not window:
            return
        kept = self._of(provider)
        one = dict(kept.get(window) or {})
        if share is not None:
            # The weekly ones (all models, one model's): the most used of them is the weekly window's.
            if window == "7d" and one.get("seen", 0) > now - 5 and one.get("share") is not None:
                share = max(share, float(one["share"]))
            one["share"] = share
        try:
            if resets:
                one["resets"] = float(resets)
        except (TypeError, ValueError):
            pass
        if status:
            one["status"] = status
        one["seen"] = now
        kept[window] = one

    def rate_limit(self, info: Dict[str, Any]) -> None:
        """The client's own word (its rate_limit_event): each window's share used, when it resets, its status."""
        info = dict(info or {})
        now = time.time()
        with self._lock:
            windows = info.get("unifiedWindows")
            if isinstance(windows, dict):
                for kind, said in windows.items():
                    if isinstance(said, dict):
                        self._seen(_window_of(kind), _share(said.get("utilization")), said.get("resetsAt"),
                                   str(said.get("status") or ""), now)
            # The window it speaks of (rateLimitType), when it says one.
            self._seen(_window_of(str(info.get("rateLimitType") or "")), _share(info.get("utilization")),
                       info.get("resetsAt"), str(info.get("status") or ""), now)
            kept = json.dumps(self._windows)
        self._set("usage.windows", kept)
        if str(info.get("status") or "") == "rejected" and info.get("resetsAt"):
            try:
                self._set("usage.blocked_until",
                          datetime.fromtimestamp(float(info["resetsAt"]), timezone.utc).isoformat())
            except (TypeError, ValueError, OSError):
                pass

    def limit_hit(self, detail: str, now: Optional[datetime] = None, provider: str = CLAUDE) -> None:
        """A limit hit: closed till it resets; that window full."""
        now = now or datetime.now(timezone.utc)
        text = str(detail or "")
        resets = text.split("resets", 1)[1] if "resets" in text.lower() else ""
        until = _reset_time(resets, now)
        if until is None and provider != CLAUDE:
            # Another client's words for when (Antigravity's are not documented): "try again in 2h 5m", "in 40 minutes";
            # Codex's "Try again at 3:45 PM." / "Try again at Nov 24th, 2026 3:45 PM." (codex-rs protocol/src/error.rs;
            # the user, 2026-11-23), read as the work runner reads a limit's reset.
            try:
                from ..agent.work.runner import limit_resets_at
                at = limit_resets_at(text, now.timestamp())
                until = datetime.fromtimestamp(at, timezone.utc) if at else None
            except Exception:                      # pragma: no cover - read as below
                until = None
            until = until or _reset_after(text, now)
        until = until or now + timedelta(hours=1)
        self._set(_key("usage.blocked_until", provider), until.isoformat())
        lowered = text.lower()
        window = ("7d" if "weekly" in lowered else "5h") if provider == CLAUDE else (
            "7d" if "week" in lowered or "7-day" in lowered or "seven-day" in lowered else "5h")
        with self._lock:
            self._seen(window, 1.0, until.timestamp(), "rejected", time.time(), provider=provider)
            kept = json.dumps(self._of(provider))
        self._set(_key("usage.windows", provider), kept)

    def seen_windows(self, provider: str, windows: Dict[str, Dict[str, Any]], credits: str = "") -> None:
        """A PROVIDER'S PLAN AS ITS OWN READER READ IT (`PLAN_KEPT`; the user, 2026-11-23: "token plan extraction"):
        each window's share used (0-1), when it resets (epoch seconds) and its status - kept as Claude Code's are, and
        a window said "rejected" closes the room till it resets. `credits`: what it said of its credits, as said
        (shown, never paced by)."""
        now = time.time()
        provider = str(provider or CLAUDE)
        if credits:
            self._set(_key("usage.credits", provider), str(credits)[:200])
        blocked: Optional[float] = None
        with self._lock:
            for window, said in (windows or {}).items():
                if window not in WINDOW_SECONDS or not isinstance(said, dict):
                    continue
                resets = said.get("resets")
                if isinstance(resets, datetime):
                    resets = resets.timestamp()
                status = str(said.get("status") or "")
                share = _share(said.get("share"))
                self._seen(window, share, resets, status, now, provider=provider)
                if (status == "rejected" or (share is not None and share >= 1.0)) and resets:
                    blocked = max(blocked or 0.0, float(resets))
            kept = json.dumps(self._of(provider))
        self._set(_key("usage.windows", provider), kept)
        if blocked:
            try:
                self._set(_key("usage.blocked_until", provider),
                          datetime.fromtimestamp(blocked, timezone.utc).isoformat())
            except (OverflowError, OSError, ValueError):
                pass

    def seen_balance(self, provider: str, amount: float, currency: str = "", available: bool = True) -> None:
        """AN API'S BALANCE (the user, 2026-11-23: "token plan extraction, 基于token plan的限制"): kept per provider
        ("usage.balance.<id>") with when it was read - a low balance saves, a spent one blocks (`standing`)."""
        try:
            amount = float(amount)
        except (TypeError, ValueError):
            amount = 0.0
        self._set(_key("usage.balance", str(provider or CLAUDE)), json.dumps(
            {"amount": amount, "currency": str(currency or ""), "available": bool(available), "at": time.time()}))

    def balance(self, provider: Optional[str] = None, now: Optional[float] = None) -> Dict[str, Any]:
        """The balance last read and still standing (BALANCE_STANDS) - {} when none is."""
        provider = provider or self.current()
        try:
            said = json.loads(self._kv(_key("usage.balance", provider)) or "{}")
        except ValueError:
            return {}
        moment = time.time() if now is None else float(now)
        if not isinstance(said, dict) or moment - float(said.get("at") or 0) > BALANCE_STANDS:
            return {}
        try:
            low = float(self.config.get("usage_balance_low", BALANCE_LOW))
        except (TypeError, ValueError):
            low = BALANCE_LOW
        amount = float(said.get("amount") or 0.0)
        out = not said.get("available", True) or amount <= 0
        return {"amount": amount, "currency": str(said.get("currency") or ""), "out": out,
                "low": out or amount < low}

    def sums(self, force: bool = False, provider: Optional[str] = None) -> Dict[str, float]:
        """The app's own estimated cost through the client in the last 5 hours and 7 days - shown, never paced by."""
        provider = provider or self.current()
        with self._lock:
            known = self._sums.get(provider) or {}
            if not force and known and time.time() - known.get("at", 0) < SUMS_FOR:
                return dict(known)
        now = datetime.now(timezone.utc)
        out: Dict[str, float] = {"at": time.time()}
        for window, seconds in WINDOW_SECONDS.items():
            try:
                row = self.db.query_one("SELECT COALESCE(SUM(estimated_cost), 0) AS used FROM model_calls WHERE "
                                        "provider = ? AND created_at > ?",
                                        (provider, (now - timedelta(seconds=seconds)).isoformat()))
                out[window] = float(row["used"] or 0.0) if row is not None else 0.0
            except Exception:
                out[window] = 0.0
        with self._lock:
            self._sums[provider] = dict(out)
        return out

    def windows(self, now: Optional[float] = None, provider: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
        """Each window as last said and not reset since: its share, when it resets, how much of its time has gone -
        of `provider`'s plan, by default the one the calls go to (`current`)."""
        now = time.time() if now is None else now
        provider = provider or self.current()
        out: Dict[str, Dict[str, Any]] = {}
        with self._lock:
            kept = {key: dict(value) for key, value in self._of(provider).items()}
        for window, one in kept.items():
            resets = one.get("resets")
            if resets is not None and float(resets) <= now:
                continue                                  # reset since: nothing known of the new one yet
            if resets is None and now - float(one.get("seen", 0)) > WINDOW_SECONDS.get(window, 0):
                continue
            if one.get("share") is None:
                continue
            gone = None
            if resets is not None:
                gone = max(0.0, min(1.0, 1.0 - (float(resets) - now) / WINDOW_SECONDS[window]))
            out[window] = {"share": float(one["share"]), "resets": resets, "gone": gone,
                           "status": one.get("status", "")}
        return out

    def share(self, provider: Optional[str] = None) -> Dict[str, Any]:
        """How much of each window is used, 0-1, as the client last said it."""
        return {window: one["share"] for window, one in self.windows(provider=provider).items()}

    def level(self, now: Optional[datetime] = None, provider: Optional[str] = None) -> str:
        return self.standing(now, provider=provider)["level"]

    def standing(self, now: Optional[datetime] = None, provider: Optional[str] = None) -> Dict[str, Any]:
        """THE LEVEL, THE WINDOW THAT SETS IT ("5h", "7d", "" not known) AND WHEN IT SHOULD COME BACK (the user, 2026-11-22:
        "pause的时候sidebar上面可以有一个条显示当前token比较低"): "back" - a datetime, the reset of the window that holds it
        (of the last of them, when several do), or the end of a block; None when not known (normal: none)."""
        now = now or datetime.now(timezone.utc)
        provider = provider or self.current()
        windows = self.windows(now.timestamp(), provider=provider)

        def latest(names: List[str]) -> Dict[str, Any]:
            timed = [(float(windows[one]["resets"]), one) for one in names if windows[one].get("resets")]
            name = max(timed)[1] if timed else (names[-1] if names else "")
            back = datetime.fromtimestamp(max(timed)[0], timezone.utc) if timed else None
            return {"window": name, "back": back}
        blocked = self._kv(_key("usage.blocked_until", provider))
        try:
            until = datetime.fromisoformat(blocked) if blocked else None
        except ValueError:
            until = None
        if until is not None and until > now:
            hit = [name for name, one in windows.items() if one.get("status") == "rejected" or one["share"] >= 1.0]
            return {"level": "blocked", "window": latest(sorted(hit))["window"], "back": until}
        # AN API'S BALANCE AS A LIMIT (the user, 2026-11-23): spent - blocked till it is read again with money in it;
        # low - saving.
        money = self.balance(provider, now.timestamp()) if provider != CLAUDE else {}
        if money.get("out"):
            return {"level": "blocked", "window": "balance", "back": None}
        if not self.protecting:
            return {"level": "normal", "window": "", "back": None}     # protection off: only a real limit holds
        keep = self.keep_for_me / 100.0
        paused, saving, warned = [], [], []
        for name, one in sorted(windows.items()):
            used, gone = one["share"], one["gone"]
            # WHAT IS KEPT FOR THE USER, AS MUCH AS THE TIME LEFT NEEDS (the user, 2026-12-01: 70% of the week used, its
            # reset 11 hours away, everything paused - "我明天就要重置了，这个不应该是token low"): their share, made smaller
            # as the window runs out - never under KEEP_FLOOR (nor their own, when theirs is less).
            kept = keep if gone is None else max(min(keep, KEEP_FLOOR), keep * (1.0 - gone))
            pause_at = 1.0 - kept
            if used >= pause_at:
                paused.append(name)
                continue
            # BY THE PACE: used faster than its time goes - on as it is, it would reach PAUSE before it resets. Or the
            # client's own warning. Never by how much alone: PAUSE holds what is near the share.
            ahead = gone is not None and gone >= PACE_FROM and used / gone >= pause_at
            if ahead:
                saving.append(name)
            elif one["status"] == "allowed_warning":
                warned.append(name)
        if paused:
            return {"level": "pause", **latest(paused)}
        if saving or warned:
            # WHY, SAID APART (the user, 2026-12-01): "pace" - used fast; "warning" - the client says its use is high
            return {"level": "save", **latest(saving or warned), "why": "pace" if saving else "warning"}
        if money.get("low"):
            return {"level": "save", "window": "balance", "back": None}
        return {"level": "normal", "window": "", "back": None}

    def check(self, task: str, from_chat: bool = False, module: str = "", record: bool = True,
              provider: Optional[str] = None) -> str:
        """Why this call is held now - "" when it goes. `from_chat`: made for what the user started from the chat
        (`tier_of`) - it goes. A call held is RECORDED (`note_held`; the user, 2026-11-23), with the module it was made
        for where its request said (`module`); `record` False: only asked, no call refused (models/manager.py held).
        `provider`: whose room it goes through (by default the one the calls go to)."""
        tier = tier_of(task, from_chat)
        if tier == "foreground":
            return ""
        provider = provider or self.current()
        level = self.level(provider=provider)
        if tier not in HELD_AT.get(level, ()):
            return ""
        if record:
            self.note_held(task, module=module, level=level, tier=tier)
        until = self._kv(_key("usage.blocked_until", provider)) if level == "blocked" else ""
        return (f"{HELD} ({level}): a {tier} call waits"
                + (f" until {until[:16]}" if until else " for the room to come back"))

    # -- what was held, and the room come back (the user, 2026-11-23: "你之前pause了之后，有token了要resume之前pause的activity")
    def held_record(self) -> Dict[str, Dict[str, Any]]:
        """Every task held and not resumed yet: {task: {"module", "tier", "level", "first", "last", "count"}} - the
        kv's, with what this process held since it last wrote."""
        try:
            kept = json.loads(self._kv(HELD_KEY) or "{}")
        except ValueError:
            kept = {}
        kept = {key: dict(value) for key, value in kept.items() if isinstance(value, dict)} if isinstance(kept, dict) else {}
        with self._lock:
            since = {key: dict(value) for key, value in self._held_since.items()}
        for task, one in since.items():
            kept[task] = _joined(kept.get(task), one)
        return kept

    def note_held(self, task: str, module: str = "", level: str = "", tier: str = "") -> None:
        """A call of `task` held: counted, and written to the kv at most once a minute a task (a task first held at
        once)."""
        task = str(task or "")
        if not task:
            return
        from ..common import modules
        now = time.time()
        at = datetime.fromtimestamp(now, timezone.utc).isoformat()
        level = level or self.level()
        one = {"module": modules.module_of(task, False, module), "tier": tier or tier_of(task), "level": level,
               "first": at, "last": at, "count": 1}
        with self._lock:
            self._held_since[task] = _joined(self._held_since.get(task), one)
            if now - self._held_written.get(task, 0.0) < HELD_WRITE_SECONDS:
                return
            self._held_written[task] = now
            batch = self._held_since.pop(task)
            # Read and written again whole under the lock: what another task (or a run's process) kept stays.
            try:
                kept = json.loads(self._kv(HELD_KEY) or "{}")
            except ValueError:
                kept = {}
            kept = kept if isinstance(kept, dict) else {}
            kept[task] = _joined(kept.get(task) if isinstance(kept.get(task), dict) else None, batch)
            if len(kept) > HELD_MOST:                    # the size capped: the longest not held again go
                kept = dict(sorted(kept.items(), key=lambda item: str(item[1].get("last") or ""))[-HELD_MOST:])
            self._set(HELD_KEY, json.dumps(kept, ensure_ascii=False))

    def _forget_held(self, tasks: List[str]) -> None:
        with self._lock:
            try:
                kept = json.loads(self._kv(HELD_KEY) or "{}")
            except ValueError:
                kept = {}
            kept = kept if isinstance(kept, dict) else {}
            for task in tasks:
                kept.pop(task, None)
                self._held_since.pop(task, None)
                self._held_written.pop(task, None)      # held again: written at once
            self._set(HELD_KEY, json.dumps(kept, ensure_ascii=False))

    def hold_again(self, held: Dict[str, Dict[str, Any]]) -> None:
        """What was to be resumed and is held again (a fresh pause before its turn): back in the record, for the next
        time the room comes back."""
        if not held:
            return
        with self._lock:
            try:
                kept = json.loads(self._kv(HELD_KEY) or "{}")
            except ValueError:
                kept = {}
            kept = kept if isinstance(kept, dict) else {}
            for task, one in held.items():
                kept[task] = _joined(kept.get(task) if isinstance(kept.get(task), dict) else None, dict(one))
            self._set(HELD_KEY, json.dumps(kept, ensure_ascii=False))

    def look(self, now: Optional[float] = None, force: bool = False) -> Optional[Dict[str, Any]]:
        """THE ROOM COME BACK, NOTICED (once a minute at most - the activity clock asks each look): every task held whose
        tier this level no longer holds - after the level dropped, or held before a restart and allowed now - taken
        out of the record and told, once: "usage.resumed" with {"tasks", "modules", "held": their records, "level",
        "was", "at"}. None when nothing may go again."""
        moment = time.time() if now is None else float(now)
        with self._lock:
            if not force and moment - self._looked < LOOK_SECONDS:
                return None
            self._looked = moment
        level = self.level()
        before, self._last_level = self._last_level, level
        held = self.held_record()
        if not held:
            return None
        holds = HELD_AT.get(level, ())
        going = {task: one for task, one in held.items() if tier_of(task) not in holds}
        if not going:
            return None
        self._forget_held(sorted(going))
        was = max((str(one.get("level") or "") for one in going.values()),
                  key=lambda name: _LEVEL_ORDER.index(name) if name in _LEVEL_ORDER else 0, default="")
        said = {"tasks": sorted(going), "modules": sorted({str(one.get("module") or "") for one in going.values()}),
                "held": going, "level": level, "was": was or before,
                "at": datetime.fromtimestamp(moment, timezone.utc).isoformat()}
        log.info("the subscription's room is back (%s -> %s): what was held may go again - %s", said["was"] or "?",
                 level, ", ".join(f"{task} ({going[task].get('count', 1)}x)" for task in said["tasks"]))
        if callable(self.publish):
            try:
                self.publish("usage.resumed", said)
            except Exception:                      # pragma: no cover - the bus isolates its subscribers
                log.warning("what may go again could not be told", exc_info=True)
        return said

    def mark_resumed(self, features: List[str], now: Optional[float] = None) -> None:
        """What is being resumed, for the side panel's token line (`status` "resumed") - shown RESUMED_SHOWN_SECONDS."""
        moment = time.time() if now is None else float(now)
        self._set(RESUMED_KEY, json.dumps({"at": datetime.fromtimestamp(moment, timezone.utc).isoformat(),
                                           "features": [str(one) for one in features if one]}, ensure_ascii=False))

    def resumed(self, now: Optional[float] = None) -> Dict[str, Any]:
        """{"at", "features"} while the token line says what is resumed - {} after RESUMED_SHOWN_SECONDS."""
        try:
            said = json.loads(self._kv(RESUMED_KEY) or "{}")
            at = datetime.fromisoformat(str(said.get("at") or ""))
        except (ValueError, AttributeError):
            return {}
        moment = time.time() if now is None else float(now)
        # (a second's leeway: the time kept is rounded to the microsecond, and can come out just after the one asked at)
        if not said.get("features") or not -1 <= moment - at.timestamp() <= RESUMED_SHOWN_SECONDS:
            return {}
        return {"at": said["at"], "features": list(said["features"])}

    #: Classes the bar never names as waiting: it says they go on (the chat, the heartbeat) - the user, 2026-11-23.
    NEVER_NAMED = ("manual_chat", "agent_heartbeat")

    def waits(self, level: str) -> Dict[str, Any]:
        """WHAT WAITS AT A LEVEL - FROM THE TIERS, BY THE FEATURES THEIR CALLS ARE COUNTED IN (the user, 2026-11-22: "所以什么
        什么暂停（根据不同的level显示的内容不一样)"): each task a call is made under (common/modules.py TASK_MODULE) by its
        tier (`tier_of`), held or not at this level (HELD_AT); a feature is named in "all" when every call of it waits,
        in "some" when the rest of it goes on. BY THE CLASSES OF THE NEW PIPELINE (common/modules.py CLASSES; the user,
        2026-11-22, the redesign's sections 39-40), each by its own name: one switched off is not named (it asks
        nothing anyway), nor the day's plan that no longer runs by itself, nor what was taken out of the application.
        WHAT THE CHAT STARTS AT THE USER'S WORD (CHAT_STARTS; the user, 2026-11-23: "通过chat启动的事情，都算前台") is
        weighed as from the chat: never named - the main chat by its own background alone."""
        from ..common import modules
        tiers = HELD_AT.get(level, ())
        seen: Dict[str, List[bool]] = {}
        for task, key in modules.TASK_MODULE.items():
            seen.setdefault(key, []).append(tier_of(task, key in CHAT_STARTS) in tiers)
        out: Dict[str, Any] = {"tiers": list(tiers), "all": [], "some": []}
        for one in modules.CLASSES:
            held = seen.get(one["key"]) or []
            if not any(held) or not modules.class_on(self.config, one["key"]):
                continue
            # NOT NAMED (the user, 2026-11-23: "为什么retired也有，其次main chat不slow呀"): what is retired, and what the
            # bar already says goes on - the main chat and the state heartbeat (only their own housekeeping waits).
            if one.get("kind") == "retired" or one["key"] in self.NEVER_NAMED:
                continue
            out["all" if all(held) else "some"].append(one["name"])
        return out

    def status(self, provider: Optional[str] = None) -> Dict[str, Any]:
        provider = provider or self.current()
        sums = self.sums(provider=provider)
        windows = self.windows(provider=provider)
        standing = self.standing(provider=provider)
        return {"keep_for_me": self.keep_for_me, "protecting": self.protecting, "level": standing["level"], "known": bool(windows),
                # Whose plan it is (`PLAN_KEPT`; the user, 2026-11-23): the provider the calls go to - and its credits,
                # as its reader read them ("" not said).
                "provider": provider, "credits": self._kv(_key("usage.credits", provider)),
                # An API's balance, as last read ({} none standing): DeepSeek's, Moonshot's (the user, 2026-11-23).
                "balance": self.balance(provider) if provider != CLAUDE else {},
                # Which window holds it, and when it should come back (UTC, "" not known).
                "window": standing["window"], "back_at": standing["back"].isoformat() if standing["back"] else "",
                "why": standing.get("why", ""),
                # What each level holds: its tiers, and the features that wait at it (`waits`).
                "levels": {level: self.waits(level) for level in ("save", "pause", "blocked")},
                "windows": {key: {"share": round(one["share"], 3), "gone": None if one["gone"] is None else
                                  round(one["gone"], 3),
                                  "resets": datetime.fromtimestamp(float(one["resets"]), timezone.utc).isoformat()
                                  if one["resets"] else ""} for key, one in windows.items()},
                "used": {key: round(float(sums.get(key, 0.0)), 2) for key in WINDOW_SECONDS},
                "blocked_until": self._kv(_key("usage.blocked_until", provider)),
                # WHAT IS RESUMED NOW THE ROOM IS BACK (the user, 2026-11-23): {"at", "features"} for a few minutes.
                "resumed": self.resumed()}


def _joined(kept: Optional[Dict[str, Any]], new: Dict[str, Any]) -> Dict[str, Any]:
    """Two records of one task's holds as one: the first first, the latest's level and tier, the counts added."""
    if not kept:
        return dict(new)
    out = dict(kept)
    out.update({key: new[key] for key in ("module", "tier", "level", "last") if new.get(key)})
    firsts = [str(one) for one in (kept.get("first"), new.get("first")) if one]
    out["first"] = min(firsts) if firsts else ""
    out["count"] = int(kept.get("count") or 0) + int(new.get("count") or 0)
    return out


__all__ = ["UsageBudget", "BUDGET", "tier_of", "seen_rate_limit", "seen_limit_hit", "seen_windows", "PLAN_KEPT",
           "CLAUDE", "token_pause", "window_words",
           "said_time", "HELD", "HELD_AT", "WINDOW_WORDS", "CHAT_OWN_BACKGROUND", "CHAT_STARTS", "note_held",
           "HELD_KEY", "RESUMED_KEY", "RESUMED_SHOWN_SECONDS", "CHAT_FIRST_SECONDS",
           "ChatFirst", "chat_holds", "serving_chat"]
