"""ONE LIVE CLAUDE CODE SESSION FOR A CONVERSATION (the user, 2026-11-22: "这些都可以", to: the side panel's conversation
answered by one Claude Code process kept alive, its earlier turns read from the prompt cache instead of sent again).

Probed that night: `claude -p --input-format stream-json --output-format stream-json --verbose --no-session-persistence`
with its standard input left open goes on with the conversation it holds - a turn for each line written, {"type":
"user", "message": {"role": "user", "content": ...}}, each ended by a "result" event with its usage; its second turn
read 11,004 of its 11,458 tokens from the cache. NOTHING KEPT ON DISK: --no-session-persistence, as every call of the
application's - never a session in the user's own ~/.claude.

THE STORE IS THE TRUTH, the process only a copy of it (agent/core/live_chat.py). Each turn the agent gives both the
opening - the conversation so far, its summary and the recent turns - and what was said that the process has not heard
(`ModelRequest.live`): a process begun now is given the first, one going on the second - then the new message.

ITS LIFE: begun at the conversation's first message that wants it; one turn at a time; its tools served by a server of
the application's own kept with it (mcp_bridge.ToolBridge - each turn's tools run by that turn); ended after
IDLE_SECONDS without a turn, when the application stops (`close_all`), when what its command would be changes (the
model, its effort, its tools, its system text - begun again with them), when what it holds passes its window (begun
again from the summary and the recent turns), after a failure, and when a turn is called off and it does not stop.

CALLED OFF (ModelRequest.cancelled - agent/two_speed.py): told to stop as the client's SDK tells it, a control_request
{"subtype": "interrupt"} on its input, and given INTERRUPT_SECONDS to end its turn; one that does not is ended, and the
next turn begins it again from the store.

RESUMED, NOT BEGUN AGAIN (the user, 2026-11-29: "这个都可以的"; "意聊天的会话文件存在 ~/.claude/projects 可以的"): measured
that day, a session ended by the application stopping, or after half an hour idle, was begun again with its opening -
~130k tokens written to the cache again, ~$1 - while the hour's cache still held them; resumed by its id it read them
(a trial: 23,925 read, 37 written, against 23,892 written). So a live session KEEPS ITS SESSION in Claude Code's own
store (~/.claude/projects - no --no-session-persistence for it alone, one file a conversation), its record kept by the
agent (agent/core/live_chat.py `on_session`: its id, what it was begun with, how much it holds, when last used); within
IDLE_SECONDS of its last turn, begun with the same command, it is RESUMED (`--resume`) and given only what it has not
heard. Ended for good - its command changed, past its window, failed, another in its place, a resume not taken - its
file is removed (`_forget_file`). IDLE_SECONDS five minutes, the cache's own (2026-12-02).

THE CHAT'S, AN HOUR (the user, 2026-12-17: "claude cli 会话一直不关，你能不能也一直不关" - "好的" to an hour): a turn
may say how long its session is kept idle (`live["idle"]`, agent/core/live_chat.py CHAT_IDLE_SECONDS) - the chat's
writes the hour's cache (Claude Code's own, measured that day: every write ephemeral_1h), so within the hour it is
carried on, or resumed, and read from it; past the hour begun again from the opening. Any other: IDLE_SECONDS.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import logging
import os
import queue
import subprocess
import threading
import time
import weakref
from collections import deque
from typing import Any, Dict, List, Optional, Tuple

from ..base import (AvailabilityState, FailureClass, ModelAvailability, ModelInvocationError, ModelRequest,
                    ModelResponse, UsageSnapshot)
from ...common import children
from ...common.agent_sessions import new_session_id
from .claude_code_provider import (MOST_PICTURES, _Stream, _settings_to_file, tool_waits,
                                   _system_to_file)

log = logging.getLogger(__name__)

#: Ended after this long without a turn (the user, 2026-11-22: thirty minutes; 2026-11-29: an hour, as the cache keeps it -
#: "这个都可以的"; 2026-12-02: five minutes - "两个都改吧"). Within it, a session ended is resumed rather than begun again.
#: AS LONG AS THE CACHE KEEPS IT: the work's calls and the chat keep five minutes (claude_code_provider CACHE_TTL_BY_TASK) -
#: a session taken up past them writes its whole conversation again (100-250k tokens), dearer than one begun from its
#: opening. Replayed over the work sessions since 2026-11-30 (scratchpad work_cache/resume_sim.py): resumed within five
#: minutes $34.7, within the hour $40.4, begun anew each time $37.9 (an hour's cache, as it was: $52.0).
IDLE_SECONDS = 5 * 60.0
#: Why a session may end and still be resumed: the application stopping, or idling. Any other end, its file removed.
RESUMABLE_ENDS = ("the application stopped", "no message for", "idle")
#: The sessions ended for good in this run of the application - never resumed, whatever record a turn carries.
_NOT_AGAIN: set = set()
#: How often the sessions are looked at for that.
LOOK_EVERY_SECONDS = 30.0
#: How long a turn called off is given to stop when told; then the process is ended.
INTERRUPT_SECONDS = 5.0
#: A session begun from more than its window (a fold that could not be made) still has this part of the window to go
#: on in before it is begun again - never begun again at every turn.
LEAST_ROOM_PART = 4

#: Every pool there is, for `close_all`.
_POOLS: "weakref.WeakSet[LivePool]" = weakref.WeakSet()
_EOF = None


def text_of(content: Any) -> str:
    """A message's words, its pictures said where they were."""
    from ..vision import text_of as said
    return said(content)


