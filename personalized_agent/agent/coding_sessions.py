"""THE USER'S CODING SESSIONS, OPENED AND SPOKEN INTO (the user, 2026-12-06: "agent ... 可以直接往某个具体的session 做input" -
"模型可以有工具打开session, 读部分原始信息" - "就c就行，用操控屏幕做" - "你就和正常cmd一样，直接提交就行").

Three tools, for the chat and for a work (not the heartbeat, whose watching stays as it was - the listener's assistant
provider: the user's words and the replies, nothing more):

- `list_sessions`: Claude Code's and Codex's sessions on this computer - the tool, its title, its folder, when last
  written, whether it looks open in a terminal now.
- `read_session`: a part of one session's own record, raw - what the user typed, what it answered, the tools it ran
  with what they gave back - by turn or by a word, at most so many characters; passwords and keys hidden, a line naming
  a privacy folder left out, a session in one never opened.
- `send_to_session`: words into a session, submitted as the user's own typing would be - never a click asked of the
  user (the user: "直接提交就行").
  - NOT OPEN in a terminal: run in the background, in its own folder, as one more turn of it (`claude --resume <id> -p`,
    `codex exec resume <id> -`), no window, nothing taken from the user. Its permissions are the user's own settings,
    nothing more (the user, 2026-12-06: "用这个"): what they do not allow is refused, and the user told where it stopped.
  - OPEN in a terminal: typed into that window by screen control - the screen-control mode as it is (the user: "如果是
    要用屏幕输入的还是做屏幕控制的版本"). The chat is told to do so; a work hands it to the chat (it never takes the
    screen). Its own permission prompts are never answered by the agent (the user: "保留").

What is sent is kept (common/coding_sent.py) so the record's line is read as the agent's, never as the user's. The
application's own sessions (its works, its model calls) are never listed, read or spoken into.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from ..common import coding_sent
from ..common.agent_sessions import is_agent_session, is_the_agent_itself
from ..models.base import ToolSpec

log = logging.getLogger(__name__)

#: Sessions written within so many days are listed; at most LIST_MOST at once.
LIST_DAYS, LIST_MOST = 30, 30
#: A part read: so many characters by default, never more than READ_MOST; each item at most ITEM_CHARS.
READ_CHARS, READ_MOST, ITEM_CHARS = 6000, 15000, 1500
#: A record larger than this is read in its last part only.
MOST_BYTES = 24 * 1024 * 1024
#: How much of a record's start is read for its folder and title.
HEAD_BYTES = 512 * 1024
#: A turn sent in the background is given so long.
BACKGROUND_SECONDS = 30 * 60
#: What the user hears of its answer.
TOLD_CHARS = 700

HARNESS = ("Another Claude session sent a message", "<agent-message", "<task-notification", "<system-reminder",
           "<command-", "Caveat: The messages below", "<local-command", "<environment_context>", "<user_instructions>",
           "# AGENTS.md instructions", "<permissions instructions>", "[Request interrupted")

LIST_SPEC = ToolSpec(
    "list_sessions",
    "The user's coding sessions on this computer - Claude Code's and Codex's - newest first: each one's id, tool, "
    "title, folder, when it was last written and whether it looks open in a terminal now. `tool` (claude / codex) and "
    "`query` (words of its title or folder) narrow it.",
    {"type": "object", "properties": {
        "tool": {"type": "string", "enum": ["claude", "codex"]},
        "query": {"type": "string"},
        "limit": {"type": "integer", "minimum": 1, "maximum": LIST_MOST}}},
    read_only=True)
READ_SPEC = ToolSpec(
    "read_session",
    "A part of one coding session's own record, raw: what the user typed, what it answered, each tool it ran with "
    "what came back, numbered. By default its end; `before` (an item's number) the part before it; `keyword` the items "
    f"holding it with those around. At most `chars` characters ({READ_CHARS} unless said, {READ_MOST} at most).",
    {"type": "object", "properties": {
        "session": {"type": "string", "description": "its id from list_sessions (its first characters do)"},
        "keyword": {"type": "string"},
        "before": {"type": "integer"},
        "chars": {"type": "integer"}}, "required": ["session"]},
    read_only=True)
SEND_SPEC = ToolSpec(
    "send_to_session",
    "Words into one of the user's coding sessions, sent as the user typing them would be. Not open in a terminal: it "
    "runs one more turn of it in the background, in its own folder, with the user's own permissions - what they do not "
    "allow is refused and the user is told where it stopped; it answers later (read_session shows it). Open in a "
    "terminal: this says so, and it is typed there with screen control. Never into the application's own sessions.",
    {"type": "object", "properties": {
        "session": {"type": "string", "description": "its id from list_sessions"},
        "text": {"type": "string", "description": "what to send, as it would be typed"}},
     "required": ["session", "text"]})
SPECS = [LIST_SPEC, READ_SPEC, SEND_SPEC]
NAMES = {spec.name for spec in SPECS}


def claude_root() -> Path:
    return Path.home() / ".claude" / "projects"


def codex_root() -> Path:
    return Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex")) / "sessions"


def _words(value: Any) -> str:
    return " ".join(str(value or "").split())


def _harness(text: str) -> bool:
    return str(text or "").lstrip().startswith(HARNESS)


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(one.get("text") or "") for one in content
                         if isinstance(one, dict) and one.get("type") in ("text", "input_text", "output_text"))
    return ""


def _short(value: Any, most: int = ITEM_CHARS) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= most else text[:most] + f" ... [{len(text) - most} more characters]"


class Session:
    """One record: where it is, whose tool, its id, its folder and title."""

    def __init__(self, path: Path, tool: str) -> None:
        self.path, self.tool = path, tool
        self.id = path.stem
        self.cwd = ""
        self.title = ""
        self.written = 0.0
        self.by_program = False

    def about(self, open_now: bool = False) -> Dict[str, Any]:
        return {"id": self.id, "tool": "Claude Code" if self.tool == "claude" else "Codex", "title": self.title,
                "folder": self.cwd, "last_written": time.strftime("%Y-%m-%d %H:%M", time.localtime(self.written)),
                "open_in_a_terminal": open_now}


def _read_bytes(path: Path, head: bool = False) -> bytes:
    """A record's bytes - a packed one (.zst) unpacked; past MOST_BYTES its end only (`head`: its start only)."""
    if path.suffix == ".zst":
        from ..listener.providers.assistant import _unpacked
        data = _unpacked(path) or b""
        return data[:HEAD_BYTES] if head else data[-MOST_BYTES:]
    try:
        with path.open("rb") as handle:
            if head:
                return handle.read(HEAD_BYTES)
            size = path.stat().st_size
            if size > MOST_BYTES:
                handle.seek(size - MOST_BYTES)
                handle.readline()                        # the cut line
            return handle.read()
    except OSError:
        return b""


