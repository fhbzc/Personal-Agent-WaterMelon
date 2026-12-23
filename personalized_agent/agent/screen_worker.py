"""THE SCREEN WORKER - THE WORK ON THE USER'S SCREEN, A CALL OF ITS OWN (the user, 2026-12-02: "屏幕模式用精简调用：去掉
Claude Code 自带的说明和工具，只留屏幕相关的工具 ... 可以的"; "屏幕模式不带完整聊天历史：只带这次任务说明加最近几条 ... 可以的";
"规则只写一份 ... 可以的").

Measured before it (2026-12-02): the chat's own session did every step on the screen - each step read again its whole
conversation (~45k tokens), Claude Code's own instructions and tools (~28k) and all of the chat's tools (~30k): ~110k at
the first step, ~180k by the thirtieth; one time on the screen 3.24M tokens.

- The chat finds what is needed and writes a BRIEF (screen_control_start `brief`, kept on its card); the user's click
  takes the screen (agent/screen_control.py); then THIS: a call with the brief, the chat's last RECENT messages and the
  screen as it is - its tools the screen's, the extension's for a web page's boxes (WEB_FORM) and a few that read
  (LOOKUPS), nothing else; the rules once, in its system words (screen_control.RULES); LEAN on Claude Code
  (claude_code_provider LEAN_WITH_ITS_TOOLS: none of the client's own instructions or tools).
- What the extension filled is CHECKED BY THE USER before it goes on (ScreenControl.review; the user, 2026-12-02:
  "调用表单填写之后，进入一个定时的waiting for approve阶段"): the form read again after, and what they changed told.
- It asks the user only by the panel (screen_ask): the user cannot type to it while it has their screen ("我正常是不能
  打字的 他要问得用approve按钮暂停问我").
- THE MODEL GONE MID-WAY (the user: "不可用就退出呗，万一是token花光了完全用不了了，第二次重新开始就行了。不能用同一张卡"): it
  stops, the screen is given back, and what was done is said - never carried on, never on the same card again.
- Its report, what the chat is given back - the chat says it to the user (and a work's hand-over reads it there).
"""
from __future__ import annotations

import json
import logging
from typing import Any, Callable, Dict, List, Optional

from ..models.base import ModelRequest

log = logging.getLogger(__name__)

#: The kind of its calls (models/usage_budget FOREGROUND; common/modules "manual_chat"; claude_code LEAN_WITH_ITS_TOOLS).
TASK = "screen_steps"
#: The screen's tools: the worker's alone - the chat no longer has them (agent_core `withheld_always`).
SCREEN_TOOLS = ("screen_look", "screen_act", "screen_read", "screen_picture", "screen_pictures_search", "screen_ask",
                "screen_elements", "screen_element_act", "document_read", "document_select", "screen_command")
#: A web page's boxes by the extension - what it fills is checked by the user (FILLED).
WEB_FORM = ("read_web_form", "fill_web_form", "edit_web_text")
FILLED = ("fill_web_form", "edit_web_text")
#: What it may look up when the brief left something out - reading only.
LOOKUPS = ("memory_read", "search_context", "read_found", "read_file", "web_records_search", "current_time")
#: All of its tools, and giving the screen back.
TOOLS = (*SCREEN_TOOLS, *WEB_FORM, *LOOKUPS, "screen_control_stop")
#: The chat's last messages it is given, each at most so long.
RECENT, RECENT_CHARS = 6, 1500
#: Its rounds at most (screen_control.CONTROL_ROUNDS), and its answer's length.
ROUNDS, MAX_TOKENS = 80, 4096

SYSTEM = """You work on the user's screen - their mouse and keyboard - for their personal agent. It took the screen with \
the user's click and handed you this work in a brief. You see only the brief, the chat's last few messages and the \
screen; look up what the brief left out (memory_read, search_context, read_file, web_records_search) - or ask the user \
(screen_ask).

{rules}

WHEN IT IS DONE, OR YOU CANNOT GO ON: give the screen back (screen_control_stop), then write your report TO THE USER, \
short, in their language: what you did; what you saw that matters (a result, a number, what a page said); what is \
left, and why. It is shown in their chat.

{used_rule}{extension}"""

