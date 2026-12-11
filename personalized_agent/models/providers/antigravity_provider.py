"""GOOGLE ANTIGRAVITY'S CLI, `agy`, AS A MODEL - AND SO ITS DESKTOP APPLICATION (the user, 2026-11-23: "另外你那个登录软件，
要支持google antigravity 的cli和desktop").

What the official docs say (antigravity.google/docs, read 2026-11-23), and how each is used here:

- THE PROGRAM: `agy` - on PATH, else where its installer puts it (Windows %LOCALAPPDATA%\\agy\\bin, macOS and Linux
  ~/.local/bin). Never installed from here: Settings shows the official one-line command, to copy (`INSTALL`).
- ITS SIGN-IN is its own, in the OS keyring - and SHARED by every local surface: signed in to the Antigravity desktop
  app (or its IDE), `agy` is signed in too. There is no status command: `agy models` needs a signed-in session, so it is
  the probe (`_probe`) - no model is asked anything - and its list is the model list too. There is no login command:
  `agy` run with no session signs in (`AgyLogin`: run in a terminal this application owns, the link it prints shown and
  opened, the code taken back in the app's own window; where it opens the browser itself, that is let be and the probe
  says when it is done). `/logout`, typed into agy, signs out (`logout`) - every surface at once.
- A CALL: `agy -p <prompt> --output-format json` - one envelope ({status, response, error, usage}). No system-prompt
  flag: the system text goes at the head of the prompt. A prompt longer than a command line holds goes on its standard
  input as one stream-json line instead (`--input-format stream-json --output-format stream-json`; its "result" event).
- ITS OWN TOOLS: a terminal command asks - and headless, with nobody to answer, it is SOFT-DENIED (exit 0, a notice on
  stderr). `--sandbox` adds its terminal sandbox. Never `--mode plan` (it prefixes every prompt with /plan: the answer
  would be a plan), never auto or --dangerously-skip-permissions (ITS MODE, below). It runs in an empty folder of its
  own (`_folder`), never the user's or the source. The agent's tools are offered as text (local_tools), the caller runs
  them - or, in a work session's turn, served over MCP (WORK SESSIONS, below).
- ITS PLAN (the user, 2026-11-23: "token plan extraction, 基于token plan的限制"): `agy -p /usage` is answered by the CLI
  itself, headless, as a text report (the docs: "Slash commands that the CLI can respond to directly (such as /model and
  /usage) produce a text report"; "use its own --print /model invocation"); its weekly and five-hour limits and its
  credits are read from it (`parse_usage_report`) into the room kept per provider (models/usage_budget.py). What the
  report looks like is not documented: read by its words, and a limit it meets (status ERROR, with quota / limit /
  exhausted / 429) closes the room till it resets either way.
- ITS MODE (the user, 2026-11-24: never its "auto" mode unless confined): headless with no agentMode set, `agy -p` takes
  auto where it is available (docs/cli/headless) - workspace edits approved, sandboxed commands run, commands outside the
  sandbox judged by itself (docs/cli/modes). "default" has no flag (docs/cli/reference: --mode takes accept-edits, auto
  or plan), plan answers with a plan: so every call is `--mode accept-edits` - edits approved inside its workspace only,
  which is a folder of its own emptied before each call (`_empty`), every terminal command still asking (soft-denied).
  `--disable-slash-commands` too (docs/cli/reference): a prompt carrying a page's words never runs one of its commands.

WORK SESSIONS (the user, 2026-11-24: "Making Antigravity able to run work sessions") - `_session_turn`:

- THE AGENT'S TOOLS OVER MCP, the same bridge as Claude Code's and Codex's (mcp_bridge.ToolBridge: this process,
  127.0.0.1, a secret in its address, each call run by the agent's own tool layer). agy has no flag for an MCP config
  (docs/cli/reference: "MCP is managed through the /mcp slash command"); a workspace's own is read from
  `<workspace>/.agents/mcp_config.json` (docs/mcp: `mcpServers`, a remote server by `serverUrl`, Streamable HTTP only,
  `enabledTools`, `timeoutSeconds` - -1 no limit -, `tools.<name>.eager`): written into its own folder for the call.
  Unconfigured MCP tools "run in Ask mode" (docs/mcp) and headless an approval nobody can give is soft-denied
  (docs/cli/headless) - allowed only by a rule `mcp(pa/*)` in the user's own settings.json (docs/permissions), never
  written from here but at the user's own click on its button in Settings (`add_allow_rule`; the user, 2026-11-24:
  "是的，加个按钮"). So it is MEASURED: its init event lists its tools (docs/cli/headless) - the agent's server not among
  them, or one of its tools refused, and that agy is given the tools as text from then on (`_native_refused`, till
  Refresh models or a restart), the turn asked again so.
- ITS READING: its own file tools see its workspace - its own empty folder; `--add-dir` (docs/cli/reference) is NOT
  used: it would add the run's folders to what its own tools read AND edit (accept-edits approves edits in the
  workspace), past the agent's sandbox, guard and reviewer. The run's files are read through the agent's tools. It is
  still NOT CONFINED (`confined`, models/manager.READS_UNCONFINED): what bounds its reading beyond its workspace are
  settings of the user's own - allowNonWorkspaceAccess, permissions.allow, toolPermission (docs/settings) - and the
  user's own MCP servers load beside the agent's (~/.gemini/config/mcp_config.json, docs/mcp); no flag of a call
  overrides them. A call whose reading must stay sealed is never given to it. Its init saying it approves every tool
  by itself (permission_mode "always-proceed") ends the call, refused.
- ITS CONVERSATION CARRIED ON across a run's turns: `--conversation <id>` (docs/cli/reference, docs/cli/headless: the id
  is in the init and result events) - each turn only what the run said since; begun again when the run's earlier
  messages changed, its model or effort did, or it holds past the session's window. `--continue` (the most recent
  conversation) is never used: two runs at once would take each other's.
- ITS PROGRESS from `--output-format stream-json` (docs/cli/headless): init; step_update - text deltas (the reply so far,
  `on_text`), usage (`on_usage`), its tool steps (kept with the turn's tool exchanges, its own marked so); result - the
  envelope. Its usage into ModelUsage (`usage_of`); a limit met closes its room (usage_budget.seen_limit_hit).
- ONLY WHEN IT IS FIRST ON THE LIST AND SIGNED IN (the user, 2026-11-24): passed a call (metadata "passed_on", set by
  models/manager.py), or not known signed in, it answers as text, as before.

THE SIDE PANEL'S CONVERSATION CARRIED ON TOO (the user, 2026-11-29: "可以，你继续吧"; measured that day: the same
conversation sent whole to a new agy read 0 of it from the cache, carried on with --conversation 83%): a turn of the
agent's live chat (`ModelRequest.live` with its "opening", agent/core/live_chat.py) begins a conversation with the
instructions, the conversation's opening and the new message, and carries it on with only what it has not heard - not
by comparing the run's messages, which a chat's summary and window change at every turn. Begun anew when its
instructions, tools, model or effort change, past its window, after an hour, or when it is not found; its record kept
by the agent (`on_session`), so that a restart carries it on; a conversation ended so, its files removed
(`_forget_conversation`, ~/.gemini/antigravity-cli).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ...common import children
from ..base import (
    AuthMethod,
    AuthMethodInfo,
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
    UsageSnapshot,
)
from .account_login import LoginState, URL_PATTERN, _plain, _tail, terminal_transport
from .local_tools import TOOL_PROTOCOL, as_written, describe_tools, leading_tool_call, tool_results
from .mcp_bridge import SERVER_NAME

log = logging.getLogger(__name__)

PROVIDER_ID = "antigravity"
CLI_NAME = "agy"
DOCS_URL = "https://antigravity.google/docs/getting-started?tab=cli"
#: THE OFFICIAL ONE-LINE INSTALL, to copy - never run from here.
INSTALL = {"windows": "irm https://antigravity.google/cli/install.ps1 | iex",
           "posix": "curl -fsSL https://antigravity.google/cli/install.sh | bash"}

DEFAULT_TIMEOUT_SECONDS = 300.0
STATUS_TIMEOUT_SECONDS = 20.0
#: How long a probe's answer stands: signed in, five minutes; anything else, one.
SIGNED_IN_FOR, SIGNED_OUT_FOR = 300.0, 60.0
#: Its plan read again at most this often, after a call (`read_plan`).
PLAN_READ_SECONDS = 600.0
#: The longest prompt given as an argument - Windows holds 32,767 characters in all.
ARG_MOST = 24_000
UNREACHABLE = "_probe_failed"
#: Its levels of thinking, as the docs list --effort.
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
#: ITS MODE FOR EVERY CALL - never auto, never plan (see the head of this file; the user, 2026-11-24). Never dropped: an
#: agy that refuses it is not run in its auto mode instead (`_mode_refused`).
MODE = ("--mode", "accept-edits")
#: Options left out from then on by an agy that does not know them (`_refused_flag`).
OPTIONAL_FLAGS = ("--sandbox", "--disable-slash-commands")

#: HOW THE AGENT'S TOOLS ARE OFFERED when they are served to it over MCP (`_session_turn`): its server "pa", whose tools
#: agy names mcp_pa_<name> (docs/mcp: "mcp_<serverName>_<toolName>").
NATIVE_TOOLS = (
    f"Your tools for this conversation are served to you directly, as the tools of the MCP server named "
    f"`{SERVER_NAME}`: call them as tools. Each named in your instructions as `name` is that server's tool `name` "
    f"(run_python is mcp_{SERVER_NAME}_run_python, and so on). They are really run - the agent executes each call in "
    "its own sandbox and gives you back what it returned; reading and writing files is done with them. Your own file "
    "and terminal tools see only an empty folder of your own and are not for this work: do not use them. When you have "
    "what you need, answer as you were asked."
)
#: Why its reading is not confined (`confined`; models/manager.READS_UNCONFINED).
NOT_CONFINED = ("Google Antigravity's agy reads with file tools of its own, bounded beyond its workspace only by settings "
                "of the user's own (allowNonWorkspaceAccess, permissions.allow and toolPermission in "
                "~/.gemini/antigravity-cli/settings.json) and with the user's own MCP servers loaded beside the agent's "
                "(~/.gemini/config/mcp_config.json) - no option of a call overrides them, so nothing here can tell "
                "where its reading stops")
#: What its init may say of its permissions for a session's turn to go on (docs/cli/headless: "request-review" by
#: default, "always-proceed" with --dangerously-skip-permissions; docs/settings: toolPermission's values). Any other -
#: always-proceed, or a word not known - ends the turn, refused.
SAFE_PERMISSIONS = ("request-review", "strict", "proceed-in-sandbox")
#: Why a turn was ended at once (`_AgyStream.end_why`): the agent's tools not served to it, or a mode not allowed.
NOT_SERVED, UNSAFE = "the agent's tools were not served to agy", "agy approves its own tools by itself"
#: The rule that lets agy call the agent's server headless, for the user's own settings (docs/permissions).
ALLOW_RULE = f"mcp({SERVER_NAME}/*)"
#: A session's folder untouched this long is removed when another is begun.
SESSION_FOLDER_DAYS = 2
#: Its usage figures read as the conversation's so far, not this call's, when the run it says took is longer than the
#: process lasted by more than this (docs/cli/headless: usage and duration_seconds are cumulative for a session).
CUMULATIVE_SLACK_SECONDS = 2.0
USAGE_KEYS = ("input_tokens", "output_tokens", "thinking_tokens", "cache_read_tokens", "total_tokens")
#: Words of a tool refused for want of approval (docs/cli/headless: soft-denied, "a notice to stderr naming the tool").
_DENIED_WORDS = ("soft-denied", "not allowed", "denied", "permission", "approval", "not approved")

#: The picker's last resort, before agy has listed its own: the docs' examples (2026-11-23). Its own list comes first
#: (`agy models`); any slug-shaped id is sent, and agy answers for it (`accepts_model_id`).
MODELS: List[ModelDescriptor] = [
    ModelDescriptor("default", "Antigravity default model"),
    ModelDescriptor("gemini-4-neon-high", "Gemini 4 Neon (High)"),
    ModelDescriptor("gemini-3.8-flash-medium", "Gemini 3.8 Flash (Medium)"),
]

#: THE WORDS OF ITS ERRORS, by what they mean (none documented: the docs say only "authentication required", and to
#: read a limit from "quota, limit, exhausted or 429") - looked for in that order (`translate`).
_AUTH_WORDS = ("authentication required", "not authenticated", "unauthenticated", "not signed in", "not logged in",
               "login required", "please log in", "please sign in", "sign in to", "log in to", "unauthorized",
               "invalid credentials", "no credentials", "credentials expired", "reauthenticate", "401")
_CREDIT_WORDS = ("out of credits", "no credits", "credit balance", "insufficient credits")
_LIMIT_WORDS = ("quota", "limit reached", "usage limit", "weekly limit", "5-hour", "five-hour", "5 hour", "exhausted",
                "resource_exhausted", "429", "rate limit", "rate-limit", "too many requests", "limit exceeded",
                "reached your limit", "hit your limit")
_PLAN_WORDS = ("subscription required", "no subscription", "not included in your plan", "plan does not include",
               "not available on your plan", "requires a paid", "payment required", "402")
_MODEL_WORDS = ("unknown model", "model not found", "invalid model", "not a valid model", "no such model",
                "unsupported model", "model is not available")


# -- where it is ---------------------------------------------------------------------------------------------------
def cli_places() -> List[str]:
    """Where its installer puts `agy`, which may not be on PATH."""
    if sys.platform.startswith("win"):
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return [str(Path(local) / "agy" / "bin" / "agy.exe")]
    return [str(Path.home() / ".local" / "bin" / "agy")]


def desktop_places() -> List[Tuple[str, str]]:
    """WHERE THE DESKTOP APP IS PUT, (a path or a glob, "app" / "ide") - from the docs' install steps and the Google AI
    forum (2026-11-23): on Windows a per-user setup puts it in %LOCALAPPDATA%\\Programs\\Antigravity (Antigravity.exe;
    "Antigravity IDE.exe" beside it once both are installed), a machine-wide one in Program Files; on macOS the
    Antigravity.dmg is dragged into Applications. On Linux the tar.gz is unpacked wherever the user likes: not looked
    for, beyond an `antigravity` on PATH."""
    if sys.platform.startswith("win"):
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        program_files = os.environ.get("ProgramFiles") or r"C:\Program Files"
        out: List[Tuple[str, str]] = []
        for folder in (Path(local) / "Programs" / "Antigravity", Path(program_files) / "Antigravity"):
            out += [(str(folder / "Antigravity.exe"), "app"), (str(folder / "Antigravity IDE.exe"), "ide")]
        out.append((str(Path(local) / "Programs" / "Antigravity IDE" / "Antigravity IDE.exe"), "ide"))
        return out
    if sys.platform == "darwin":
        return [("/Applications/Antigravity*.app", "app"), (str(Path.home() / "Applications" / "Antigravity*.app"), "app")]
    return []


def find_desktop_app() -> Dict[str, Any]:
    """The Antigravity desktop app (or its IDE) on this computer: {"found", "name", "path", "kind"}."""
    import glob
    import shutil
    for place, kind in desktop_places():
        for path in sorted(glob.glob(place)) if "*" in place else ([place] if os.path.exists(place) else []):
            name = Path(path).stem
            return {"found": True, "name": name, "path": path,
                    "kind": "ide" if "ide" in name.lower() else kind}
    if not sys.platform.startswith("win") and sys.platform != "darwin":
        found = shutil.which("antigravity")
        if found:
            return {"found": True, "name": "Antigravity", "path": found, "kind": "app"}
    return {"found": False, "name": "", "path": "", "kind": ""}


def install_command() -> str:
    return INSTALL["windows" if sys.platform.startswith("win") else "posix"]


# -- the user's own rule for the agent's tools ---------------------------------------------------------------------
# THE ALLOW RULE, ADDED AT THE USER'S CLICK (the user, 2026-11-24: "是的，加个按钮"): without `mcp(pa/*)` in
# permissions.allow of agy's own settings (docs/permissions), a headless work session cannot call the agent's MCP server
# - every call soft-denied - and agy is given the tools as text. Settings shows whether the rule is there
# (`allow_rule_state`, read on every Settings load) and a button that adds it (`add_allow_rule`) - ONLY from that click
# (POST /api/models/antigravity/allow): never at start, on Refresh models, or by a model or a tool. The file is the
# user's: everything else in it is kept as it was, nothing removed or reordered, the old file copied beside it first,
# and a file that cannot be read as JSON is left untouched - the user is told to add the rule by hand.
UNREADABLE_SETTINGS = (f"Could not read your Antigravity settings - add {ALLOW_RULE} to permissions.allow yourself.")


def settings_path() -> Path:
    """agy's own settings file (docs/settings): ~/.gemini/antigravity-cli/settings.json."""
    return Path.home() / ".gemini" / "antigravity-cli" / "settings.json"