def _rows(data: bytes) -> Iterable[Dict[str, Any]]:
    for line in data.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue                                     # cut, or still being written
        if isinstance(row, dict):
            yield row


def _looked_at(session: Session) -> None:
    """Its folder, title and id from the record's start."""
    first_entry = ""
    for row in _rows(_read_bytes(session.path, head=True)):
        if session.tool == "claude":
            session.cwd = session.cwd or str(row.get("cwd") or "")
            if not first_entry and row.get("entrypoint"):
                first_entry = str(row.get("entrypoint"))
            if row.get("type") == "summary" and row.get("summary") and not session.title:
                session.title = _words(row["summary"])[:120]
            message = row.get("message") if isinstance(row.get("message"), dict) else {}
            if not session.title and row.get("type") == "user" and not row.get("isMeta"):
                said = _text_of(message.get("content")).strip()
                if said and not _harness(said):
                    session.title = _words(said)[:120]
        else:
            payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
            if row.get("type") in ("session_meta", "turn_context"):
                session.cwd = session.cwd or str(payload.get("cwd") or "")
                if row.get("type") == "session_meta":
                    session.id = str(payload.get("id") or session.id)
                    source = payload.get("source")
                    session.by_program = (isinstance(source, dict) or str(source or "") in ("exec", "mcp")
                                          or str(payload.get("originator") or "").startswith("codex_exec"))
            elif (not session.title and payload.get("type") == "message" and payload.get("role") == "user"):
                said = _text_of(payload.get("content")).strip()
                if said and not _harness(said):
                    session.title = _words(said)[:120]
        if session.cwd and session.title and (session.tool == "codex" or first_entry):
            break
    if session.tool == "claude":
        session.by_program = first_entry.startswith("sdk")


