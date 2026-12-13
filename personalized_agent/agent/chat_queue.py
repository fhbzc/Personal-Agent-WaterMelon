"""SEVERAL MESSAGES SENT ONE AFTER ANOTHER (the user, 2026-12-11: "类似claude cli的queue机制，先回上面的" and "比如我连续发4小句，
前3小句是一个topic, 后面一个是1个topic, 模型自动识别应该是从3句开始（结合1-2-3的内容）进行回复，然后弄完了再弄4").

What agent/two_speed.py keeps of a message not answered yet - its "job" - and what is done with several:

- WHETHER IT GOES ON WITH THE CONVERSATION JUST ABOVE IT is a small call of its own (`GOES_ON`, task "chat_goes_on"), beside
  the quick voice's (the user, 2026-12-11: "第二句前面有东西的时候，迅速判断一个是否接着上一句" - said by the quick voice in
  its own answer, it took 3.7 s, and the message above was answered alone meanwhile). Given only the user's own messages
  of that conversation ("B被判断和A是同一个conversation, 那么C的判断就是是不是接着A+B"): B going on with A, C is asked of A
  and B; B a matter of its own, C of B alone (`talk_with`, kept on each job). Never one further up. No word of it (the
  call failed, a file without words): with the one waiting beside it.
- ONES THAT GO TOGETHER ARE ONE TURN (`as_one`): their words in the order they were sent, what each was about and the
  screen each was written before, one answer.
- KEPT IN THE ORDER THEY WERE SENT (`Places`): a message's window and picture are read before it is kept, and one sent
  just after it could have come first.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .core.turn_control import TurnControl

#: A turn begun again with what was added to it at most so often: past it, what is added waits for its answer.
MOST_JOINS = 2
#: Of each message above, so much shown to the quick voice; at most so many of them, the latest.
ABOVE_CHARS = 300
ABOVE_MOST = 8
#: Of the messages taken together, the screens before the last one's: at most so many, the latest.
SCREENS_MOST = 2

#: The small call's instructions: one word back.
GOES_ON = """Someone is typing to their assistant: several short messages one after another, sent before any was \
answered. You are shown the last conversation - their messages on one matter, oldest first - and the new message they sent \
after it. Say whether the new message goes on with that conversation: it adds to it, corrects or narrows it, reacts to it, \
or asks about the same thing - or cannot be understood without it. It does not when it stands by itself, about something \
else. When you cannot tell: yes. Answer with one word only: yes or no."""


def goes_on_prompt(talk: Sequence[Tuple[str, str]], words: str) -> str:
    """What the small call is given: the conversation's messages, (id, words) each - the latest ABOVE_MOST - and the new one."""
    def short(one: str) -> str:
        one = " ".join(str(one or "").split())
        return one if len(one) <= ABOVE_CHARS else one[:ABOVE_CHARS - 1] + "…"
    said = "\n".join(f"- {short(one) or '(a file)'}" for _ident, one in list(talk)[-ABOVE_MOST:])
    return f"THE LAST CONVERSATION:\n{said}\n\nTHE NEW MESSAGE:\n{short(words)}"


def goes_on_said(text: Any) -> Optional[bool]:
    """Its one word read; None when it is neither."""
    word = str(text or "").strip().strip("\"'.*` ").lower()
    return True if word.startswith("yes") else False if word.startswith("no") else None


