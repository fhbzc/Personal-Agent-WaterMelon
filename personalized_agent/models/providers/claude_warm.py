"""A CLAUDE CODE PROCESS KEPT READY FOR THE QUICK VOICE (the user, 2026-11-24: "1+2=?" answered "3。" and "Took 10 s" -
"为什么这个也花了10秒"; then "都做": a warm process too, where its start is a real part of the time).

WHY: every call through Claude Code begins a process - the program starts, loads, reads what it is given - before a word
is asked of the model. Measured (2026-11-22, claude_code_provider `_command`): a one-word answer took 2.7-3.5 s with the
lean command, the model itself 0.6-0.7 s of it; the quick voice's quiet calls of 2026-11-23/24 took 2.4-2.7 s for 22-87
words, about 5 ms a word more - some 1.5-2 s of each is the process starting, and more when other calls start theirs at
the same moment. A process started beforehand has done all that when the message comes.

ONE READY PROCESS, USED ONCE. Started with the very command the one-time call would run (claude_code_provider
`_command`: the same program, model, effort and system text; no tools, none of the user's settings, no MCP server, no
session kept; the same working folder) - only its input a stream (`--input-format stream-json`, as a call with pictures
already is). It starts, and waits. A call of its kind writes its one message, reads its answer to the "result", and
closes its input: the process ends. Nothing of one call is in the next - the quick voice is given its last few messages
each time, as before - and its usage is the call's own, counted as a one-time call's (`_from_payload`).

MADE READY: when asked (ModelManager.prepare - agent/two_speed.py at the application's start), again after each use, and
again when one died; one that waited MOST_READY_SECONDS is replaced. FALLING BACK: none ready, one of another command
(its system text, model or effort changed), one gone, or any trouble before its answer - the one-time call, as before
(`turn` gives None). An answer that is an error (a limit, a sign-in) is that answer, said as a one-time call says it.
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
from typing import Any, Dict, List, Optional

from ..base import (AvailabilityState, FailureClass, ModelAvailability, ModelInvocationError, ModelRequest,
                    ModelResponse)
from ...common import children
from ...common.agent_sessions import new_session_id

log = logging.getLogger(__name__)

#: A ready process waits this long at most, then is replaced by a fresh one (its sign-in, its program, kept current).
MOST_READY_SECONDS = 20 * 60.0
#: How often the ready processes are looked at for that.
LOOK_EVERY_SECONDS = 60.0
#: A process gone this many times in a row, nothing more is started for that kind till a call is made again.
MOST_FAILED_STARTS = 3

_POOLS: "weakref.WeakSet[WarmPool]" = weakref.WeakSet()
_EOF = None


def _fingerprint(command: List[str], cwd: Optional[str]) -> str:
    """What the process runs: its command, without its session's id, and where it runs."""
    kept: List[str] = []
    skip = False
    for one in command:
        if skip:
            skip = False
            continue
        if one == "--session-id":
            skip = True
            continue
        kept.append(one)
    return hashlib.sha256(json.dumps([kept, cwd or ""]).encode("utf-8")).hexdigest()


def _content(prompt: str, pictures: List[Dict[str, str]]) -> Any:
    """The one message written to it: the prompt, and its pictures as pictures (as `with_pictures`)."""
    from .claude_code_provider import MOST_PICTURES
    if not pictures:
        return prompt
    return [{"type": "text", "text": prompt},
            *[{"type": "image", "source": {"type": "base64", "media_type": one["media_type"], "data": one["data"]}}
              for one in pictures[-MOST_PICTURES:]]]