def _content(before: str, message: Any, pictures: Optional[List[Dict[str, str]]] = None) -> Any:
    """The user message written to the process: `before` (the opening, or what it has not heard), then the new
    message - its pictures, and the opening's, the latest MOST_PICTURES of them."""
    blocks: List[Dict[str, Any]] = []
    if isinstance(message, list):
        blocks = [dict(one) for one in message if isinstance(one, dict)]
    else:
        blocks = [{"type": "text", "text": str(message or "")}]
    texts = [one for one in blocks if one.get("type") == "text"]
    images = [one for one in blocks if one.get("type") == "image"]
    earlier = [{"type": "image", "source": {"type": "base64", "media_type": one["media_type"], "data": one["data"]}}
               for one in pictures or [] if one.get("data") and one.get("media_type")]
    words = before + "\n".join(str(one.get("text") or "") for one in texts) if texts else before
    images = [*earlier, *images][-MOST_PICTURES:]
    if not images:
        return words
    return [{"type": "text", "text": words}, *images]


def _fingerprint(provider: Any, request: ModelRequest, model: str, cli: str, web: bool) -> str:
    """What the process's command is made of - the program, the model and its effort, its system text, its tools, where
    it may not read, its own web and where it works: a change to any, and it is begun again with it."""
    parts = {
        "cli": cli, "model": model, "effort": request.reasoning_effort or "",
        "system": provider._system(request, native=True),
        "tools": [[one.name, str(one.description or ""), json.dumps(one.input_schema or {}, sort_keys=True,
                                                                     default=str), bool(one.read_only)]
                  for one in request.tools or []],
        "read": list(request.native_read) if request.native_read is not None else None,
        "web": bool(web), "cwd": str(getattr(provider, "workspace", "") or ""),
        "chrome": request.chrome_guard is not None,
        "own": bool(request.own_commands),
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _between_turns(_name: str, _arguments: Dict[str, Any]) -> Dict[str, Any]:
    """A tool asked for while no turn is being answered: refused - only a turn runs its tools."""
    return {"error": "no message is being answered now"}


def _forget_file(session_id: str) -> None:
    """A session's own file in Claude Code's store (~/.claude/projects/<its folder>/<id>.jsonl) removed: it will never be
    resumed. Only an id of the agent's own (common/agent_sessions.py) - never one of the user's."""
    from pathlib import Path
    from ...common.agent_sessions import is_agent_session
    if not session_id or not is_agent_session(session_id) or "/" in session_id or "\\" in session_id:
        return
    for one in (Path.home() / ".claude" / "projects").glob(f"*/{session_id}.jsonl"):
        try:
            one.unlink()
        except OSError:
            log.debug("a live session's file could not be removed", exc_info=True)


class _Session:
    """One live process: what it is, what it holds, and its output read as it comes."""

    def __init__(self, key: str, fingerprint: str, process: Any, bridge: Any, files: List[Any],
                 command: List[str], system: str, session_id: str = "") -> None:
        self.key, self.fingerprint, self.session_id = key, fingerprint, session_id
        #: Told its record after each turn (agent/core/live_chat.py `on_session`), to resume it by.
        self.on_session: Any = None
        self.process, self.bridge, self.files = process, bridge, files
        self.command, self.system = command, system
        self.lines: "queue.Queue[Optional[str]]" = queue.Queue()
        self.stderr: deque = deque(maxlen=200)
        self.lock = threading.Lock()                 # one turn at a time
        self.held = 0                                # what it holds, in characters
        self.opening = 0                             # of which its first message
        self.turns = 0
        self.last_used = time.monotonic()
        self.closed = False
        self.asked = 0
        self.idle = 0.0                              # kept idle this long; 0: the pool's own (`live["idle"]`)
        self._readers = [threading.Thread(target=target, name=name, daemon=True)
                         for target, name in ((self._read_out, "claude-live-out"), (self._read_err, "claude-live-err"))]
        for one in self._readers:
            one.start()

    def _read_out(self) -> None:
        try:
            for raw in iter(self.process.stdout.readline, b""):
                self.lines.put(raw.decode("utf-8", "replace"))
        except (OSError, ValueError):
            pass
        self.lines.put(_EOF)

    def _read_err(self) -> None:
        try:
            for raw in iter(self.process.stderr.readline, b""):
                self.stderr.append(raw.decode("utf-8", "replace"))
        except (OSError, ValueError):
            pass

    def alive(self) -> bool:
        return not self.closed and self.process.poll() is None

    def write(self, event: Dict[str, Any]) -> None:
        """One line of its input - raises OSError when it is gone."""
        if self.closed:
            raise OSError("the session was ended")
        data = (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")
        self.process.stdin.write(data)
        self.process.stdin.flush()

    def close(self, why: str) -> None:
        """Ended: its input closed, the process given a moment and then ended with all it started, its server and
        files let go. Once."""
        if self.closed:
            return
        self.closed = True
        log.info("the live Claude Code session %s ended: %s (%d turns, %d characters held)",
                 self.key, why, self.turns, self.held)
        if not str(why).startswith(RESUMABLE_ENDS):
            # Never to be resumed: its file let go, and its record - and its id never taken up again, though a turn
            # asked before it ended still carries its record.
            if self.session_id:
                _NOT_AGAIN.add(self.session_id)
            _forget_file(self.session_id)
            if callable(self.on_session):
                try:
                    self.on_session(None)
                except Exception:
                    log.debug("a live session's end could not be told", exc_info=True)
        try:
            self.process.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self.process.wait(timeout=1.0)
        except (subprocess.TimeoutExpired, OSError):
            pass
        if self.process.poll() is None:
            children.end_tree(self.process)
        for one in self._readers:                    # its output read to its end, then let go
            one.join(2.0)
        for pipe in (self.process.stdout, self.process.stderr):
            try:
                pipe.close()
            except (OSError, ValueError, AttributeError):
                pass
        try:
            self.bridge.__exit__(None, None, None)
        except Exception:                            # pragma: no cover - let go all the same
            log.debug("the live session's tool server could not be stopped", exc_info=True)
        for made in self.files:
            if made is not None:
                try:
                    made.unlink()
                except OSError:
                    pass


class LivePool:
    """The live sessions of one provider, by key (a conversation)."""

    def __init__(self, idle_seconds: float = IDLE_SECONDS) -> None:
        self.idle_seconds = float(idle_seconds)
        self._sessions: Dict[str, _Session] = {}
        self._lock = threading.Lock()
        self._looking: Optional[threading.Thread] = None
        self._stop = threading.Event()
        _POOLS.add(self)

    # -- looked at -------------------------------------------------------------------------------------------
    def held(self, key: str) -> Dict[str, Any]:
        """How the session of `key` stands: {"alive", "turns", "held", "pid"} ({"alive": False} when there is none)."""
        with self._lock:
            session = self._sessions.get(key)
        if session is None or not session.alive():
            return {"alive": False}
        return {"alive": True, "turns": session.turns, "held": session.held,
                "pid": getattr(session.process, "pid", None)}

    def close(self, key: str, why: str) -> None:
        with self._lock:
            session = self._sessions.pop(key, None)
        if session is not None:
            session.close(why)

    def close_all(self, why: str) -> None:
        with self._lock:
            sessions, self._sessions = list(self._sessions.values()), {}
        for session in sessions:
            session.close(why)

    def _look_after(self) -> None:
        """Each session idle past IDLE_SECONDS ended - never one answering."""
        while not self._stop.wait(min(LOOK_EVERY_SECONDS, max(0.05, self.idle_seconds / 4))):
            with self._lock:
                sessions = list(self._sessions.items())
            for key, session in sessions:
                idle = session.idle or self.idle_seconds
                if time.monotonic() - session.last_used < idle:
                    continue
                if not session.lock.acquire(blocking=False):
                    continue
                try:
                    with self._lock:
                        if self._sessions.get(key) is session:
                            self._sessions.pop(key)
                    session.close(f"no message for {int(idle // 60) or idle:g} min" if idle >= 60 else "idle")
                finally:
                    session.lock.release()

    def _looking_after(self) -> None:
        if self._looking is None or not self._looking.is_alive():
            self._looking = threading.Thread(target=self._look_after, name="claude-live-idle", daemon=True)
            self._looking.start()

    # -- a turn ----------------------------------------------------------------------------------------------
    def _why_again(self, session: _Session, fingerprint: str, window: int) -> str:
        """Why the session cannot take this turn - "" when it can."""
        if not session.alive():
            return "it had ended"
        if session.fingerprint != fingerprint:
            return "its model, tools or instructions changed"
        if time.monotonic() - session.last_used >= (session.idle or self.idle_seconds):
            return "idle"
        if window and session.held > max(window, session.opening + window // LEAST_ROOM_PART):
            return "what it holds passed its window"
        return ""

    def turn(self, provider: Any, request: ModelRequest, model: str, cli: str, web: bool) -> ModelResponse:
        """The new message answered in the session of `request.live["key"]` - begun, or begun again, when it must."""
        live = dict(request.live or {})
        key = str(live.get("key") or "")
        window = int(live.get("window") or 0)
        fingerprint = _fingerprint(provider, request, model, cli, web)
        with self._lock:
            session = self._sessions.get(key)
        if session is not None:
            why = self._why_again(session, fingerprint, window)
            if why:
                self._drop(key, session, why)
                session = None
        resume = self._resumable(live, fingerprint, window) if session is None else None
        for again in (False, True):
            fresh = session is None
            if fresh and resume:
                # RESUMED BY ITS ID (2026-11-29): its turns from Claude Code's own store, read from the cache - given
                # only what it has not heard. Not taken up: begun anew below, its file let go.
                try:
                    session = self._begin(provider, request, model, cli, web, key, fingerprint, resume=resume)
                    answered = self._answer(provider, request, model, session, False, live)
                    log.info("the live Claude Code session %s resumed (%s)", key, resume.get("id"))
                    return answered
                except (_Gone, ModelInvocationError) as exc:
                    if callable(request.cancelled) and request.cancelled():
                        raise                                   # called off: not a resume that failed
                    log.info("the live Claude Code session %s could not be resumed (%s): begun anew", key,
                             str(exc)[:160])
                    if session is not None:
                        self._drop(key, session, "a resume not taken")
                    _forget_file(str(resume.get("id") or ""))
                    session, resume = None, None
                    fresh = True
            if fresh:
                session = self._begin(provider, request, model, cli, web, key, fingerprint)
            try:
                return self._answer(provider, request, model, session, fresh, live)
            except _Gone:
                # Gone while it waited (a crash, the machine asleep): begun again, once, from the store.
                self._drop(key, session, "it was gone when written to")
                session = None
                if again:
                    raise ModelInvocationError("Claude Code could not be started", ModelAvailability(
                        available=False, state=AvailabilityState.PROVIDER_UNAVAILABLE,
                        reason="Claude Code could not be started", failure_class=FailureClass.TEMPORARY))
        raise AssertionError("unreachable")                 # pragma: no cover

    def _resumable(self, live: Dict[str, Any], fingerprint: str, window: int = 0) -> Optional[Dict[str, Any]]:
        """The session to resume, as the agent kept its record (`live["resume"]`) - Claude Code's, not ended for good,
        begun with this same command, last used within IDLE_SECONDS, within its window; else None (and its file let
        go)."""
        record = live.get("resume") if isinstance(live.get("resume"), dict) else None
        if not record or record.get("provider") != "claude_code" or not record.get("id"):
            return None
        if str(record["id"]) in _NOT_AGAIN:
            return None
        held, opening = int(record.get("held") or 0), int(record.get("opening") or 0)
        idle = float(live.get("idle") or 0) or self.idle_seconds
        fit = (record.get("fingerprint") == fingerprint and time.time() - float(record.get("at") or 0) < idle
               and not (window and held > max(window, opening + window // LEAST_ROOM_PART)))
        if not fit:
            _forget_file(str(record["id"]))
            return None
        return record

    def _drop(self, key: str, session: _Session, why: str) -> None:
        with self._lock:
            if self._sessions.get(key) is session:
                self._sessions.pop(key)
        with session.lock:
            session.close(why)

    def _begin(self, provider: Any, request: ModelRequest, model: str, cli: str, web: bool, key: str,
               fingerprint: str, resume: Optional[Dict[str, Any]] = None) -> _Session:
        """The process begun: its command as any call's (claude_code_provider `_command`) with its input a stream,
        its tools' server kept with it - its session kept in Claude Code's store, to be resumed (`resume`: the
        agent's record of one to take up)."""
        from .mcp_bridge import ToolBridge
        from .claude_code_provider import own_checks, own_tools
        bridge = ToolBridge(own_tools(request), _between_turns, guard=request.web_guard if web else None,
                            chrome=request.chrome_guard, checks=own_checks(request))
        bridge.__enter__()
        files: List[Any] = []
        try:
            session_id = str((resume or {}).get("id") or "") or new_session_id()
            command = provider._command(request, model, session_id, bridge=bridge)
            at = command.index("-p") + 1
            command[at:at] = ["--input-format", "stream-json"]
            # ITS SESSION KEPT, TO BE RESUMED (2026-11-29) - this one alone; and taken up by its id where it is one.
            command = [one for one in command if one != "--no-session-persistence"]
            if resume:
                at = command.index("--session-id")
                command[at] = "--resume"
            system, system_file = _system_to_file(command)
            files = [system_file, _settings_to_file(command)]
            env = dict(os.environ)
            env["ENABLE_TOOL_SEARCH"] = "false"
            env.update(tool_waits())
            cwd = str(provider.workspace) if getattr(provider, "workspace", None) else None
            request.emit_debug("provider_request", {
                "provider": provider.provider_id, "model": model, "command": command, "system": system,
                "input": "", "cwd": cwd, "live": {"key": key, "begun": True}})
            process = children.popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, cwd=cwd, env=env)
        except OSError as exc:
            bridge.__exit__(None, None, None)
            for made in files:
                if made is not None:
                    try:
                        made.unlink()
                    except OSError:
                        pass
            message = f"could not run {cli}: {exc}"
            raise ModelInvocationError(message, ModelAvailability(
                available=False, state=AvailabilityState.PROVIDER_UNAVAILABLE, reason=message,
                failure_class=FailureClass.USER_ACTION_REQUIRED)) from exc
        session = _Session(key, fingerprint, process, bridge, files, command, system, session_id)
        session.on_session = (request.live or {}).get("on_session")
        if resume:
            session.held = int(resume.get("held") or 0)
            session.opening = int(resume.get("opening") or 0)
            session.turns = int(resume.get("turns") or 0)
        log.info("a live Claude Code session %s for %s (%s)", "resumed" if resume else "begun", key, model)
        with self._lock:
            old = self._sessions.get(key)
            self._sessions[key] = session
        if old is not None and old is not session:
            old.close("another was begun in its place")
        self._looking_after()
        return session

    def _answer(self, provider: Any, request: ModelRequest, model: str, session: _Session, fresh: bool,
                live: Dict[str, Any]) -> ModelResponse:
        with session.lock:
            if session.closed:
                raise _Gone()
            session.idle = float(live.get("idle") or 0)
            before = str(live.get("opening") or "") if fresh else str(live.get("since") or "")
            content = _content(before, live.get("message"), live.get("opening_pictures") if fresh else None)
            said = text_of(content)
            # THIS TURN'S TOOLS AND CHECKS: its own runner (the turn's sandbox, record and guard), its web checks.
            from .claude_code_provider import own_checks, own_runner
            session.bridge.runner = own_runner(request, request.tool_runner or _between_turns)
            if request.own_commands and session.bridge.checks is not None:
                session.bridge.checks = own_checks(request)
            if request.web_guard is not None and session.bridge.guard is not None:
                session.bridge.guard = request.web_guard
            if request.chrome_guard is not None and session.bridge.chrome is not None:
                session.bridge.chrome = request.chrome_guard
            session.bridge.calls = []
            request.emit_debug("provider_request", {
                "provider": provider.provider_id, "model": model, "input": said,
                "live": {"key": session.key, "fresh": fresh, "turn": session.turns + 1, "held": session.held}})
            try:
                session.write({"type": "user", "message": {"role": "user", "content": content}})
            except (OSError, ValueError):
                raise _Gone()
            if fresh:
                session.opening = len(said)
            session.held += len(said)
            told = live.get("on_given")
            if callable(told):
                try:
                    told(fresh)
                except Exception:                    # pragma: no cover - the agent's record
                    log.debug("the live session's record could not be kept", exc_info=True)
            stream = _Stream(request, session.bridge, provider.timeout_seconds)
            try:
                result, why = self._read_turn(session, stream)
            finally:
                session.bridge.runner = _between_turns
                session.last_used = time.monotonic()
                session.held += sum(len(json.dumps(one.get("arguments"), ensure_ascii=False, default=str))
                                    + len(str(one.get("result") or "")) for one in session.bridge.calls)
            if why == "cancelled":
                return self._stopped(session, stream)
            if result is None:
                return self._failed(provider, session, why)
            session.turns += 1
            text = str(result.get("result") or "")
            session.held += len(text)
            self._told(session)
            if result.get("is_error"):
                verdict = provider._translate(subprocess.CompletedProcess(
                    session.command, 1, "", "".join(session.stderr)), result)
                session.close(f"its turn failed: {str(verdict.reason or '')[:120]}")
                raise ModelInvocationError(verdict.reason or "Claude Code failed", verdict)
            answered = self._response(provider, model, session, result, text, fresh)
            try:                                          # the Debugger's cache check, per turn (call_cache.py)
                answered.usage.details["per_turn"] = stream.turns()
                answered.usage.details["client_tools"] = stream.client_tools()
                answered.usage.details["client_calls"] = stream.client_calls()
                answered.usage.details["agent_tools"] = stream.agent_tools()
            except Exception:                             # pragma: no cover - a record, not the turn
                pass
            return answered

    def _read_turn(self, session: _Session, stream: _Stream) -> Tuple[Optional[Dict[str, Any]], str]:
        """Its output read to the turn's "result" - (the result, "") - or why there is none: "cancelled", "ended",
        or why its watch ended it (silent too long)."""
        looked = 0.0
        while True:
            try:
                line = session.lines.get(timeout=0.25)
            except queue.Empty:
                line = ""
            if line is _EOF:
                return None, "ended"
            if line:
                stream.line(line)
                event = _event(line)
                kind = event.get("type")
                if kind == "rate_limit_event":
                    from .. import usage_budget
                    usage_budget.seen_rate_limit(dict(event.get("rate_limit_info") or {}))
                elif kind == "result":
                    return event, ""
            now = time.monotonic()
            if now - looked >= 0.25:
                looked = now
                reason = stream.watch()
                if reason:
                    return None, reason

    def _stopped(self, session: _Session, stream: _Stream) -> ModelResponse:
        """CALLED OFF: told to stop, given INTERRUPT_SECONDS to end its turn - kept when it does, ended when not."""
        session.asked += 1
        ended: Optional[Dict[str, Any]] = None
        try:
            session.write({"type": "control_request", "request_id": f"pa_interrupt_{session.asked}",
                           "request": {"subtype": "interrupt"}})
            until = time.monotonic() + INTERRUPT_SECONDS
            while time.monotonic() < until:
                try:
                    line = session.lines.get(timeout=0.2)
                except queue.Empty:
                    continue
                if line is _EOF:
                    break
                event = _event(line)
                if event.get("type") == "result":
                    ended = event
                    break
        except (OSError, ValueError):
            ended = None
        if ended is None:
            session.close("a turn called off did not stop when told")
        else:
            session.turns += 1
            log.info("the live Claude Code session %s stopped a turn called off", session.key)
        message = "the call was ended: the run was stopped"
        error = ModelInvocationError(message, ModelAvailability(
            available=False, state=AvailabilityState.UNKNOWN_ERROR, reason=message,
            failure_class=FailureClass.UNKNOWN))
        if ended is not None:
            from .claude_code_provider import ClaudeCodeProvider
            error.usage = ClaudeCodeProvider._usage_of(ended)        # what the stopped turn used, counted
        raise error

    @staticmethod
    def _told(session: _Session) -> None:
        """Its record told to the agent after a turn (agent/core/live_chat.py `on_session`)."""
        if callable(session.on_session):
            try:
                session.on_session(_record(session))
            except Exception:
                log.debug("a live session's record could not be told", exc_info=True)

    def _failed(self, provider: Any, session: _Session, why: str) -> ModelResponse:
        """No result: the process ended, or fell silent - ended, and said as a one-time call says it."""
        if why == "ended":
            try:
                code = session.process.wait(timeout=2.0)
            except (subprocess.TimeoutExpired, OSError):
                code = -1
            completed = subprocess.CompletedProcess(session.command, code if code else 1, "",
                                                    "".join(session.stderr))
            session.close(f"the process ended (code {code})")
            verdict = provider._translate(completed, {})
            raise ModelInvocationError(verdict.reason or "Claude Code failed", verdict)
        session.close(f"it {why}")
        message = f"Claude Code {why}"
        raise ModelInvocationError(message, ModelAvailability(
            available=False, state=AvailabilityState.PROVIDER_UNAVAILABLE, reason=message,
            failure_class=FailureClass.TEMPORARY))

    @staticmethod
    def _response(provider: Any, model: str, session: _Session, result: Dict[str, Any], text: str,
                  fresh: bool) -> ModelResponse:
        from dataclasses import replace as _replace
        # ITS COST ESTIMATED FROM ITS TOKENS (models/prices.py): what a long-lived session says it cost may be the
        # session's so far, not the turn's.
        usage = _replace(provider._usage_of(result), cost_usd=None)
        answered = provider._answered_by(result) or model
        provider._usage = UsageSnapshot(
            request_count=provider._usage.request_count + 1,
            input_tokens=provider._usage.input_tokens + usage.input_tokens,
            output_tokens=provider._usage.output_tokens + usage.output_tokens,
            total_tokens=provider._usage.total_tokens + usage.total_tokens,
            estimated_cost=provider._usage.estimated_cost)
        if provider._changed("call", "answered"):
            log.info("%s calls answer", provider.display_name)
        return ModelResponse(
            text=text, tool_calls=[], usage=usage, stop_reason=str(result.get("stop_reason") or "end_turn"),
            raw_content=text, model=answered, provider=provider.provider_id,
            tool_exchanges=list(session.bridge.calls),
            session={"live": True, "fresh": fresh, "turn": session.turns, "held": session.held,
                     "pid": getattr(session.process, "pid", None)})


def _record(session: _Session) -> Dict[str, Any]:
    """What the agent keeps of a session, to resume it by."""
    return {"provider": "claude_code", "id": session.session_id, "fingerprint": session.fingerprint,
            "held": session.held, "opening": session.opening, "turns": session.turns, "at": time.time()}


class _Gone(Exception):
    """The process was gone when its turn was to be written."""


def _event(line: str) -> Dict[str, Any]:
    try:
        event = json.loads(line.strip())
    except ValueError:
        return {}
    return event if isinstance(event, dict) else {}


def pool_of(provider: Any) -> LivePool:
    """The provider's pool of live sessions, made the first time."""
    with _MAKING:
        pool = getattr(provider, "_live_sessions", None)
        if pool is None:
            pool = LivePool()
            provider._live_sessions = pool
        return pool


_MAKING = threading.Lock()


def close_all(why: str = "the application stopped") -> None:
    """Every live session of every provider ended (the application stopping)."""
    for pool in list(_POOLS):
        try:
            pool.close_all(why)
        except Exception:                            # pragma: no cover - ended all the same with the application
            log.debug("a live session could not be ended", exc_info=True)


atexit.register(close_all, "the application ended")

__all__ = ["IDLE_SECONDS", "INTERRUPT_SECONDS", "LivePool", "close_all", "pool_of"]