def talk_with(before: Dict[str, Any], job: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The conversation of the job above it, and its own messages."""
    talk = list(before["talk"])
    return talk + [one for one in job["said"] if one not in talk]


def filled(job: Dict[str, Any]) -> Dict[str, Any]:
    """A job with everything looked at here, whoever made it. "phase": "waiting" or "running"; "ready": whether it may
    begin - not while it is not known whether it goes on with what is above it, nor the quick voice heard ("judged", an
    event; "goes_on", what was said; "quick_heard", "quick_reply"; "with_above": it goes with one not answered yet);
    "before": the job just above it as it was sent, "sent" its number in that order; "talk": its conversation's messages; "group": those with the same are one turn;
    "into": the job it became part of; "over": answered by the quick voice alone; "own_answer": the quick voice's, kept till its turn comes."""
    for key, value in (("phase", "waiting"), ("ready", False), ("joins", 0), ("origin", "user"), ("notes", ""),
                       ("screen", ""), ("own_answer", ""), ("into", None), ("stopped", False), ("heard", False), ("over", False),
                       ("reply", ""), ("goes_on", None), ("with_above", False), ("quick_heard", False), ("quick_reply", ""),
                       ("before", None), ("sent", 0), ("seen", None), ("offer", None), ("direct", None), ("on_done", None),
                       ("front", ""), ("attachments", []), ("mentions", []), ("ids", [])):
        job.setdefault(key, value)
    job.setdefault("group", job["turn"])
    job.setdefault("keys", [job["key"]] if job.get("key") else [])
    job.setdefault("said", [(str(one), job.get("text") or "") for one in job["ids"][:1]])
    job.setdefault("talk", list(job["said"]))
    if job.get("judged") is None:
        job["judged"] = threading.Event()
        job["judged"].set()                             # nothing above it: nothing to judge (else `_enter` in two_speed)
    if job.get("control") is None:
        job["control"] = TurnControl(job.get("began"))
    job.setdefault("began", job["control"].began)
    return job


def of_the_user(job: Dict[str, Any]) -> bool:
    """Whether it is the user's own words - never a line the application put there (a work's hand-over, a card approved
    later), which is a turn by itself."""
    return job.get("origin") in ("user", "", None) and not callable(job.get("direct"))


def as_one(jobs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Several as one turn - the last one's, by its id. Its words: all of theirs, as they were sent. What is said beside
    them: the last one's; before it, what the others were about, and the screens they were written before, where another."""
    jobs = list(jobs)
    last = jobs[-1]
    notes = "".join(one["notes"] for one in jobs[:-1])
    screens: List[str] = []
    for one in jobs[:-1]:
        if one["screen"].strip() and one["screen"] != last["screen"] and one["screen"] not in screens:
            screens.append(one["screen"])
    notes += "".join(f"\n\n[Before them when they wrote an earlier one of these messages:{one}\n]"
                     for one in screens[-SCREENS_MOST:])
    began = min(float(one["began"]) for one in jobs)
    talk: List[Tuple[str, str]] = []
    for one in jobs:
        talk += [each for each in one["talk"] if each not in talk]
    return filled({
        "turn": last["turn"], "group": jobs[0]["group"], "began": began, "control": TurnControl(began),
        "text": "\n\n".join(one["text"] for one in jobs if one["text"]),
        "ids": [ident for one in jobs for ident in one["ids"]],
        "said": [each for one in jobs for each in one["said"]],
        "talk": talk, "sent": max(one["sent"] for one in jobs), "before": jobs[0]["before"],
        "keys": [key for one in jobs for key in one["keys"]],
        "attachments": [each for one in jobs for each in one["attachments"]],
        "mentions": [each for one in jobs for each in one["mentions"]],
        "front": notes + last["front"], "notes": notes + last["notes"], "screen": last["screen"], "seen": last["seen"],
        "offer": next((one["offer"] for one in reversed(jobs) if one["offer"]), None),
        "on_done": last["on_done"], "origin": last["origin"], "joins": max(one["joins"] for one in jobs),
        "heard": any(one["heard"] for one in jobs), "ready": True})


class Places:
    """FIRST SENT, FIRST KEPT: a place taken as a message arrives (`take`), waited for before it is kept (`wait`) and
    given up once it is (`done`) - never waited for longer than MOST_SECONDS."""

    MOST_SECONDS = 15.0

    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._last = 0
        self._out: set = set()

    def take(self) -> int:
        with self._changed:
            self._last += 1
            self._out.add(self._last)
            return self._last

    def wait(self, place: Optional[int]) -> None:
        if not place:
            return
        until = time.monotonic() + self.MOST_SECONDS
        with self._changed:
            while any(one < place for one in self._out):
                left = until - time.monotonic()
                if left <= 0:
                    return
                self._changed.wait(left)

    def done(self, place: Optional[int]) -> None:
        with self._changed:
            self._out.discard(place)
            self._changed.notify_all()


__all__ = ["ABOVE_MOST", "GOES_ON", "MOST_JOINS", "Places", "as_one", "filled", "goes_on_prompt", "goes_on_said",
           "of_the_user", "talk_with"]
