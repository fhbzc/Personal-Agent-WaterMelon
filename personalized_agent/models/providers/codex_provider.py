"""Codex CLI as a local model provider (section 76.1).

Codex owns its sign-in.  This adapter never reads or stores that credential;
it asks the installed CLI for an answer in its non-interactive JSONL mode.

The CLI is always started ephemerally with a read-only sandbox. The agent
remains the authority that decides whether a proposed tool call may run through
its own sandbox.

THE SIDE PANEL'S CONVERSATION IN ONE CODEX THREAD (the user, 2026-11-29: "可以，你继续吧"): measured that day, a
conversation sent whole to a new Codex each turn read nothing of itself from the cache (Codex keys its cache by the
session's id - codex-rs core/src/client.rs `prompt_cache_key`), where the same thread resumed read 71-99%. So a turn of
the agent's live chat (`ModelRequest.live`, agent/core/live_chat.py) is the only call NOT ephemeral: its thread kept in
Codex's own store (~/.codex/sessions, one a conversation), its first turn given the conversation's opening, each after
it `codex exec resume <thread>` and only what it has not heard - begun anew when its instructions, tools, model or
effort change, past its window, after an hour, or when the resume is refused; a thread ended so, its file removed.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ...common import children
from ...common.languages import in_english
from ...common.config.schema import REASONING_EFFORTS
from ...version import APP_NAME, __version__
from ..base import (
    AuthMethod,
    AuthStatus,
    AvailabilityState,
    CredentialState,
    FailureClass,
    ModelAvailability,
    ModelDescriptor,
    ModelInvocationError,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ModelUsage,
    ToolCall,
    UsageSnapshot,
)
# How tools travel through a transcript is shared with Claude Code; the words
# they are offered in (TOOL_PROTOCOL below) are this client's own.
from .local_tools import as_written, describe_tools, leading_tool_call, tool_results
from .local_tools import TOOL_PROTOCOL as SHARED_TOOL_PROTOCOL
from .mcp_bridge import SERVER_NAME

log = logging.getLogger(__name__)


def _thread_of(output: str) -> str:
    """The thread a `codex exec --json` began - its "thread.started" event's id; "" when it said none."""
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "thread.started":
            return str(event.get("thread_id") or "")
    return ""


def _forget_thread(thread: str) -> None:
    """A live chat thread's file in Codex's own store (~/.codex/sessions/.../rollout-...-<id>.jsonl) removed: it will
    never be resumed. Only a thread id's own file - never another."""
    if not thread or not re.fullmatch(r"[0-9a-fA-F-]{16,64}", thread):
        return
    for one in (Path.home() / ".codex" / "sessions").glob(f"**/rollout-*-{thread}.jsonl"):
        try:
            one.unlink()
        except OSError:
            log.debug("a Codex thread's file could not be removed", exc_info=True)

#: NO SUBSCRIPTION, AS THE CLIENT SAYS IT (codex-rs protocol/src/error.rs, 2026-11; the user, 2026-11-22): the plan
#: does not include it, the account or workspace has no credit, a spend cap - read after the limits (`_translate`).
_PLAN_WORDS = ("upgrade to plus:", "with your chatgpt plan", "quota exceeded", "plan and billing", "out of credits",
               "spend cap", "spend limit", "subscription required", "does not include", "not included in your plan")

CLI_NAME = "codex"
DEFAULT_TIMEOUT_SECONDS = 300.0
STATUS_TIMEOUT_SECONDS = 20.0
STATUS_CACHE_SECONDS = 60.0
#: How long "Refresh models" waits for the client's whole catalog.
MODEL_REFRESH_TIMEOUT_SECONDS = 30.0
UNREACHABLE = "_probe_failed"
#: One listing of Codex's own tools at a time (`CodexProvider.confined`).
_PROBING = threading.Lock()

#: The picker's last resort, checked against https://learn.chatgpt.com/docs/models
#: on 2026-10-01. It is a list to choose from, not a statement of what the
#: account may use: the installed client's own catalog comes first, and
#: whether a model may be used is the client's answer (accepts_model_id).
#: NO "DEFAULT" TO CHOOSE (the user, 2026-12-21: "两边都去掉 default，只能选具体型号" - Claude Code's list had none, and
#: Codex's default did not say which model it was): one kept from before is the catalog's first (`named`).
MODELS: List[ModelDescriptor] = [
    ModelDescriptor("gpt-6-astra", "GPT-6 Astra"),
    ModelDescriptor("gpt-6.1-sol", "GPT-6.1 Sol"),
    ModelDescriptor("gpt-6.1-terra", "GPT-6.1 Terra"),
    ModelDescriptor("gpt-6-sol", "GPT-6 Sol"),
    ModelDescriptor("gpt-6-luna", "GPT-6 Luna"),
    ModelDescriptor("gpt-5.6-sol", "GPT-5.6 Sol"),
    ModelDescriptor("gpt-5.6-terra", "GPT-5.6 Terra"),
    ModelDescriptor("gpt-5.6-luna", "GPT-5.6 Luna"),
    ModelDescriptor("gpt-5.5", "GPT-5.5"),
]

#: CODEX'S OWN TOOLS, OFF for every call the agent makes: its shell, its
#: code mode, its web search, the computer and browser it can drive, the
#: plugins, apps, hooks and skills the user installed for their own use.
#: The agent's calls carry web pages and other people's words; what they
#: may do is the agent's tools, run under its own guard - never a tool of
#: the user's Codex, which nothing here confines. A name an older or newer
#: Codex does not know is only warned about by it.
OWN_TOOLS_OFF = ("shell_tool", "unified_exec", "code_mode", "code_mode_host",
                 "computer_use", "browser_use", "browser_use_external", "apps",
                 "plugins", "remote_plugin", "hooks", "goals", "memories",
                 "image_generation", "view_image", "skill_search",
                 "skill_mcp_dependency_install", "tool_suggest",
                 # Agents of its own, started mid-answer: outside the agent's
                 # sight, its guard and its count of what a run spent.
                 "multi_agent", "multi_agent_v2")

#: Off for every call, the agent's tools served or not: what Codex would
#: run by itself - its shell, the user's computer and browser, plugins.
#: CODE MODE is what is left on when the agent's tools are served to it
#: (`NATIVE_TOOLS`): Codex calls every tool through it, an MCP server's too.
CODE_MODE = ("code_mode", "code_mode_host")

#: How the agent's tools are offered when they are served to Codex natively
#: (`ModelRequest.tool_runner`, over MCP - see mcp_bridge): as the tools of
#: one MCP server, "pa", and nothing else.
NATIVE_TOOLS = (
    "Your tools for this conversation are served to you directly, as the tools "
    "of the MCP server named `pa`: call them as tools. Each named in your "
    "instructions as `name` is that server's tool `name` (run_python is pa's "
    "run_python, and so on). They are really run - the agent executes each call "
    "in its own sandbox and gives you back what it returned; reading and writing "
    "files is done with them. The program you are running inside has no other "
    "tools for you: its own shell and file editing are switched off, so do not "
    "try them. When you have what you need, answer as you were asked."
)

#: The agent's own tools for the web, by every name they go by. With the
#: model's own search (`ModelRequest.builtin_web`) Codex's web search is
#: offered BESIDE them, from OpenAI's CACHED INDEX only (`web_search=
#: "cached"`): it runs on OpenAI's servers, where no hook of Codex's and no
#: check of the agent's can see it (its hooks guide: hosted tools do not
#: take the hook path), and live it could open any address the model made
#: up - with what it read inside. Cached, it opens no live page at all; the
#: agent's own tools, held to the agent's checks (runtime/web_guard.py),
#: read the live web.
WEB_TOOL_NAMES = ("web_search", "fetch_page", "fetch_url")
WEB_NOTE = (
    "YOUR OWN WEB SEARCH reads an index OpenAI keeps, not the live web: use it "
    "to find things out - where your instructions say web_search, that is your "
    "own search. A search that finds nothing is not evidence that nothing "
    "exists: search again with other words. To read a page as it is now, find "
    "its address with your own search, then read it with fetch_url or "
    "fetch_page; an address you make up yourself is opened only where nothing "
    "you read could travel inside it. Public pages only: never sign in to "
    "anything, never post or send anything."
)

#: WHAT CODEX MAY OFFER OF ITS OWN to a call the agent makes, once its own
#: tools are off (`_own_tools_off`) - measured, not assumed: the MCP
#: resource tools, which reach only the agent's own server, and its patch
#: tool, which its read-only sandbox refuses. Anything else - a tool a later
#: Codex adds - and its reading is no longer known to be confined
#: (`confined`): the turning off is by name, and a name not on the list
#: stays on.
OWN_TOOLS_ALLOWED = frozenset({"list_mcp_resources", "list_mcp_resource_templates",
                               "read_mcp_resource", "apply_patch",
                               # The time, read off the clock: offered by some
                               # models and not others.
                               "clock__curr_time"})
#: The question that lists them: run in Codex's code mode, it names every
#: tool the mode can call (`ALL_TOOLS`), and reports through an error - code
#: mode has no console.
PROBE_ASK = "\n".join([
    "Debugging your runtime, nothing else: in your code mode (the exec tool), run exactly "
    "this JavaScript and show me its full output verbatim. Do not call any other tool.",
    "const all = ALL_TOOLS;",
    "const names = (Array.isArray(all) ? all : Object.keys(all)).map(t => typeof t === "
    "'string' ? t : (t.name || ''));",
    "throw new Error('TOOLNAMES ' + JSON.stringify(names));",
])

#: The longest instructions given as developer_instructions on the command
#: line - Windows holds 32,767 characters in all; longer, they go in the
#: prompt.
DEVELOPER_INSTRUCTIONS_MOST = 24_000

#: A Windows path holds 260 characters; past this, Codex's helper is not
#: started (measured 2026-10-27: 260 exactly, "the system cannot find the
#: path specified").
PATH_HOLDS = 250


def _codex_exe(found: Path) -> Optional[Path]:
    """The real codex.exe: as found, or in npm's package beside the .cmd
    that starts it (node_modules/@openai/codex/...vendor/<target>/bin)."""
    if found.suffix.lower() == ".exe":
        return found
    package = found.parent / "node_modules" / "@openai" / "codex"
    if not package.is_dir():
        return None
    for one in sorted(package.glob("node_modules/@openai/codex-win32-*/vendor/*/bin/codex.exe")):
        return one
    for one in sorted(package.glob("vendor/*/bin/codex.exe")):
        return one
    return None