class _Ready:
    """One process started and waiting for its one message."""

    def __init__(self, key: str, fingerprint: str, process: Any, command: List[str], files: List[Any]) -> None:
        self.key, self.fingerprint = key, fingerprint
        self.process, self.command, self.files = process, command, files
        self.lines: "queue.Queue[Optional[str]]" = queue.Queue()
        self.stderr: deque = deque(maxlen=200)
        self.born = time.monotonic()
        self.closed = False
        self._readers = [threading.Thread(target=target, name=name, daemon=True)
                         for target, name in ((self._read_out, "claude-warm-out"), (self._read_err, "claude-warm-err"))]
        for one in self._readers:
            one.start()

    def _read_out(self) -> None:
        try:
            for raw in iter(self.process.stdout.readline, b""):
                self.lines.put(raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw))
        except (OSError, ValueError):
            pass
        self.lines.put(_EOF)

    def _read_err(self) -> None:
        try:
            for raw in iter(self.process.stderr.readline, b""):
                self.stderr.append(raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw))
        except (OSError, ValueError):
            pass

    def alive(self) -> bool:
        return not self.closed and self.process.poll() is None

    def write(self, event: Dict[str, Any]) -> None:
        self.process.stdin.write((json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8"))
        self.process.stdin.flush()

    def close(self, why: str, end: bool = False) -> None:
        """Its input closed (it ends by itself once it has answered), ended outright when `end` or when it does not;
        its files let go. Once."""
        if self.closed:
            return
        self.closed = True
        log.debug("a ready Claude Code process (%s) closed: %s", self.key, why)
        try:
            self.process.stdin.close()
        except (OSError, ValueError, AttributeError):
            pass
        if not end:
            try:
                self.process.wait(timeout=2.0)
            except (subprocess.TimeoutExpired, OSError):
                pass
        if self.process.poll() is None:
            children.end_tree(self.process)
            try:
                self.process.wait(timeout=2.0)
            except (subprocess.TimeoutExpired, OSError):
                pass
        for one in self._readers:
            one.join(2.0)
        for pipe in (self.process.stdout, self.process.stderr):
            try:
                pipe.close()
            except (OSError, ValueError, AttributeError):
                pass
        for made in self.files:
            if made is not None:
                try:
                    made.unlink()
                except OSError:
                    pass


class WarmPool:
    """One provider's ready processes, one for each kind of call ("chat_fast")."""

    def __init__(self, most_ready_seconds: float = MOST_READY_SECONDS) -> None:
        self.most_ready_seconds = float(most_ready_seconds)
        self._ready: Dict[str, _Ready] = {}
        #: The last request of each kind, to start the next from: (provider, request, model, cli).
        self._last: Dict[str, tuple] = {}
        self._starting: set = set()
        self._failed: Dict[str, int] = {}
        self._lock = threading.Lock()
        self._looking: Optional[threading.Thread] = None
        self._stop = threading.Event()
        #: What happened, for a test and the log: "started", "used", "fallback" counts.
        self.counts: Dict[str, int] = {"started": 0, "used": 0, "fallback": 0}
        _POOLS.add(self)

    # -- made ready ----------------------------------------------------------------------------------------------
    def prepare(self, provider: Any, request: ModelRequest, model: str, cli: str, key: str,
                wait: bool = False) -> bool:
        """A process for calls like `request` started on a thread of its own (`wait`: here) - unless one of the same
        command is ready, or being started. True when one is ready or on its way."""
        if self._stop.is_set():
            return False
        with self._lock:
            self._last[key] = (provider, request, model, cli)
            ready = self._ready.get(key)
            if ready is not None and ready.alive() and ready.fingerprint == self._command_print(provider, request,
                                                                                                model, key):
                return True
            if key in self._starting:
                return True
            if self._failed.get(key, 0) >= MOST_FAILED_STARTS:
                return False
            self._starting.add(key)
        if wait:
            self._start(provider, request, model, cli, key)
        else:
            threading.Thread(target=self._start, args=(provider, request, model, cli, key), name="claude-warm-start",
                             daemon=True).start()
        self._looking_after()
        return True

    @staticmethod
    def _command_print(provider: Any, request: ModelRequest, model: str, key: str) -> str:
        command = provider._command(request, model, None, bridge=None)
        at = command.index("-p") + 1
        command[at:at] = ["--input-format", "stream-json"]
        return _fingerprint(command, str(provider.workspace) if getattr(provider, "workspace", None) else None)

    def _start(self, provider: Any, request: ModelRequest, model: str, cli: str, key: str) -> None:
        from .claude_code_provider import _settings_to_file, _system_to_file, tool_waits
        files: List[Any] = []
        try:
            command = provider._command(request, model, new_session_id(), bridge=None)
            at = command.index("-p") + 1
            command[at:at] = ["--input-format", "stream-json"]
            cwd = str(provider.workspace) if getattr(provider, "workspace", None) else None
            fingerprint = _fingerprint(command, cwd)
            _system, system_file = _system_to_file(command)
            files = [system_file, _settings_to_file(command)]
            env = dict(os.environ)
            env["ENABLE_TOOL_SEARCH"] = "false"
            env.update(tool_waits())
            process = children.popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, cwd=cwd, env=env)
        except Exception:
            log.info("a ready Claude Code process could not be started (%s)", key, exc_info=True)
            for made in files:
                if made is not None:
                    try:
                        made.unlink()
                    except OSError:
                        pass
            with self._lock:
                self._starting.discard(key)
                self._failed[key] = self._failed.get(key, 0) + 1
            return
        ready = _Ready(key, fingerprint, process, command, files)
        if self._stop.is_set():                           # all ended while it was starting: ended too
            with self._lock:
                self._starting.discard(key)
            ready.close("all were ended", end=True)
            return
        with self._lock:
            self._starting.discard(key)
            old = self._ready.get(key)
            self._ready[key] = ready
            self.counts["started"] += 1
        if old is not None and old is not ready:
            old.close("another was made ready in its place", end=True)

    def again(self, key: str) -> None:
        """The next process of this kind made ready, from its last request - after a call (the provider, once it is
        over: never started beside the call it would slow), a death, an age."""
        with self._lock:
            last = self._last.get(key)
        if last is not None:
            self.prepare(*last, key)

    # -- a call --------------------------------------------------------------------------------------------------
    def turn(self, provider: Any, request: ModelRequest, model: str, cli: str, key: str) -> Optional[ModelResponse]:
        """The call answered by the process made ready for it; None when none could be used (the caller then makes the
        one-time call, and makes the next ready once it is over - `again`)."""
        try:
            fingerprint = self._command_print(provider, request, model, key)
        except Exception:
            log.debug("the ready process's command could not be made", exc_info=True)
            return None
        with self._lock:
            self._last[key] = (provider, request, model, cli)
            self._failed.pop(key, None)                 # a call made: starting is tried again
            ready = self._ready.pop(key, None)
        if ready is None or not ready.alive() or ready.fingerprint != fingerprint:
            if ready is not None:
                ready.close("not the command of this call" if ready.alive() else "it had ended", end=True)
            self.counts["fallback"] += 1
            return None
        answered = self._answer(provider, request, model, ready)
        self.counts["fallback" if answered is None else "used"] += 1
        return answered

    def _answer(self, provider: Any, request: ModelRequest, model: str, ready: _Ready) -> Optional[ModelResponse]:
        from ..vision import pictures_in
        from .claude_code_provider import _Stream
        started = time.perf_counter()
        prompt = provider._prompt(request)
        content = _content(prompt, pictures_in(request.messages))
        cwd = str(provider.workspace) if getattr(provider, "workspace", None) else None
        request.emit_debug("provider_request", {
            "provider": provider.provider_id, "model": model, "command": ready.command, "input": prompt, "cwd": cwd,
            "warm": {"key": ready.key, "waited_seconds": round(time.monotonic() - ready.born, 1)}})
        try:
            ready.write({"type": "user", "message": {"role": "user", "content": content}})
        except (OSError, ValueError, AttributeError):
            ready.close("it was gone when written to", end=True)
            return None
        stream = _Stream(request, None, provider.timeout_seconds)
        result: Optional[Dict[str, Any]] = None
        why = ""
        looked = 0.0
        while True:
            try:
                line = ready.lines.get(timeout=0.25)
            except queue.Empty:
                line = ""
            if line is _EOF:
                why = "ended"
                break
            if line:
                stream.line(line)
                event = _event(line)
                kind = event.get("type")
                if kind == "rate_limit_event":
                    from .. import usage_budget
                    usage_budget.seen_rate_limit(dict(event.get("rate_limit_info") or {}))
                elif kind == "result":
                    result = event
                    break
            now = time.monotonic()
            if now - looked >= 0.25:
                looked = now
                why = stream.watch() or ""
                if why:
                    break
        if why == "cancelled":
            ready.close("its call was called off", end=True)
            message = "the call was ended: the run was stopped"
            raise ModelInvocationError(message, ModelAvailability(
                available=False, state=AvailabilityState.UNKNOWN_ERROR, reason=message,
                failure_class=FailureClass.UNKNOWN))
        if result is None:
            ready.close(f"no answer: it {why}", end=True)
            return None                                   # trouble before its answer: the one-time call
        ready.close("used")
        completed = subprocess.CompletedProcess(ready.command, 0, "", "".join(ready.stderr))
        response = provider._from_payload(completed, result, request, model, None)
        response.usage.details["per_turn"] = stream.turns()      # the Debugger's cache check (call_cache.py)
        response.usage.details["client_tools"] = stream.client_tools()
        response.usage.details["client_calls"] = stream.client_calls()
        response.usage.details["agent_tools"] = stream.agent_tools()
        log.debug("a ready Claude Code process answered in %.0f ms", (time.perf_counter() - started) * 1000)
        return response

    # -- looked after --------------------------------------------------------------------------------------------
    def held(self, key: str) -> Dict[str, Any]:
        """How the process of `key` stands: {"alive", "pid", "age"} ({"alive": False} when there is none)."""
        with self._lock:
            ready = self._ready.get(key)
        if ready is None or not ready.alive():
            return {"alive": False}
        return {"alive": True, "pid": getattr(ready.process, "pid", None),
                "age": round(time.monotonic() - ready.born, 1)}

    def _look_after(self) -> None:
        """Each ready process gone or waited past MOST_READY_SECONDS replaced by a fresh one."""
        while not self._stop.wait(min(LOOK_EVERY_SECONDS, max(0.05, self.most_ready_seconds / 4))):
            with self._lock:
                kinds = list(self._ready.items())
            for key, ready in kinds:
                old = time.monotonic() - ready.born >= self.most_ready_seconds
                if ready.alive() and not old:
                    continue
                with self._lock:
                    if self._ready.get(key) is ready:
                        self._ready.pop(key)
                    else:
                        continue
                if not ready.alive():
                    with self._lock:
                        self._failed[key] = self._failed.get(key, 0) + 1
                ready.close("waited too long" if old else "it had ended", end=True)
                self.again(key)

    def _looking_after(self) -> None:
        if self._looking is None or not self._looking.is_alive():
            self._looking = threading.Thread(target=self._look_after, name="claude-warm-look", daemon=True)
            self._looking.start()

    def close_all(self, why: str) -> None:
        self._stop.set()
        with self._lock:
            kinds, self._ready = list(self._ready.values()), {}
            self._last.clear()
        for ready in kinds:
            ready.close(why, end=True)


def _event(line: str) -> Dict[str, Any]:
    try:
        event = json.loads(line.strip())
    except ValueError:
        return {}
    return event if isinstance(event, dict) else {}


_MAKING = threading.Lock()


def pool_of(provider: Any) -> WarmPool:
    """The provider's ready processes, made the first time."""
    with _MAKING:
        pool = getattr(provider, "_warm_processes", None)
        if pool is None:
            pool = WarmPool()
            provider._warm_processes = pool
        return pool


def close_all(why: str = "the application stopped") -> None:
    """Every ready process of every provider ended (the application stopping)."""
    for pool in list(_POOLS):
        try:
            pool.close_all(why)
        except Exception:                                 # pragma: no cover - ended with the application all the same
            log.debug("a ready process could not be ended", exc_info=True)


atexit.register(close_all, "the application ended")

__all__ = ["MOST_READY_SECONDS", "WarmPool", "close_all", "pool_of"]