def _items(session: Session) -> List[Dict[str, Any]]:
    """The record as numbered items: (kind, when, text) - the user's words, the answers, each tool run and what came
    back. A user's line the agent sent is said to be the agent's."""
    out: List[Dict[str, Any]] = []

    def add(kind: str, at: Any, text: str) -> None:
        text = str(text or "").strip()
        if not text:
            return
        if kind == "user":
            if _harness(text):
                return
            if coding_sent.was_sent(session.id, text):
                kind = "sent by the agent"
        out.append({"n": len(out) + 1, "at": str(at or "")[:19], "kind": kind, "text": _short(text)})

    for row in _rows(_read_bytes(session.path)):
        stamp = row.get("timestamp")
        if session.tool == "claude":
            if row.get("type") not in ("user", "assistant") or row.get("isMeta"):
                continue
            message = row.get("message") if isinstance(row.get("message"), dict) else {}
            content = message.get("content")
            if isinstance(content, str):
                add("user" if row["type"] == "user" else "answer", stamp, content)
                continue
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                kind = block.get("type")
                if kind == "text":
                    add("user" if row["type"] == "user" else "answer", stamp, block.get("text"))
                elif kind == "tool_use":
                    add("tool", stamp, f"{block.get('name')} {_short(block.get('input') or {}, ITEM_CHARS - 40)}")
                elif kind == "tool_result":
                    given = block.get("content")
                    add("tool gave back", stamp, given if isinstance(given, str) else _text_of(given))
        else:
            if row.get("type") != "response_item":
                continue
            payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
            kind = payload.get("type")
            if kind == "message" and payload.get("role") in ("user", "assistant"):
                add("user" if payload["role"] == "user" else "answer", stamp, _text_of(payload.get("content")))
            elif kind in ("function_call", "custom_tool_call", "local_shell_call"):
                add("tool", stamp, f"{payload.get('name') or kind} "
                                   f"{_short(payload.get('arguments') or payload.get('input') or payload.get('action') or '', ITEM_CHARS - 40)}")
            elif kind in ("function_call_output", "custom_tool_call_output"):
                given = payload.get("output")
                add("tool gave back", stamp, given if isinstance(given, str) else json.dumps(given, ensure_ascii=False))
    return out