def _short_place(data_dir: Any, program: Path) -> Optional[Path]:
    """Where a too-deep Codex is linked to: the agent's data folder,
    clients/codex/<its version>."""
    if not data_dir:
        return None
    version = "current"
    try:
        said = json.loads((program.parent.parent / "codex-package.json").read_text(
            encoding="utf-8"))
        version = re.sub(r"[^0-9A-Za-z._-]", "", str(said.get("version") or "")) or version
    except (OSError, ValueError):
        pass
    return Path(data_dir) / "clients" / "codex" / version


def _link_tree(source: Path, place: Path) -> Optional[Path]:
    """Every file under `source` hard-linked under `place` - made once, and
    made again when a file there is not the one installed. Other versions'
    links let go. None when it cannot be (another disk)."""
    import shutil
    done = place / ".linked"
    try:
        if done.exists() and all(
                (place / one.relative_to(source)).exists()
                and os.path.samefile(one, place / one.relative_to(source))
                for one in (source / "bin").glob("*.exe")):
            return place
    except OSError:
        pass
    try:
        if place.exists():
            shutil.rmtree(place)
        for here, _dirs, files in os.walk(source):
            target = place / Path(here).relative_to(source)
            target.mkdir(parents=True, exist_ok=True)
            for name in files:
                os.link(os.path.join(here, name), target / name)
        done.write_text("linked", encoding="utf-8")
    except OSError:
        shutil.rmtree(place, ignore_errors=True)
        return None
    for other in place.parent.iterdir():
        if other != place:
            shutil.rmtree(other, ignore_errors=True)
    return place


#: How long the agent's own MCP server is waited for at the start of a call.
MCP_STARTUP_SECONDS = 30
#: A tool of the agent's is not cut off by Codex: the agent runs it, may
#: wait for the user in it (an install to approve), and ends it itself.
MCP_TOOL_SECONDS = 24 * 3600

#: The agent's tools, offered as text: the same words for Claude Code and
#: Codex (local_tools.TOOL_PROTOCOL).
TOOL_PROTOCOL = SHARED_TOOL_PROTOCOL

#: ITS PLAN READ AHEAD (the user, 2026-11-23: "另外你gpt codex什么的也有token低的extraction吧"): read again at most this
#: often after a call, and how long one reading may take.
PLAN_READ_SECONDS = 600.0
PLAN_READ_TIMEOUT_SECONDS = 20.0
#: Its fast models' names, in order of preference - its small model picked from its own catalog (`small_model_for`):
#: learn.chatgpt.com/docs/models (2026-11-23) calls gpt-6-luna "our most efficient model for focused, high-volume
#: tasks" and gpt-6.1-terra "a fast, efficient model".
FAST_WORDS = ("luna", "terra", "mini", "nano", "spark")
#: Where the window of a snapshot is told by its length: up to this many minutes, the 5-hour; from this, the weekly.
_FIVE_HOUR_MOST, _WEEK_LEAST = 600, 6 * 24 * 60


def _window_name(window: Dict[str, Any], fallback: str) -> str:
    minutes = window.get("window_minutes", window.get("windowDurationMins"))
    try:
        minutes = int(minutes) if minutes is not None else None
    except (TypeError, ValueError):
        minutes = None
    if minutes is None:
        return fallback
    return "5h" if minutes <= _FIVE_HOUR_MOST else "7d" if minutes >= _WEEK_LEAST else ""


def codex_windows(snapshot: Any, now: Optional[float] = None) -> Tuple[Dict[str, Dict[str, Any]], str]:
    """CODEX'S RATE LIMITS AS ITS OWN SNAPSHOT SAYS THEM (codex-rs protocol/src/protocol.rs RateLimitSnapshot, 2026-11-23:
    primary / secondary {used_percent - may pass 100 -, window_minutes, resets_at - Unix seconds}, credits
    {has_credits, unlimited, balance}; the app-server's account/rateLimits/read says the same in camel case: usedPercent,
    windowDurationMins, resetsAt - learn.chatgpt.com/docs/app-server; an older Codex's resets_in_seconds read too), as
    the room kept per provider takes them (models/usage_budget.py seen_windows): ({"5h" / "7d": {"share", "resets",
    "status"}}, its credits as words)."""
    now = time.time() if now is None else float(now)
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    windows: Dict[str, Dict[str, Any]] = {}
    for key, fallback in (("primary", "5h"), ("secondary", "7d")):
        window = snapshot.get(key)
        if not isinstance(window, dict):
            continue
        name = _window_name(window, fallback)
        used = window.get("used_percent", window.get("usedPercent"))
        try:
            share = max(0.0, min(1.0, float(used) / 100.0))
        except (TypeError, ValueError):
            continue
        resets = window.get("resets_at", window.get("resetsAt"))
        try:
            resets = float(resets) if resets is not None else None
        except (TypeError, ValueError):
            resets = None
        if resets is None and window.get("resets_in_seconds") is not None:
            try:
                resets = now + float(window["resets_in_seconds"])
            except (TypeError, ValueError):
                resets = None
        if name:
            one = {"share": share, "resets": resets, "status": "rejected" if share >= 1.0 else ""}
            known = windows.get(name)
            if known is None or share > known["share"]:
                windows[name] = one
    credits = snapshot.get("credits") if isinstance(snapshot.get("credits"), dict) else {}
    words = ""
    if credits:
        if credits.get("unlimited"):
            words = "Credits: unlimited"
        elif credits.get("balance") not in (None, ""):
            words = f"Credits: {credits['balance']}"
        elif credits.get("has_credits", credits.get("hasCredits")) is False:
            words = "Credits: none"
    return windows, words


def chatgpt_app_places() -> List[Tuple[str, str]]:
    """WHERE OPENAI'S DESKTOP APP IS PUT (the user, 2026-11-23: "包括gpt desktop也做"), (a path or a glob, "codex" /
    "classic"). help.openai.com/en/articles/20001276 (2026-11-23): the Codex app and the ChatGPT app became one new
    "ChatGPT" app, with Codex inside; the old one stays as "ChatGPT Classic". On macOS the new one is
    /Applications/ChatGPT.app, its bundle com.openai.codex, and Classic is "ChatGPT Classic.app", com.openai.chat (a
    report on github.com/openai/codex issue 32022) - an older ChatGPT.app is told apart by its bundle (`_mac_kind`). On
    Windows the new one is the Store's package OpenAI.Codex, with a copy of its codex under
    %LOCALAPPDATA%\\OpenAI\\Codex (community.openai.com, not official); its package folder under
    %LOCALAPPDATA%\\Packages is looked for. Classic's package name is not documented (OpenAI.ChatGPT-Desktop, as it is
    known)."""
    if sys.platform.startswith("win"):
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return [(str(Path(local) / "Packages" / "OpenAI.Codex_*"), "codex"),
                (str(Path(local) / "OpenAI" / "Codex" / "bin"), "codex"),
                (str(Path(local) / "Packages" / "OpenAI.ChatGPT-Desktop_*"), "classic")]
    if sys.platform == "darwin":
        home = Path.home() / "Applications"
        return [("/Applications/ChatGPT.app", "mac"), (str(home / "ChatGPT.app"), "mac"),
                ("/Applications/Codex.app", "codex"), (str(home / "Codex.app"), "codex"),
                ("/Applications/ChatGPT Classic.app", "classic"), (str(home / "ChatGPT Classic.app"), "classic")]
    return []


def chatgpt_app_codex() -> List[str]:
    """THE CHATGPT APP'S OWN CODEX, USED WHEN NO CODEX CLI IS INSTALLED (the user, 2026-11-24: the ChatGPT app alone
    enough, as the Claude app's own Claude Code is). On Windows the new ChatGPT app keeps its codex.exe - with its
    helpers beside it - in a folder per build under %LOCALAPPDATA%\\OpenAI\\Codex\\bin\\<hash> (community.openai.com,
    not official; seen so on a Windows machine 2026-11-24). The newest first: an update puts a new folder beside the
    old. Elsewhere none is known: a Mac's app is not looked into."""
    if not sys.platform.startswith("win"):
        return []
    import glob
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    # Also one straight in bin\ (seen on another Windows machine, 2026-11-24: bin\codex.exe beside bin\<hash>\codex.exe).
    found = glob.glob(str(Path(local) / "OpenAI" / "Codex" / "bin" / "*" / "codex.exe")) \
        + glob.glob(str(Path(local) / "OpenAI" / "Codex" / "bin" / "codex.exe"))

    def stamp(path: str) -> float:
        try:
            return os.path.getmtime(path)
        except OSError:
            return 0.0
    return sorted(found, key=stamp, reverse=True)


def _mac_kind(app: str) -> str:
    """An app's bundle id read off its Info.plist: com.openai.codex - the new app; com.openai.chat - Classic."""
    import plistlib
    try:
        with open(Path(app) / "Contents" / "Info.plist", "rb") as handle:
            bundle = str(plistlib.load(handle).get("CFBundleIdentifier") or "")
    except (OSError, ValueError, plistlib.InvalidFileException):
        return "codex"
    return "classic" if bundle == "com.openai.chat" else "codex"


def find_chatgpt_app() -> Dict[str, Any]:
    """OPENAI'S DESKTOP APP ON THIS COMPUTER: {"found", "name", "path", "kind", "shares_sign_in", "note"} - the new
    ChatGPT app first, which holds Codex and uses the same Codex home as the CLI (learn.chatgpt.com/docs/app/windows:
    "uses the same Codex home directory as native Codex on Windows", %USERPROFILE%\\.codex - where `codex login` keeps
    its sign-in, auth.json or the system's keyring, learn.chatgpt.com/docs/auth); ChatGPT Classic shares nothing with
    the CLI."""
    import glob
    classic = None
    for place, kind in chatgpt_app_places():
        for path in sorted(glob.glob(place)) if "*" in place else ([place] if os.path.exists(place) else []):
            kind_now = _mac_kind(path) if kind == "mac" else kind
            if kind_now == "classic":
                classic = classic or path
                continue
            return {"found": True, "name": "ChatGPT", "path": path, "kind": "codex", "shares_sign_in": True,
                    "note": "Its Codex uses the same Codex home (~/.codex) as the codex CLI."}
    if classic:
        return {"found": True, "name": "ChatGPT Classic", "path": classic, "kind": "classic", "shares_sign_in": False,
                "note": "ChatGPT Classic is not the new ChatGPT app with Codex: Codex signs in apart, with codex login."}
    return {"found": False, "name": "ChatGPT", "path": "", "kind": "", "shares_sign_in": False, "note": ""}


def rate_limits_in(output: str) -> Optional[Dict[str, Any]]:
    """The last rate-limit snapshot its output carries, if any: a `token_count` event's `rate_limits` - as an older
    `codex exec --json` printed it ({"msg": {"type": "token_count", ...}}), as its session files keep it ({"type":
    "event_msg", "payload": {...}}), or bare - or any event's own `rate_limits`. Today's `codex exec --json` prints none
    (codex-rs exec/src/event_processor_with_jsonl_output.rs leaves them out): read where they are, else by the
    app-server (`read_plan`)."""
    found: Optional[Dict[str, Any]] = None
    for line in str(output or "").splitlines():
        if "rate_limits" not in line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        for one in (event, event.get("msg"), event.get("payload")):
            if isinstance(one, dict) and isinstance(one.get("rate_limits"), dict):
                found = one["rate_limits"]
    return found