def _read_settings(path: Path) -> Tuple[Optional[Dict[str, Any]], str]:
    """(its settings, "") - {} for a missing or empty file - or (None, why) where it is not a JSON object whose
    permissions is an object and permissions.allow a list (a comment in it, too: read as JSON only)."""
    if not path.is_file():
        return {}, ""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"could not be read: {exc}"
    if not text.strip():
        return {}, ""
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, f"is not valid JSON: {exc}"
    if not isinstance(data, dict):
        return None, "is not a JSON object"
    permissions = data.get("permissions", {})
    if not isinstance(permissions, dict):
        return None, "its permissions is not an object"
    if not isinstance(permissions.get("allow", []), list):
        return None, "its permissions.allow is not a list"
    return data, ""


def allow_rule_state(path: Optional[Path] = None) -> Dict[str, Any]:
    """Whether ALLOW_RULE is in the user's agy settings: {"path", "exists", "allowed", "rule"} - and "unreadable": True
    (with "why") where the file is there but not readable as settings. Only read, never written."""
    path = Path(path) if path else settings_path()
    state: Dict[str, Any] = {"path": str(path), "exists": path.is_file(), "allowed": False, "rule": ALLOW_RULE}
    data, why = _read_settings(path)
    if data is None:
        state.update(unreadable=True, why=why)
        return state
    state["allowed"] = ALLOW_RULE in (data.get("permissions") or {}).get("allow", [])
    return state


def add_allow_rule(path: Optional[Path] = None) -> Dict[str, Any]:
    """ALLOW_RULE appended to permissions.allow of the user's agy settings - at the user's click only (see above).
    {"ok", "added", "backup", "error", ...allow_rule_state}. Already there: nothing written. Not readable as settings:
    nothing written, "error" says to add it by hand. Else the old file copied to settings.json.bak-<time> beside it,
    and the new one written to a temporary file in the same folder and put in its place at once (os.replace)."""
    path = Path(path) if path else settings_path()
    data, why = _read_settings(path)
    if data is None:
        log.warning("Google Antigravity's settings %s %s: %s not added - the user is told to add it by hand",
                    path, why, ALLOW_RULE)
        return {**allow_rule_state(path), "ok": False, "added": False, "backup": "", "error": UNREADABLE_SETTINGS}
    permissions = data.setdefault("permissions", {})
    allow = permissions.setdefault("allow", [])
    if ALLOW_RULE in allow:
        return {**allow_rule_state(path), "ok": True, "added": False, "backup": "", "error": ""}
    allow.append(ALLOW_RULE)
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = ""
    if path.is_file():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = path.with_name(f"{path.name}.bak-{stamp}")
        n = 1
        while target.exists():
            n += 1
            target = path.with_name(f"{path.name}.bak-{stamp}-{n}")
        shutil.copy2(path, target)
        backup = str(target)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    log.info("Google Antigravity: %s added to permissions.allow of %s at the user's click in Settings%s", ALLOW_RULE,
             path, f" (the old file kept as {backup})" if backup else "")
    return {**allow_rule_state(path), "ok": True, "added": True, "backup": backup, "error": ""}


# -- what it says --------------------------------------------------------------------------------------------------
_SLUG = re.compile(r"^[\s*>\-\u2022\u25b8\u276f]*([a-z0-9][a-z0-9._-]*[a-z0-9])(?:\s+(.*\S))?\s*$")


def parse_models(text: str) -> List[ModelDescriptor]:
    """`agy models`: one line per model, its slug, then its display name ("gemini-3.8-flash-medium  Gemini 3.8 Flash
    (Medium)") - a heading, an empty line or a line that is not one is passed over."""
    out: List[ModelDescriptor] = []
    seen = set()
    for line in _plain(str(text or "")).splitlines():
        found = _SLUG.match(line)
        if not found:
            continue
        slug, name = found.group(1), (found.group(2) or "").strip(" -:\t")
        # A slug names a model: letters and digits joined by "-" (a word alone, "models", is a heading).
        if "-" not in slug or not re.search(r"\d|[a-z]-[a-z]", slug) or slug in seen:
            continue
        name = re.sub(r"\s*\((?:current|default|selected)\)\s*$", "", name, flags=re.I) or slug
        seen.add(slug)
        out.append(ModelDescriptor(slug, name))
    return out


def parse_envelope(output: str) -> Optional[Dict[str, Any]]:
    """The one JSON envelope `--output-format json` prints - the whole output, else its last line that is one."""
    text = str(output or "").strip()
    if not text:
        return None
    candidates = [text] + [line.strip() for line in reversed(text.splitlines()) if line.strip().startswith("{")]
    for one in candidates:
        try:
            said = json.loads(one)
        except ValueError:
            continue
        if isinstance(said, dict) and "status" in said:
            return said
    return None


def _flat(event: Dict[str, Any]) -> Dict[str, Any]:
    """AN EVENT WHOSE FIELDS ARE UNDER ITS KIND, READ AS ONE WHOSE FIELDS ARE ITS OWN (measured 2026-11-29, agy 1.5.16:
    {"event": "result", "result": {"status", "response", "usage", ...}}, {"event": "step_update", "step_update":
    {"step_index", "text_delta", ...}} - where the docs, and agy before, put them beside "event")."""
    kind = str(event.get("type") or event.get("event") or "")
    inner = event.get(kind) if kind else None
    return {**event, **inner} if isinstance(inner, dict) and kind != "init" else event


def parse_stream(output: str) -> Optional[Dict[str, Any]]:
    """`--output-format stream-json`: its "result" event, as the envelope - its response, else the text deltas of its
    steps put together."""
    result: Optional[Dict[str, Any]] = None
    deltas: List[str] = []
    for line in str(output or "").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        event = _flat(event)
        kind = str(event.get("type") or event.get("event") or "")
        if kind == "step_update" and isinstance(event.get("text_delta"), str):
            deltas.append(event["text_delta"])
        elif kind == "result":
            result = dict(event)
    if result is None:
        return None
    if not isinstance(result.get("response"), str) or not result.get("response"):
        result["response"] = "".join(deltas)
    result.setdefault("status", "SUCCESS" if result.get("response") else "ERROR")
    return result