OPENING = """THE BRIEF:
{brief}

WHAT THE USER APPROVED (their click on the card): {why}

THE CHAT'S LAST MESSAGES (only for what the brief may leave out - the brief leads):
{recent}

THE SCREEN NOW (just taken):
{screen}"""


class ScreenWorker:
    """One time on the screen, done by a call of its own."""

    def __init__(self, control: Any, tools: Any, models: Callable[[], Any], recent: Callable[[], List[Dict[str, Any]]],
                 extension: Optional[Callable[[], str]] = None,
                 record: Optional[Callable[[str, Dict[str, Any], Any], None]] = None) -> None:
        self.control, self.tools, self.models = control, tools, models
        self.recent = recent
        self.extension = extension or (lambda: "")
        self.record = record or (lambda name, arguments, outcome: None)
        #: Where what it used of what it looked up is kept (common/used_results.py) - the app's database.
        self.db: Any = None

    # -- its tools ----------------------------------------------------------------------------------------------------
    def specs(self) -> List[Any]:
        return [spec for spec in self.tools.specs if spec.name in TOOLS]

    def run_tool(self, name: str, arguments: Dict[str, Any]) -> Any:
        """One of its tools - only its own; what the extension filled checked by the user before it goes on."""
        if name not in TOOLS:
            return {"error": f"{name} is not one of the screen worker's tools"}
        try:
            outcome = self.tools.call(name, arguments or {})
        except Exception as err:                       # pragma: no cover - a tool's own failure, said back
            log.info("a screen worker's tool failed", exc_info=True)
            outcome = {"error": f"{type(err).__name__}: {err}"}
        if name in FILLED and isinstance(outcome, dict) and not outcome.get("error") and self.control.on:
            outcome = self._checked(name, outcome)
        try:
            self.record(name, arguments or {}, outcome)
        except Exception:
            log.debug("a screen worker's tool could not be recorded", exc_info=True)
        return outcome

    def _checked(self, name: str, outcome: Dict[str, Any]) -> Dict[str, Any]:
        """WHAT WAS FILLED, CHECKED BY THE USER (ScreenControl.review), then the form read again - what they changed is
        theirs."""
        from ..common.interface_words import fill, translated
        code = self.control._code()
        if name == "fill_web_form":
            what = fill("Filled {0} boxes - check them on the page. Continue when it is right, or change what is "
                        "not.", code, str(outcome.get("filled") or 0))
            lines = [fill("Missing: {0}", code, str(one)) for one in outcome.get("missing") or []]
            lines += [fill("Unsure - check it: {0}", code, str(one)) for one in outcome.get("unsure") or []]
        else:
            what = translated("The text was changed - check it on the page. Continue when it is right, or change what "
                              "is not.", code)
            lines = []
        checked = self.control.review(what, lines)
        out = {**outcome, "checked_by_the_user": checked}
        if checked.get("stopped"):
            return out
        if name == "fill_web_form":
            try:
                now = self.tools.call("read_web_form", {})
            except Exception:
                now = {"error": "the form could not be read again"}
            out["form_now"] = now
            out["form_note"] = ("The form as it is now, after the user checked it: where a box differs from what you "
                                "filled, the user changed it - keep theirs, never fill it again.")
        return out

    def judge(self, command: str, cwd: str, why: str, task: str = "") -> Dict[str, Any]:
        """WHETHER A COMMAND THAT DOES NOT ONLY READ MAY RUN (agent/screen_commands.py JUDGE): {"verdict": "allow" | "refuse" |
        "ask", "why"} - its why in the chat's language, shown in the question's panel when the user is asked."""
        from ..common.languages import in_language
        from ..models.answers import json_objects
        from .screen_commands import JUDGE
        response = self.models().invoke(ModelRequest(
            messages=[{"role": "user", "content": f"THE COMMAND (run in {cwd}):\n{command[:6000]}"}],
            system=JUDGE.format(task=why or "-"), max_tokens=400, task=str(task or TASK),
            language=in_language(self.control._code(), "the why")), role="primary")
        found = json_objects(getattr(response, "text", "") or "")
        return found[0] if found else {}

    # -- the work -----------------------------------------------------------------------------------------------------
    def run(self, brief: str, why: str, first: Dict[str, Any], task: str = "") -> Dict[str, Any]:
        """The work on the screen from its brief - its report. The screen given back at the end, whatever happened.
        `task`: whose calls they are counted as - the main chat's (TASK) unless another asked for the screen (the
        Instruction tab's "instruction_screen"; the user, 2026-12-03: "这个算使用说明")."""
        task = str(task or TASK)
        from ..common.languages import in_reply
        from ..models.manager import CallCancelled, ModelUnavailable
        from ..models.vision import tool_content
        from .core.tools import result_to_text
        from .screen_control import RULES
        extension = ""
        try:
            extension = str(self.extension() or "")
        except Exception:
            log.debug("the extension's state could not be read for the screen worker", exc_info=True)
        from ..common.used_results import REPORT_RULE, RefBook
        system = SYSTEM.format(rules=RULES, extension=extension, used_rule=REPORT_RULE)
        # EACH RESULT OF A LOOK-UP NUMBERED FOR THIS TIME ON THE SCREEN (common/used_results.py; the user, 2026-12-14).
        refs = RefBook()
        screen = {key: value for key, value in (first or {}).items() if key not in ("_pictures", "_screen_picture")}
        opening = OPENING.format(brief=brief.strip() or "(none - the card's words only)", why=why or "-",
                                 recent=self._recent_text() or "(none)",
                                 screen=json.dumps(screen, ensure_ascii=False, default=str)[:20000])
        pictures = (first or {}).get("_pictures") or []
        messages: List[Dict[str, Any]] = [{"role": "user", "content": _with_pictures(opening, pictures)}]
        says: List[str] = []
        # the pictures shown, in order: (message, block - None for the opening's - , its id)
        shown: List[tuple] = [(0, None, str((first or {}).get("_screen_picture") or ""))] if pictures else []
        answer, trouble = "", ""
        manager = self.models()
        # A COMMAND IN THE BACKGROUND, JUDGED BY A SHORT CALL OF ITS OWN (agent/screen_commands.py JUDGE; the user,
        # 2026-12-05: "写的命令模型判断") - counted as this time on the screen's
        self.control.judge_command = lambda command, cwd: self.judge(command, cwd, why, task)

        def runner(name: str, arguments: Dict[str, Any]) -> Any:
            if str((arguments or {}).get("say") or "").strip():
                says.append(" ".join(str(arguments["say"]).split())[:200])
            return refs.tag(name, self.run_tool(name, arguments), arguments)
        after_back = 0
        try:
            for _ in range(ROUNDS):
                on = bool(self.control.on)
                if not on:
                    # THE SCREEN GIVEN BACK: one call more, to write its report - no more
                    after_back += 1
                    if after_back > 1:
                        break
                request = ModelRequest(
                    messages=messages, system=system, tools=self.specs(), tool_runner=runner,
                    max_tokens=MAX_TOKENS, task=task, language=in_reply(),
                    # THE USER'S HAND TOOK IT BACK while the call went: it ends at once (its report call is let be)
                    cancelled=lambda on=on: on and bool(getattr(self.control, "taken_by_user", False)))
                try:
                    response = manager.invoke(request, role="primary")
                except CallCancelled:
                    trouble = "the user took the screen back"
                    break
                except ModelUnavailable as err:
                    # GONE MID-WAY: stopped, never carried on (the user, 2026-12-02)
                    trouble = f"the model could not go on: {err}"
                    log.info("the screen worker's model could not go on: %s", err)
                    break
                if response.text:
                    answer = response.text
                if not response.tool_calls:
                    break
                messages.append({"role": "assistant", "content": response.raw_content or response.text})
                results = []
                for call in response.tool_calls:
                    outcome = runner(call.name, call.arguments)
                    if isinstance(outcome, dict) and outcome.get("_screen_picture") and outcome.get("_pictures"):
                        shown.append((len(messages), len(results), str(outcome["_screen_picture"])))
                    results.append({"type": "tool_result", "tool_use_id": call.id,
                                    "content": tool_content(outcome)
                                    if isinstance(outcome, dict) and outcome.get("_pictures")
                                    else result_to_text(outcome)})
                messages.append({"role": "user", "content": results})
                _earlier_pictures_named(messages, shown, self.control)
            else:
                trouble = trouble or f"it took {ROUNDS} rounds and was stopped"
        finally:
            given_back = False
            self.control.judge_command = None
            if self.control.on:
                self.control.stop(trouble or "the screen worker ended")
                given_back = True
        taken_back = bool(getattr(self.control, "taken_by_user", False))
        # WHAT IT USED, taken off its report and kept (common/used_results.py).
        from ..common.used_results import keep as keep_used, take_used_line
        report, used = take_used_line(answer.strip())
        # USED OR NOT (the user, 2026-12-15: "没用上也要写，只是是空的内容而已"): its searches logged whatever it named -
        # `keep` writes nothing when it looked nothing up.
        keep_used(self.db, "screen", refs, used)
        if not report and says:
            # STOPPED BEFORE ITS REPORT: its steps, as it said them to the user
            from ..common.interface_words import fill
            report = fill("Stopped before its report. Its last steps: {0}", self.control._code(), "; ".join(says[-8:]))
        out: Dict[str, Any] = {"done": not trouble and not taken_back, "report": report or "(no report)",
                               "screen": "given back"}
        if trouble:
            out["trouble"] = trouble
        if taken_back:
            out["taken_back"] = "the user took the screen back"
        if given_back:
            out["note"] = "the screen worker had not given the screen back - it was given back for it"
        if says:
            out["steps_said"] = says[-40:]
        out["say_to_the_user"] = ("Tell the user, in their language, what was done on their screen and what is left - "
                                  "from the report" + (" and where it stopped" if trouble or taken_back else "")
                                  + ". Do not take the screen again for this unless they ask; a new card each time.")
        return out

    def _recent_text(self) -> str:
        try:
            said = list(self.recent() or [])[-RECENT:]
        except Exception:
            said = []
        lines = []
        for one in said:
            words = str(one.get("content") or "")
            if words.strip():
                lines.append(f"[{one.get('role')}] {words[:RECENT_CHARS]}")
        return "\n\n".join(lines)