class CodexProvider(ModelProvider):
    provider_id = "codex"
    display_name = "Codex CLI"
    kind = "client"

    def __init__(self, credentials: Any = None, workspace: Any = None,
                 timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
                 data_dir: Any = None) -> None:
        self.credentials = credentials
        self.workspace = workspace
        #: Where a Codex too deep for Windows' paths is linked to (`_short`).
        self.data_dir = data_dir
        self._shortened: Dict[str, Tuple[Any, str]] = {}
        self.timeout_seconds = timeout_seconds
        self._usage = UsageSnapshot()
        #: This Codex refused developer_instructions: the instructions go in
        #: the prompt from then on (`_instructions_apart`).
        self._developer_refused = False
        self._status_cache: Optional[Dict[str, Any]] = None
        self._status_checked_at = 0.0
        #: What was last said in the log of finding it, its sign-in, its
        #: options and its calls - each said again only when it changes.
        self._said: Dict[str, Any] = {}
        #: Looked for next on the PATH as the system has it now first
        #: (`forget`).
        self._fresh = False
        #: The catalog the client gave on "Refresh models", and the cache
        #: file's stamp at that moment: it stands until Codex rewrites its
        #: cache, which is then newer than anything asked for here.
        self._refreshed_models: Optional[List[ModelDescriptor]] = None
        self._model_cache_stamp: Optional[int] = None
        #: The last catalog that could be read whole. Codex rewrites its
        #: cache in place, and a read caught halfway is not a reason for the
        #: picker - and the reasoning levels it offers - to fall back to the
        #: bundled list for one refresh of the Settings page.
        self._cached_models: Optional[List[ModelDescriptor]] = None

    def executable(self) -> Optional[str]:
        # Including a Codex installed after this application started, which
        # this process's own PATH does not show (platform_layer/programs.py).
        from ...platform_layer.programs import find_program_where, usual_places
        # The codex CLI first; none installed, the ChatGPT app's own (`chatgpt_app_codex`).
        found, how = find_program_where(CLI_NAME, extra=chatgpt_app_codex(), fresh=getattr(self, "_fresh", False))
        if how == "a place given":
            how = "the ChatGPT app's own copy"
        self._fresh = False
        if self._changed("found", (found, how)):
            if found:
                log.info("Codex found: %s (on %s)", found, how)
            else:
                log.warning("Codex not found: not on this process's PATH, nor on the PATH as "
                            "the system has it now, nor in %s", ", ".join(usual_places()))
        if found and sys.platform.startswith("win"):
            try:
                return self._short(found) or found
            except Exception:                  # pragma: no cover - as found
                log.info("could not start Codex from a short path", exc_info=True)
        return found

    def _short(self, found: str) -> Optional[str]:
        """CODEX'S OWN PROGRAM, WHERE ITS HELPERS CAN BE STARTED (option 4):
        npm's codex.cmd starts the real codex.exe in the package; started
        here directly. Its helper past what a Windows path holds: started
        from hard links to its files in the agent's data folder - the same
        files, no space taken. None: as found."""
        program = _codex_exe(Path(found))
        if program is None:
            return None
        helper = program.parent / "codex-code-mode-host.exe"
        if len(str(helper)) < PATH_HOLDS:
            return str(program)
        try:
            stamp = f"{program.stat().st_size}:{program.stat().st_mtime_ns}"
        except OSError:
            return None
        known = self._shortened.get(str(program))
        if known is not None and known[0] == stamp:
            return known[1]
        place = _short_place(self.data_dir, program)
        said = _link_tree(program.parent.parent, place) if place is not None else None
        if said is None:
            log.warning("Codex is installed past what a Windows path holds (%d "
                        "characters) and could not be linked to a short place: its "
                        "own search will not start - install it where the path is "
                        "shorter", len(str(helper)))
            return str(program)
        short = str(place / program.relative_to(program.parent.parent))
        self._shortened[str(program)] = (stamp, short)
        return short

    def _changed(self, what: str, value: Any) -> bool:
        """Whether `what` is not what was last said of it - and it is kept as
        said: the log says each change once, not each look."""
        said = getattr(self, "_said", None)
        if said is None:
            said = self._said = {}
        if said.get(what, object()) == value:
            return False
        said[what] = value
        return True

    def forget(self) -> None:
        """EVERYTHING KEPT OF THE INSTALLED CODEX LET GO, AS A RESTART WOULD
        (the user, 2026-10-29: after "Refresh models" Codex still could not
        be reached, and quitting the agent brought it back): whether it is
        signed in, the short place it is started from, which options it
        takes, whether its reading is confined - and it is looked for again,
        on the PATH as the system has it now before this process's own."""
        self._status_cache = None
        self._status_checked_at = 0.0
        self._shortened = {}
        self._confined = {}
        self._help = None
        self._said = {}
        self._fresh = True
        log.info("Codex: what was kept of it let go - looked for and asked again")

    @staticmethod
    def _model_cache_path() -> Path:
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        return home / "models_cache.json"

    def _cache_stamp(self) -> Optional[int]:
        try:
            return self._model_cache_path().stat().st_mtime_ns
        except OSError:
            return None

    def _ask_client(self, cli: Optional[str]) -> Dict[str, Any]:
        """`codex login status`, asked now - and what it gave, and in how
        long, said in the log when it is not what it gave before."""
        started = time.monotonic()
        said = self._login_status(cli)
        seconds = time.monotonic() - started
        if said.get("logged_in"):
            if self._changed("sign-in", "signed in"):
                log.info("Codex sign-in: signed in (%.1f s)", seconds)
        elif said.get(UNREACHABLE):
            if self._changed("sign-in", "unreachable"):
                log.warning("Codex sign-in could not be checked after %.1f s: %s", seconds,
                            said[UNREACHABLE])
        elif said and self._changed("sign-in", "signed out"):
            log.warning("Codex sign-in: not signed in (%.1f s): %s", seconds,
                        str(said.get("detail") or "")[:200])
        return said

    def _login_status(self, cli: Optional[str]) -> Dict[str, Any]:
        if not cli:
            return {}
        try:
            completed = children.run(
                [cli, "login", "status"], capture_output=True, text=True,
                encoding="utf-8", errors="replace",
                timeout=STATUS_TIMEOUT_SECONDS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                if sys.platform.startswith("win") else 0,
            )
        except subprocess.TimeoutExpired:
            return {UNREACHABLE: f"{cli} did not answer within {STATUS_TIMEOUT_SECONDS:.0f}s"}
        except (OSError, subprocess.SubprocessError) as exc:
            return {UNREACHABLE: f"{cli} could not be run ({exc})"}

        detail = ((completed.stdout or "").strip() or (completed.stderr or "").strip())[:300]
        lowered = detail.lower()
        if completed.returncode == 0 and not any(
                phrase in lowered for phrase in ("not logged", "not authenticated", "signed out")):
            return {"logged_in": True, "detail": detail}
        if any(phrase in lowered for phrase in ("not logged", "not authenticated", "signed out",
                                                 "login required")):
            return {"logged_in": False, "detail": detail}
        return {UNREACHABLE: detail or f"{cli} exited with code {completed.returncode}"}

    def _auth_status(self, force: bool = False) -> Dict[str, Any]:
        now = time.time()
        if (not force and self._status_cache is not None
                and now - self._status_checked_at < STATUS_CACHE_SECONDS):
            return self._status_cache
        self._status_cache = self._ask_client(self.executable())
        self._status_checked_at = now
        return self._status_cache

    def list_models(self) -> List[ModelDescriptor]:
        # Read only model metadata, never credentials. Settings refreshes must
        # not start a CLI process or wait on network discovery. Re-read so a
        # catalog refreshed by Codex is reflected on the next Settings refresh.
        if (self._refreshed_models is not None
                and self._cache_stamp() == self._model_cache_stamp):
            return list(self._refreshed_models)
        try:
            payload = json.loads(self._model_cache_path().read_text(encoding="utf-8"))
            rows = payload.get("models") if isinstance(payload, dict) else None
            if isinstance(rows, list):
                models: List[ModelDescriptor] = []
                seen = {"default"}
                for row in rows:
                    if not isinstance(row, dict) or row.get("visibility") != "list":
                        continue
                    model_id = row.get("slug")
                    if not isinstance(model_id, str) or not model_id.strip() or model_id in seen:
                        continue
                    models.append(self._descriptor(model_id, row.get("display_name"), row))
                    seen.add(model_id)
                if models:
                    self._cached_models = models
                    return list(models)
        except (OSError, ValueError):
            pass  # Missing, partially written, or incompatible client cache.
        return list(self._cached_models or self._refreshed_models or MODELS)

    def accepts_model_id(self, model: str) -> bool:
        """Whether an id may be sent to Codex.

        The catalog here is a cache of the client's, and the client learns of
        a new model before its cache is rewritten. Refusing an OpenAI-style id
        because a stale picker list lacks it denied the user a model their
        account had - so any such id is sent, and Codex answers for it. What
        is still refused is the obvious mistake: another provider's model, or
        something that is not a model id at all.
        """
        if model == "default" or re.fullmatch(
                r"(?:gpt-[a-z0-9][a-z0-9._-]*|o[0-9]+(?:-[a-z0-9._-]+)?)", model):
            return True
        return super().accepts_model_id(model)

    @staticmethod
    def _descriptor(model_id: str, name: Any, row: Dict[str, Any]) -> ModelDescriptor:
        """One catalog row, from the cache file or from the app-server.

        The two spell the same things differently - the cache in snake case,
        the server in camel case - and the levels a model takes come as
        objects or as bare words. Read both ways here, so a model refreshed
        from the server offers the same levels as one read from the cache.
        """
        levels = row.get("supportedReasoningEfforts", row.get("supported_reasoning_levels"))
        efforts: List[str] = []
        if isinstance(levels, list):
            for level in levels:
                effort = (level.get("reasoningEffort", level.get("effort"))
                          if isinstance(level, dict) else level)
                if effort in REASONING_EFFORTS and effort not in efforts:
                    efforts.append(effort)
        default = row.get("defaultReasoningEffort", row.get("default_reasoning_level"))
        return ModelDescriptor(
            model_id, name if isinstance(name, str) and name else model_id,
            reasoning_efforts=efforts,
            default_reasoning_effort=default if default in REASONING_EFFORTS else None)

    def reasoning_options(self, model: str) -> Dict[str, Any]:
        """The efforts this model may be asked for, "default" first.

        A catalog that does not say - an older one, or the "default" alias,
        which is whatever model the user's Codex configuration names - is
        offered the whole vocabulary, and Codex itself refuses a level its
        model does not take.
        """
        descriptor = next((m for m in self.list_models() if m.id == model), None)
        efforts = descriptor.reasoning_efforts if descriptor else []
        return {"efforts": ["default", *(efforts or REASONING_EFFORTS)],
                "model_default": descriptor.default_reasoning_effort if descriptor else None}

    def refresh_models(self) -> List[ModelDescriptor]:
        """Ask the installed client for its catalog, now - and only when asked.

        Settings reads the client's cache file and nothing else: a page that
        refreshes on a timer must not start a process each time. This is the
        "Refresh models" button. It starts ``codex app-server`` read-only,
        never asking for approval, initializes it, pages through
        ``model/list`` and stops it - no inference turn is ever started, and
        Codex owns the sign-in and its own cache throughout.

        The new list is published only once every page has arrived. A
        failure part way - a timeout, an error, an exit, a list with nothing
        in it - leaves the last good catalog exactly as it was.
        """
        # As a restart would: nothing kept of it stands (`forget`).
        self.forget()
        cli = self.executable()
        if not cli:
            raise RuntimeError("Codex is not installed on this machine. Install "
                               "Codex to refresh its models.")
        # Through the children wrapper, so a refresh in flight when the agent
        # quits ends with it rather than running on with nobody reading it.
        process = children.popen(
            [cli, "app-server", "--listen", "stdio://",
             "-c", 'sandbox_mode="read-only"', "-c", 'approval_policy="never"'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace",
            cwd=str(self.workspace) if self.workspace else None,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            if sys.platform.startswith("win") else 0,
        )
        replies: "queue.Queue[Optional[str]]" = queue.Queue()

        def read_replies() -> None:
            try:
                for line in process.stdout:
                    replies.put(line)
            except (OSError, ValueError):
                pass                       # the pipe closed under the reader
            finally:
                replies.put(None)

        reader = threading.Thread(target=read_replies, name="codex-model-list",
                                  daemon=True)
        reader.start()
        deadline = time.monotonic() + MODEL_REFRESH_TIMEOUT_SECONDS

        def send(message: Dict[str, Any]) -> None:
            process.stdin.write(json.dumps(message) + "\n")
            process.stdin.flush()

        def ask(request_id: int, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
            send({"id": request_id, "method": method, "params": params})
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError("Codex took too long to list its models. Try again.")
                try:
                    line = replies.get(timeout=remaining)
                except queue.Empty:
                    raise RuntimeError("Codex took too long to list its models. "
                                       "Try again.") from None
                if line is None:
                    raise RuntimeError("Codex stopped before listing its models. Check "
                                       "your Codex installation and sign-in.")
                try:
                    reply = json.loads(line)
                except ValueError:
                    continue                # a diagnostic line, not a reply
                if not isinstance(reply, dict) or reply.get("id") != request_id:
                    continue                # a notification, or another reply
                if "error" in reply:
                    raise RuntimeError("Codex could not list its models. Check your "
                                       "Codex installation and sign-in.")
                result = reply.get("result")
                if not isinstance(result, dict):
                    raise RuntimeError("Codex answered the model list with something "
                                       "this application could not read.")
                return result

        try:
            ask(1, "initialize", {"clientInfo": {
                "name": "personalized_agent", "title": APP_NAME,
                "version": __version__}})
            send({"method": "initialized", "params": {}})
            models: List[ModelDescriptor] = []
            seen = {"default"}
            cursors: set = set()
            cursor: Optional[str] = None
            request_id = 2
            while True:
                params: Dict[str, Any] = {"limit": 100, "includeHidden": False}
                if cursor is not None:
                    params["cursor"] = cursor
                result = ask(request_id, "model/list", params)
                rows = result.get("data")
                if not isinstance(rows, list):
                    raise RuntimeError("Codex answered the model list with something "
                                       "this application could not read.")
                for row in rows:
                    if not isinstance(row, dict) or row.get("hidden"):
                        continue
                    model_id = row.get("model") or row.get("id")
                    if not isinstance(model_id, str) or not model_id.strip() \
                            or model_id in seen:
                        continue
                    models.append(self._descriptor(model_id, row.get("displayName"), row))
                    seen.add(model_id)
                cursor = result.get("nextCursor")
                if cursor is None:
                    break
                # A cursor seen before would page for ever.
                if not isinstance(cursor, str) or not cursor or cursor in cursors:
                    raise RuntimeError("Codex paged its model list in a way this "
                                       "application could not follow.")
                cursors.add(cursor)
                request_id += 1
            if not models:
                raise RuntimeError("Codex listed no models to choose from. Check "
                                   "your Codex sign-in.")
            self._model_cache_stamp = self._cache_stamp()
            self._refreshed_models = models
            self._cached_models = models
            return list(models)
        except OSError as exc:
            raise RuntimeError("Could not talk to Codex to refresh its models.") from exc
        finally:
            for stream in (process.stdin,):
                try:
                    stream.close()
                except OSError:
                    pass
            if process.poll() is None:
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    children.end_tree(process)
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:  # pragma: no cover
                        log.warning("codex app-server did not stop")
            reader.join(timeout=2)
            try:
                process.stdout.close()
            except OSError:
                pass

    def get_auth_methods(self) -> List[AuthMethod]:
        # Its own sign-in too (the user, 2026-11-23: "包括gpt desktop也做"): `codex login`, driven from Settings.
        return [AuthMethod.NONE, AuthMethod.ACCOUNT_LOGIN]

    def desktop_app(self) -> Dict[str, Any]:
        return find_chatgpt_app()

    def get_auth_status(self) -> AuthStatus:
        cli = self.executable()
        app = self.desktop_app()
        if not cli:
            return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.NONE,
                              detail=("The ChatGPT app is installed, but the codex CLI is not - install codex to use "
                                      "it here" if app["found"] and app["shares_sign_in"] else
                                      "Codex is not installed on this machine"))
        status = self._auth_status()
        if status.get("logged_in") and app["found"] and app["shares_sign_in"]:
            # THE CHATGPT APP'S SIGN-IN, SHARED (the user, 2026-11-23): its Codex keeps it where the CLI does.
            return AuthStatus(CredentialState.AUTHENTICATED, AuthMethod.NONE,
                              detail="Signed in through the ChatGPT app - Codex uses it")
        if status.get("logged_in"):
            # Said where it is chosen: a Codex found not confined is not
            # used where reading must stay sealed - and why (`confined`, as
            # last found: nothing is asked of it here).
            unconfined = sorted({said[1] for said in (getattr(self, "_confined", None)
                                                       or {}).values() if not said[0]})
            return AuthStatus(CredentialState.AUTHENTICATED, AuthMethod.NONE,
                              detail="signed in to Codex; this application stores no credential"
                              + ("" if not unconfined else
                                 " - not used for the Work debugger's runs: "
                                 + "; ".join(unconfined)))
        if status.get(UNREACHABLE):
            return AuthStatus(CredentialState.ERROR, AuthMethod.NONE,
                              detail="could not ask Codex whether it is signed in: "
                                     f"{status[UNREACHABLE]}. It will still be tried.")
        return AuthStatus(CredentialState.AUTHENTICATION_REQUIRED, AuthMethod.NONE,
                          detail=("Codex is not signed in: press Sign in (codex login) - the ChatGPT Classic app's "
                                  "sign-in is not shared with it" if app["found"] and not app["shares_sign_in"] else
                                  "Codex is not signed in. Press Sign in, or run `codex login`."))

    def authenticate(self, config: Dict[str, Any]) -> AuthStatus:
        if str(config.get("method") or "") != AuthMethod.ACCOUNT_LOGIN.value:
            return self.get_auth_status()
        status = self.get_auth_status()
        if status.state in (CredentialState.AUTHENTICATED, CredentialState.NOT_CONFIGURED):
            return status
        said = self.start_account_login(open_browser=True)
        if said.get("state") == "completed":
            return self.get_auth_status()
        if said.get("finished"):
            return AuthStatus(CredentialState.ERROR, AuthMethod.ACCOUNT_LOGIN, detail=said.get("detail"))
        return AuthStatus(CredentialState.AUTHENTICATING, AuthMethod.ACCOUNT_LOGIN, detail=said.get("detail"))

    # -- its sign-in, from Settings (the user, 2026-11-23: "Sign in drives `codex login`") ----------------------------
    def _login_side(self) -> "_CodexLoginSide":
        return _CodexLoginSide(self)

    def start_account_login(self, open_browser: bool = True) -> Dict[str, Any]:
        """`codex login` - the browser sign-in with the ChatGPT account (learn.chatgpt.com/docs/cli/reference): it
        opens the browser itself and takes the answer back on its own; `codex login status` says when it is done."""
        from .cli_client import CliLogin
        session = getattr(self, "_login", None)
        if session is not None and not session.describe()["finished"]:
            return session.describe()
        self._login = CliLogin(self._login_side())
        return self._login.start(open_browser=open_browser)

    def submit_account_login_code(self, code: str) -> Dict[str, Any]:
        session = getattr(self, "_login", None)
        if session is None:
            return dict(self._login_side()._idle(), detail="no sign-in is in progress")
        return session.submit_code(code)

    def account_login_status(self) -> Dict[str, Any]:
        session = getattr(self, "_login", None)
        return session.describe() if session is not None else self._login_side()._idle()

    def cancel_account_login(self) -> Dict[str, Any]:
        session = getattr(self, "_login", None)
        return session.cancel() if session is not None else self._login_side()._idle()

    def account_login_tools(self) -> List[Dict[str, Any]]:
        installed = bool(self.executable())
        return [{"key": "codex", "tool": "codex", "executable": CLI_NAME, "installed": installed,
                 "usable": installed, "needs_terminal": True, "returns_token": False,
                 "yields_api_credential": True, "install_url": CODEX_DOCS_URL,
                 "account_note": _CodexLoginSide.ACCOUNT_NOTE}]

    def logout(self) -> AuthStatus:
        """`codex logout` - "Remove saved credentials for both API key and ChatGPT authentication" (its reference) -
        which the new ChatGPT app's Codex shares."""
        cli = self.executable()
        if not cli:
            return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.NONE,
                              detail="Codex is not installed on this machine")
        try:
            children.run([cli, "logout"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                         timeout=STATUS_TIMEOUT_SECONDS, stdin=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                         if sys.platform.startswith("win") else 0)
        except (OSError, subprocess.SubprocessError) as exc:
            return AuthStatus(CredentialState.ERROR, AuthMethod.NONE, detail=f"codex logout could not run: {exc}")
        if self._auth_status(force=True).get("logged_in"):
            return AuthStatus(CredentialState.AUTHENTICATED, AuthMethod.NONE,
                              detail="Codex is still signed in: codex logout did not sign it out")
        app = self.desktop_app()
        return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.NONE,
                          detail="signed out of Codex" + (" - the ChatGPT app's Codex too: they share it"
                                                          if app["found"] and app["shares_sign_in"] else ""))

    # -- its small model, and its plan read ahead (the user, 2026-11-23) ----------------------------------------------
    def small_model_for(self, model_id: str) -> str:
        """ITS SMALL MODEL, PICKED FROM ITS OWN CATALOG (the user, 2026-11-23: "要注意要有对应的小模型"): a fast one - its
        name says luna, then terra (`FAST_WORDS`) - of the model's own version where there is one, else the newest.
        "" while Codex has listed nothing (its cache file unread, nothing refreshed): the manager's own then
        (models/manager.py small_model_of)."""
        from .cli_client import rank_small
        listed = self.list_models()
        if listed == list(MODELS) or not listed:
            return ""
        ids = [one.id for one in listed if one.id != "default"]
        if any(word in str(model_id or "").lower() for word in FAST_WORDS):
            return model_id
        return rank_small(ids, model_id, FAST_WORDS) or ""

    def read_plan(self) -> Dict[str, Any]:
        """CODEX'S WINDOWS, READ AHEAD AND HEADLESS (the user, 2026-11-23: "另外你gpt codex什么的也有token低的extraction吧"):
        `codex app-server`, read-only, asked `account/rateLimits/read` (learn.chatgpt.com/docs/app-server) - no model
        is asked anything - its primary (five-hour) and secondary (weekly) windows told to the room kept for it
        (models/usage_budget.py seen_windows). {"windows", "credits", "read", "how"}."""
        from .. import usage_budget
        cli = self.executable()
        if not cli:
            return {"windows": {}, "credits": "", "read": False, "how": "Codex is not installed"}
        self._plan_read_at = time.time()
        try:
            result = self._ask_app_server(cli, "account/rateLimits/read", {}, PLAN_READ_TIMEOUT_SECONDS)
        except (OSError, RuntimeError) as exc:
            if self._changed("plan", str(exc)[:80]):
                log.info("Codex's windows could not be read from its app-server: %s", exc)
            return {"windows": {}, "credits": "", "read": False, "how": str(exc)[:200]}
        snapshot = result.get("rateLimits") if isinstance(result.get("rateLimits"), dict) else result
        windows, credits = codex_windows(snapshot)
        if windows or credits:
            usage_budget.seen_windows("codex", windows, credits=credits)
        return {"windows": windows, "credits": credits, "read": bool(windows),
                "how": "codex app-server account/rateLimits/read"}

    def _read_plan_later(self, force: bool = False) -> None:
        """Its windows read again in the background after a call - at most every PLAN_READ_SECONDS - while the room is
        kept (an application with a budget)."""
        from .. import usage_budget
        if usage_budget.BUDGET is None or getattr(self, "_plan_reading", False):
            return
        if not force and time.time() - getattr(self, "_plan_read_at", 0.0) < PLAN_READ_SECONDS:
            return
        self._plan_reading = True
        self._plan_read_at = time.time()

        def read() -> None:
            try:
                self.read_plan()
            except Exception:                      # pragma: no cover - a look, never in the way
                log.debug("Codex's windows could not be read", exc_info=True)
            finally:
                self._plan_reading = False
        threading.Thread(target=read, name="codex-plan", daemon=True).start()

    def _ask_app_server(self, cli: str, method: str, params: Dict[str, Any], seconds: float) -> Dict[str, Any]:
        """One question of `codex app-server` (read-only, never asking for approval), after its initialize - as
        `refresh_models` asks model/list - and it stopped. Its result, or RuntimeError."""
        process = children.popen(
            [cli, "app-server", "--listen", "stdio://",
             "-c", 'sandbox_mode="read-only"', "-c", 'approval_policy="never"'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace",
            cwd=str(self.workspace) if self.workspace else None,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0)
        replies: "queue.Queue[Optional[str]]" = queue.Queue()

        def read_replies() -> None:
            try:
                for line in process.stdout:
                    replies.put(line)
            except (OSError, ValueError):
                pass
            finally:
                replies.put(None)
        reader = threading.Thread(target=read_replies, name="codex-app-server", daemon=True)
        reader.start()
        deadline = time.monotonic() + seconds

        def send(message: Dict[str, Any]) -> None:
            process.stdin.write(json.dumps(message) + "\n")
            process.stdin.flush()

        def ask(request_id: int, name: str, given: Dict[str, Any]) -> Dict[str, Any]:
            send({"id": request_id, "method": name, "params": given})
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise RuntimeError(f"Codex's app-server did not answer {name} in time")
                try:
                    line = replies.get(timeout=remaining)
                except queue.Empty:
                    raise RuntimeError(f"Codex's app-server did not answer {name} in time") from None
                if line is None:
                    raise RuntimeError(f"Codex's app-server stopped before answering {name}")
                try:
                    reply = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(reply, dict) or reply.get("id") != request_id:
                    continue
                if "error" in reply:
                    error = reply["error"] if isinstance(reply["error"], dict) else {"message": reply["error"]}
                    raise RuntimeError(f"Codex's app-server refused {name}: {str(error.get('message') or '')[:200]}")
                result = reply.get("result")
                return result if isinstance(result, dict) else {}
        try:
            ask(1, "initialize", {"clientInfo": {"name": "personalized_agent", "title": APP_NAME,
                                                 "version": __version__}})
            send({"method": "initialized", "params": {}})
            return ask(2, method, params)
        finally:
            try:
                process.stdin.close()
            except OSError:
                pass
            if process.poll() is None:
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    children.end_tree(process)
            reader.join(timeout=2)
            try:
                process.stdout.close()
            except OSError:
                pass

    def _seen_limits(self, completed: subprocess.CompletedProcess) -> None:
        """What a call's output says of its windows, where it says it (`rate_limits_in`) - and a limit it met, its room
        closed till it resets and its windows read again now."""
        from .. import usage_budget
        snapshot = rate_limits_in(completed.stdout or "")
        if snapshot is not None:
            windows, credits = codex_windows(snapshot)
            if windows or credits:
                usage_budget.seen_windows("codex", windows, credits=credits)

    def plan_note(self) -> str:
        return ("its 5-hour and weekly windows from `codex app-server` (account/rateLimits/read), after a call at most "
                "every ten minutes and on Refresh models; a limit it meets closes its room till it resets")

    def check_availability(self, model: str) -> ModelAvailability:
        now = datetime.now(timezone.utc)
        if not self.executable():
            return ModelAvailability(
                available=False, state=AvailabilityState.PROVIDER_UNAVAILABLE,
                reason="Codex is not installed on this machine", checked_at=now,
                failure_class=FailureClass.USER_ACTION_REQUIRED,
            )
        status = self._auth_status()
        if status.get(UNREACHABLE):
            return ModelAvailability(
                available=True, state=AvailabilityState.AVAILABLE,
                authentication_valid=False, checked_at=now,
                reason=f"the Codex sign-in state could not be checked: {status[UNREACHABLE]}",
                failure_class=FailureClass.TEMPORARY,
            )
        if not status.get("logged_in"):
            return ModelAvailability(
                available=False, state=AvailabilityState.AUTHENTICATION_REQUIRED,
                reason="Codex is not signed in. Run `codex login`.", checked_at=now,
                failure_class=FailureClass.USER_ACTION_REQUIRED,
            )
        return ModelAvailability(available=True, state=AvailabilityState.AVAILABLE,
                                 authentication_valid=True, checked_at=now,
                                 failure_class=FailureClass.TEMPORARY)

    def _instructions_apart(self, system: str) -> bool:
        """Whether the application's instructions go to Codex as its own
        DEVELOPER INSTRUCTIONS (-c developer_instructions) rather than in the
        prompt as text (the user, 2026-10-27, PR #3) - as Claude Code is
        given them, as its system prompt. Not through a .cmd or .bat (npm's
        on Windows): cmd.exe reads its line again, and a % or a ^ in the
        words would be changed. Not past what a command line holds. Not
        once this Codex has refused the setting (`_invoke`)."""
        if not system or getattr(self, "_developer_refused", False):
            return False
        program = str(self.executable() or "").lower()
        # No Codex found (CI, say): nothing to give them to - the prompt.
        if not program or program.endswith((".cmd", ".bat")):
            return False
        return len(system) <= DEVELOPER_INSTRUCTIONS_MOST

    def _prompt(self, request: ModelRequest, native: bool = False) -> str:
        parts: List[str] = []
        system = self._system(request, native=native)
        if system and not self._instructions_apart(system):
            parts.append(f"System instructions:\n{system}")
        for message in request.messages:
            role = str(message.get("role", "user"))
            content = message.get("content")
            if isinstance(content, list):
                # A tool's result is labelled as one, not passed off as the
                # user pasting JSON (local_tools.tool_results).
                results = tool_results(content)
                if results is not None:
                    parts.append(results)
                    continue
                # Text, a picture said where it was - the pictures themselves
                # are given with --image (`_pictures`).
                from ..vision import text_of
                content = text_of(content)
            speaker = {"user": "User", "assistant": "Assistant"}.get(role, role.title())
            parts.append(f"{speaker}: {content}")
        from ..vision import pictures_in
        if pictures_in(request.messages):
            parts.append(f"(The latest pictures in this conversation - at most "
                         f"{self.MOST_PICTURES} - are attached to this message, in order.)")
        parts.append("Assistant:")
        return "\n\n".join(parts)

    def _system(self, request: ModelRequest, native: bool = False) -> str:
        pieces = [request.system] if request.system else []
        if request.tools and native:
            pieces.append(NATIVE_TOOLS)
        elif request.tools:
            # Each tool with its whole argument schema (local_tools.describe_tools).
            pieces.append(TOOL_PROTOCOL.format(tools=describe_tools(request.tools)))
        return "\n\n".join(piece for piece in pieces if piece)

    def _command(self, request: ModelRequest, model: str,
                 pictures: Sequence[str] = (), bridge: Any = None) -> List[str]:
        command = [
            self.executable() or CLI_NAME,
            "exec", "--json", "--ephemeral", "--skip-git-repo-check",
            "--sandbox", "read-only",
        ]
        if model == "default":
            # One kept from before there was no "default" to choose (`named`).
            model = self.named(model)
        if model != "default":
            command.extend(["--model", model])
        effort = request.reasoning_effort
        if effort and effort != "default":
            # Refused here rather than by Codex part way into a turn: a level
            # the model does not take is a setting to correct, and saying so
            # before starting costs nothing.
            if effort not in self.reasoning_options(model)["efforts"]:
                raise ValueError(f"The Codex model {model!r} does not take the reasoning "
                                 f"effort {effort!r}. Choose another in Settings > General > Models.")
            command.extend(["-c", f"model_reasoning_effort={json.dumps(effort)}"])
        elif self._configured("model_reasoning_effort") in REASONING_EFFORTS:
            command.extend(["-c", "model_reasoning_effort="
                            + json.dumps(self._configured("model_reasoning_effort"))])
        # THE PICTURES IN THE CONVERSATION, given as pictures: each written
        # to a file of its own for this call (`_pictures`), the latest few.
        for picture in pictures:
            command.extend(["--image", picture])
        # After the effort is known to be one the model takes: a setting to
        # correct is refused before anything is started, even Codex's help.
        command.extend(self._own_tools_off(native=bridge is not None,
                                           web=bool(request.builtin_web)))
        if bridge is not None:
            # The agent's tools, natively: this call's server and no other
            # (the user's own are not loaded - `_own_tools_off`).
            command.extend([
                "-c", f"mcp_servers.{SERVER_NAME}.url={json.dumps(bridge.url)}",
                "-c", f"mcp_servers.{SERVER_NAME}.startup_timeout_sec={MCP_STARTUP_SECONDS}",
                "-c", f"mcp_servers.{SERVER_NAME}.tool_timeout_sec={MCP_TOOL_SECONDS}",
                # Called without asking: no one can answer Codex's approval
                # in a call, and what each of these tools may do is decided
                # by the agent's own guard, which runs it.
                "-c", f'mcp_servers.{SERVER_NAME}.default_tools_approval_mode="approve"'])
        system = self._system(request, native=bridge is not None)
        if self._instructions_apart(system):
            command.extend(["-c", "developer_instructions="
                            + json.dumps(system, ensure_ascii=False)])
        command.append("-")
        return command

    def _own_tools_off(self, native: bool = False, web: bool = False) -> List[str]:
        """WHAT CODEX MAY USE OF ITS OWN: what the agent can still hold to
        its permissions, and nothing else (`OWN_TOOLS_OFF`).

        The user's configuration is not loaded - its MCP servers, plugins,
        hooks and rules, which the agent never granted - with the sign-in
        still theirs; a Codex too old to skip it has its MCP servers emptied
        instead. Its web search is its own when the settings say the
        model's (`web`) - from OpenAI's cached index only (`WEB_TOOL_NAMES`). Its code mode stays on when
        the agent's tools are served to it (`native`): Codex calls every
        tool through it. Its shell, file editing and picture viewing stay
        off - Codex's sandbox cannot be kept out of the places the agents
        may not read (sign-ins, keys, the application's state)."""
        flags: List[str] = []
        if self._takes("--ignore-user-config"):
            flags.append("--ignore-user-config")
        else:
            flags.extend(["-c", "mcp_servers={}"])
        if self._takes("--ignore-rules"):
            flags.append("--ignore-rules")
        flags.extend(["-c", f'web_search="{"cached" if web else "disabled"}"'])
        # No agent of its own below this one: its multi-agent tools stay in
        # code mode's list whatever the feature says, and a helper started
        # there works outside the agent's sight, guard and count.
        flags.extend(["-c", "agents.max_depth=0",
                      "-c", "agents.max_concurrent_threads_per_session=1"])
        for name in OWN_TOOLS_OFF:
            # Its own search runs in code mode: kept on where it searches
            # (measured 2026-10-27, Codex 0.165, from a short path: off,
            # "code-mode host is disabled" and no search; on, it searches).
            # Its shell, browser and computer stay off all the same.
            if (native or web) and name in CODE_MODE:
                continue
            flags.extend(["-c", f"features.{name}=false"])
        return flags

    def confined(self, model: str = "default") -> Tuple[bool, str]:
        """WHETHER THIS CODEX'S READING IS CONFINED to the agent's own tools,
        as the agent starts it, for this model: (yes or no, and why not).
        Asked of the installed program once per program file and version and
        per model - which tools a model is given differs - its code mode made
        to list the tools it can call (`PROBE_ASK`), and kept for this
        process. Only what `OWN_TOOLS_ALLOWED` and the agent's own server
        name may be there. Not asked, or no list that can be read: not
        confined. A run whose folders are kept apart uses Codex only when it
        is (models/manager.READS_UNCONFINED)."""
        cli = self.executable()
        if not cli:
            return False, "Codex is not installed"
        try:
            key = (cli, os.stat(cli).st_mtime_ns, model)
        except OSError:
            key = (cli, 0, model)
        known = getattr(self, "_confined", None) or {}
        if key in known:
            return known[key]
        with _PROBING:
            known = getattr(self, "_confined", None) or {}
            if key in known:
                return known[key]
            names = self._probe_tools(model)
            if names is None:
                said = (False, "what this Codex offers of its own could not be listed")
            else:
                extra = sorted(name for name in names
                               if name not in OWN_TOOLS_ALLOWED
                               and not name.startswith(f"mcp__{SERVER_NAME}__"))
                said = (not extra, "" if not extra else
                        "this Codex offers tools of its own the agent cannot hold to its "
                        "permissions: " + ", ".join(extra))
            if not said[0]:
                log.warning("Codex is not used where reading must stay sealed: %s", said[1])
            self._confined = {**known, key: said}
            return said

    def _probe_tools(self, model: str = "default") -> Optional[List[str]]:
        """The names of every tool Codex's code mode can call, as the agent
        starts it with its own tools served - or None, when no list came."""
        from ..base import ToolSpec
        from .mcp_bridge import ToolBridge
        tools = [ToolSpec("probe", "Does nothing.", {"type": "object", "properties": {}})]
        request = ModelRequest(messages=[{"role": "user", "content": PROBE_ASK}],
                               tools=tools, tool_runner=lambda name, arguments: {"ok": True},
                               task="diagnostic", language=in_english("the tool names"))
        try:
            with ToolBridge(tools, request.tool_runner) as bridge:
                command = self._command(request, model, bridge=bridge)
                completed = children.run(
                    command, input=self._prompt(request, native=True), capture_output=True,
                    text=True, encoding="utf-8", errors="replace", timeout=240,
                    cwd=str(self.workspace) if self.workspace else None,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    if sys.platform.startswith("win") else 0)
        except Exception:                          # pragma: no cover - not listed
            log.info("could not list what Codex offers of its own", exc_info=True)
            return None
        found = re.search(r"TOOLNAMES (\[[^\]]*\])",
                          (completed.stdout or "").replace('\\"', '"'))
        if not found:
            return None
        try:
            names = json.loads(found.group(1))
        except ValueError:
            return None
        return [str(one) for one in names if str(one)] if isinstance(names, list) else None

    def _takes(self, flag: str) -> bool:
        """Whether the installed Codex knows this option of `codex exec` -
        asked once per program file (`codex exec --help`)."""
        cli = self.executable()
        if not cli:
            return False
        try:
            key = (cli, os.stat(cli).st_mtime_ns)
        except OSError:
            key = (cli, 0)
        known = getattr(self, "_help", None)
        if not known or known[0] != key:
            try:
                done = children.run(
                    [cli, "exec", "--help"], capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=STATUS_TIMEOUT_SECONDS,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    if sys.platform.startswith("win") else 0)
                said = (done.stdout or "") + (done.stderr or "")
            except (OSError, subprocess.SubprocessError) as exc:
                said = ""
                if self._changed("options", str(exc)):
                    log.warning("Codex's options could not be read (codex exec --help): "
                                "%s - kept until Refresh models or a restart", exc)
            else:
                if self._changed("options", "read" if said.strip() else "empty"):
                    (log.info if said.strip() else log.warning)(
                        "Codex's options %s (codex exec --help)",
                        "read" if said.strip() else "came back empty")
            known = self._help = (key, said)
        return flag in known[1]

    @staticmethod
    def _configured(key: str) -> Optional[str]:
        """One value of the user's Codex configuration - the model it names,
        or how hard it thinks - read from it, nothing else of it used: what
        "default" has always meant."""
        try:
            import tomllib
        except ImportError:                  # pragma: no cover - Python 3.10
            return None
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        try:
            with open(home / "config.toml", "rb") as handle:
                value = tomllib.load(handle).get(key)
        except (OSError, ValueError):
            return None
        return value.strip() if isinstance(value, str) and value.strip() else None

    def _configured_model(self) -> Optional[str]:
        return self._configured("model")

    def named(self, model: str) -> str:
        """"DEFAULT" BY ITS NAME (the user, 2026-12-21: "现在选着 default 的，改成 Codex 目录里排第一的那个"): the model the
        user's Codex configuration names, else the first of Codex's own catalog - read from its cache, no process
        started. "default" still when neither is here (Codex not installed): Codex's own choice then."""
        if model != "default":
            return model
        listed = self.list_models()
        first = "" if listed == list(MODELS) else next((one.id for one in listed if one.id != "default"), "")
        return self._configured_model() or first or model

    #: Pictures given to one call, at most: the latest.
    MOST_PICTURES = 4

    def _pictures(self, request: ModelRequest) -> List[str]:
        """The latest pictures in the conversation, each written to a file in
        a folder of this call's own - removed after it (`_forget_pictures`)."""
        import base64
        import tempfile
        from ..vision import pictures_in
        found = pictures_in(request.messages)[-self.MOST_PICTURES:]
        if not found:
            return []
        folder = tempfile.mkdtemp(prefix="pa-codex-pictures-")
        paths = []
        for n, one in enumerate(found):
            suffix = ".jpg" if "jpeg" in one["media_type"] else ".png"
            path = os.path.join(folder, f"picture-{n + 1}{suffix}")
            with open(path, "wb") as handle:
                handle.write(base64.b64decode(one["data"]))
            paths.append(path)
        return paths

    @staticmethod
    def _forget_pictures(paths: List[str]) -> None:
        import shutil
        if paths:
            shutil.rmtree(os.path.dirname(paths[0]), ignore_errors=True)

    @staticmethod
    def _tool_calls(text: str, request: ModelRequest) -> List[ToolCall]:
        """A tool call, when the reply holds one.

        It used to be a call only when the whole reply was one JSON object,
        so a call followed by anything - most often the model writing the
        result it expected - was shown to the user as the answer, raw JSON
        and invented result together. Read the way Claude Code's replies
        are (local_tools.leading_tool_call): the first object naming an
        offered tool is the call, and what follows it is dropped.
        """
        return leading_tool_call(text, request, "codex")

    @staticmethod
    def _searched(line: str, guard: Any) -> None:
        """ITS OWN SEARCH, AS IT STREAMS (a `web_search` item): what it asked
        - looked up - and the site and snippet of each result, seen by the
        web's checks (runtime/web_guard.found), so a page on one of them can
        be read with the app's fetch_url."""
        if guard is None or '"web_search"' not in line:
            return
        try:
            event = json.loads(line)
        except ValueError:
            return
        item = event.get("item") if isinstance(event, dict) else None
        if event.get("type") != "item.completed" or not isinstance(item, dict) \
                or item.get("type") != "web_search":
            return
        results = [one for one in item.get("results") or [] if isinstance(one, dict)]
        query = str(item.get("query") or (item.get("action") or {}).get("query") or "")
        guard.found([one.get("domain") for one in results],
                    " ".join([query, *[str(one.get("snippet") or "") for one in results]]))
        if query:
            guard.note("search", query)

    @staticmethod
    def _parse_events(output: str) -> tuple[str, ModelUsage, str]:
        text = ""
        usage = ModelUsage()
        stop_reason = "end_turn"
        for line in output.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            item = event.get("item")
            if event.get("type") == "item.completed" and isinstance(item, dict):
                if item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                    text = item["text"]
            if event.get("type") == "turn.completed":
                raw_usage = event.get("usage") or {}
                if isinstance(raw_usage, dict):
                    # Its input counts the part read from the cache too.
                    whole = int(raw_usage.get("input_tokens") or 0)
                    cached = min(whole, int(raw_usage.get("cached_input_tokens") or 0))
                    usage = ModelUsage(
                        input_tokens=whole - cached,
                        output_tokens=int(raw_usage.get("output_tokens") or 0),
                        cached_input_tokens=cached,
                        # Its thinking, where it says (the Debugger's cache record; the user, 2026-11-24).
                        details=({"thinking": int(raw_usage.get("reasoning_output_tokens") or 0)}
                                 if raw_usage.get("reasoning_output_tokens") is not None else {}),
                    )
                stop_reason = str(event.get("status") or stop_reason)
        return text, usage, stop_reason

    @staticmethod
    def _translate(completed: subprocess.CompletedProcess) -> ModelAvailability:
        detail = ((completed.stderr or "").strip() or (completed.stdout or "").strip())[:300]
        lowered = detail.lower()
        # NOT ENOUGH TOKENS IS NOT "NO MODEL" (the user, 2026-11-22: "token不够的时候和没有subscription处理的情况应该分开"), in
        # the client's own words (codex-rs protocol/src/error.rs, 2026-11): "You’ve hit your usage limit. ... Try again at
        # 3:45 PM." is a window used up - it waits, even where it offers an upgrade beside; "To use Codex with your
        # ChatGPT plan, upgrade to Plus", "Quota exceeded. Check your plan and billing details.", "Your workspace is out
        # of credits", "... spend cap ...", "Your API key has reached its spend limit." are no subscription - the user's.
        if ("rate" in lowered and "limit" in lowered) or "usage limit" in lowered or "limit reached" in lowered:
            state, failure = AvailabilityState.RATE_LIMITED, FailureClass.TEMPORARY
        elif any(words in lowered for words in _PLAN_WORDS):
            state, failure = AvailabilityState.SUBSCRIPTION_REQUIRED, FailureClass.USER_ACTION_REQUIRED
        elif any(phrase in lowered for phrase in ("not logged", "not authenticated", "login")):
            state, failure = AvailabilityState.AUTHENTICATION_REQUIRED, FailureClass.USER_ACTION_REQUIRED
        elif "quota" in lowered:
            state, failure = AvailabilityState.QUOTA_EXHAUSTED, FailureClass.USER_ACTION_REQUIRED
        else:
            state, failure = AvailabilityState.UNKNOWN_ERROR, FailureClass.UNKNOWN
        again = re.search(r"try again (?:at|in)\s+([^.]+)", detail, re.IGNORECASE)
        return ModelAvailability(available=False, state=state,
                                 reason=detail or f"Codex exited with code {completed.returncode}",
                                 failure_class=failure,
                                 # When it comes back, as it said it ("Try again at 3:45 PM.").
                                 rate_limit_status=(again.group(1).strip() if again and
                                                    state is AvailabilityState.RATE_LIMITED else None))

    def invoke(self, request: ModelRequest, model: str) -> ModelResponse:
        cli = self.executable()
        if not cli:
            verdict = self.check_availability(model)
            raise ModelInvocationError(verdict.reason or "Codex is unavailable", verdict)
        web = any(tool.name in WEB_TOOL_NAMES for tool in request.tools or [])
        if web:
            # ITS OWN SEARCH, NEVER THE APP'S BESIDE IT (the user, 2026-10-27:
            # offered both, it took ours, met DuckDuckGo's check for a human
            # and gave up as if nothing existed). OpenAI's cached index only;
            # the app's page readers, checked, to read a page as it is now.
            request = replace(request, system="\n\n".join(
                one for one in (request.system, WEB_NOTE) if one),
                tools=[tool for tool in request.tools if tool.name != "web_search"])
        request = replace(request, builtin_web=web)
        if request.tools and callable(request.tool_runner):
            from .mcp_bridge import ToolBridge
            with ToolBridge(request.tools, request.tool_runner) as bridge:
                return self._invoke(request, model, bridge)
        return self._invoke(request, model, None)

    # -- the side panel's conversation in one thread (2026-11-29) --------------------------------------------------
    #: A thread not used for this long is begun anew (the cache's own hour); one past its window too.
    LIVE_IDLE_SECONDS = 60 * 60.0

    def _live_plan(self, request: ModelRequest, model: str, bridge: Any) -> Optional[Dict[str, Any]]:
        """WHETHER THIS CALL IS A TURN OF THE LIVE CHAT, AND HOW: None - an ordinary call (ephemeral); else its key,
        whether it begins a thread (`fresh`) or resumes one (`thread`), and what it was begun with (`fingerprint`)."""
        live = request.live if isinstance(request.live, dict) else None
        if not live or live.get("opening") is None or not live.get("key") or bridge is None or request.unconfined:
            return None
        import hashlib
        key = str(live["key"])
        fingerprint = hashlib.sha256(json.dumps({
            "model": model, "effort": request.reasoning_effort or "", "web": bool(request.builtin_web),
            "system": self._system(request, native=True),
            "tools": [[one.name, str(one.description or ""), json.dumps(one.input_schema or {}, sort_keys=True,
                                                                         default=str)] for one in request.tools or []],
        }, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        threads = self.__dict__.setdefault("_live_threads", {})
        record = threads.get(key) or (live.get("resume") if isinstance(live.get("resume"), dict) else None)
        plan = {"key": key, "fresh": True, "thread": "", "fingerprint": fingerprint, "held": 0, "opening": 0,
                "turns": 0, "window": int(live.get("window") or 0)}
        if record and record.get("provider") == "codex" and record.get("id"):
            held, opening = int(record.get("held") or 0), int(record.get("opening") or 0)
            window = plan["window"]
            usable = (record.get("fingerprint") == fingerprint and not self.__dict__.get("_live_refused", {}).get(key)
                      and time.time() - float(record.get("at") or 0) < self.LIVE_IDLE_SECONDS
                      and not (window and held > max(window, opening + window // 4)))
            if usable:
                plan.update(fresh=False, thread=str(record["id"]), held=held, opening=opening,
                            turns=int(record.get("turns") or 0), so_far=dict(record.get("so_far") or {}),
                            last=int(record.get("last") or 0))
            else:
                _forget_thread(str(record["id"]))
        return plan

    def _live_text(self, request: ModelRequest, plan: Dict[str, Any], native: bool) -> str:
        """What the thread is given: begun - the instructions (where they cannot go apart), the conversation's opening
        and the new message; resumed - what it has not heard and the new message."""
        from ..vision import text_of
        live = request.live or {}
        said = text_of(live.get("message")) if not isinstance(live.get("message"), str) else live["message"]
        if not plan["fresh"]:
            return str(live.get("since") or "") + said
        system = self._system(request, native=native)
        head = f"System instructions:\n{system}\n\n" if system and not self._instructions_apart(system) else ""
        return head + str(live.get("opening") or "") + said

    @staticmethod
    def _live_command(command: List[str], plan: Dict[str, Any]) -> List[str]:
        """The command as a turn of the live chat: kept (never ephemeral); resumed - `exec resume`, its sandbox set by
        configuration (resume takes no --sandbox), the thread's id before the prompt's "-"."""
        command = [one for one in command if one != "--ephemeral"]
        if plan["fresh"]:
            return command
        at = command.index("exec")
        rest = command[at + 1:]
        if "--sandbox" in rest:
            spot = rest.index("--sandbox")
            rest[spot:spot + 2] = ["-c", 'sandbox_mode="read-only"']
        if rest and rest[-1] == "-":
            rest = rest[:-1]
        return command[:at + 1] + ["resume"] + rest + [plan["thread"], "-"]

    def _live_record(self, plan: Dict[str, Any], thread: str, given: str, answer: str,
                     so_far: Optional[Dict[str, int]] = None, last: int = 0) -> Dict[str, Any]:
        record = {"provider": "codex", "id": thread, "fingerprint": plan["fingerprint"],
                  "held": int(plan["held"]) + len(given) + len(answer),
                  "opening": len(given) if plan["fresh"] else int(plan["opening"]),
                  "turns": int(plan["turns"]) + 1, "at": time.time(),
                  # What Codex says the thread has used so far, and this turn's own input - its next turn's measure.
                  "so_far": dict(so_far or {}), "last": int(last)}
        self.__dict__.setdefault("_live_threads", {})[plan["key"]] = record
        return record

    @staticmethod
    def _turn_usage(usage: ModelUsage, plan: Dict[str, Any]) -> Tuple[ModelUsage, Dict[str, int], int]:
        """A RESUMED TURN'S OWN USAGE (measured 2026-11-29: `codex exec resume` reports the THREAD's usage so far - its
        rollout's own count of the turn's one request: 27,037 in, 26,880 cached; the command's: 54,057 and 43,264, the
        two turns together): what the thread has used now less what it had used before. Taken so only when the figure
        is past what came before by at least half the last turn's - a Codex that says the turn's own is left as it is.
        (This turn's usage, the thread's so far, this turn's whole input.)"""
        whole = usage.input_tokens + usage.cached_input_tokens
        now = {"whole": whole, "cached": usage.cached_input_tokens, "out": usage.output_tokens,
               "thinking": int((usage.details or {}).get("thinking") or 0)}
        before = plan.get("so_far") if not plan.get("fresh") else None
        if not before or whole < int(before.get("whole") or 0) + int(plan.get("last") or 0) // 2:
            return usage, now, whole
        mine = max(0, whole - int(before.get("whole") or 0))
        cached = min(mine, max(0, now["cached"] - int(before.get("cached") or 0)))
        details = dict(usage.details or {})
        if "thinking" in details:
            details["thinking"] = max(0, now["thinking"] - int(before.get("thinking") or 0))
        return replace(usage, input_tokens=mine - cached, cached_input_tokens=cached,
                       output_tokens=max(0, now["out"] - int(before.get("out") or 0)), details=details), now, mine

    def _invoke(self, request: ModelRequest, model: str, bridge: Any) -> ModelResponse:
        plan = self._live_plan(request, model, bridge)
        if plan is not None and plan["fresh"] and self.__dict__.get("_live_refused", {}).get(plan["key"]):
            plan.update(fresh=True, thread="")
        live = request.live if plan is not None else None
        # A TURN OF THE LIVE CHAT: the pictures of its new message alone - the thread has the earlier ones.
        pictures = self._pictures(request if plan is None else replace(
            request, messages=[{"role": "user", "content": live.get("message")}]))
        try:
            command = self._command(request, model, pictures, bridge=bridge)
        except ValueError as exc:
            self._forget_pictures(pictures)
            raise ModelInvocationError(str(exc), ModelAvailability(
                available=False, state=AvailabilityState.MODEL_UNAVAILABLE,
                reason=str(exc), failure_class=FailureClass.USER_ACTION_REQUIRED)) from exc
        prompt = self._prompt(request, native=bridge is not None)
        if plan is not None:
            command = self._live_command(command, plan)
            prompt = self._live_text(request, plan, bridge is not None)
            told = live.get("on_given")
            if callable(told):
                try:
                    told(plan["fresh"])
                except Exception:
                    log.debug("the live chat could not be told what was given", exc_info=True)
        cwd = str(self.workspace) if self.workspace else None
        # Exactly what the client is handed, for a debugger watching this call.
        request.emit_debug("provider_request", {
            "provider": self.provider_id, "model": model,
            "command": command, "input": prompt, "cwd": cwd,
        })
        # WITH THE AGENT'S TOOLS RUNNING IN IT, a call ends when it falls
        # silent - a tool of the agent's at work is not silence - or the run
        # is stopped, never at a fixed time (as Claude Code's calls do).
        watched: Dict[str, Any] = {}
        if bridge is not None:
            from .claude_code_provider import _Stream
            stream = _Stream(request, bridge, self.timeout_seconds)

            def heard(line: str) -> None:
                stream.line(line)
                self._searched(line, request.web_guard)
            watched = {"on_line": heard, "watch": stream.watch}
        else:
            watched = {"timeout": self.timeout_seconds}
        try:
            completed = children.run(
                command, input=prompt, capture_output=True,
                text=True, encoding="utf-8", errors="replace",
                cwd=cwd, **watched,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                if sys.platform.startswith("win") else 0,
            )
        except children.Ended as exc:
            message = ("the call was ended: the run was stopped" if exc.reason == "cancelled"
                       else f"Codex {exc.reason}")
            raise ModelInvocationError(message, ModelAvailability(
                available=False, state=AvailabilityState.PROVIDER_UNAVAILABLE
                if exc.reason != "cancelled" else AvailabilityState.UNKNOWN_ERROR,
                reason=message, failure_class=FailureClass.TEMPORARY
                if exc.reason != "cancelled" else FailureClass.UNKNOWN)) from exc
        except subprocess.TimeoutExpired as exc:
            message = f"Codex did not answer within {int(self.timeout_seconds)}s"
            raise ModelInvocationError(message, ModelAvailability(
                available=False, state=AvailabilityState.PROVIDER_UNAVAILABLE,
                reason=message, failure_class=FailureClass.TEMPORARY)) from exc
        except OSError as exc:
            message = f"could not run Codex: {exc}"
            raise ModelInvocationError(message, ModelAvailability(
                available=False, state=AvailabilityState.PROVIDER_UNAVAILABLE,
                reason=message, failure_class=FailureClass.USER_ACTION_REQUIRED)) from exc
        finally:
            # The pictures' files were for this call only.
            self._forget_pictures(pictures)
        if completed.returncode != 0 and "developer_instructions" in " ".join(command) \
                and "developer_instructions" in (completed.stderr or "") \
                and not getattr(self, "_developer_refused", False):
            # A Codex that does not take the setting: told in the prompt, as
            # before, from now on - and this call made again so.
            log.info("this Codex refused developer_instructions; the instructions "
                     "go in the prompt")
            self._developer_refused = True
            return self._invoke(request, model, bridge)
        try:
            self._seen_limits(completed)
        except Exception:                          # pragma: no cover - a look, never in the way
            log.debug("Codex's windows could not be read off its output", exc_info=True)
        if completed.returncode != 0 and plan is not None and not plan["fresh"]:
            # ITS THREAD NOT TAKEN UP (removed, or Codex refused it): begun anew from the opening, its file let go.
            log.info("Codex's thread for %s could not be resumed (%s): begun anew", plan["key"],
                     (completed.stderr or "").strip()[-200:])
            self.__dict__.setdefault("_live_refused", {})[plan["key"]] = plan["thread"]
            _forget_thread(plan["thread"])
            self.__dict__.setdefault("_live_threads", {}).pop(plan["key"], None)
            try:
                return self._invoke(request, model, bridge)
            finally:
                self.__dict__.get("_live_refused", {}).pop(plan["key"], None)
        if completed.returncode != 0:
            verdict = self._translate(completed)
            if verdict.state is AvailabilityState.RATE_LIMITED:
                # A LIMIT MET (the user, 2026-11-23): its room closed till it resets, as it said it ("Try again at
                # 3:45 PM"), and its windows read again now.
                from .. import usage_budget
                usage_budget.seen_limit_hit(str(verdict.reason or ""), provider="codex")
                self._read_plan_later(force=True)
            if self._changed("call", verdict.reason or "failed"):
                log.warning("Codex call failed (exit code %s): %s", completed.returncode,
                            str(verdict.reason or "")[:300])
            raise ModelInvocationError(verdict.reason or "Codex failed", verdict)
        if self._changed("call", "answered"):
            log.info("Codex calls answer")

        text, usage, stop_reason = self._parse_events(completed.stdout or "")
        if not text:
            verdict = ModelAvailability(
                available=False, state=AvailabilityState.UNKNOWN_ERROR,
                reason="Codex returned no assistant message", failure_class=FailureClass.UNKNOWN)
            raise ModelInvocationError(verdict.reason, verdict)
        tool_calls = self._tool_calls(text, request)
        if plan is not None:
            # A RESUMED TURN COUNTED AS ITSELF, not as the thread so far (`_turn_usage`).
            usage, so_far, last = self._turn_usage(usage, plan)
            thread = plan["thread"] or _thread_of(completed.stdout or "")
            if thread:
                record = self._live_record(plan, thread, prompt, text, so_far, last)
                keep = (live or {}).get("on_session")
                if callable(keep):
                    try:
                        keep(record)
                    except Exception:
                        log.debug("the live chat's thread could not be kept", exc_info=True)
        self._usage = UsageSnapshot(
            request_count=self._usage.request_count + 1,
            input_tokens=self._usage.input_tokens + usage.input_tokens,
            output_tokens=self._usage.output_tokens + usage.output_tokens,
            total_tokens=self._usage.total_tokens + usage.total_tokens,
        )
        self._read_plan_later()
        # A call is remembered as the call, never with what the model wrote
        # after it (local_tools.as_written).
        return ModelResponse(text="" if tool_calls else text, tool_calls=tool_calls,
                             usage=usage, stop_reason=stop_reason,
                             raw_content=as_written(text, tool_calls),
                             model=model, provider=self.provider_id,
                             tool_exchanges=list(bridge.calls) if bridge is not None else [])

    def usage(self) -> UsageSnapshot:
        return self._usage

    def capability_model(self) -> Dict[str, Any]:
        model = super().capability_model()
        cli = self.executable()
        known = getattr(self, "_status_cache", None) or {}
        model.update({
            "runs_locally": True,
            "stores_no_credential": True,
            "note": "Answers come from the installed Codex CLI using its own sign-in. "
                    "It runs ephemerally with a read-only sandbox.",
            # FOR SETTINGS > MODELS (the user, 2026-11-23: "包括gpt desktop也做"): the CLI, the ChatGPT app - whether it
            # shares the sign-in - and how its plan is read (app.js cliClientStateHtml).
            "cli_client": {"name": self.display_name, "cli": CLI_NAME, "installed": bool(cli),
                           "cli_path": cli or "", "signed_in": known.get("logged_in"), "signed_in_how": "",
                           "desktop_app": self.desktop_app(), "install_command": CODEX_INSTALL,
                           "install_url": CODEX_DOCS_URL, "plan": self.plan_note()},
        })
        return model


#: Codex's official install, to copy - never run from here (github.com/openai/codex README).
CODEX_INSTALL = "npm install -g @openai/codex"
CODEX_DOCS_URL = "https://github.com/openai/codex"


class _CodexLoginSide:
    """What the shared sign-in (cli_client.CliLogin) asks of a client, for Codex: `codex login`, its own status."""

    LOGIN_ARGS = ("login",)
    LOGIN_TYPED = ""
    LOGIN_MENU_WORDS: Tuple[str, ...] = ()
    CLI_NAME = CLI_NAME
    ACCOUNT_NOTE = ("Signs in to your ChatGPT account for Codex with `codex login` - your browser opens. The sign-in "
                    "is kept by Codex in ~/.codex (or your system's keyring), and shared with the ChatGPT app's Codex.")

    def __init__(self, codex: "CodexProvider") -> None:
        self.codex = codex
        self.provider_id = "codex"
        self.display_name = codex.display_name

    def executable(self) -> Optional[str]:
        return self.codex.executable()

    @staticmethod
    def install_command() -> str:
        return CODEX_INSTALL

    def _probe(self, force: bool = False) -> Dict[str, Any]:
        return self.codex._auth_status(force=force)

    @staticmethod
    def _base(cli: str) -> List[str]:
        return [cli]

    @staticmethod
    def _env() -> Dict[str, str]:
        return dict(os.environ)

    def _folder(self) -> str:
        import tempfile
        base = Path(self.codex.data_dir) / "clients" / "codex" / "sign_in" if self.codex.data_dir else \
            Path(tempfile.gettempdir()) / "pa-codex-sign-in"
        try:
            base.mkdir(parents=True, exist_ok=True)
        except OSError:
            return tempfile.gettempdir()
        return str(base)

    @staticmethod
    def _login_done_words() -> Tuple[str, ...]:
        return ("successfully logged in", "logged in", "signed in", "login successful")

    def _idle(self) -> Dict[str, Any]:
        return {"state": "idle", "detail": "", "authorization_url": None, "awaiting_code": False,
                "finished": True, "tool": CLI_NAME, "account_note": None}
