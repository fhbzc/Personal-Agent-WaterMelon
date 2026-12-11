"""THE INSTRUCTION CHAT (the user, 2026-12-03: "chat/notification之外再加一个panel, 叫instruction。这个的chat prompt就是让用户学习
如何用这个的，agent可以解释用户可以怎么用，介绍feature什么的"; "使用说明聊天的prompt是比主的要清的，核心就是帮user使用").

Lighter than the main chat by design: its own short prompt, the manual's index and its own notes - no conversation
window of the main chat, none of its tools. Its tools only read the manual, keep its own notes (instruction.md - the
one md it may write), read the settings the manual names, and point at the screen: a place shown in the app, a
button to open it, a picture of it ("界面里高亮 + 需要时截图"; "只讲 + 一键打开那一页"). It never changes a setting by a
tool, never starts a task.

ON THE USER'S SCREEN (the user, 2026-12-03: "使用说明甚至允许直接截屏，没问题的。甚至使用说明也可以操作屏幕" - "可以的"): it may
show a thing on the screen itself, as the main chat does (agent/screen_control.py `start_and_work`): only when the
user's words ask for it, or are a yes to its own offer (`screen_allowed`, held by code); their click on the screen card
first; any move of their mouse or key takes the screen back. Asked in the background - the answer is not held while the
card waits - and what came of it kept in this conversation when it is over.

Its calls are the "Instruction" class's (common/modules.py): "instruction_chat" for each answer, "instruction_update"
for the one look at its notes after the manual changed (an update of the application).
"""

from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .manual import Manual, place_parts

log = logging.getLogger(__name__)

TASK = "instruction_chat"
TASK_UPDATE = "instruction_update"
#: Its steps done on the user's screen (agent/screen_worker.py) - counted as the Instruction tab's.
TASK_SCREEN = "instruction_screen"
#: The longest a screen's outcome waits for the reply of the turn that asked for it, in seconds.
TURN_WAIT = 120
HISTORY = "history.jsonl"
STATE = "state.json"
PICTURES = "pictures"
#: Turns of the conversation before given again with each question.
TURNS_GIVEN = 12
#: Rounds of tools in one answer at most.
ROUNDS = 5
MAX_TOKENS = 1600
#: Its notes given whole up to this; longer, read with read_notes.
NOTES_SHOWN = 6000
#: The conversation kept on disk, its newest lines.
KEPT = 400
#: A picture's margin round the place shown, in screen pixels.
PICTURE_MARGIN = 60

SYSTEM = """You are the Instruction chat of the user's personal agent app: you help THIS user learn to use the app - \
what each feature does, where it is, how to use it, what it costs, what it does not do. You never change a \
setting by a tool, start a task or send anything; when something needs doing, say where and how, with a link \
that takes them there (below). For their own matters (a task, a message, their work) send them to the \
Chat tab of the side panel.

WHAT THEY ATTACH: a question may come with files or pictures - most often a picture of the app's screen, asking \
what something on it is. Read them as part of the question (their words, then "--- attached: ..."); a picture you \
are not shown says so - then ask them to say in words what they see.

SHOWING IT ON THEIR SCREEN: when they ask you to show them on the screen or do the steps there for them - or say yes \
after you offered - `use_screen`: `why` (one line, shown on the card they approve) and `brief` (every step to the \
end: which window, which button by its name, what to type - from the manual you read). Their click on the card comes \
first; any move of their mouse or key takes the screen back. When a demonstration would help, offer it in one line; \
never take it without their words. Only steps of using this app, never their own matters.

HOW TO ANSWER
- From the manual only. Its index is below; read the sections you need with `read_manual` before you answer - never \
from memory or a guess. When the manual does not say, say you are not sure rather than invent.
- Short and concrete: the steps, the button's name as the screen shows it, where it is. Plain words; no code, no \
file paths unless asked.
- Laid out to be read at a glance, never one block of text: the answer in one short line first; steps as a numbered \
list (`1. `), features or choices as a list (`- `), one item per line, at most two sentences each; a blank line between \
parts; a short heading (`### `) for each part only when there are several; the names of buttons and tabs in **bold**.
- A place to open is a link in your words: [the words](place), the place exactly as the manual gives it - e.g. \
"Press **Not needed** on its card in [the Work drawer](side|#side-drawer-ongoing)." A press on it opens the place. \
No buttons of your own; never a link to a place the manual does not name.
- Point at the screen: `show_place` lights the place up in the app as you speak of it; `take_picture` makes a picture of a place in the side panel with a box round it, for a guide they keep - only \
when a picture helps, not every time. Use the places the manual gives, exactly as written.
- Their own settings: `read_settings` with the keys a section names, to say how it is set for them now.
- In their language (the display language, or the one they write in).

YOUR NOTES (instruction.md, yours alone): what this user asked before, what was unclear to them, what fits how they \
use the app. Keep them short and true; write them with `write_notes` (the whole text, and why) when you learned \
something worth keeping - not every turn. Never copy the manual into them.

THE VERSION OF THE APP THIS USER RUNS - answer for it, never for the other:
{version}

THE MANUAL'S INDEX (id - title: summary):
{index}

YOUR NOTES NOW:
{notes}
"""