class CodingSessions:
    """The three tools for the chat (`screen` true: it may take the screen) or a work (it hands the screen to the chat).

    `config`: the settings (privacy folders); `agent_root()`: the application's data folder (its own sessions run
    there); `tell(title, words)`: the user told what a turn run in the background did; `run`: a child process run
    (common/children.run); `programs`: the executable of "claude" / "codex", or None."""

    def __init__(self, config: Any, agent_root: Callable[[], str], tell: Callable[[str, str], Any], screen: bool,
                 data_dir: Any = None, run: Optional[Callable[..., Any]] = None,
                 program: Optional[Callable[[str], Optional[str]]] = None,
                 roots: Optional[Dict[str, Path]] = None, processes: Optional[Callable[[], List[Dict[str, Any]]]] = None,
                 clock: Callable[[], float] = time.time) -> None:
        self.config, self.agent_root, self.tell, self.screen = config, agent_root, tell, screen
        self._run, self._program = run, program
        self.roots = roots
        self._processes = processes
        self.clock = clock
        self._looked: Dict[str, Tuple[float, Session]] = {}
        self._busy: Dict[str, float] = {}
        if data_dir is not None and coding_sent._folder[0] is None:
            coding_sent.set_folder(data_dir)

    # -- the tools ---------------------------------------------------------------------------------------------------
    def specs(self) -> List[ToolSpec]:
        return list(SPECS)

    def handles(self, name: str) -> bool:
        return name in NAMES

    def run(self, name: str, args: Dict[str, Any]) -> Any:
        try:
            if name == "list_sessions":
                return self.list(args or {})
            if name == "read_session":
                return self.read(args or {})
            if name == "send_to_session":
                return self.send(args or {})
        except Exception as exc:
            log.info("%s failed", name, exc_info=True)
            return {"error": f"{name} failed: {exc}"}
        return {"error": f"no tool {name}"}

    # -- what there is -----------------------------------------------------------------------------------------------
    def _roots(self) -> Dict[str, Path]:
        return self.roots if self.roots is not None else {"claude": claude_root(), "codex": codex_root()}

    def _files(self) -> List[Tuple[Path, str, float]]:
        found: List[Tuple[Path, str, float]] = []
        since = self.clock() - LIST_DAYS * 86400
        for tool, root in self._roots().items():
            if not root.is_dir():
                continue
            try:
                paths = (list(root.glob("*/*.jsonl")) if tool == "claude"
                         else [*root.rglob("rollout-*.jsonl"), *root.rglob("rollout-*.jsonl.zst")])
            except OSError:
                continue
            for path in paths:
                if is_agent_session(path.stem):
                    continue
                try:
                    written = path.stat().st_mtime
                except OSError:
                    continue
                if written >= since:
                    found.append((path, tool, written))
        found.sort(key=lambda one: one[2], reverse=True)
        return found

    def _session(self, path: Path, tool: str, written: float) -> Optional[Session]:
        key = str(path)
        kept = self._looked.get(key)
        if kept and kept[0] == written:
            return kept[1]
        session = Session(path, tool)
        session.written = written
        _looked_at(session)
        self._looked[key] = (written, session)
        return session

    def _allowed(self, session: Session) -> str:
        """Why this session is not for the agent, or ""."""
        if session.by_program or is_the_agent_itself(session.id, session.cwd, self.agent_root()):
            return "the application's own session (or one a program ran) - never read or spoken into"
        from ..common.privacy_folders import is_private
        if session.cwd and is_private(session.cwd, self.config):
            return "its folder is a privacy folder - never opened"
        return ""

    def sessions(self) -> List[Session]:
        out = []
        for path, tool, written in self._files():
            session = self._session(path, tool, written)
            if session is not None and not self._allowed(session):
                out.append(session)
        return out

    def find(self, wanted: str) -> Optional[Session]:
        wanted = str(wanted or "").strip()
        if len(wanted) < 6:
            return None
        for path, tool, written in self._files():
            if path.stem.startswith(wanted) or wanted in path.stem:
                return self._session(path, tool, written)
        for path, tool, written in self._files():                  # Codex's id is inside its record
            session = self._session(path, tool, written)
            if session is not None and session.id.startswith(wanted):
                return session
        return None

    # -- open in a terminal now? -------------------------------------------------------------------------------------
    def _process_list(self) -> List[Dict[str, Any]]:
        if self._processes is not None:
            return self._processes()
        try:
            import psutil
        except ImportError:
            return []
        out = []
        for one in psutil.process_iter(["name", "cmdline", "pid"]):
            name = str(one.info.get("name") or "").lower()
            line = " ".join(one.info.get("cmdline") or []).lower()
            if not ("claude" in name or "codex" in name or ("node" in name and ("claude" in line or "codex" in line))):
                continue
            try:
                cwd = one.cwd()
            except Exception:
                cwd = ""
            out.append({"name": name, "cmdline": line, "cwd": cwd, "pid": one.info.get("pid")})
        return out

    def open_now(self, session: Session, every: Optional[List[Session]] = None,
                 running: Optional[List[Dict[str, Any]]] = None) -> bool:
        """Whether it looks open in a terminal: a program of its tool running with its id on its command line - or in
        its folder, it the newest of its tool's sessions there. The agent's own background turn is not that."""
        if session.id in self._busy:
            return False
        running = self._process_list() if running is None else running
        mine = [one for one in running if session.tool in one.get("name", "") + " " + one.get("cmdline", "")
                and " -p" not in f" {one.get('cmdline', '')} " and " exec " not in f" {one.get('cmdline', '')} "]
        if any(session.id.lower() in one.get("cmdline", "") for one in mine):
            return True
        here = os.path.normcase(os.path.abspath(session.cwd)) if session.cwd else ""
        if not here or not any(one.get("cwd") and os.path.normcase(os.path.abspath(one["cwd"])) == here for one in mine):
            return False
        every = self.sessions() if every is None else every
        newest = max((one for one in every if one.tool == session.tool and one.cwd and
                      os.path.normcase(os.path.abspath(one.cwd)) == here), key=lambda one: one.written, default=None)
        return newest is not None and newest.path == session.path

    # -- list_sessions -----------------------------------------------------------------------------------------------
    def list(self, args: Dict[str, Any]) -> Dict[str, Any]:
        tool = str(args.get("tool") or "").lower()
        query = _words(args.get("query")).lower()
        most = max(1, min(LIST_MOST, int(args.get("limit") or 15)))
        every = self.sessions()
        chosen = [one for one in every if (not tool or one.tool == tool)
                  and (not query or query in f"{one.title} {one.cwd}".lower())][:most]
        running = self._process_list()
        return {"sessions": [one.about(self.open_now(one, every, running)) for one in chosen],
                "of": len(every)}

    # -- read_session ------------------------------------------------------------------------------------------------
    def read(self, args: Dict[str, Any]) -> Dict[str, Any]:
        session = self.find(str(args.get("session") or ""))
        if session is None:
            return {"error": "no such session - list_sessions gives their ids"}
        why = self._allowed(session)
        if why:
            return {"error": why}
        items = _items(session)
        most = max(500, min(READ_MOST, int(args.get("chars") or READ_CHARS)))
        keyword = _words(args.get("keyword")).lower()
        before = int(args.get("before") or 0)
        pool = [one for one in items if not before or one["n"] < before]
        if keyword:
            hits = {one["n"] for one in pool if keyword in one["text"].lower()}
            near = {n for hit in hits for n in range(hit - 2, hit + 3)}
            pool = [one for one in pool if one["n"] in near]
            if not hits:
                return {"session": session.id, "found": 0, "items": [], "of": len(items)}
        chosen, used = [], 0
        for one in reversed(pool):
            one = self._filtered(one)
            if chosen and used + len(one["text"]) > most:
                break
            chosen.append(one)
            used += len(one["text"])
        chosen.reverse()
        said: Dict[str, Any] = {"session": session.id, "tool": session.about()["tool"], "title": session.title,
                                "folder": session.cwd, "items": chosen, "of": len(items)}
        if chosen and chosen[0]["n"] > 1 and not keyword:
            said["earlier"] = f"items before {chosen[0]['n']}: read_session with before={chosen[0]['n']}"
        return said

    def _filtered(self, item: Dict[str, Any]) -> Dict[str, Any]:
        from ..common.credentials_guard import hide_credentials
        from ..common.privacy_folders import names_private
        lines = []
        for line in str(item["text"]).splitlines():
            lines.append("[a line naming a privacy folder, left out]" if names_private(line, self.config) else line)
        return dict(item, text=str(hide_credentials("\n".join(lines))))

    # -- send_to_session ---------------------------------------------------------------------------------------------
    def _executable(self, tool: str) -> Optional[str]:
        if self._program is not None:
            return self._program(tool)
        from ..platform_layer.programs import find_program_where
        found, _how = find_program_where("claude" if tool == "claude" else "codex")
        return found

    def send(self, args: Dict[str, Any]) -> Dict[str, Any]:
        text = str(args.get("text") or "").strip()
        if not text:
            return {"error": "give the text to send"}
        session = self.find(str(args.get("session") or ""))
        if session is None:
            return {"error": "no such session - list_sessions gives their ids"}
        why = self._allowed(session)
        if why:
            return {"error": why}
        if session.id in self._busy:
            return {"error": "a turn sent to it in the background is still running - wait for it"}
        name = session.about()["tool"]
        if self.open_now(session):
            coding_sent.record(session.tool, session.id, text, "screen", self.clock)
            where = f"the {name} terminal of the session \"{session.title}\" (its folder {session.cwd})"
            if self.screen:
                return {"open_in_a_terminal": True,
                        "do": f"Type it there with screen control: screen_control_start, asking to type into {where} "
                              f"exactly this, then press Enter - and never to answer a permission prompt of {name} "
                              f"(the user answers those): {text}"}
            return {"open_in_a_terminal": True,
                    "do": f"Hand it to the chat to type with screen control (hand_screen_step_to_chat): into {where}, "
                          f"exactly this, then Enter, never answering a permission prompt of {name}: {text}"}
        program = self._executable(session.tool)
        if not program:
            return {"error": f"{name} is not installed here - it cannot be run in the background"}
        if not session.cwd or not Path(session.cwd).is_dir():
            return {"error": f"its folder {session.cwd or '(unknown)'} is not there - it cannot be carried on"}
        command = ([program, "--resume", session.id, "-p", "--output-format", "json"] if session.tool == "claude"
                   else [program, "exec", "resume", session.id, "-"])
        coding_sent.record(session.tool, session.id, text, "background", self.clock)
        self._busy[session.id] = self.clock()
        threading.Thread(target=self._background, args=(session, command, text), name="coding-session-turn",
                         daemon=True).start()
        return {"started": True, "in_the_background": True,
                "said": f"Sent to {name} \"{session.title}\" as one more turn, run in the background in {session.cwd} "
                        f"with the user's own permissions; the user is told when it ends (read_session shows its answer)."}

    def _background(self, session: Session, command: List[str], text: str) -> None:
        name = session.about()["tool"]
        try:
            runner = self._run
            if runner is None:
                from ..common import children
                runner = children.run
            extra: Dict[str, Any] = {}
            if sys.platform == "win32":
                import subprocess
                extra["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            done = runner(command, input=text.encode("utf-8"), timeout=BACKGROUND_SECONDS, capture_output=True,
                          cwd=session.cwd, **extra)
            out = done.stdout.decode("utf-8", errors="replace") if isinstance(done.stdout, bytes) else str(done.stdout or "")
            err = done.stderr.decode("utf-8", errors="replace") if isinstance(done.stderr, bytes) else str(done.stderr or "")
            title, words = self._outcome(session, done.returncode, out, err)
        except Exception as exc:
            log.info("a turn sent to a coding session in the background failed", exc_info=True)
            title, words = f"{name}: the turn sent did not run", f"\"{session.title}\": {exc}"
        finally:
            self._busy.pop(session.id, None)
        try:
            self.tell(title, words)
        except Exception:
            log.debug("the user could not be told how a coding session's turn ended", exc_info=True)

    @staticmethod
    def _outcome(session: Session, code: int, out: str, err: str) -> Tuple[str, str]:
        """What the user is told: its answer's start, and what it was refused (their settings do not allow it)."""
        name = session.about()["tool"]
        answer, refused = "", []
        if session.tool == "claude":
            try:
                said = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
            except (ValueError, IndexError):
                said = {}
            answer = str(said.get("result") or "")
            for one in said.get("permission_denials") or []:
                if isinstance(one, dict):
                    given = one.get("tool_input") or {}
                    detail = given.get("command") or given.get("file_path") or given.get("url") or ""
                    refused.append(f"{one.get('tool_name')}{(' ' + _words(detail)[:120]) if detail else ''}")
            failed = bool(said.get("is_error")) or code != 0
        else:
            answer = out.strip()
            failed = code != 0
        lines = [f"Session \"{session.title}\" ({session.cwd})."]
        if refused:
            lines.append("Stopped where your settings do not allow it: " + "; ".join(refused[:5]))
        if answer:
            lines.append(_short(answer.strip(), TOLD_CHARS))
        elif failed:
            lines.append(_short(_words(err) or f"it ended with code {code}", TOLD_CHARS))
        if refused:
            title = f"{name}: stopped - not allowed by your settings"
        elif failed:
            title = f"{name}: the turn sent failed"
        else:
            title = f"{name}: the turn sent is done"
        return title, "\n".join(lines)


def add_tools(registry: Any, sessions: CodingSessions) -> None:
    """The three tools, for the main chat."""
    for spec in SPECS:
        registry.add(spec, lambda args, _name=spec.name: sessions.run(_name, args))


__all__ = ["CodingSessions", "add_tools", "SPECS", "NAMES", "Session"]