def usage_of(raw: Any) -> ModelUsage:
    """Its usage, as the app counts tokens. In the docs' example, input 10415 + output 657 = total 11072: its thinking
    (616) is inside its output, and what it read from the cache (8113) inside its input - read so whenever its total says
    so; a total that says otherwise is read as it adds up."""
    raw = raw if isinstance(raw, dict) else {}

    def number(key: str) -> int:
        try:
            return max(0, int(raw.get(key) or 0))
        except (TypeError, ValueError):
            return 0
    given, out, thinking, cache, total = (number("input_tokens"), number("output_tokens"), number("thinking_tokens"),
                                          number("cache_read_tokens"), number("total_tokens"))
    if total and thinking and total not in (given + out, given + out + cache) \
            and total in (given + out + thinking, given + out + thinking + cache):
        out += thinking                                  # its thinking counted apart from its output
    apart = bool(total) and cache > 0 and total == given + out + cache
    if apart:
        return ModelUsage(input_tokens=given, output_tokens=out, cached_input_tokens=cache)
    cached = min(given, cache)
    return ModelUsage(input_tokens=given - cached, output_tokens=out, cached_input_tokens=cached)


def translate(detail: str, status: str = "ERROR") -> ModelAvailability:
    """Its failure, as the app's states - the shapes Claude Code's and Codex's take, so the list passes the call on
    (models/manager.py switches) and the side panel's model line says it: not signed in; a limit reached (RATE_LIMITED,
    with "usage limit reached" in its reason - it waits, and comes back by itself); no subscription; a model it does not
    have; else unknown."""
    detail = " ".join(str(detail or "").split())[:400]
    lowered = detail.lower()
    if any(words in lowered for words in _AUTH_WORDS):
        return ModelAvailability(False, AvailabilityState.AUTHENTICATION_REQUIRED,
                                 reason=f"Google Antigravity is not signed in: {detail}" if detail else
                                 "Google Antigravity is not signed in",
                                 failure_class=FailureClass.USER_ACTION_REQUIRED)
    if any(words in lowered for words in _CREDIT_WORDS + _PLAN_WORDS):
        return ModelAvailability(False, AvailabilityState.SUBSCRIPTION_REQUIRED,
                                 reason=f"Google Antigravity: {detail}",
                                 failure_class=FailureClass.USER_ACTION_REQUIRED)
    if any(words in lowered for words in _LIMIT_WORDS) or re.search(r"\blimit\b", lowered):
        again = re.search(r"(?:try again|resets?)\s+(?:at|in)?\s*([^.;]+)", detail, re.I)
        return ModelAvailability(False, AvailabilityState.RATE_LIMITED,
                                 reason=f"Google Antigravity: usage limit reached - {detail}",
                                 failure_class=FailureClass.TEMPORARY,
                                 rate_limit_status=again.group(1).strip() if again else None)
    if any(words in lowered for words in _MODEL_WORDS):
        return ModelAvailability(False, AvailabilityState.MODEL_UNAVAILABLE,
                                 reason=f"Google Antigravity: {detail}",
                                 failure_class=FailureClass.USER_ACTION_REQUIRED)
    if status in ("CANCELED", "INTERRUPTED", "WAITING", "RUNNING"):
        return ModelAvailability(False, AvailabilityState.PROVIDER_UNAVAILABLE,
                                 reason=f"Google Antigravity's run ended {status.lower()}"
                                        + (f": {detail}" if detail else ""),
                                 failure_class=FailureClass.TEMPORARY)
    return ModelAvailability(False, AvailabilityState.UNKNOWN_ERROR,
                             reason=f"Google Antigravity failed: {detail}" if detail else "Google Antigravity failed",
                             failure_class=FailureClass.UNKNOWN)


def parse_usage_report(text: str, now: Optional[datetime] = None) -> Tuple[Dict[str, Dict[str, Any]], str]:
    """`agy -p /usage`'s report - its weekly and five-hour limits and its credits - read BY ITS WORDS, its layout not
    being documented: a line naming a window ("Weekly limit", "5-hour limit", "session") and a share ("42% used",
    "58% left", "120 / 500"), on the same line or the next, and when it resets ("resets Mon 12:00am", "resets in 2h 5m");
    "reached" or "exhausted" said of it - full. ({"5h" / "7d": {"share", "resets", "status"}}, the credits line.)"""
    from ..usage_budget import _reset_after, _reset_time
    now = now or datetime.now(timezone.utc)
    windows: Dict[str, Dict[str, Any]] = {}
    credits = ""
    current = ""
    # Each line, and each part of one ("5-hour: 10% · Weekly: 40%"): a part names its window, or speaks of the last named.
    parts = [part for raw in _plain(str(text or "")).splitlines()
             for part in re.split(r"\s+[·|;]\s+|\s{3,}|\t", raw)]
    for raw in parts:
        line = " ".join(raw.split())
        lowered = line.lower()
        if not lowered:
            continue
        if "credit" in lowered and not credits:
            credits = line[:200]
        named = ("7d" if re.search(r"week|7-day|7 day|seven-day|\b7d\b", lowered) else
                 "5h" if re.search(r"5-hour|five-hour|5 hour|\b5h\b|session", lowered) else "")
        if named:
            current = named
        if not current:
            continue
        share: Optional[float] = None
        percent = re.search(r"(\d+(?:\.\d+)?)\s*%", line)
        fraction = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(?:/|of)\s*(\d[\d,]*(?:\.\d+)?)", line)
        left = bool(re.search(r"\b(left|remaining|available)\b", lowered)) and "used" not in lowered
        if percent:
            share = float(percent.group(1)) / 100.0
        elif fraction:
            whole = float(fraction.group(2).replace(",", ""))
            share = float(fraction.group(1).replace(",", "")) / whole if whole > 0 else None
        if share is not None and left:
            share = 1.0 - share
        one = windows.setdefault(current, {"share": None, "resets": None, "status": ""})
        if share is not None:
            one["share"] = max(0.0, min(1.0, share))
        if "reset" in lowered:
            after = lowered.split("reset", 1)[1]
            at = _reset_after(after, now) or _reset_time(after.split("s", 1)[1] if after.startswith("s") else after,
                                                         now)
            if at is not None:
                one["resets"] = at.timestamp()
        if re.search(r"\b(reached|exhausted|exceeded|used up)\b", lowered):
            one["status"] = "rejected"
            if one["share"] is None:
                one["share"] = 1.0
    return {key: one for key, one in windows.items() if one["share"] is not None}, credits