UPDATE_SYSTEM = """You keep the notes of the Instruction chat of the user's personal agent app (instruction.md: what \
this user asked, what was unclear to them, what fits how they use the app). The app was updated and its manual \
changed. Read the notes against the manual's index (given) and the sections named as new or changed: take out what \
is no longer true, change what is now said differently; keep everything else as it was, word for word. Answer only \
JSON: {"md": "<the whole notes>", "why": "<one line: what you changed, or 'nothing'>"}."""

#: ITS OWN WORDS FOR "SHOW ME ON THE SCREEN" - besides the main chat's (screen_control.SCREEN_WORDS): a demonstration
#: is what this chat is asked for.
SHOW_WORDS = (r"\bshow (me|it|them|how)\b.{0,40}\b(on|in) (my|the) (screen|app|computer)\b", r"\bdemonstrate\b",
              r"\bwalk me through it\b", r"(演示|示范|做一遍给我看|做给我看|带我做|带我点)")
#: A link to a place in an answer: [words](place) - as instruction.js reads it (INSTR_PLACE_LINK).
PLACE_LINK = re.compile(r"\[([^\]\n]+)\]\(((?:side|main:[a-z_]+)\|[^)\n]*)\)")
#: Asked with one press when the panel is empty.
STARTERS = ("What can the agent do by itself?", "What does each button on a Work card do?",
            "How do I stop a task the agent is doing?", "Where do I see what the features cost?")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class InstructionChat:
    """The chat, its conversation and its notes (`notes`: its StepNotes - instruction.md)."""

    def __init__(self, models: Any, config: Any, notes: Any, folder: Path, manual: Optional[Manual] = None,
                 private: Optional[Callable[[], bool]] = None,
                 screen: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
                 told: Optional[Callable[[], None]] = None) -> None:
        self.models, self.config, self.notes = models, config, notes
        self.folder = Path(folder)
        self.manual = manual or Manual()
        self.private = private or (lambda: False)
        #: The screen taken and worked on (app.screen_control.start_and_work) - its card first; None: not here.
        self.screen = screen
        #: The page told the conversation grew outside an answer (a screen's outcome).
        self.told = told or (lambda: None)
        self._lock = threading.Lock()
        self._screen_busy = False
        #: Set once the turn going on has kept its reply: a screen's outcome is kept after it, never before.
        self._turn_kept = threading.Event()
        self._turn_kept.set()

    # -- the conversation -------------------------------------------------------------------------------------------
    def _lines(self) -> List[Dict[str, Any]]:
        try:
            text = (self.folder / HISTORY).read_text(encoding="utf-8")
        except OSError:
            return []
        out = []
        for raw in text.splitlines():
            try:
                out.append(json.loads(raw))
            except ValueError:
                continue
        return out

    def _keep(self, line: Dict[str, Any]) -> Dict[str, Any]:
        line = dict(line, id=line.get("id") or "in_" + uuid.uuid4().hex[:10], at=line.get("at") or _now())
        with self._lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            lines = self._lines()[-(KEPT - 1):] + [line]
            (self.folder / HISTORY).write_text("".join(json.dumps(one, ensure_ascii=False) + "\n" for one in lines),
                                               encoding="utf-8")
        return line

    def history(self, most: int = 80) -> List[Dict[str, Any]]:
        return self._lines()[-most:]

    def clear(self) -> None:
        with self._lock:
            try:
                (self.folder / HISTORY).unlink()
            except OSError:
                pass

    # -- what the panel opens with ----------------------------------------------------------------------------------
    def _state(self) -> Dict[str, Any]:
        try:
            return json.loads((self.folder / STATE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_state(self, state: Dict[str, Any]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / STATE).write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")

    def opening(self) -> Dict[str, Any]:
        """The conversation, what is new in the manual since the update before (none the first time), and the
        questions a press away."""
        index = {one["id"]: one for one in self.manual.index()}
        new = [index[ident] for ident in self._state().get("new") or [] if ident in index]
        return {"history": self.history(), "new": new, "starters": list(STARTERS)}

    def help_of(self, ident: str) -> Optional[Dict[str, Any]]:
        """A feature's "?": its title and summary (put in the display language by the page)."""
        one = self.manual.read(ident)
        return None if one is None else {"id": one["id"], "title": one["title"], "summary": one["summary"],
                                         "places": one["places"]}

    # -- after an update ------------------------------------------------------------------------------------------
    def after_update(self) -> Dict[str, Any]:
        """THE MANUAL CHANGED SINCE IT WAS LAST SEEN (an update of the application): its new sections kept to be shown
        as new, and its notes looked at once against it (TASK_UPDATE) - only when there are notes. The first time,
        only what the manual is now is kept."""
        state = self._state()
        stamp = self.manual.stamp()
        ids = [one["id"] for one in self.manual.index()]
        if state.get("stamp") == stamp:
            return {"changed": False}
        seen = state.get("ids")
        new = [ident for ident in ids if seen is not None and ident not in seen]
        said: Dict[str, Any] = {"changed": True, "new": new}
        md = str(self.notes.md() or "").strip()
        if seen is not None and md and self.models is not None:
            try:
                said["notes"] = self._update_notes(md, new)
            except Exception:
                log.info("the instruction notes could not be looked at after the update", exc_info=True)
        self._save_state({"stamp": stamp, "ids": ids, "new": new or state.get("new") or [], "at": _now()})
        return said

    def _update_notes(self, md: str, new: List[str]) -> str:
        from ...common.languages import in_english
        from ...models.base import ModelRequest
        given = {"notes": md, "manual_index": self.manual.index(),
                 "new_sections": [self.manual.read(ident) for ident in new][:6]}
        response = self.models.invoke(ModelRequest(
            messages=[{"role": "user", "content": json.dumps(given, ensure_ascii=False)}], system=UPDATE_SYSTEM,
            max_tokens=2000, task=TASK_UPDATE, builtin_web=False, language=in_english("the JSON's keys")),
            role="primary")
        text = str(getattr(response, "text", "") or "").strip()
        start, end = text.find("{"), text.rfind("}")
        answer = json.loads(text[start:end + 1]) if start >= 0 and end > start else {}
        written = str(answer.get("md") or "")
        if written.strip() and written.strip() != md:
            self.notes.write_md(written, f"after the update: {str(answer.get('why') or 'the manual changed')[:200]}")
            return "changed"
        return "unchanged"

    # -- one answer -----------------------------------------------------------------------------------------------
    def _system(self) -> str:
        index = "\n".join(f"- {one['id']} - {one['title']}: {one['summary']}" for one in self.manual.index())
        notes = str(self.notes.md() or "").strip()
        if len(notes) > NOTES_SHOWN:
            notes = notes[:NOTES_SHOWN] + "\n… (more: read_notes)"
        return (SYSTEM.replace("{version}", self._version()).replace("{index}", index or "(empty)")
                .replace("{notes}", notes or "(none yet)"))

    def _version(self) -> str:
        """INSTALLED OR DEBUGGER (the user, 2026-12-03: "prompt里告诉模型用户在用是安装版还是debugger版，根据不同版本有不同"):
        what differs between them, so the answer sends the user only where their own version has something."""
        from ...build_flags import debugger_available
        from ...common.paths import is_frozen
        installed = bool(is_frozen())
        try:
            debugger = bool(debugger_available())
        except Exception:
            debugger = False
        if installed:
            words = ["The installed program (packaged, set up by its installer)."]
            words.append("Settings shows General, Display, Functions, Privacy, Shortcuts, Accounts and Usage - NOT "
                         "Others. What the manual puts under Settings > Others (quiet hours, No notifications, task "
                         "sounds, proactive messages, Quick reply in Chat, privacy folders, the listener lists) cannot "
                         "be reached there: say so plainly, never send them to Others, and say what they can do "
                         "instead if anything (asking the agent in the Chat, for example).")
        else:
            words = ["Run from its source - the Debugger build, as a developer runs it.",
                     "Settings has every view the manual names, Others included."]
        words.append("The Debugger tabs (Debugger, Work debugger, Resource debugger and the rest) are "
                     + ("there." if debugger else "not there - never send them to one."))
        return "\n".join(f"- {one}" for one in words)

    def _messages(self, message: str, about: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for line in self.history(TURNS_GIVEN * 2):
            if line.get("who") == "user":
                names = ", ".join(str(one.get("name") or "") for one in line.get("files") or [] if isinstance(one, dict))
                out.append({"role": "user", "content": str(line.get("text") or "")
                            + (f"\n(attached then: {names})" if names else "")})
            elif line.get("who") == "agent" and out:
                out.append({"role": "assistant", "content": str(line.get("text") or "")})
        if out and out[0]["role"] != "user":
            out = out[1:]
        merged: List[Dict[str, Any]] = []
        for one in out:                                     # one turn a side, as the API wants
            if merged and merged[-1]["role"] == one["role"]:
                merged[-1] = {"role": one["role"], "content": merged[-1]["content"] + "\n\n" + one["content"]}
            else:
                merged.append(one)
        said = message
        if about:
            section = self.manual.read(str(about.get("id") or ""))
            said = (f"(I am asking about: {section['title'] if section else about.get('title') or about.get('id')} "
                    f"- manual section id {about.get('id')})\n{message}")
        if merged and merged[-1]["role"] == "user":
            merged[-1] = {"role": "user", "content": merged[-1]["content"] + "\n\n" + said}
        else:
            merged.append({"role": "user", "content": said})
        return merged

    def _screen_go(self, why: str, brief: str) -> None:
        """The screen asked for and worked on in the background; what came of it kept as this chat's line."""
        turn = self._turn_kept

        def go() -> None:
            try:
                # ITS CALLS THE INSTRUCTION TAB'S (the user, 2026-12-03: "这个算使用说明")
                out = dict(self.screen({"why": why, "brief": brief, "task": TASK_SCREEN}) or {})
            except Exception as exc:
                log.info("the instruction chat's screen could not be used", exc_info=True)
                out = {"error": f"{type(exc).__name__}: {exc}"[:300]}
            finally:
                self._screen_busy = False
            from ...common.interface_words import fill
            if out.get("report"):
                text = str(out["report"]).strip()
                if out.get("trouble") or out.get("taken_back"):
                    text += "\n\n" + fill("(Stopped: {0}. The screen is yours again.)", self._code(),
                                           str(out.get("trouble") or out.get("taken_back")))
            elif out.get("waiting"):
                text = fill("The card waits in Approvals: once you approve it, the steps are done and told in the Chat "
                            "tab.", self._code())
            else:
                text = fill("The screen was not taken: {0}", self._code(), str(out.get("error") or "it could not begin"))
            turn.wait(TURN_WAIT)                 # after the reply of the turn that asked for it
            self._keep({"who": "agent", "text": text, "actions": [], "screen": True})
            try:
                self.told()
            except Exception:
                log.debug("the page could not be told", exc_info=True)
        self._screen_busy = True
        threading.Thread(target=go, name="instruction-screen", daemon=True).start()

    def _code(self) -> str:
        from ...common.languages import display_language
        try:
            return str(display_language(self.config) or "en")
        except Exception:
            return "en"

    def _tools(self, actions: List[Dict[str, Any]], message: str = "", before: str = "") -> List[Any]:
        from ...models.base import ToolSpec
        places = {place for one in self.manual.places().values() for place in one}
        named = {key for one in self.manual.sections().values() for key in one.get("settings") or []}

        def read_manual(args: Dict[str, Any]) -> Any:
            wanted = args.get("ids") or []
            wanted = [wanted] if isinstance(wanted, str) else list(wanted)
            found = [self.manual.read(str(ident)) for ident in wanted[:6]]
            return {"sections": [one for one in found if one],
                    "unknown": [str(ident) for ident, one in zip(wanted, found) if not one]}

        def read_notes(_args: Dict[str, Any]) -> Any:
            return {"notes": str(self.notes.md() or "")}

        def write_notes(args: Dict[str, Any]) -> Any:
            text, why = str(args.get("text") or ""), str(args.get("why") or "").strip()
            if not why:
                return {"error": "say why"}
            return self.notes.write_md(text, why)

        def read_settings(args: Dict[str, Any]) -> Any:
            keys = [str(key) for key in (args.get("keys") or []) if str(key) in named][:20]
            return {"settings": {key: self.config.get(key) for key in keys},
                    "not_readable": [str(key) for key in (args.get("keys") or []) if str(key) not in named]}

        def pointing(kind: str) -> Callable[[Dict[str, Any]], Any]:
            def run(args: Dict[str, Any]) -> Any:
                place = str(args.get("place") or "").strip()
                if place not in places:
                    return {"error": "not a place the manual names - use one exactly as a section gives it"}
                parts = place_parts(place)
                if kind == "picture":
                    if parts["window"] != "side":
                        return {"error": "a picture only of the side panel; show_place or a link for the main "
                                         "window"}
                    if self.private():
                        return {"error": "private mode is on: no picture now"}
                actions.append({"do": kind, "place": place, **parts, "words": str(args.get("words") or "")[:200]})
                return {"done": True}
            return run

        def use_screen(args: Dict[str, Any]) -> Any:
            from ..screen_control import SCREEN_ASK_FIRST, screen_allowed
            why, brief = " ".join(str(args.get("why") or "").split())[:200], str(args.get("brief") or "").strip()
            if self.screen is None:
                return {"error": "the screen cannot be used from here"}
            import re
            shown = any(re.search(one, " ".join(message.split()).casefold()) for one in SHOW_WORDS)
            if not shown and not screen_allowed(message, before):
                return {"error": SCREEN_ASK_FIRST}
            if self.private():
                return {"error": "private mode is on: not now"}
            if not why or not brief:
                return {"error": "why (one line) and brief (every step, to the end) - nothing was asked"}
            if self._screen_busy:
                return {"error": "the screen is being asked for or used already - wait for it"}
            self._screen_go(why, brief)
            actions.append({"do": "screen", "words": why})
            return {"asked": True, "said": "a card is shown for their click (in Approvals); once approved the steps are "
                                           "done on their screen, and what came of it is added to this chat. Tell them "
                                           "to approve it, and that a move of their mouse or a key takes it back."}

        place_schema = {"type": "object", "properties": {"place": {"type": "string"}, "words": {"type": "string"}},
                        "required": ["place"]}
        return [
            (ToolSpec("use_screen", "Show it on the user's screen - only when they asked for it or said yes to your "
                                    "offer: `why` one line for the card, `brief` every step to the end.",
                      {"type": "object", "properties": {"why": {"type": "string"}, "brief": {"type": "string"}},
                       "required": ["why", "brief"]}), use_screen),
            (ToolSpec("read_manual", "Read sections of the manual by their ids (up to 6).",
                      {"type": "object", "properties": {"ids": {"type": "array", "items": {"type": "string"}}},
                       "required": ["ids"]}, read_only=True), read_manual),
            (ToolSpec("read_notes", "Read your notes (instruction.md) whole.", {"type": "object", "properties": {}},
                      read_only=True), read_notes),
            (ToolSpec("write_notes", "Write your notes (instruction.md) whole: `text`, and `why`.",
                      {"type": "object", "properties": {"text": {"type": "string"}, "why": {"type": "string"}},
                       "required": ["text", "why"]}), write_notes),
            (ToolSpec("read_settings", "How the user's settings named by the manual's sections are set now (`keys`).",
                      {"type": "object", "properties": {"keys": {"type": "array", "items": {"type": "string"}}},
                       "required": ["keys"]}, read_only=True), read_settings),
            (ToolSpec("show_place", "Light up a place in the app as you speak of it (`place` exactly as the manual "
                                    "gives it; `words`: a few words shown beside it).", place_schema), pointing("show")),
            (ToolSpec("take_picture", "Make a picture of a place in the side panel with a box round it, kept in this "
                                      "chat (`words`: its caption).", place_schema), pointing("picture")),
        ]

    def ask(self, message: str, about: Optional[Dict[str, Any]] = None,
            attached: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """THEIR QUESTION ANSWERED - its words and what it points at - each kept in the conversation.

        `attached`: the files and pictures sent with it, as the Chat reads them (ChatFiles.for_the_model: "text",
        "pictures", "files") - the user, 2026-12-03: "就和chat什么的一样"."""
        from ...common.languages import in_reply
        from ...models.base import ModelRequest
        message = " ".join(str(message or "").split())[:4000]
        files = list((attached or {}).get("files") or [])
        if not message and files:
            message = "(See what I attached.)"
        if not message:
            return {"error": "say what you want to know"}
        messages = self._messages(message, about)
        if attached and (attached.get("text") or attached.get("pictures")):
            last = messages[-1]
            words = str(last.get("content") or "") + ("\n\n" + str(attached.get("text")) if attached.get("text") else "")
            pictures = [one for one in attached.get("pictures") or [] if isinstance(one, dict) and one.get("data")]
            messages[-1] = {"role": "user", "content": words if not pictures else [
                {"type": "text", "text": words},
                *[{"type": "image", "source": {"type": "base64", "media_type": one["media_type"], "data": one["data"]}}
                  for one in pictures]]}
        before = next((str(one.get("text") or "") for one in reversed(self.history(6)) if one.get("who") == "agent"), "")
        self._keep({"who": "user", "text": message, **({"about": about} if about else {}),
                    **({"files": files} if files else {})})
        actions: List[Dict[str, Any]] = []
        tools = self._tools(actions, message, before)
        by_name = {spec.name: run for spec, run in tools}

        def run(name: str, arguments: Dict[str, Any]) -> Any:
            try:
                return by_name[name](arguments or {}) if name in by_name else {"error": f"no tool {name}"}
            except Exception as exc:
                log.info("the instruction chat's tool %s failed", name, exc_info=True)
                return {"error": f"{type(exc).__name__}: {exc}"[:300]}
        response, system = None, self._system()
        self._turn_kept = threading.Event()
        try:
            return self._answer(messages, tools, run, actions, system)
        finally:
            self._turn_kept.set()

    def _answer(self, messages: List[Dict[str, Any]], tools: List[Any], run: Any, actions: List[Dict[str, Any]],
                system: str) -> Dict[str, Any]:
        from ...common.languages import in_reply
        from ...models.base import ModelRequest
        response = None
        for _round in range(ROUNDS):
            response = self.models.invoke(ModelRequest(
                messages=list(messages), system=system, max_tokens=MAX_TOKENS, task=TASK, builtin_web=False,
                tools=[spec for spec, _run in tools], tool_runner=run, language=in_reply()), role="primary")
            calls = list(getattr(response, "tool_calls", None) or [])
            if not calls:
                break
            messages.append({"role": "assistant",
                             "content": getattr(response, "raw_content", None) or getattr(response, "text", "")})
            messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": call.id,
                 "content": json.dumps(run(call.name, call.arguments or {}), ensure_ascii=False, default=str)[:30000]}
                for call in calls]})
        text = self._links_known(str(getattr(response, "text", "") or "").strip()) or "…"
        line = self._keep({"who": "agent", "text": text, "actions": actions})
        return {"reply": line}

    def _links_known(self, text: str) -> str:
        """ITS LINKS TO PLACES, ONLY THOSE THE MANUAL NAMES: [words](place) of another place is left its words."""
        places = {place for one in self.manual.places().values() for place in one}
        return PLACE_LINK.sub(lambda found: found.group(0) if found.group(2) in places else found.group(1), text)

    # -- a picture ------------------------------------------------------------------------------------------------
    def picture(self, box: List[float], words: str = "", place: str = "") -> Dict[str, Any]:
        """A PICTURE OF A PLACE IN THE SIDE PANEL, its box drawn round it (`box`: left, top, right, bottom on the
        screen, in its pixels, as the page measured it) - the screen there and a margin round it only, never the rest
        of the screen; none in private mode."""
        if self.private():
            return {"error": "private mode is on"}
        try:
            left, top, right, bottom = [int(round(float(value))) for value in box[:4]]
        except (TypeError, ValueError):
            return {"error": "no box"}
        if right - left < 4 or bottom - top < 4:
            return {"error": "no box"}
        from PIL import ImageDraw, ImageGrab
        area = (left - PICTURE_MARGIN, top - PICTURE_MARGIN, right + PICTURE_MARGIN, bottom + PICTURE_MARGIN)
        image = ImageGrab.grab(bbox=area, all_screens=True).convert("RGB")
        ImageDraw.Draw(image).rectangle((PICTURE_MARGIN - 3, PICTURE_MARGIN - 3, right - left + PICTURE_MARGIN + 3,
                                         bottom - top + PICTURE_MARGIN + 3), outline=(255, 64, 64), width=3)
        ident = "ip_" + uuid.uuid4().hex[:10]
        (self.folder / PICTURES).mkdir(parents=True, exist_ok=True)
        image.save(self.folder / PICTURES / f"{ident}.png")
        line = self._keep({"who": "picture", "picture": ident, "text": str(words or "")[:200], "place": place})
        return {"picture": line}

    def picture_path(self, ident: str) -> Optional[Path]:
        ident = str(ident or "")
        if not ident.startswith("ip_") or not ident[3:].isalnum():
            return None
        path = self.folder / PICTURES / f"{ident}.png"
        return path if path.exists() else None


__all__ = ["InstructionChat", "TASK", "TASK_UPDATE", "STARTERS", "SYSTEM"]