def _with_pictures(text: str, pictures: List[Dict[str, Any]]) -> Any:
    if not pictures:
        return text
    return [{"type": "text", "text": text},
            *[{"type": "image", "source": {"type": "base64", "media_type": one["media_type"], "data": one["data"]}}
              for one in pictures if isinstance(one, dict) and one.get("data")]]


def _earlier_pictures_named(messages: List[Dict[str, Any]], shown: List[tuple], control: Any) -> None:
    """ONE PICTURE AT A TIME (screen_control; the user, 2026-11-18: "每次只给最新的截图，让agent给每个过去截图署名") - where
    this loop runs the steps (a client running them in its own call keeps what it showed): each picture before the
    newest is the name the worker gave it."""
    for at, block, ident in shown[:-1]:
        try:
            name = str(control.named(ident) or "") if ident else ""
        except Exception:
            name = ""
        words = (f"(An earlier picture of the screen{', ' + ident if ident else ''}: {name or 'not named'}. Not shown "
                 "any more - screen_picture with its id shows it again.)")
        content = messages[at].get("content")
        if block is None:
            if isinstance(content, list):
                messages[at]["content"] = [one for one in content if one.get("type") != "image"] +                     [{"type": "text", "text": words}]
        elif isinstance(content, list) and block < len(content):
            content[block]["content"] = words
    del shown[:-1]


__all__ = ["ScreenWorker", "TASK", "TOOLS", "SCREEN_TOOLS", "WEB_FORM", "LOOKUPS", "SYSTEM"]