# -- the provider ----------------------------------------------------------------------------------------------------
class AntigravityProvider(ModelProvider):
    provider_id = PROVIDER_ID
    display_name = "Google Antigravity"
    kind = "client"

    def __init__(self, credentials: Any = None, workspace: Any = None,
                 timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS, data_dir: Any = None) -> None:
        self.credentials = credentials
        #: Never used to run it (the application sets every client's): agy runs in a folder of its own (`_folder`).
        self.workspace = workspace
        self.data_dir = data_dir
        self.timeout_seconds = timeout_seconds
        self._usage = UsageSnapshot()
        self._status: Optional[Dict[str, Any]] = None
        self._status_at = 0.0
        self._models: Optional[List[ModelDescriptor]] = None
        self._said: Dict[str, Any] = {}
        self._fresh = False
        self._lock = threading.RLock()
        self._login: Optional["AgyLogin"] = None
        #: Options this agy refused ("--sandbox"): left out from then on.
        self._refused: set = set()
        self._plan_read_at = 0.0
        self._plan_reading = False
        #: A WORK SESSION'S CONVERSATIONS, by its key (`_session_turn`): which agy conversation, and how much of the
        #: run's messages it has heard.
        self._sessions: Dict[str, Dict[str, Any]] = {}
        #: Why this agy is given the agent's tools as text, not over MCP - "" while they are served (`_session_turn`).
        self._native_refused = ""

    # -- finding it ------------------------------------------------------------------------------------------------
    def _changed(self, what: str, value: Any) -> bool:
        if self._said.get(what, object()) == value:
            return False
        self._said[what] = value
        return True

    def executable(self) -> Optional[str]:
        from ...platform_layer.programs import find_program_where
        found, how = find_program_where(CLI_NAME, extra=cli_places(), fresh=self._fresh)
        self._fresh = False
        if self._changed("found", (found, how)):
            if found:
                log.info("Google Antigravity's agy found: %s (on %s)", found, how)
            else:
                log.info("Google Antigravity's agy not found: not on PATH, nor in %s", ", ".join(cli_places()))
        return found

    def _base(self, cli: str) -> List[str]:
        """How agy is started: itself."""
        return [cli]

    def forget(self) -> None:
        """Everything kept of it let go, as a restart would: looked for again, asked again."""
        with self._lock:
            self._status, self._status_at = None, 0.0
            self._said, self._fresh, self._refused = {}, True, set()
            # Asked again whether it calls the agent's server (a rule the user has added since, a newer agy).
            self._native_refused = ""

    def _folder(self) -> str:
        """ITS OWN EMPTY FOLDER to run in - never the user's, the workspace or the application's source: what its own
        file tools see there is nothing."""
        base = Path(self.data_dir) / "clients" / PROVIDER_ID if self.data_dir else \
            Path(tempfile.gettempdir()) / "pa-antigravity"
        folder = base / "run"
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            folder = Path(tempfile.mkdtemp(prefix="pa-antigravity-"))
        # Whatever a call before wrote of its workspace's own settings (hooks, MCP servers, plugins - accept-edits
        # approves its edits there) never read by the next.
        shutil.rmtree(folder / ".agents", ignore_errors=True)
        return str(folder)

    @staticmethod
    def _env() -> Dict[str, str]:
        # Its self-updater off for what this application starts (the docs' AGY_CLI_DISABLE_AUTO_UPDATE).
        return dict(os.environ, AGY_CLI_DISABLE_AUTO_UPDATE="true")

    def _run(self, cli: str, args: List[str], timeout: float = STATUS_TIMEOUT_SECONDS) -> subprocess.CompletedProcess:
        return children.run(self._base(cli) + list(args), capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=timeout, stdin=subprocess.DEVNULL, cwd=self._folder(),
                            env=self._env(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                            if sys.platform.startswith("win") else 0)

    # -- signed in? ------------------------------------------------------------------------------------------------
    def _probe(self, force: bool = False) -> Dict[str, Any]:
        """WHETHER IT IS SIGNED IN - asked of `agy models`, which needs a session and asks no model anything; its list
        kept as the model list. {"logged_in": bool, "detail"} or {UNREACHABLE: why}; {} when it is not installed."""
        now = time.time()
        with self._lock:
            known = self._status
            if not force and known is not None and now - self._status_at < (
                    SIGNED_IN_FOR if known.get("logged_in") else SIGNED_OUT_FOR):
                return known
        cli = self.executable()
        said: Dict[str, Any]
        if not cli:
            said = {}
        else:
            try:
                done = self._run(cli, ["models"])
            except subprocess.TimeoutExpired:
                said = {UNREACHABLE: f"agy did not answer within {STATUS_TIMEOUT_SECONDS:.0f}s"}
            except (OSError, subprocess.SubprocessError) as exc:
                said = {UNREACHABLE: f"agy could not be run ({exc})"}
            else:
                said = self._read_probe(done)
        self._set_status(said)
        return said

    def _read_probe(self, done: subprocess.CompletedProcess) -> Dict[str, Any]:
        text = ((done.stdout or "") + "\n" + (done.stderr or "")).strip()
        models = parse_models(done.stdout or "") if done.returncode == 0 else []
        if models:
            self._keep_models(models)
            return {"logged_in": True, "detail": f"{len(models)} models listed"}
        verdict = translate(text)
        if verdict.state is AvailabilityState.AUTHENTICATION_REQUIRED:
            return {"logged_in": False, "detail": _tail(text)}
        if done.returncode == 0:
            # It answered, with nothing that reads as a list: a session it has, and a list this could not read.
            return {"logged_in": True, "detail": "signed in; its model list could not be read"}
        return {UNREACHABLE: _tail(text) or f"agy exited with code {done.returncode}"}

    def _set_status(self, said: Dict[str, Any]) -> None:
        with self._lock:
            self._status, self._status_at = said, time.time()
        state = "signed in" if said.get("logged_in") else "unreachable" if said.get(UNREACHABLE) else \
            "not installed" if not said else "signed out"
        if self._changed("sign-in", state):
            (log.info if state in ("signed in", "not installed") else log.warning)(
                "Google Antigravity: %s%s", state, f" ({str(said.get(UNREACHABLE) or said.get('detail') or '')[:200]})"
                if state != "not installed" else "")

    # -- its models ------------------------------------------------------------------------------------------------
    def _cache_path(self) -> Optional[Path]:
        return Path(self.data_dir) / "clients" / PROVIDER_ID / "models.json" if self.data_dir else None

    def _keep_models(self, models: List[ModelDescriptor]) -> None:
        listed = [MODELS[0]] + [one for one in models if one.id != "default"]
        with self._lock:
            self._models = listed
        path = self._cache_path()
        if path is not None:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"at": time.time(), "models": [
                    {"id": one.id, "display_name": one.display_name} for one in listed]}), encoding="utf-8")
            except OSError:
                log.debug("Antigravity's model list could not be kept", exc_info=True)

    def list_models(self) -> List[ModelDescriptor]:
        """As agy last listed them - kept from its probe, and over a restart in a file of the app's own - never by
        starting agy (Settings refreshes on a timer): "Refresh models" asks it now (`refresh_models`)."""
        with self._lock:
            if self._models:
                return list(self._models)
        path = self._cache_path()
        if path is not None:
            try:
                rows = json.loads(path.read_text(encoding="utf-8")).get("models") or []
                listed = [ModelDescriptor(str(row["id"]), str(row.get("display_name") or row["id"]))
                          for row in rows if isinstance(row, dict) and row.get("id")]
                if len(listed) > 1:
                    with self._lock:
                        self._models = listed
                    return list(listed)
            except (OSError, ValueError, AttributeError):
                pass
        return list(MODELS)

    def refresh_models(self) -> List[ModelDescriptor]:
        """`agy models`, now - and only when asked (the "Refresh models" button)."""
        self.forget()
        if not self.executable():
            raise RuntimeError("Google Antigravity's agy is not installed on this computer.")
        said = self._probe(force=True)
        if said.get(UNREACHABLE):
            raise RuntimeError(f"agy could not list its models: {said[UNREACHABLE]}")
        if not said.get("logged_in"):
            raise RuntimeError("agy is not signed in: sign in first, then its models are listed.")
        return self.list_models()

    def accepts_model_id(self, model: str) -> bool:
        """Any slug-shaped id: its list is a cache of agy's, which knows a new model first; agy answers for it."""
        return model == "default" or bool(re.fullmatch(r"[a-z0-9][a-z0-9._-]*", str(model or "")))

    def reasoning_options(self, model: str) -> Dict[str, Any]:
        return {"efforts": ["default", *EFFORTS], "model_default": None}

    def small_model_for(self, model_id: str) -> str:
        """ITS SMALL MODEL, PICKED FROM WHAT IT LISTS (the user, 2026-11-23: "要注意要有对应的小模型"): a fast one - "flash"
        (or "lite") in its name - of the same version as the model where there is one, else the newest; of those the
        least thinking its name says (low, then medium). Never a name written here, which may be gone: none listed, the
        model itself."""
        listed = self.list_models()
        if listed == MODELS:                       # agy has listed nothing yet: the picker's hints are not its list
            return model_id
        fast = [one.id for one in listed
                if one.id != "default" and re.search(r"flash|lite", one.id)]
        if not fast:
            return model_id
        version = re.search(r"\d+(?:\.\d+)*", str(model_id or ""))

        def rank(slug: str) -> Tuple[int, Tuple[float, ...], int, int]:
            found = re.search(r"\d+(?:\.\d+)*", slug)
            number = tuple(float(part) for part in found.group(0).split(".")) if found else (0.0,)
            same = 0 if version and found and found.group(0) == version.group(0) else 1
            effort = next((n for n, word in enumerate(("low", "medium", "high")) if slug.endswith("-" + word)), 3)
            lite = 1 if "lite" in slug else 0
            return (same, tuple(-part for part in number), effort, lite)
        return sorted(fast, key=rank)[0]

    # -- sign-in ---------------------------------------------------------------------------------------------------
    def get_auth_methods(self) -> List[AuthMethod]:
        return [AuthMethod.ACCOUNT_LOGIN]

    def describe_auth_methods(self) -> List[AuthMethodInfo]:
        if self.executable():
            return [AuthMethodInfo(AuthMethod.ACCOUNT_LOGIN)]
        return [AuthMethodInfo(AuthMethod.ACCOUNT_LOGIN, available=False,
                               reason="Google Antigravity's agy is not installed on this computer",
                               remedy=f"Install it with its official command: {install_command()}",
                               remedy_url=DOCS_URL)]

    def desktop_app(self) -> Dict[str, Any]:
        return find_desktop_app()

    def get_auth_status(self) -> AuthStatus:
        app = self.desktop_app()
        if not self.executable():
            return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.ACCOUNT_LOGIN,
                              detail=("The Antigravity app is installed, but its agy CLI is not - install agy to use "
                                      "it here" if app["found"] else
                                      "Google Antigravity's agy is not installed on this computer"))
        said = self._probe()
        if said.get("logged_in"):
            return AuthStatus(CredentialState.AUTHENTICATED, AuthMethod.ACCOUNT_LOGIN,
                              detail=("Signed in through the Antigravity app - the agy CLI uses it" if app["found"]
                                      else "signed in to agy; this application stores no credential"))
        if said.get(UNREACHABLE):
            return AuthStatus(CredentialState.ERROR, AuthMethod.ACCOUNT_LOGIN,
                              detail=f"could not ask agy whether it is signed in: {said[UNREACHABLE]}. "
                                     "It will still be tried.")
        return AuthStatus(CredentialState.AUTHENTICATION_REQUIRED, AuthMethod.ACCOUNT_LOGIN,
                          detail=("agy is not signed in: sign in in the Antigravity app, or press Sign in"
                                  if app["found"] else "agy is not signed in: press Sign in"))

    def authenticate(self, config: Dict[str, Any]) -> AuthStatus:
        status = self.get_auth_status()
        if status.state in (CredentialState.AUTHENTICATED, CredentialState.NOT_CONFIGURED):
            return status
        said = self.start_account_login(open_browser=True)
        if said.get("state") == LoginState.COMPLETED:
            return self.get_auth_status()
        if said.get("finished"):
            return AuthStatus(CredentialState.ERROR, AuthMethod.ACCOUNT_LOGIN, detail=said.get("detail"))
        return AuthStatus(CredentialState.AUTHENTICATING, AuthMethod.ACCOUNT_LOGIN, detail=said.get("detail"))

    def start_account_login(self, open_browser: bool = True) -> Dict[str, Any]:
        with self._lock:
            session = self._login
            if session is not None and not session.describe()["finished"]:
                return session.describe()
            session = self._login = AgyLogin(self)
        return session.start(open_browser=open_browser)

    def submit_account_login_code(self, code: str) -> Dict[str, Any]:
        session = self._login
        if session is None:
            return dict(_IDLE, detail="no sign-in is in progress")
        return session.submit_code(code)

    def account_login_status(self) -> Dict[str, Any]:
        return self._login.describe() if self._login is not None else dict(_IDLE)

    def cancel_account_login(self) -> Dict[str, Any]:
        return self._login.cancel() if self._login is not None else dict(_IDLE)

    def account_login_tools(self) -> List[Dict[str, Any]]:
        installed = bool(self.executable())
        return [{"key": PROVIDER_ID, "tool": "agy", "executable": CLI_NAME, "installed": installed,
                 "usable": installed, "needs_terminal": True, "returns_token": False,
                 "yields_api_credential": True, "install_url": DOCS_URL, "account_note": ACCOUNT_NOTE}]

    def logout(self) -> AuthStatus:
        """SIGNED OUT WITH agy's OWN /logout (typed into it, in a terminal this application owns) - which signs out the
        Antigravity app too: they share one sign-in."""
        cli = self.executable()
        if not cli:
            return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.ACCOUNT_LOGIN,
                              detail="Google Antigravity's agy is not installed on this computer")
        if not self._probe(force=True).get("logged_in"):
            return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.ACCOUNT_LOGIN, detail="agy is not signed in")
        said = _typed_into(self, cli, "/logout", ("signed out", "logged out", "log out", "sign out", "goodbye"))
        after = self._probe(force=True)
        if after.get("logged_in"):
            return AuthStatus(CredentialState.AUTHENTICATED, AuthMethod.ACCOUNT_LOGIN,
                              detail=f"agy is still signed in: /logout did not sign it out. {said}".strip())
        return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.ACCOUNT_LOGIN,
                          detail="signed out of Google Antigravity - the agy CLI and the Antigravity app")

    # -- a call ----------------------------------------------------------------------------------------------------
    def check_availability(self, model: str) -> ModelAvailability:
        now = datetime.now(timezone.utc)
        if not self.executable():
            return ModelAvailability(False, AvailabilityState.PROVIDER_UNAVAILABLE, checked_at=now,
                                     reason="Google Antigravity's agy is not installed on this computer",
                                     failure_class=FailureClass.USER_ACTION_REQUIRED)
        said = self._probe()
        if said.get(UNREACHABLE):
            return ModelAvailability(True, AvailabilityState.AVAILABLE, checked_at=now,
                                     reason=f"whether agy is signed in could not be checked: {said[UNREACHABLE]}",
                                     failure_class=FailureClass.TEMPORARY)
        if not said.get("logged_in"):
            return ModelAvailability(False, AvailabilityState.AUTHENTICATION_REQUIRED, checked_at=now,
                                     reason="Google Antigravity is not signed in: sign in in Settings > General > "
                                            "Models, or in the Antigravity app",
                                     failure_class=FailureClass.USER_ACTION_REQUIRED)
        return ModelAvailability(True, AvailabilityState.AVAILABLE, authentication_valid=True, checked_at=now,
                                 failure_class=FailureClass.TEMPORARY)

    def _system(self, request: ModelRequest, native: bool = False) -> str:
        pieces = [request.system] if request.system else []
        if request.tools and native:
            # The agent's tools, served over MCP (`_session_turn`): it calls them as tools.
            pieces.append(NATIVE_TOOLS)
        elif request.tools:
            # The agent's tools, as text (local_tools): the caller runs what it calls.
            pieces.append(TOOL_PROTOCOL.format(tools=describe_tools(request.tools)))
        return "\n\n".join(piece for piece in pieces if piece)

    @staticmethod
    def _lines(messages: List[Dict[str, Any]]) -> List[str]:
        """The conversation, as words: each message by its speaker, a tool's result labelled as one."""
        from ..vision import text_of
        parts: List[str] = []
        for message in messages:
            content = message.get("content")
            if isinstance(content, list):
                results = tool_results(content)
                if results is not None:
                    parts.append(results)
                    continue
                content = text_of(content)
            role = str(message.get("role", "user"))
            speaker = {"user": "User", "assistant": "Assistant"}.get(role, role.title())
            parts.append(f"{speaker}: {content}")
        return parts

    def _prompt(self, request: ModelRequest, native: bool = False) -> str:
        """The system text at the head of the prompt - agy has no flag for it - then the conversation."""
        parts: List[str] = []
        system = self._system(request, native=native)
        if system:
            parts.append(f"System instructions:\n{system}")
        parts += self._lines(request.messages)
        parts.append("Assistant:")
        return "\n\n".join(parts)

    def _flags(self, request: ModelRequest, model: str) -> List[str]:
        """Every call's options: its model, its effort, its mode, its sandbox. ValueError: an effort it does not take."""
        flags: List[str] = []
        if model and model != "default":
            flags += ["--model", model]
        effort = request.reasoning_effort
        if effort and effort != "default":
            if effort not in EFFORTS:
                raise ValueError(f"Google Antigravity takes the reasoning efforts {', '.join(EFFORTS)}, "
                                 f"not {effort!r}. Choose another in Settings > General > Models.")
            flags += ["--effort", effort]
        flags += list(MODE)
        flags += [one for one in OPTIONAL_FLAGS if one not in self._refused]
        return flags

    def _command(self, cli: str, request: ModelRequest, model: str, prompt: str,
                 stream: bool = False) -> Tuple[List[str], Optional[str]]:
        """The command, and what goes on its standard input (None: nothing)."""
        flags = self._flags(request, model)
        if len(prompt) <= ARG_MOST:
            return self._base(cli) + ["-p", prompt, "--output-format", "stream-json" if stream else "json",
                                      *flags], None
        line = json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False)
        return self._base(cli) + ["--input-format", "stream-json", "--output-format", "stream-json", *flags], line + "\n"

    def _refused_flag(self, command: List[str], stderr: str) -> str:
        """An option of OPTIONAL_FLAGS this agy said it does not know - "" when none."""
        for one in OPTIONAL_FLAGS:
            if one in command and one not in self._refused and re.search(
                    r"(unknown|unrecognized|invalid)\s+(flag|option|argument).{0,40}" + re.escape(one.lstrip("-")),
                    stderr, re.I):
                return one
        return ""

    @staticmethod
    def _mode_refused(command: List[str], stderr: str, returncode: int) -> None:
        """AN agy THAT DOES NOT TAKE ITS MODE is not run without it (the user, 2026-11-24: never its auto mode unless
        confined) - left out, headless would take auto where it is available."""
        if returncode == 0 or MODE[0] not in command or not re.search(
                r"(unknown|unrecognized|invalid)\s+(flag|option|argument|value|mode).{0,40}(\bmode\b|accept-edits)",
                stderr, re.I):
            return
        message = ("this agy does not take --mode accept-edits, and it is never run in its auto mode instead: update "
                   f"agy ({_tail(stderr)})")
        log.warning("Google Antigravity: %s", message)
        raise ModelInvocationError(message, ModelAvailability(
            False, AvailabilityState.PROVIDER_UNAVAILABLE, reason=f"Google Antigravity: {message}",
            failure_class=FailureClass.USER_ACTION_REQUIRED))

    def _fail(self, detail: str, status: str, returncode: int) -> None:
        """A call that did not answer: raised as the app's states - a limit closes its room, not signed in said."""
        verdict = translate(detail, status or "ERROR")
        if verdict.state is AvailabilityState.AUTHENTICATION_REQUIRED:
            self._set_status({"logged_in": False, "detail": detail[:200]})
        elif verdict.state is AvailabilityState.RATE_LIMITED:
            from .. import usage_budget
            usage_budget.seen_limit_hit(detail, provider=PROVIDER_ID)
            self._read_plan_later(force=True)
        if self._changed("call", verdict.reason):
            log.warning("Google Antigravity call failed (%s, exit %s): %s", status or "no envelope",
                        returncode, str(verdict.reason or "")[:300])
        raise ModelInvocationError(verdict.reason or "Google Antigravity failed", verdict)

    def _answered(self, usage: ModelUsage) -> None:
        """A call answered: said once, its usage counted, its plan read again later."""
        if not (self._status or {}).get("logged_in"):
            self._set_status({"logged_in": True, "detail": "it answered"})
        if self._changed("call", "answered"):
            log.info("Google Antigravity calls answer")
        self._usage = UsageSnapshot(request_count=self._usage.request_count + 1,
                                    input_tokens=self._usage.input_tokens + usage.input_tokens,
                                    output_tokens=self._usage.output_tokens + usage.output_tokens,
                                    total_tokens=self._usage.total_tokens + usage.total_tokens)
        self._read_plan_later()

    def invoke(self, request: ModelRequest, model: str) -> ModelResponse:
        cli = self.executable()
        if not cli:
            verdict = self.check_availability(model)
            raise ModelInvocationError(verdict.reason or "Google Antigravity is unavailable", verdict)
        try:
            self._flags(request, model)
        except ValueError as exc:
            raise ModelInvocationError(str(exc), ModelAvailability(
                False, AvailabilityState.MODEL_UNAVAILABLE, reason=str(exc),
                failure_class=FailureClass.USER_ACTION_REQUIRED)) from exc
        # A WORK SESSION'S TURN (the user, 2026-11-24): the agent's tools over MCP, its conversation carried on - only
        # first on the list and signed in, and while this agy calls the agent's server (`_serves`).
        if not self._serves(request):
            from .mcp_bridge import ToolBridge
            try:
                with ToolBridge(request.tools, request.tool_runner) as bridge:
                    return self._session_turn(request, model, cli, bridge)
            except _NotServed as exc:
                self._native_refused = str(exc)
                log.warning("Google Antigravity is given the agent's tools as text from now on: %s. To have them "
                            "served to it, allow %s in permissions.allow of ~/.gemini/antigravity-cli/settings.json - "
                            "Settings > Models has a button for it -, then press Refresh models.", exc, ALLOW_RULE)
        return self._invoke_text(request, model, cli)

    def _invoke_text(self, request: ModelRequest, model: str, cli: str) -> ModelResponse:
        """A CALL AS TEXT: the agent's tools, if any, described in the prompt - the caller runs what it calls."""
        prompt = self._prompt(request)
        command, given = self._command(cli, request, model, prompt)
        cwd = self._folder()
        request.emit_debug("provider_request", {"provider": self.provider_id, "model": model,
                                                "command": command, "input": prompt, "cwd": cwd})
        started = time.monotonic()

        def watch() -> Optional[str]:
            if callable(request.cancelled) and request.cancelled():
                return "cancelled"
            if time.monotonic() - started > self.timeout_seconds:
                return f"did not answer within {int(self.timeout_seconds)}s"
            return None
        try:
            done = children.run(command, input=given, text=True, encoding="utf-8", errors="replace", cwd=cwd,
                                env=self._env(), watch=watch,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                                if sys.platform.startswith("win") else 0)
        except children.Ended as exc:
            cancelled = exc.reason == "cancelled"
            message = "the call was ended: the run was stopped" if cancelled else f"Google Antigravity {exc.reason}"
            raise ModelInvocationError(message, ModelAvailability(
                False, AvailabilityState.UNKNOWN_ERROR if cancelled else AvailabilityState.PROVIDER_UNAVAILABLE,
                reason=message, failure_class=FailureClass.UNKNOWN if cancelled else FailureClass.TEMPORARY)) from exc
        except OSError as exc:
            message = f"could not run agy: {exc}"
            raise ModelInvocationError(message, ModelAvailability(
                False, AvailabilityState.PROVIDER_UNAVAILABLE, reason=message,
                failure_class=FailureClass.USER_ACTION_REQUIRED)) from exc
        stderr = (done.stderr or "").strip()
        refused = self._refused_flag(command, stderr) if done.returncode != 0 else ""
        if refused:
            # An agy without this option: asked again without it, from now on.
            log.info("this agy refused %s; its calls go without it", refused)
            self._refused.add(refused)
            return self._invoke_text(request, model, cli)
        self._mode_refused(command, stderr, done.returncode)
        envelope = parse_envelope(done.stdout) if given is None else parse_stream(done.stdout)
        status = str((envelope or {}).get("status") or "").upper()
        if envelope is None or status != "SUCCESS":
            detail = str((envelope or {}).get("error") or "") or stderr or (done.stdout or "").strip() \
                or f"agy exited with code {done.returncode}"
            self._fail(detail, status, done.returncode)
        if stderr and self._changed("soft-denied", stderr[:200]):
            # A tool action of its own it was not allowed: soft-denied, the run went on (exit 0, a notice).
            log.info("Google Antigravity said beside its answer: %s", stderr[:300])
        text = str(envelope.get("response") or "")
        if not text.strip():
            verdict = ModelAvailability(False, AvailabilityState.UNKNOWN_ERROR,
                                        reason="Google Antigravity returned no answer", failure_class=FailureClass.UNKNOWN)
            raise ModelInvocationError(verdict.reason, verdict)
        usage = usage_of(envelope.get("usage"))
        tool_calls = leading_tool_call(text, request, PROVIDER_ID)
        self._answered(usage)
        return ModelResponse(text="" if tool_calls else text, tool_calls=tool_calls, usage=usage,
                             stop_reason="end_turn",
                             raw_content=as_written(text, tool_calls), model=model, provider=self.provider_id)

    # -- a work session's turn (the user, 2026-11-24: "Making Antigravity able to run work sessions") ------------------
    def confined(self, model: str = "default") -> Tuple[bool, str]:
        """WHETHER ITS READING IS CONFINED (models/manager.READS_UNCONFINED): never - see NOT_CONFINED. A call whose
        reading must stay sealed (a way or a try of the Work debugger) is never given to it."""
        return False, NOT_CONFINED

    def _serves(self, request: ModelRequest) -> str:
        """Why this call's tools are NOT served to agy over MCP - "" when they are: the agent's tools run by the agent
        during the call (`ModelRequest.tool_runner`), agy first on the list (models/manager.py says when it was passed
        the call), signed in by its probe, and not found to refuse the agent's server."""
        if not request.tools or not callable(request.tool_runner):
            return "no tools of the agent's in this call"
        if (request.metadata or {}).get("passed_on"):
            return "not first on the list of models"
        if self._native_refused:
            return self._native_refused
        if not self._probe().get("logged_in"):
            return "not known to be signed in"
        return ""

    def _workspace(self, key: str) -> Tuple[Path, bool]:
        """ITS WORKSPACE FOR A TURN - a folder of its own, never the run's: one per work session (`key`), kept for its
        conversation; else one for this call, removed after it (True). EMPTIED before each turn (`_empty`)."""
        base = Path(self.data_dir) / "clients" / PROVIDER_ID if self.data_dir else \
            Path(tempfile.gettempdir()) / "pa-antigravity"
        if key:
            folder = base / "sessions" / hashlib.sha256(key.encode("utf-8")).hexdigest()[:20]
            if not folder.exists():
                _prune(folder.parent)
        else:
            folder = base / "calls" / secrets.token_hex(8)
        folder.mkdir(parents=True, exist_ok=True)
        _empty(folder)
        return folder, not key

    @staticmethod
    def _mcp_config(bridge: Any) -> Dict[str, Any]:
        """The workspace's MCP config (docs/mcp): the agent's server and only its tools, each listed at once (eager),
        no time limit of agy's on a tool - the agent's may wait for the user; the agent ends a call that falls silent."""
        names = list(bridge.tools)
        return {"mcpServers": {SERVER_NAME: {"serverUrl": bridge.url, "timeoutSeconds": -1, "enabledTools": names,
                                             "tools": {name: {"eager": True} for name in names}}}}

    def _session_turn(self, request: ModelRequest, model: str, cli: str, bridge: Any,
                      again: bool = False) -> ModelResponse:
        """ONE TURN WITH THE AGENT'S TOOLS SERVED OVER MCP, its conversation carried on where the call is a work
        session's (`ModelRequest.live`'s key): each turn only what the run said since the turn before - begun again
        when the run's earlier messages changed, its model or effort did, or it holds past the session's window.
        _NotServed: the agent's tools were not served to it - the caller asks again as text."""
        live = request.live if isinstance(request.live, dict) else {}
        key = str(live.get("key") or "")
        messages = list(request.messages)
        effort = str(request.reasoning_effort or "")
        with self._lock:
            state = dict(self._sessions.get(key) or {}) if key else {}
        window = int(live.get("window") or 0)
        heard = int(state.get("heard") or 0)
        # THE LIVE CHAT (2026-11-29): carried on by what it heard (agent/core/live_chat.py), not by the messages.
        chat = isinstance(live.get("opening"), str) and bool(key)
        if chat:
            chat_print = _fingerprint([model, effort, self._system(request, native=True),
                                       [[one.name, str(one.description or ""), one.input_schema or {}]
                                        for one in request.tools or []]])
            record = live.get("resume") if isinstance(live.get("resume"), dict) and not again else None
            if not state and record and record.get("provider") == PROVIDER_ID and record.get("id"):
                state = {"conversation": str(record["id"]), "chat_print": record.get("fingerprint"),
                         "chars": int(record.get("held") or 0), "opening": int(record.get("opening") or 0),
                         "turns": int(record.get("turns") or 0), "at": float(record.get("at") or 0)}
            going_on = bool(state.get("conversation")) and state.get("chat_print") == chat_print and not again \
                and time.time() - float(state.get("at") or 0) < LIVE_IDLE_SECONDS \
                and not (window and int(state.get("chars") or 0) > max(window, int(state.get("opening") or 0)
                                                                         + window // 4))
            if state.get("conversation") and not going_on:
                _forget_conversation(str(state["conversation"]))
        else:
            going_on = bool(state.get("conversation")) and state.get("model") == model \
                and state.get("effort") == effort and len(messages) > heard >= 1 \
                and str(messages[heard - 1].get("role")) == "assistant" \
                and _fingerprint(messages[:heard - 1]) == state.get("print") \
                and not (window and int(state.get("chars") or 0) >= window)
        if chat:
            from ..vision import text_of
            said = live.get("message")
            said = said if isinstance(said, str) else text_of(said)
            if going_on:
                prompt = str(live.get("since") or "") + said
            else:
                state = {}
                system = self._system(request, native=True)
                prompt = (f"System instructions:\n{system}\n\n" if system else "") + str(live["opening"]) + said
            told = live.get("on_given")
            if callable(told):
                try:
                    told(not going_on)
                except Exception:
                    log.debug("the live chat could not be told what was given", exc_info=True)
        elif going_on:
            # Only what is new: its own answer it holds; the system text and what came before, it has.
            new = messages[heard:]
            prompt = str(new[0].get("content")) if len(new) == 1 and new[0].get("role") == "user" \
                and isinstance(new[0].get("content"), str) else "\n\n".join(self._lines(new))
        else:
            state = {}
            prompt = self._prompt(request, native=True)
        command, given = self._command(cli, request, model, prompt, stream=True)
        if going_on:
            command += ["--conversation", str(state["conversation"])]
        folder, once = self._workspace(key)
        stream = _AgyStream(request, bridge, self.timeout_seconds)
        started = time.monotonic()
        try:
            config = folder / ".agents" / "mcp_config.json"
            config.parent.mkdir(parents=True, exist_ok=True)
            config.write_text(json.dumps(self._mcp_config(bridge)), encoding="utf-8")
            request.emit_debug("provider_request", {"provider": self.provider_id, "model": model, "command": command,
                                                    "input": prompt, "cwd": str(folder),
                                                    "conversation": state.get("conversation") or None})
            done = children.run(command, input=given, text=True, encoding="utf-8", errors="replace", cwd=str(folder),
                                env=self._env(), on_line=stream.line, watch=stream.watch,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                                if sys.platform.startswith("win") else 0)
        except children.Ended as exc:
            if stream.end_why.startswith(NOT_SERVED):
                raise _NotServed(stream.end_why) from exc
            if stream.end_why.startswith(UNSAFE):
                log.warning("Google Antigravity refused for a work session's turn: %s", stream.end_why)
                raise ModelInvocationError(stream.end_why, ModelAvailability(
                    False, AvailabilityState.PERMISSION_DENIED, reason=f"Google Antigravity: {stream.end_why}",
                    failure_class=FailureClass.USER_ACTION_REQUIRED)) from exc
            cancelled = exc.reason == "cancelled"
            message = "the call was ended: the run was stopped" if cancelled else f"Google Antigravity {exc.reason}"
            raise ModelInvocationError(message, ModelAvailability(
                False, AvailabilityState.UNKNOWN_ERROR if cancelled else AvailabilityState.PROVIDER_UNAVAILABLE,
                reason=message, failure_class=FailureClass.UNKNOWN if cancelled else FailureClass.TEMPORARY)) from exc
        except OSError as exc:
            message = f"could not run agy: {exc}"
            raise ModelInvocationError(message, ModelAvailability(
                False, AvailabilityState.PROVIDER_UNAVAILABLE, reason=message,
                failure_class=FailureClass.USER_ACTION_REQUIRED)) from exc
        finally:
            if once:
                shutil.rmtree(folder, ignore_errors=True)
        if stream.end_why.startswith(UNSAFE):
            # A SHORT TURN DONE BEFORE IT COULD BE ENDED: what its start said of its permissions holds all the same -
            # never taken as an answer.
            log.warning("Google Antigravity refused for a work session's turn: %s", stream.end_why)
            raise ModelInvocationError(stream.end_why, ModelAvailability(
                False, AvailabilityState.PERMISSION_DENIED, reason=f"Google Antigravity: {stream.end_why}",
                failure_class=FailureClass.USER_ACTION_REQUIRED))
        stderr = (done.stderr or "").strip()
        refused = self._refused_flag(command, stderr) if done.returncode != 0 else ""
        if refused:
            log.info("this agy refused %s; its calls go without it", refused)
            self._refused.add(refused)
            return self._session_turn(request, model, cli, bridge, again)
        self._mode_refused(command, stderr, done.returncode)
        envelope = parse_stream(done.stdout)
        status = str((envelope or {}).get("status") or "").upper()
        if envelope is None or status != "SUCCESS":
            detail = str((envelope or {}).get("error") or "") or stderr or (done.stdout or "").strip() \
                or f"agy exited with code {done.returncode}"
            if going_on and not again and re.search(r"conversation", detail, re.I) and re.search(
                    r"not found|unknown|invalid|no such|does not exist|expired", detail, re.I):
                # Its conversation gone (removed in its app, say): begun again from the run's messages.
                log.info("Google Antigravity's conversation for a work session is gone (%s); begun again",
                         detail[:200])
                with self._lock:
                    self._sessions.pop(key, None)
                return self._session_turn(request, model, cli, bridge, again=True)
            self._fail(detail, status, done.returncode)
        denied = stream.denied or _server_denied(stderr)
        if denied:
            raise _NotServed(f"{NOT_SERVED}: {denied}")
        if stderr and self._changed("soft-denied", stderr[:200]):
            log.info("Google Antigravity said beside its answer: %s", stderr[:300])
        text = str(envelope.get("response") or "")
        if not text.strip():
            verdict = ModelAvailability(False, AvailabilityState.UNKNOWN_ERROR,
                                        reason="Google Antigravity returned no answer", failure_class=FailureClass.UNKNOWN)
            raise ModelInvocationError(verdict.reason, verdict)
        raw = dict(envelope.get("usage") or {}) if isinstance(envelope.get("usage"), dict) else {}
        mine = raw
        try:
            lasted = float(envelope.get("duration_seconds") or 0)
        except (TypeError, ValueError):
            lasted = 0.0
        if going_on and state.get("raw") and lasted > time.monotonic() - started + CUMULATIVE_SLACK_SECONDS:
            # ITS FIGURES ARE THE CONVERSATION'S (longer than this process lasted): this turn's is what they grew by.
            mine = {name: max(0, _number(raw.get(name)) - _number(state["raw"].get(name))) for name in USAGE_KEYS}
        usage = usage_of(mine)
        conversation = str(envelope.get("conversation_id") or stream.conversation or "")
        turn = int(state.get("turns") or 0) + 1
        if key and conversation:
            with self._lock:
                self._sessions[key] = {"conversation": conversation, "heard": len(messages) + 1,
                                       "print": _fingerprint(messages), "model": model, "effort": effort,
                                       "chars": int(state.get("chars") or 0) + len(prompt) + len(text),
                                       "turns": turn, "raw": raw,
                                       **({"chat_print": chat_print, "at": time.time(),
                                           "opening": len(prompt) if not going_on else int(state.get("opening") or 0)}
                                          if chat else {})}
                for old in list(self._sessions)[:-64]:
                    self._sessions.pop(old, None)
                kept = dict(self._sessions[key])
            keep = live.get("on_session") if chat else None
            if callable(keep):
                try:
                    keep({"provider": PROVIDER_ID, "id": conversation, "fingerprint": chat_print,
                          "held": kept["chars"], "opening": kept["opening"], "turns": turn, "at": kept["at"]})
                except Exception:
                    log.debug("the live chat's conversation could not be kept", exc_info=True)
        self._answered(usage)
        tool_calls = leading_tool_call(text, request, PROVIDER_ID)
        return ModelResponse(text="" if tool_calls else text, tool_calls=tool_calls, usage=usage,
                             stop_reason="end_turn", raw_content=as_written(text, tool_calls), model=model,
                             provider=self.provider_id,
                             tool_exchanges=list(bridge.calls) + stream.own_steps(),
                             session={"antigravity": {"conversation": conversation, "fresh": not going_on,
                                                      "turn": turn, "steps": len(stream.steps)}})

    # -- its plan --------------------------------------------------------------------------------------------------
    def read_plan(self) -> Dict[str, Any]:
        """ITS PLAN, READ HEADLESS (the user, 2026-11-23: "token plan extraction"): `agy -p /usage`, which the CLI
        answers itself with a text report - its weekly and five-hour windows and its credits - told to the room kept
        for it (models/usage_budget.py seen_windows). {"windows", "credits", "read": the report could be read}."""
        from .. import usage_budget
        cli = self.executable()
        if not cli:
            return {"windows": {}, "credits": "", "read": False, "why": "agy is not installed"}
        self._plan_read_at = time.time()
        try:
            done = self._run(cli, ["-p", "/usage"], timeout=STATUS_TIMEOUT_SECONDS)
        except (OSError, subprocess.SubprocessError) as exc:
            return {"windows": {}, "credits": "", "read": False, "why": str(exc)[:200]}
        text = done.stdout or ""
        envelope = parse_envelope(text)
        if envelope is not None:
            text = str(envelope.get("response") or envelope.get("error") or "")
        windows, credits = parse_usage_report(text)
        if windows or credits:
            usage_budget.seen_windows(PROVIDER_ID, windows, credits=credits)
        elif self._changed("plan", "unread"):
            log.info("Google Antigravity's /usage could not be read: %s", _tail(text + " " + (done.stderr or "")))
        return {"windows": windows, "credits": credits, "read": bool(windows or credits)}

    def _read_plan_later(self, force: bool = False) -> None:
        """Its plan read again in the background after a call - at most every PLAN_READ_SECONDS - while the room is
        kept (an application with a budget)."""
        from .. import usage_budget
        if usage_budget.BUDGET is None or self._plan_reading:
            return
        if not force and time.time() - self._plan_read_at < PLAN_READ_SECONDS:
            return
        self._plan_reading = True
        self._plan_read_at = time.time()

        def read() -> None:
            try:
                self.read_plan()
            except Exception:                      # pragma: no cover - a look, never in the way
                log.debug("Antigravity's plan could not be read", exc_info=True)
            finally:
                self._plan_reading = False
        threading.Thread(target=read, name="antigravity-plan", daemon=True).start()

    def usage(self) -> UsageSnapshot:
        return self._usage

    def allow_agent_tools(self) -> Dict[str, Any]:
        """THE USER'S CLICK on "Allow the agent's tools in Antigravity" (the user, 2026-11-24: "是的，加个按钮") - the only
        caller of `add_allow_rule`. Added or already there: agy is asked again whether it serves the agent's tools at
        its next work session (what Refresh models' `forget` does for that), nothing else of it let go."""
        said = add_allow_rule()
        if said.get("ok"):
            with self._lock:
                self._native_refused = ""
        return said

    def capability_model(self) -> Dict[str, Any]:
        model = super().capability_model()
        cli = self.executable()
        with self._lock:
            known = dict(self._status or {})
        model.update({
            "runs_locally": True,
            "stores_no_credential": True,
            "note": "Answers come from Google Antigravity's agy CLI with its own sign-in - shared with the "
                    "Antigravity app. It runs in an empty folder of its own, with its sandbox.",
            # ITS WORK SESSIONS (the user, 2026-11-24): the agent's tools over MCP, or as text - and why.
            "work_sessions": {"tools_served": not self._native_refused, "why_not": self._native_refused,
                              "allow_rule": ALLOW_RULE, "reads_confined": False, "why_unconfined": NOT_CONFINED},
            # FOR SETTINGS > MODELS (the user, 2026-11-23): installed? signed in? through the desktop app? - and how
            # to install agy, to copy (never run from here).
            "antigravity": {"installed": bool(cli), "cli_path": cli or "", "signed_in": known.get("logged_in"),
                            "desktop_app": self.desktop_app(), "install_command": install_command(),
                            "install_url": DOCS_URL,
                            # Its rule for the agent's tools there or not, for the button (the user, 2026-11-24).
                            "tools_allow": allow_rule_state()},
        })
        return model


class _NotServed(Exception):
    """The agent's tools were not served to agy in a turn: its server not loaded, or a tool of it refused."""


#: The most a turn works in all, its tools' time aside (as Claude Code's: claude_code_provider.MOST_WORKING_SECONDS).
MOST_WORKING_SECONDS = 3 * 3600.0


class _AgyStream:
    """ONE TURN'S stream-json, read as it comes (docs/cli/headless: init, step_update, result): the reply so far told
    (`on_text`), its usage so far (`on_usage`), its steps kept (`steps`), and the turn ended at once - the agent's server
    not among its tools, a tool of it refused, agy approving its own tools by itself (`end_why`) - or once it falls
    silent, a tool of the agent's at work not being silence, or the run is stopped (`watch`)."""

    def __init__(self, request: ModelRequest, bridge: Any, silent_seconds: float) -> None:
        self.request, self.bridge, self.silent_seconds = request, bridge, float(silent_seconds)
        self.last = self.mark = time.monotonic()
        self.working = 0.0
        self.conversation = ""
        self.steps: Dict[int, Dict[str, Any]] = {}
        self.text, self._text_step = "", None
        self._usage: Dict[int, ModelUsage] = {}
        self.end_why = ""
        self.denied = ""

    def line(self, line: str) -> None:
        self.last = time.monotonic()
        try:
            event = json.loads(line)
        except ValueError:
            return
        if not isinstance(event, dict):
            return
        event = _flat(event)
        if event.get("conversation_id") and not self.conversation:
            self.conversation = str(event["conversation_id"])
        kind = str(event.get("type") or event.get("event") or "")
        if kind == "init":
            self._init(event.get("init") if isinstance(event.get("init"), dict) else {})
        elif kind == "step_update":
            self._step(event)

    def _init(self, init: Dict[str, Any]) -> None:
        mode = str(init.get("permission_mode") or "")
        if mode and mode not in SAFE_PERMISSIONS:
            self.end_why = (f"{UNSAFE} (its permission mode is {mode!r}): a work session's turn is never given to "
                            "it so - set its Tool Permission back to request-review")
            return
        tools = init.get("tools")
        if not isinstance(tools, list) or self.bridge is None:
            return
        names = [str(one if isinstance(one, str) else (one or {}).get("name") or "") for one in tools]
        ours = f"mcp_{SERVER_NAME}_"
        if not any(name.startswith(ours) or name == "call_mcp_tool" for name in names):
            self.end_why = f"{NOT_SERVED}: its tools at the start did not include the agent's server"
            return
        others = sorted(name for name in names if name.startswith("mcp_") and not name.startswith(ours))
        if others:
            log.info("Google Antigravity loaded MCP tools of the user's own beside the agent's: %s",
                     ", ".join(others[:10]))

    def _step(self, event: Dict[str, Any]) -> None:
        try:
            index = int(event.get("step_index") or 0)
        except (TypeError, ValueError):
            index = 0
        step = self.steps.setdefault(index, {"index": index})
        for name in ("step_type", "state", "tool_name"):
            if event.get(name):
                step[name] = str(event[name])
        info = event.get("tool_info") if isinstance(event.get("tool_info"), dict) else None
        if info:
            step["tool"] = info
        delta = event.get("text_delta")
        if isinstance(delta, str) and delta:
            if self._text_step != index:
                self.text, self._text_step = "", index
            self.text += delta
            if callable(self.request.on_text):
                try:
                    self.request.on_text(self.text)
                except Exception:                  # pragma: no cover - the caller's display
                    log.debug("could not tell the reply so far", exc_info=True)
        if isinstance(event.get("usage"), dict):
            self._usage[index] = usage_of(event["usage"])
            if callable(self.request.on_usage):
                try:
                    self.request.on_usage(ModelUsage(
                        input_tokens=sum(one.input_tokens for one in self._usage.values()),
                        output_tokens=sum(one.output_tokens for one in self._usage.values()),
                        cached_input_tokens=sum(one.cached_input_tokens for one in self._usage.values())))
                except Exception:                  # pragma: no cover - the caller's count
                    log.debug("could not report a turn's usage so far", exc_info=True)
        if self._ours(step) and info and info.get("error"):
            error = info.get("error")
            said = " ".join(str(error.get(one) or "") for one in ("type", "message")) if isinstance(error, dict) \
                else str(error)
            if any(word in said.lower() for word in _DENIED_WORDS):
                self.denied = f"{step.get('tool_name') or info.get('name')} was refused: {said.strip()[:300]}"
                self.end_why = f"{NOT_SERVED}: {self.denied}"

    @staticmethod
    def _ours(step: Dict[str, Any]) -> bool:
        """A step calling the agent's server: mcp_pa_<name>, or its lazy call_mcp_tool naming the server."""
        info = step.get("tool") or {}
        name = str(step.get("tool_name") or info.get("name") or "")
        if name.startswith(f"mcp_{SERVER_NAME}_"):
            return True
        given = info.get("parameters") if isinstance(info.get("parameters"), dict) else {}
        return name == "call_mcp_tool" and str(given.get("ServerName") or "") == SERVER_NAME

    def own_steps(self) -> List[Dict[str, Any]]:
        """ITS OWN TOOL STEPS (its file tools, its terminal - not the agent's server's, which the bridge kept), as the
        turn's tool exchanges: {"name", "arguments", "result", "error", "own"}."""
        out: List[Dict[str, Any]] = []
        for index in sorted(self.steps):
            step = self.steps[index]
            info = step.get("tool") or {}
            name = str(step.get("tool_name") or info.get("name") or "")
            if step.get("step_type") != "tool" and not info:
                continue
            if not name or self._ours(step):
                continue
            error = info.get("error")
            out.append({"name": f"agy's own {name}", "arguments": info.get("parameters") or {},
                        "result": str(info.get("output") if not error else error)[:4000], "error": bool(error),
                        "own": True})
        return out

    def watch(self) -> Optional[str]:
        if self.end_why:
            return self.end_why
        now = time.monotonic()
        busy = self.bridge is not None and self.bridge.busy
        if not busy:
            self.working += now - self.mark
        self.mark = now
        if callable(self.request.cancelled):
            try:
                if self.request.cancelled():
                    return "cancelled"
            except Exception:                      # pragma: no cover
                pass
        if busy:
            self.last = now                        # a tool of the agent's is working
            return None
        heard = max(self.last, self.bridge.last_activity if self.bridge is not None else 0.0)
        if now - heard > self.silent_seconds:
            return f"was silent for {int(self.silent_seconds)}s"
        if self.working > MOST_WORKING_SECONDS:
            return f"worked for more than {int(MOST_WORKING_SECONDS // 60)} min"
        return None


def _empty(folder: Path) -> None:
    """Everything in its workspace removed - what a turn before wrote there (its hooks, MCP servers or plugins in
    .agents/, which accept-edits approves) never read by the next. Something left: the turn is not made."""
    for one in list(folder.iterdir()):
        if one.is_dir() and not one.is_symlink():
            shutil.rmtree(one, ignore_errors=True)
        else:
            try:
                one.unlink()
            except OSError:
                pass
    left = [one.name for one in folder.iterdir()]
    if left:
        message = f"Google Antigravity's workspace could not be emptied ({', '.join(left[:5])})"
        raise ModelInvocationError(message, ModelAvailability(
            False, AvailabilityState.PROVIDER_UNAVAILABLE, reason=message, failure_class=FailureClass.TEMPORARY))


def _prune(sessions: Path) -> None:
    """Work sessions' folders untouched for SESSION_FOLDER_DAYS, removed."""
    try:
        cut = time.time() - SESSION_FOLDER_DAYS * 86400
        for one in sessions.iterdir() if sessions.is_dir() else []:
            if one.is_dir() and one.stat().st_mtime < cut:
                shutil.rmtree(one, ignore_errors=True)
    except OSError:                                # pragma: no cover - tidying, never in the way
        pass


#: A live chat's conversation not used for this long is begun anew (2026-11-29: the cache's own hour).
LIVE_IDLE_SECONDS = 60 * 60.0


def _forget_conversation(conversation: str) -> None:
    """A live chat's agy conversation that will never be carried on: its files in agy's own store removed
    (~/.gemini/antigravity-cli: brain/<id>, conversations/<id>.db, presence/<id>.lock) - only that id's."""
    if not conversation or not re.fullmatch(r"[0-9a-fA-F-]{16,64}", conversation):
        return
    home = Path.home() / ".gemini" / "antigravity-cli"
    for one in (home / "conversations" / f"{conversation}.db", home / "presence" / f"{conversation}.lock"):
        try:
            one.unlink()
        except OSError:
            pass
    shutil.rmtree(home / "brain" / conversation, ignore_errors=True)


def _fingerprint(messages: Any) -> str:
    return hashlib.sha256(json.dumps(messages, sort_keys=True, default=str, ensure_ascii=False)
                          .encode("utf-8")).hexdigest()


def _number(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _server_denied(stderr: str) -> str:
    """A notice on its stderr that a tool of the agent's server was soft-denied (docs/cli/headless) - "" when none."""
    for line in str(stderr or "").splitlines():
        lowered = line.lower()
        if (f"mcp_{SERVER_NAME}_" in lowered or f"mcp({SERVER_NAME}/" in lowered) \
                and any(word in lowered for word in _DENIED_WORDS):
            return line.strip()[:300]
    return ""


_IDLE = {"state": LoginState.IDLE, "detail": "", "authorization_url": None, "awaiting_code": False,
         "finished": True, "tool": "agy", "account_note": None}

#: Words of agy's sign-in: a code to paste back (as over SSH), and its first choice - a personal Google account.
_CODE_WORDS = ("authorization code", "paste the code", "enter the code", "paste code", "enter code", "code:")
_MENU_WORDS = ("google oauth", "use a google cloud project")
#: What it may say once signed in: the probe is asked then, at once.
_DONE_WORDS = ("signed in", "logged in", "authenticated", "authentication successful", "welcome")
ACCOUNT_NOTE = ("Signs in to your Google account for Google Antigravity. The sign-in is kept by agy in your system's "
                "keyring and shared with the Antigravity app.")
#: How often the probe asks, while a sign-in runs; how long the first link is waited for.
PROBE_EVERY, LINK_WAIT, SESSION_SECONDS, EXCHANGE_SECONDS = 10.0, 15.0, 900.0, 120.0


def _enter(transport: Any) -> str:
    """Enter, as the terminal takes it: a carriage return in a terminal, a new line down a pipe."""
    return "\r" if getattr(transport, "name", "") == "pty" else "\n"


def _typed_into(provider: AntigravityProvider, cli: str, typed: str, done_words: Tuple[str, ...],
                seconds: float = 30.0) -> str:
    """agy started in a terminal this application owns, `typed` typed into it once it has drawn itself, and stopped
    once it says one of `done_words` or ends: what it said last."""
    output: "queue.Queue" = queue.Queue()
    transport = terminal_transport(provider._base(cli), env=provider._env(), cwd=provider._folder())
    threading.Thread(target=transport.read_stream, args=(output,), daemon=True, name="agy-typed").start()
    buffer, sent, mark = "", False, 0
    began = quiet_since = time.monotonic()
    deadline = began + seconds
    try:
        while time.monotonic() < deadline:
            try:
                chunk = output.get(timeout=0.3)
            except queue.Empty:
                chunk = ""
            if chunk is None:
                break
            if chunk:
                buffer += chunk
                quiet_since = time.monotonic()
            # Typed once it has drawn itself and gone quiet - or after a few seconds of nothing drawn at all.
            if not sent and ((buffer and time.monotonic() - quiet_since > 1.0) or time.monotonic() - began > 5.0):
                transport.write(typed + _enter(transport))
                sent, mark = True, len(buffer)
            if sent and any(word in _plain(buffer[mark:]).lower() for word in done_words):
                break
            if not transport.alive() and output.empty():
                break
    finally:
        transport.stop()
    return _tail(buffer)


class AgyLogin:
    """ONE SIGN-IN THROUGH agy (the user, 2026-11-23): agy run with no session, in a terminal this application owns.
    Its first choice taken (a personal Google account, "Google OAuth"); the link it prints shown here - and opened, where
    it asks for a code back (as over SSH: the code is taken in this window and typed into it); where it opens the browser
    itself, that is let be. Either way the probe (`agy models`) says when it is signed in, and agy is stopped then."""

    def __init__(self, provider: AntigravityProvider) -> None:
        self.provider = provider
        self.state = LoginState.IDLE
        self.detail = ""
        self.authorization_url: Optional[str] = None
        self.awaiting_code = False
        self.started_at = time.monotonic()
        self._transport: Any = None
        self._output: "queue.Queue" = queue.Queue()
        self._buffer = ""
        self._seen: set = set()
        self._chose = False
        self._opened = False
        #: Where in its output the latest link was: a code asked for near it is that link's.
        self._asked_at = 0
        self._open_browser = True
        self._lock = threading.RLock()

    def start(self, open_browser: bool = True) -> Dict[str, Any]:
        cli = self.provider.executable()
        if not cli:
            self.state, self.detail = LoginState.FAILED, (
                f"Google Antigravity's agy is not installed. Install it with: {install_command()}")
            return self.describe()
        if self.provider._probe(force=True).get("logged_in"):
            self.state, self.detail = LoginState.COMPLETED, "already signed in"
            return self.describe()
        self._open_browser = open_browser
        self.state, self.detail = LoginState.STARTING, "starting agy's sign-in"
        try:
            self._transport = terminal_transport(self.provider._base(cli), env=self.provider._env(),
                                                 cwd=self.provider._folder())
        except Exception as exc:
            self.state, self.detail = LoginState.FAILED, f"could not start agy: {exc}"
            return self.describe()
        threading.Thread(target=self._transport.read_stream, args=(self._output,), daemon=True,
                         name="agy-sign-in-reader").start()
        # Its first words, for a moment: a link to show at once, where it prints one.
        until = time.monotonic() + LINK_WAIT
        while time.monotonic() < until and self.authorization_url is None and self._transport.alive():
            self._read(0.3)
        if self.state == LoginState.STARTING:
            self.state = LoginState.AWAITING_AUTHORIZATION
            if not self.authorization_url:
                self.detail = "Finish the sign-in in the browser page agy opened. This window notices by itself."
        threading.Thread(target=self._watch, daemon=True, name="agy-sign-in-watch").start()
        return self.describe()

    def _read(self, timeout: float) -> bool:
        """What agy wrote, read and acted on - False once it has ended."""
        try:
            chunk = self._output.get(timeout=timeout)
        except queue.Empty:
            return True
        if chunk is None:
            return False
        self._buffer += chunk
        text = _plain(self._buffer)
        lowered = text.lower()
        transport = self._transport
        if not self._chose and any(word in lowered for word in _MENU_WORDS) and transport is not None:
            # Its first choice: a personal Google account (the docs: "Google OAuth" or "Use a Google Cloud project").
            self._chose = True
            try:
                transport.write(_enter(transport))
            except Exception:                      # pragma: no cover - it ended
                pass
        for found in URL_PATTERN.findall(text):
            url = found.rstrip(".,)")
            if url in self._seen:
                continue
            self._seen.add(url)
            with self._lock:
                self.authorization_url, self.awaiting_code, self._asked_at = url, False, len(text)
                self._opened = False
                if self.state == LoginState.STARTING or self.state == LoginState.AWAITING_AUTHORIZATION:
                    self.detail = "Finish the sign-in in the browser page. This window notices by itself."
        # A CODE ASKED BACK after the link (as over SSH): taken in this window - and the link opened here, since agy
        # printed it for that; where it asks for none, it opened the browser itself, and two pages for one sign-in are
        # worse than one.
        if self.authorization_url and not self.awaiting_code and self.state in (
                LoginState.STARTING, LoginState.AWAITING_AUTHORIZATION) and any(
                word in lowered[max(0, self._asked_at - 400):] for word in _CODE_WORDS):
            with self._lock:
                self.awaiting_code = True
                self.detail = "Approve the sign-in in your browser, then paste the code it gives you below."
            if self._open_browser and not self._opened:
                self._opened = True
                try:
                    webbrowser.open(self.authorization_url)
                except Exception:                  # pragma: no cover - no browser
                    log.debug("could not open a browser for agy's sign-in", exc_info=True)
        return True

    def _watch(self) -> None:
        deadline = self.started_at + SESSION_SECONDS
        asked = time.monotonic()
        heard = 0
        while time.monotonic() < deadline:
            with self._lock:
                if self.state in (LoginState.COMPLETED, LoginState.FAILED, LoginState.CANCELLED):
                    return
            self._read(0.3)
            ended = self._transport is None or not self._transport.alive()
            # Asked at once when agy says it is signed in, and when it ends; else every PROBE_EVERY seconds.
            said = _plain(self._buffer[heard:]).lower()
            done_words = any(word in said for word in _DONE_WORDS)
            heard = len(self._buffer) if done_words else heard
            if done_words or time.monotonic() - asked >= PROBE_EVERY or (ended and self._output.empty()):
                asked = time.monotonic()
                if self.provider._probe(force=True).get("logged_in"):
                    with self._lock:
                        self.state, self.detail, self.awaiting_code = LoginState.COMPLETED, "signed in through agy", \
                            False
                    self._stop()
                    return
                if ended and self._output.empty():
                    with self._lock:
                        if self.state != LoginState.CANCELLED:
                            self.state = LoginState.FAILED
                            self.detail = f"agy ended before it was signed in. {_tail(self._buffer)}".strip()
                    return
        with self._lock:
            self.state, self.detail = LoginState.FAILED, "the sign-in was not finished in time; start it again"
        self._stop()

    def submit_code(self, code: str) -> Dict[str, Any]:
        code = (code or "").strip()
        with self._lock:
            if self.state == LoginState.COMPLETED:
                return self.describe()
            if not code:
                self.detail = "enter the code from your browser first"
                return self.describe()
            transport = self._transport
            if transport is None or not transport.alive():
                self.state, self.detail = LoginState.FAILED, "the sign-in is no longer running; start it again"
                return self.describe()
            self.state, self.detail, self.awaiting_code = LoginState.EXCHANGING, "completing the sign-in", False
            try:
                transport.write(code + _enter(transport))
            except Exception as exc:
                self.state, self.detail = LoginState.FAILED, f"could not give agy the code: {exc}"
                return self.describe()
        until = time.monotonic() + EXCHANGE_SECONDS
        while time.monotonic() < until:
            if self.state in (LoginState.COMPLETED, LoginState.FAILED, LoginState.CANCELLED):
                return self.describe()
            time.sleep(0.2)
        return self.describe()

    def _stop(self) -> None:
        with self._lock:
            transport, self._transport = self._transport, None
        if transport is not None:
            try:
                transport.stop()
            except Exception:                      # pragma: no cover - already gone
                pass

    def cancel(self) -> Dict[str, Any]:
        with self._lock:
            before = self.state
        self._stop()
        if before not in (LoginState.COMPLETED, LoginState.FAILED):
            self.state, self.detail = LoginState.CANCELLED, "the sign-in was cancelled"
        return self.describe()

    def describe(self) -> Dict[str, Any]:
        return {"state": self.state, "authorization_url": self.authorization_url, "detail": self.detail,
                "tool": "agy", "account_note": ACCOUNT_NOTE,
                "awaiting_code": bool(self.awaiting_code and self.state == LoginState.AWAITING_AUTHORIZATION),
                "finished": self.state in (LoginState.COMPLETED, LoginState.FAILED, LoginState.CANCELLED)}


__all__ = ["AntigravityProvider", "AgyLogin", "parse_models", "parse_envelope", "parse_stream", "usage_of",
           "translate", "parse_usage_report", "find_desktop_app", "install_command", "cli_places", "desktop_places"]
