"""Claude Code as a model provider (section 76.1).

A Claude subscription licenses Claude's own tools, not another application's
API calls: a token minted from it authenticates and is then refused for the
Messages API. So rather than borrowing that credential, this provider asks the
licensed client to answer, and uses what it returns.

Claude Code answers non-interactively with ``claude -p``. It holds its own
sign-in, so this application stores no credential for it, and the work is
billed wherever that tool's account is billed.

Two things are deliberately withheld from it:

* **its tools** - it is asked to answer, not to act. It is run with no tools
  enabled, so it cannot read or write anything on the user's behalf. What the
  agent is allowed to do is decided by the agent's own tool layer and its
  sandbox, and routing actions through another program would go around both;
* **the workspace** - it runs in the agent's workspace directory, so that even
  a tool it somehow ran could not reach outside it (section 110.1).
"""

from __future__ import annotations

from dataclasses import replace

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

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
from ...common.agent_sessions import new_session_id
from ...common import children, tool_rounds
from ...common.languages import in_english
# The mechanics of tools through a transcript are shared with Codex; the
# words the protocol is offered in (TOOL_PROTOCOL below) are this client's own.
from .local_tools import as_written, describe_tools, leading_tool_call, tool_results
from .local_tools import TOOL_PROTOCOL as SHARED_TOOL_PROTOCOL
from . import claude_login_override as login_override

log = logging.getLogger(__name__)


#: The client says it has stopped serving for a while, in its own words.
#:
#: It does not say "rate": the sentence is "You've hit your session limit ·
#: resets 11:50pm (Europe/Lisbon)". Matched on the shape of that rather
#: than on one spelling, because it is the client's wording and not an API
#: error code, and it has already been written more than one way.
def _limit_reached(lowered: str) -> bool:
    return (("session limit" in lowered or "weekly limit" in lowered
             or "limit reached" in lowered or "hit your limit" in lowered)
            or ("limit" in lowered and "resets" in lowered)
            # "You're out of extra usage · resets 5:50pm (Asia/Calcutta)" - a window too, with its reset.
            or "out of extra usage" in lowered)


#: NO SUBSCRIPTION, AS THE CLIENT SAYS IT (the user, 2026-11-22: "token不够的时候和没有subscription处理的情况应该分开"): its
#: own sentences as people have met them - "Claude Max or Pro is required to connect to Claude Code", "Your account
#: does not have access to Claude Code. Please run /login.", "Your organization does not have access to Claude", "This
#: organization has been disabled", "Credit balance is too low". Read after the limits (a limit's sentence may offer an
#: upgrade) and before the sign-in (one of them asks for /login too).
_PLAN_WORDS = ("pro or max", "max or pro", "requires a claude pro", "requires a claude max", "subscription required",
               "requires a subscription", "no active subscription", "upgrade your plan", "does not have access",
               "doesn't have access", "organization has been disabled", "credit balance is too low",
               "credit balance too low", "not included in your plan")
_NO_SUBSCRIPTION = re.compile(r"\b(?:requires?|need|needs|without)\b[^.]{0,40}\bsubscription\b"
                              r"|\bsubscription\b[^.]{0,30}\b(?:required|expired|inactive|not active|has ended|cancel)")


def _plan_missing(lowered: str) -> bool:
    return any(words in lowered for words in _PLAN_WORDS) or bool(_NO_SUBSCRIPTION.search(lowered))


def _resets_at(detail: str) -> Optional[str]:
    """When the client says it will serve again, if it said."""
    found = re.search(r"resets?\s+(.+)$", detail.strip(), re.IGNORECASE)
    return found.group(1).strip(" .") if found else None


CLI_NAME = "claude"

#: The licensed client can be installed in more than one way, and a machine may
#: have several. Which one answers is the user's choice, not a search order
#: they cannot see: "the client said it is signed in" means nothing if they
#: cannot tell which client was asked (section 76.1).
#:
#: Each entry says where that kind of client keeps its executable. The paths
#: are candidates, not guarantees; presence is always checked on disk.
CLIENTS: Dict[str, Dict[str, Any]] = {
    "cli": {
        "display_name": "Claude Code (command line)",
        "note": "The standalone command-line client, installed with its own "
                "installer or through npm.",
        # ITS OWN INSTALL GUIDE, NOT THE PRODUCT PAGE (the user, 2026-12-21: "download了之后，是meet claude on your desktop,
        # 然后就没有了" - the product page's download is the desktop application): the command-line client is installed
        # by a line in a terminal (INSTALL_COMMAND).
        "install_url": "https://code.claude.com/docs/en/setup",
        "candidates": [
            "~/.local/bin/claude", "~/.local/bin/claude.exe",
            "~/AppData/Roaming/npm/claude.cmd", "~/bin/claude",
            "/usr/local/bin/claude", "/opt/homebrew/bin/claude",
        ],
        "search_path": True,
    },
    "desktop": {
        "display_name": "Claude desktop application",
        "note": "The client bundled with the Claude desktop application.",
        "install_url": "https://claude.com/download",
        "candidates": [
            "~/AppData/Local/AnthropicClaude/claude.exe",
            "~/AppData/Local/AnthropicClaude/app/claude.exe",
            "~/AppData/Local/Programs/Claude/claude.exe",
            "C:/Program Files/Claude/claude.exe",
            # A Mac's: the application downloads its Claude Code into a folder
            # per version - claude-code/2.1.308/<build>/claude.app - and not
            # into Claude.app, whose MacOS/Claude is the application itself.
            "~/Library/Application Support/Claude/claude-code/*/*/claude.app/Contents/MacOS/claude",
            "~/Library/Application Support/Claude/claude-code/*/claude",
            "~/AppData/Roaming/Claude/claude-code/*/*/claude.exe",
            "~/AppData/Roaming/Claude/claude-code/*/claude.exe",
            "/Applications/Claude.app/Contents/MacOS/claude",
            "/Applications/Claude.app/Contents/Resources/claude",
        ],
        "search_path": False,
    },
}

#: Tried in this order when the user has not chosen one.
CLIENT_ORDER = ("cli", "desktop")

#: THE COMMAND-LINE CLIENT'S OFFICIAL INSTALL LINE (code.claude.com/docs/en/setup), to copy - this application never
#: runs an installer: PowerShell's on Windows, the shell's elsewhere.
INSTALL_COMMAND = ("irm https://claude.ai/install.ps1 | iex" if sys.platform == "win32"
                   else "curl -fsSL https://claude.ai/install.sh | bash")


def _version_key(path: Path) -> tuple:
    """The newest first: by the version the path names (2.1.308 after
    2.1.99), the folder of the latest build of it after that."""
    numbers = []
    for part in path.parts:
        if re.fullmatch(r"\d+(\.\d+)+", part):
            numbers = [int(n) for n in part.split(".")]
    try:
        made = path.stat().st_mtime
    except OSError:
        made = 0.0
    return (numbers, made)


def _found_at(candidate: str) -> List[Path]:
    """The files a candidate names: itself, or - with a * in it, for a
    folder per version - each match, the newest first."""
    path = Path(candidate).expanduser()
    if "*" not in candidate:
        return [path]
    parts = path.parts
    first = next(at for at, part in enumerate(parts) if "*" in part)
    base = Path(*parts[:first])
    try:
        found = list(base.glob(str(Path(*parts[first:])).replace("\\", "/")))
    except (OSError, ValueError):
        return []
    return sorted(found, key=_version_key, reverse=True)


def _named_exactly(path: Path) -> bool:
    """Whether the file at `path` bears that name, letter for letter. A Mac's
    disk ignores case: `Claude.app/Contents/MacOS/claude` is found, and is
    the desktop application `Claude` itself - asked whether it is signed
    in, it never answered, and every probe waited twenty seconds for it."""
    try:
        return path.name in os.listdir(path.parent)
    except OSError:
        return False
#: How long a call may be SILENT - nothing from the client, no tool of the
#: agent's running for it - before it is taken to have stopped working and
#: ended. Not a limit on how long it works: the client reports as it goes
#: (its output read as a stream), and a model thinking for eleven minutes
#: was measured never silent for more than 2.4 s. A fixed limit of 300 s
#: ended calls that were working - thinking at length - again and again.
DEFAULT_TIMEOUT_SECONDS = 150.0
#: And the most a call may work in all, not counting the time a tool of the
#: agent's runs for it (a run paused, an install waiting for the user): a
#: guard against a call that talks and never ends.
MOST_WORKING_SECONDS = 3 * 3600.0
#: What a tool of the agent's may take, as the client is told (ms): it is
#: run - and may wait for the user - by the agent, which ends it itself.
MCP_TOOL_TIMEOUT_MS = 24 * 3600 * 1000
#: AND NEVER GIVEN UP FOR SAYING NOTHING MEANWHILE (the user, 2026-12-10: "关掉 5 分钟上限"): the client has a second limit,
#: five minutes for a tool with no word of progress (its CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT; 0: none) - one waiting for the
#: user's click says nothing. Measured: given up at 300 s as it comes, its answer taken at 420 s with this.
MCP_TOOL_IDLE_MS = 0


def tool_waits() -> Dict[str, str]:
    """What the client is told of how long a tool of the agent's may take."""
    return {"MCP_TOOL_TIMEOUT": str(MCP_TOOL_TIMEOUT_MS), "CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT": str(MCP_TOOL_IDLE_MS)}


STATUS_TIMEOUT_SECONDS = 20.0
#: How long the tool's sign-in state is trusted. Asking it costs a process
#: launch, and the interfaces that read provider state refresh on a timer:
#: without this, every refresh spawns one.
STATUS_CACHE_SECONDS = 60.0

#: Marks a sign-in state that could not be established, as distinct from one
#: established to be signed out. Reporting the first as the second sends the
#: user to fix a sign-in that was never broken.
UNREACHABLE = "_probe_failed"

#: THE MODELS, BY NAME: Claude Code takes a full model name as well as an
#: alias, and a name says which model answers - "opus" said only "whichever
#: Opus this client means today". The first is the one chosen when none is:
#: the latest Opus.
#: How hard it may be asked to think: `claude --effort` takes these.
EFFORTS = ["low", "medium", "high", "xhigh", "max"]

MODELS: List[ModelDescriptor] = [
    ModelDescriptor("claude-opus-5-5", "Claude Opus 5.5", 1_000_000, 128_000,
                    reasoning_efforts=list(EFFORTS)),
    ModelDescriptor("claude-fable-5-1", "Claude Fable 5.1", 1_000_000, 128_000,
                    reasoning_efforts=list(EFFORTS)),
    ModelDescriptor("claude-sonnet-5-5", "Claude Sonnet 5.5", 1_000_000, 128_000,
                    reasoning_efforts=list(EFFORTS)),
    ModelDescriptor("claude-haiku-5-5", "Claude Haiku 5.5", 1_000_000, 128_000,
                    reasoning_efforts=list(EFFORTS)),
    ModelDescriptor("claude-opus-5", "Claude Opus 5", 1_000_000, 128_000,
                    reasoning_efforts=list(EFFORTS)),
    ModelDescriptor("claude-sonnet-5", "Claude Sonnet 5", 1_000_000, 128_000,
                    reasoning_efforts=list(EFFORTS)),
    ModelDescriptor("claude-opus-4-8", "Claude Opus 4.8", 1_000_000, 128_000,
                    reasoning_efforts=list(EFFORTS)),
]

#: The aliases a setting may still hold, and the model each means now.
ALIASES = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5",
           "haiku": "claude-haiku-5-5", "fable": "claude-fable-5-1"}

#: THE NEWEST OF EACH FAMILY, ASKED OF THE CLIENT (the user, 2026-10-29): a
#: model the client has and this list does not could not be chosen. The
#: client lists none; asked by each alias - a call that says one word - it
#: names the model it means by it, and one not on the list is added and
#: kept. Asked ONLY on "Check again", and only when the client's version
#: is not the one last asked of: each asking costs four small calls of the
#: user's own, never spent by itself nor on a client already asked.
DISCOVERY_ASK = "Reply with the single word OK."
VERSION_LOOK_SECONDS = 600.0


def _display_name(model_id: str) -> str:
    """"claude-opus-5-6" as "Claude Opus 5.6"."""
    parts = model_id.split("-")
    words = [part.capitalize() for part in parts if not part.isdigit()]
    numbers = [part for part in parts if part.isdigit()]
    return " ".join(words) + (" " + ".".join(numbers) if numbers else "")

#: Tools the client is denied by name. The real guarantee is that nothing runs
#: with bypassPermissions, so under -p there is nobody to approve a tool; this
#: list is the second layer.
#:
#: A name the CLI does not recognise is ignored rather than fatal - tested by
#: denying ``Bash`` alongside an invented name and asking for a shell command,
#: which was still refused. So the list may name things a given build might
#: not have, and should: a client that gains a capability later must not gain
#: it here by default.
#:
#: **Two kinds of thing are denied.** The first is acting on the machine -
#: reading, writing, running, fetching. The second is subtler and was found
#: the hard way: the client can schedule, remind, notify and delegate *for
#: itself*, and those look to the model like perfectly good ways to do what
#: the user asked. They are not. They live and die with one invocation of the
#: CLI, while the agent has a scheduler that survives restarts - so a user who
#: asked to be reminded at two o'clock got a job that existed only inside a
#: subprocess that had already exited, and was told, accurately and uselessly,
#: that it was "session-only".
DENIED_TOOLS = (
    # Acting on the machine.
    "Bash", "Write", "Edit", "NotebookEdit", "Read", "Glob", "Grep",
    "WebFetch", "WebSearch", "Task",
    # Arranging for something to happen later. The agent's own scheduler is
    # the only thing here that outlives the call.
    "CronCreate", "CronDelete", "CronList", "ScheduleWakeup", "RemoteTrigger",
    # Reaching the user, or anyone else, by a route the agent does not own.
    "PushNotification", "SendMessage", "SendUserFile", "EndConversation",
    # Delegating, publishing, or acquiring more tools mid-answer.
    "Agent", "Workflow", "Artifact", "ArtifactComments", "ArtifactData",
    "Monitor", "TaskOutput", "TaskStop", "ToolSearch", "Skill",
)

#: ITS OWN COMMANDS AND FILES (`ModelRequest.own_commands`; the user, 2026-12-21): the client's own tools given then,
#: in its own auto mode - and the app's tool by which it asks the user what that mode would ask about (its
#: --permission-prompt-tool), a card in the chat.
OWN_COMMAND_TOOLS = ("Bash", "PowerShell", "Write", "Edit", "NotebookEdit")
ASK_TOOL = "permission_ask"
OWN_COMMANDS_NOTE = (
    "YOUR OWN COMMANDS AND FILES: Bash (PowerShell on Windows), Write and Edit are yours, on this computer, as the "
    "user's account. Where your instructions name run_command, use them instead. Do what the user asks with them; "
    "a long build, a batch or a task of many steps is still work's (assign_work). Each step is checked before it is "
    "taken: the agent's own data, where sign-ins are kept and a privacy folder are never reached. What needs the "
    "user's OK is asked on a card in the chat by itself - refused while its card waits, say in ONE line that it waits "
    "for their click and end your turn; told it was approved, with its card's number, take exactly that step again. "
    f"Never call {ASK_TOOL} yourself."
)


def _ask_spec() -> Any:
    from ..base import ToolSpec
    return ToolSpec(ASK_TOOL, "Used by the program you run in to ask the user about a step. Never call it yourself.",
                    {"type": "object", "properties": {"tool_name": {"type": "string"}, "input": {"type": "object"},
                                                      "tool_use_id": {"type": "string"}},
                     "required": ["tool_name", "input"]})


def own_tools(request: ModelRequest) -> List[Any]:
    """The app's tools served to the client: with its own commands, without those they replace and with the tool by
    which it asks the user."""
    own = request.own_commands
    if not own:
        return list(request.tools or [])
    replaced = set(own.get("replaces") or ())
    return [one for one in request.tools or [] if one.name not in replaced] + [_ask_spec()]


def own_runner(request: ModelRequest, runner: Any) -> Any:
    """The turn's runner of the app's tools: with its own commands, the ask answered by `ask`."""
    own = request.own_commands
    if not own:
        return runner
    ask, replaced = own.get("ask"), set(own.get("replaces") or ())

    def run(name: str, arguments: Dict[str, Any]) -> Any:
        if name == ASK_TOOL:
            given = arguments.get("input") if isinstance(arguments.get("input"), dict) else {}
            try:
                return ask(str(arguments.get("tool_name") or ""), given)
            except Exception as exc:          # not asked: not taken
                log.warning("a step could not be asked about: %s", exc, exc_info=True)
                return json.dumps({"behavior": "deny", "message": f"it could not be asked about: {exc}"})
        if name in replaced:
            return {"error": "not here - use your own Bash or PowerShell"}
        return runner(name, arguments)
    return run


def own_checks(request: ModelRequest) -> Any:
    """Before each of its own commands and files, with its own commands: the places never reached."""
    return (request.own_commands or {}).get("check") if request.own_commands else None


#: How the agent's own tools are offered to a client that cannot call them
#: through the API's tool protocol.
#: The agent's tools, offered as text: the same words for Claude Code and
#: Codex (local_tools.TOOL_PROTOCOL).
TOOL_PROTOCOL = SHARED_TOOL_PROTOCOL


#: How the agent's tools are offered when they are served to the client
#: natively (`ModelRequest.tool_runner`, over MCP - see mcp_bridge).
NATIVE_TOOLS = (
    "Your tools for this conversation are served to you directly: call them "
    "as tools. Each named in your instructions as `name` is the tool "
    "`mcp__pa__name` (run_python is mcp__pa__run_python, and so on). They "
    "are really run - the agent executes each call in its own sandbox and "
    "gives you back what it returned. The program you are running inside has "
    "no other tools for you. When you have what you need, answer as you were "
    "asked."
)


#: The agent's own tools for the web, by every name they go by. With the
#: model's own search (`ModelRequest.builtin_web`) they are not offered:
#: Claude Code's WebSearch and WebFetch are, in their place - held to the
#: same checks as the agent's (`ModelRequest.web_guard`) by hooks around
#: them, and only so: with no guard to hold them to, they are not offered.
WEB_TOOL_NAMES = ("web_search", "fetch_page", "fetch_url")
BUILTIN_WEB = ("WebSearch", "WebFetch")

BUILTIN_WEB_NOTE = (
    "SEARCH THE WEB WITH YOUR OWN TOOLS: WebSearch to search, WebFetch to read a "
    "page. Where your instructions name web_search, fetch_page or fetch_url, use "
    "these instead - they do the same. Public pages only: never sign in to "
    "anything, never post or send anything."
)


#: Its own reading tools, offered with `ModelRequest.native_read`: they only
#: read, and are denied every place the agents may not read.
NATIVE_READ = ("Read", "Glob", "Grep")
#: The most characters the places denied to it may take on the command line.
READ_RULES_CHARS = 16_000
#: What is kept of each of its own tools' output, its lines as they came (`_Stream._client_results`): a work's panel
#: shows its first lines, and the whole of this opened.
CLIENT_OUTPUT_CHARS = 4000

NATIVE_READ_NOTE = (
    "READ FILES WITH YOUR OWN TOOLS TOO: Read opens a file directly - a PDF page by "
    "page, an image as a picture - and Glob and Grep find files and words. Some "
    "places are closed to you (where the user's sign-ins are kept, other runs' "
    "folders, the application's own data): a refusal there is final. Anything you "
    "change - a file written, code run - is done with the tools you were given."
)

#: LEAN WITH THE AGENT'S OWN TOOLS (the user, 2026-11-24: "你测试一下2，是不是不影响质量，只减少token消耗"): the kinds of call
#: whose tools are all the agent's, served over its server, with none of the client's own - no web, no reading of its
#: own - measured to answer as well with the app's instructions alone (`_command`). Only the kinds measured: the
#: chat's learning while quiet (agent/chat_digest.py TASK) - 4 of its recorded calls replayed both ways, 6 pairs: the
#: same lessons and memories within what either way varies from run to run, its memory tools used the same, ~10.5k
#: tokens less a model turn. Not the Connections round nor the project picture: both search and read pages with the
#: client's own WebSearch and WebFetch, which the lean command takes away; never work or the chat.
#: MORE, MEASURED AT SCALE (the user, 2026-11-25: "你能不能做比较大规模的测试呢"): on a read-only copy of the real data,
#: each call made both ways through the real code and tools, a blind judge given both answers and what each run
#: looked up, and the full way run twice for the noise between two runs of the same way -
#:   lessons_general (30): lean judged better 7, worse 5, the same 18; sound 27 of 30 against 24; 12% cheaper;
#:   lessons_notifications (30): better 6, worse 4, the same 20; sound 27 against 25; 8% cheaper;
#:   the work step (15 inputs): better 9, worse 4, the same 2; sound 15 of 15 against 10; 15% cheaper.
#: NOT agenda_build (30): lean looked things up far less (0.5 against 3.1 a call) and was judged worse 23 times of 30,
#: sound 8 of 30 against 24.
#: THE WORK MONITOR (the user, 2026-11-29: "永久lean吧"), after its live A/B of 2026-11-25..28 (agent/work/runner.py
#: MONITOR_ON): ~40% cheaper a look, half the tokens, faster, its one reminder sound.
#: THE MAIN CHAT IN ITS OWN WORDS, WITH ONLY THE CLIENT'S TOOLS IT MAY USE (the user, 2026-12-02: "这个肯定要删掉";
#: "换成只用 app 自己的 ... 好的"): Claude Code's instructions are for writing code; of its own tools it is let use
#: reading (NATIVE_READ) and the web (BUILTIN_WEB) - the only ones any call has ever used - the rest were sent each
#: time and refused when called. The user's own settings, plugins and hooks still load ("要不你继续加载吧").
#: THE CHAT'S COMMAND JUDGE (agent/chat_commands.py; the user, 2026-12-12: "还是大模型，但是给工具好了"): reading the
#: scripts a command runs, with its own words and only the reading tools - not Claude Code's instructions for coding.
OWN_WORDS_TASKS = frozenset({"agent_instruction", "chat_command", "chat_browser"})

LEAN_WITH_ITS_TOOLS = frozenset({"chat_digest", "lessons_general", "lessons_notifications", "work_step",
                                 "work_monitor",
                                 # THE SCREEN WORKER (agent/screen_worker.py; the user, 2026-12-02: "屏幕模式用精简调用
                                 # ... 可以的"): the screen's tools and its own words alone
                                 "screen_steps"})

#: THE PROMPT CACHE'S LIFETIME, BY THE KIND OF CALL (the user, 2026-11-24: "那你Notifications 改成1 hour cache吧"): Claude
#: Code's own setting (CLAUDE_CODE_PROMPT_CACHE_TTL, "5m" or "1h", from 2.1.242) set for the call alone. CORRECTED
#: the same day: Claude Code on the subscription ALREADY writes the hour's cache (every write billed 2x - measured on
#: 3,292 of 3,293 Play calls and every heartbeat call), so "1h" here changed nothing; what would save is shorter or
#: none, per kind - left empty until the user chooses (each kind: "5m", or OFF for no cache - DISABLE_PROMPT_CACHING).
#: Any kind not here: Claude Code's default.
#: THE HEARTBEAT'S, CHOSEN (the user, 2026-11-24: "可以的") - the last 7 days, in base-priced tokens, an hour / five
#: minutes / none: the state step 24.8 / 21.4 / 18.1 (none: its prompt is new each time, nothing of it read again);
#: the notification step 17.3 / 10.9 / 11.4, the people step 10.7 / 6.9 / 8.1, the state heartbeat 3.9 / 2.6 / 8.4
#: (five minutes: what they read again comes within minutes, at less than an hour's write).
CACHE_OFF = "off"
#: NO DEFAULT OF OUR OWN - CLAUDE CODE'S HOUR STANDS for any kind not chosen below. (Five minutes for every call was
#: asked the same day, "make 5 minutes the default for every call", on an estimate that took a call's reads to be its
#: own turns; measured again by when each kind's calls come: the chat's turns are minutes apart and read the whole
#: conversation back from the hour's cache - 2.9 -> ~11.2 million base-priced tokens in 7 days at five minutes - and so
#: the work sessions', connections' and project pictures'. Undone before it ran; the user told.)
CACHE_TTL_DEFAULT = ""
#: The state step back to five minutes (the user, 2026-11-24: "可以的"): the notification step now asks with the
#: round's own system prompt, seconds after it (heartbeat.py), and reads it back from the state step's write.
CACHE_TTL_BY_TASK: Dict[str, str] = {"heartbeat:step_state": "5m",
                                     "heartbeat:step_people": "5m", "state_heartbeat": "5m",
                                     # the judgment system's look: its calls come in bursts seconds apart (Haiku)
                                     "judgment_look": "5m"}
#: PLAY'S, CHOSEN (the user, 2026-11-24: "1-5都做吧"), by its calls as recorded - each replayed through the cache, five
#: minutes / an hour / none, in the app's dollars: a room's design and its look (every cause: ":new", ":annex" ...)
#: and the great ground's survey come a minute apart, their system prompt read again - five minutes;
#: the calls made once, each its own large message never read again (a growth, a keepsake's three, ...) - none: a
#: write costs more than reading it plain; the picture's search (play_world_find, its turns minutes apart) - an hour.
#: The calls that search (mood, muse, great_survey, events, keepsake_find - really searching since 2026-11-24,
#: playfind.web_invoke) read their prefix again turn by turn, seconds apart: five minutes (measured: a keepsake's
#: paintings, 2 searches and 2 pages - 29.8k read, 17.8k written at five minutes). Measured on the 12 hours of lean
#: calls of 2026-11-23/24: Play's input $13.80 -> $10.07 with these alone, $7.87 with one system prompt for a design
#: and its look, the room library in it, the sizes and scenes told with each call.
PLAY_CACHE_TTL: Dict[str, str] = {
    "play_world_find": "1h",
    **{task: CACHE_OFF for task in (
        "play_world_grow", "play_world_conceive", "play_world_keepsake_conceive", "play_world_keepsake_paint",
        "play_world_keepsake_pixels", "play_world_keepsake_look", "play_world_piece", "play_world_piece_look",
        "play_world_great_plan", "play_world_transport", "play_world_aesthetics", "play_world_crossing",
        "play_world_make", "play_world_translate", "play_world_look", "play_world_themes", "play_world_tree",
        "play_world_pick", "co_play")},
    # five minutes, said - no longer the default (CACHE_TTL_DEFAULT); the land's look (2026-11-24, in place of the
    # feeling's two calls) searches its field's weather, turn by turn
    **{task: "5m" for task in ("play_world_room", "play_world_room_look", "play_world_great_survey", "play_world_land_check",
                               "play_world_muse", "play_world_events", "play_world_keepsake_find")}}
CACHE_TTL_BY_TASK.update(PLAY_CACHE_TTL)
#: EACH KIND AT ITS CHEAPEST, BY THE REPLAY OF EVERY CALL SINCE v4-LIGHT (the user, 2026-11-27: "每个地方的cache都是最省钱的
#: 吗 ... 改成light版本以来所有数据都重放" - "你其它cache可以按现在的改"): 2,678 calls of 2026-11-25..27 replayed through the
#: cache from what each was counted (its turns, its prefix's fingerprints - models/cache_check.py - and where its first
#: turn read from, how long before), at five minutes, an hour and none; checked first against the bill as it was
#: ($182.20 replayed, $181.53 counted). Changed where it saves $0.10 or more on 5 calls or more: those made once, their
#: write never read - none (an hour's write is twice the input); those read again within minutes - five minutes; a
#: room's design and its look, read again 5-60 minutes on - an hour. Together $19.91 of $182 in 2.7 days. The
#: heartbeat's three steps (state, notify, people) wait, to change with where the screen's text goes.
CACHE_TTL_BY_TASK.update({
    **{task: CACHE_OFF for task in (
        "play_day_summary", "play_milestones", "notify_model",
        "check a reminder is still so", "hang activity on its matters",
        "state_heartbeat", "heartbeat:same_notification", "brief the user", "work_draft", "todo_check")},
    **{task: "5m" for task in ("work_session_reviewer", "chat_digest")},
    # THE CHAT (agent_instruction) AND WHAT FOLLOWS ITS ANSWER (chat_after_answer) LEFT AT CLAUDE CODE'S OWN HOUR (the
    # user, 2026-11-27: "改回一小时"): the replay had them at five minutes, but those days the application was started
    # again and again - each start a new live session, its conversation written whole - so the hour was never seen to
    # read; in use, messages 5-30 minutes apart read the conversation back from the hour's cache (2026-11-24: five
    # minutes cost the chat about four times as much).
    **{task: "1h" for task in ("play_world_room:new", "play_world_room_look:new")},
    # THE HEARTBEAT'S THREE STEPS, NONE (the user, 2026-11-27: "再一起改"): with the record moved from their shared system
    # prompt into each step's own message (heartbeat.py RECORD_OPENS), nothing of one is read by another - by the
    # replay, all three none $30.48 against $31.92 at five minutes in 2.7 days.
    # (The notifications step's, its review's and the triggers' went with them, 2026-12-15.)
    **{task: CACHE_OFF for task in ("heartbeat:step_state", "heartbeat:step_people")},
    # THE WORK'S CALLS, FIVE MINUTES (the user, 2026-12-02: "可以"): left at Claude Code's own hour, their writes were 62%
    # of the work's $43.7 in two days (2026-12-01/02, by the calls as recorded) - an hour's write is twice the input,
    # five minutes' a quarter more - and the hour was never read: each run, and each resume hours later, writes its
    # prefix again (~100k); within one its turns come seconds apart. About $11 of the $43.7. The urgent reviewer had
    # been missed beside the ordinary one (five minutes since 2026-11-27).
    **{task: "5m" for task in ("work_session", "work_session_urgent", "work_session_urgent_reviewer",
                               "work_monitor", "work_step")},
    # A WORK'S OWN RUN AND ITS PRIVACY CHECK, FIVE MINUTES TOO (the user, 2026-12-22: "是的，改成5分钟"): left at the
    # hour, a routine's run of 2026-12-21 wrote ~70k tokens at twice the input ($0.56 of its $0.62) and its privacy
    # check ~59k ($0.47 of $0.54) - each run new, its turns seconds apart, the next hours later: the hour never read.
    **{task: "5m" for task in ("work_run", "work_privacy_check")},
    # THE CHAT, FIVE MINUTES TOO (the user, 2026-12-02: "那你改成5min吧"): replayed over 2026-12-01/02 (17 calls), $8.65
    # at five minutes against $11.49 at the hour - its messages came hours apart, or its session was begun again; once
    # only (13.6 minutes) the hour was read. Its follow-up (chat_after_answer) left at the hour.
    "agent_instruction": "5m",
    # THE WAITING CHECK, FIVE MINUTES (the user, 2026-12-02: "好的"): it opens records it asks for (`expand`) and is asked
    # again, seconds later, with its whole first message before them - 11 of its 18 looks in 2026-12-01/02, that message
    # paid twice (up to 300k characters, $0.59 each). Read back, about $1.10 of its $4.19 saved.
    "hanging_check": "5m"})
#: THE REFLECTION'S CALLS (the user, 2026-12-15: "你那个缓存能不能优化"), by a trial reflection of that day (87 calls,
#: replayed at an hour / five minutes / none: $10.64 / $7.60 / $7.47 at the best of each): those that read their own
#: turns or a shared opening again within seconds - the searches' analysis and change with their tries - five minutes;
#: those made once, never read again - none (an hour's write is twice the input, five minutes' a quarter more).
CACHE_TTL_BY_TASK.update({
    **{task: "5m" for task in ("search_tuning", "search_tuning_apply")},
    # THE DIRECT LOOK (the user, 2026-12-17), opening originals and searching over many turns: its first message read back
    # at each - five minutes. The hours' things, set out and then settled, are each made in one turn: none.
    "reflection_find": "5m",
    **{task: CACHE_OFF for task in ("reflection_sort", "reflection_sort_settle")},
    **{task: CACHE_OFF for task in ("reflection_plan", "reflection_edit")},
    # THE RANDOM WANDER'S (the old reflection's wander.py, deleted 2026-12-20; the user, 2026-12-16: "v5就行"): each made once - a batch's
    # opening shared with the lesson's other batches is below what the small model caches - none.
    **{task: CACHE_OFF for task in ("reflection_wander_pick", "reflection_wander_translate",
                                    "reflection_wander_small", "reflection_wander_review")}})


def cache_setting_of(env: Any) -> str:
    """THE CACHE'S LIFETIME A CALL WAS RUN WITH (the user, 2026-11-24: "所有prompt调用在debugger模式运行的情况下都记录cache
    cost, 真实cost, 是否hit cache之类"): "off" (DISABLE_PROMPT_CACHING), "5m" / "1h" (CLAUDE_CODE_PROMPT_CACHE_TTL), or
    "default" - Claude Code's own. From the environment the client was given, so the user's own setting counts too."""
    try:
        if str(env.get("DISABLE_PROMPT_CACHING") or "").strip() not in ("", "0"):
            return CACHE_OFF
        return str(env.get("CLAUDE_CODE_PROMPT_CACHE_TTL") or "").strip() or "default"
    except Exception:                              # pragma: no cover - a record, never the call
        return ""


def _envelope_details(payload: Dict[str, Any]) -> Dict[str, Any]:
    """What the envelope says of the call besides its four counts (ModelUsage.details): the cache's write by its
    lifetime (`usage.cache_creation` - ephemeral_5m / ephemeral_1h), its turns, how long it took. Read by the
    Debugger's cache record only; nothing said, nothing kept. The lifetime asked defaults to the process's own
    environment (a ready process's call, a live session's turn) - a one-time call says its own (`_invoke`)."""
    details: Dict[str, Any] = {"cache_setting": cache_setting_of(os.environ)}
    try:
        usage = payload.get("usage") or {}
        split = usage.get("cache_creation") if isinstance(usage, dict) else None
        if isinstance(split, dict):
            details["cache_5m"] = int(split.get("ephemeral_5m_input_tokens") or 0)
            details["cache_1h"] = int(split.get("ephemeral_1h_input_tokens") or 0)
        for key, name in (("num_turns", "turns"), ("duration_ms", "duration_ms"),
                          ("duration_api_ms", "duration_api_ms")):
            if payload.get(key) is not None:
                details[name] = int(float(payload.get(key) or 0))
    except (TypeError, ValueError, AttributeError):
        pass
    return details


#: The most pictures sent with one call, the latest: a document's pages too.
MOST_PICTURES = 24


def with_pictures(command: List[str], prompt: str, pictures: List[Dict[str, str]]) -> tuple:
    """A CALL THAT CARRIES PICTURES (the user, 2026-11-04: "正常claude/gpt都能读文件和图片"):
    the client takes a prompt as text, and a picture said in words never reached
    the model. Given as a message of its stream instead - measured - the words
    and then each picture as the picture it is. A call with none is as ever."""
    if not pictures:
        return command, prompt
    at = command.index("-p") + 1
    message = {"type": "user", "message": {"role": "user", "content": [
        {"type": "text", "text": prompt},
        *[{"type": "image", "source": {"type": "base64", "media_type": one["media_type"],
                                       "data": one["data"]}} for one in pictures[-MOST_PICTURES:]]]}}
    return ([*command[:at], "--input-format", "stream-json", *command[at:]],
            json.dumps(message, ensure_ascii=False) + "\n")


def _unconfined_checks(request: ModelRequest) -> Any:
    """Without the sandbox: the agent's check of the client's own tools,
    for its hook (agent/work/unconfined.py) - each refusal told."""
    spec = request.unconfined
    if not spec:
        return None
    from ...agent.work import unconfined
    places = [Path(str(one)) for one in spec.get("places") or []]
    told = spec.get("on_denied")

    def checks(body: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if body.get("hook_event_name") not in (None, "PreToolUse"):
            return None
        why = unconfined.hook(body, places)
        if why is None:
            return None
        if callable(told):
            told(str(body.get("tool_name") or ""), body.get("tool_input") or {}, why)
        return unconfined.denied_answer(why)
    return checks


def read_rule(place: str) -> str:
    """A place denied to Read, as Claude Code writes one: an absolute path as
    //c/Users/... (a Windows drive as its lower-case letter), a folder with
    everything in it."""
    path = Path(place)
    text = path.as_posix()
    if len(text) >= 2 and text[1] == ":":
        text = "/" + text[0].lower() + text[2:]
    text = "/" + text.rstrip("/") if text != "/" else "/"
    if path.is_dir() or text.endswith("/") or not path.exists():
        return f"Read({text.rstrip('/')}/**)" if text != "/" else "Read(//**)"
    return f"Read({text})"


def _system_to_file(command: List[str]) -> "tuple[str, Optional[Path]]":
    """The command's system prompt moved into a file of its own - the
    command then names the file (--append-system-prompt-file). The prompt,
    and the file to remove once the call is over; none when there is none."""
    import tempfile
    flag = next((one for one in ("--append-system-prompt", "--system-prompt") if one in command), "")
    if not flag:
        return "", None
    at = command.index(flag)
    system = command[at + 1]
    handle, name = tempfile.mkstemp(prefix="pa-system-", suffix=".txt")
    with os.fdopen(handle, "w", encoding="utf-8") as written:
        written.write(system)
    command[at:at + 2] = [flag + "-file", name]
    return system, Path(name)


def _settings_to_file(command: List[str]) -> Optional[Path]:
    """The command's settings (the web hooks) moved into a file of their own
    - a path, not JSON, on a command line a shell may read; the file to
    remove once the call is over, or None."""
    import tempfile
    if "--settings" not in command:
        return None
    at = command.index("--settings")
    handle, name = tempfile.mkstemp(prefix="pa-settings-", suffix=".json")
    with os.fdopen(handle, "w", encoding="utf-8") as written:
        written.write(command[at + 1])
    command[at + 1] = name
    return Path(name)


class ClaudeCodeProvider(ModelProvider):
    """CLAUDE CODE, THE COMMAND LINE: `claude` as installed on its own. The
    Claude desktop application's client is another provider
    (`ClaudeDesktopProvider`): a different program, signed in on its own,
    perhaps to another account - so chosen as itself, never in place of
    this one."""

    provider_id = "claude_code"
    display_name = "Claude Code CLI"
    kind = "client"
    #: Which of `CLIENTS` this provider runs.
    client = "cli"

    def __init__(self, credentials: Any = None,
                 workspace: Any = None,
                 timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
                 settings: Any = None) -> None:
        self.credentials = credentials
        self.workspace = workspace
        # Which installed client answers is the user's explicit choice.
        self.settings = settings
        self.timeout_seconds = timeout_seconds
        self._usage = UsageSnapshot()
        self._status_cache: Optional[Dict[str, Any]] = None
        self._status_client: Optional[str] = None
        self._status_checked_at = 0.0
        #: What was last said in the log of it - each said again only when
        #: it changes - and whether it is looked for next on the PATH as the
        #: system has it now first (`forget`).
        self._said: Dict[str, Any] = {}
        self._fresh = False
        #: When the client's version was last looked at, of which client,
        #: and what it was; one asking by aliases at a time.
        self._version_seen: tuple = (0.0, None, "")
        self._asking = threading.Lock()
        #: WHAT TAKES ITS LOGIN OVER (claude_login_override.py; the user, 2026-11-24: "要加"): what was found by name,
        #: and when - and, once a call was refused for it, the words said of it and what was found then.
        self._overrides_seen: tuple = (0.0, [], None)
        self._login_refused: Optional[tuple] = None

    # -- availability -------------------------------------------------------
    def executable(self) -> Optional[str]:
        """The client that will actually answer, or None if there is none."""
        client, path, problem = self._resolve()
        if self._changed("found", (client, path)):
            if path:
                log.info("%s found: %s (%s)", self.display_name, path, client)
            else:
                log.warning("%s not found: %s", self.display_name, problem or "not installed")
        return path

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
        """EVERYTHING KEPT OF THE CLIENT LET GO, AS A RESTART WOULD (the user,
        2026-10-29): whether it is signed in, its version - and it is looked
        for again, on the PATH as the system has it now first."""
        self._status_cache = None
        self._status_client = None
        self._status_checked_at = 0.0
        self._said = {}
        self._fresh = True
        self._version_seen = (0.0, None, "")
        self._overrides_seen = (0.0, [], None)
        self._login_refused = None
        log.info("%s: what was kept of it let go - looked for and asked again",
                 self.display_name)

    # -- the models, as the client names them ---------------------------------
    def _learned(self) -> List[Dict[str, Any]]:
        """The models the client named by an alias that the list did not have."""
        getter = getattr(self, "settings", None)
        try:
            said = getter.get(f"{self.provider_id}_learned_models") if getter else None
        except Exception:                                   # pragma: no cover
            said = None
        return [one for one in said or [] if isinstance(one, dict)
                and str(one.get("id") or "").startswith("claude-")]

    def _keep(self, key: str, value: Any) -> None:
        getter = getattr(self, "settings", None)
        if getter is None:
            return
        try:
            getter.set(f"{self.provider_id}_{key}", value, internal=True)
        except Exception:                                   # pragma: no cover
            log.debug("could not keep %s", key, exc_info=True)

    def cli_version(self, cli: str) -> str:
        """`<client> --version`: its first line, or "" when it says none."""
        try:
            done = children.run(
                [cli, "--version"], capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=STATUS_TIMEOUT_SECONDS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                if sys.platform.startswith("win") else 0)
        except (OSError, subprocess.SubprocessError) as exc:
            if self._changed("version", str(exc)):
                log.warning("%s's version could not be read: %s", self.display_name, exc)
            return ""
        return ((done.stdout or "").strip().splitlines() or [""])[0][:80]

    def models_by_alias(self, force: bool = False) -> Dict[str, Any]:
        """The model each alias means, asked of the client - only when its
        version is not the one last asked of (`force`: its version read
        again, now): a call of one word by each. One it names that the list
        does not have is added and kept."""
        if not self._asking.acquire(blocking=force):
            return {"checked": False, "why": "already being asked"}
        try:
            cli = self.executable()
            if not cli:
                return {"checked": False, "why": "not installed"}
            now = time.time()
            at, seen, version = self._version_seen
            if force or seen != cli or now - at > VERSION_LOOK_SECONDS:
                version = self.cli_version(cli)
                self._version_seen = (now, cli, version)
            getter = getattr(self, "settings", None)
            asked_of = getter.get(f"{self.provider_id}_models_checked") if getter else None
            if version and asked_of == version:
                log.info("%s %s: the version already asked of - no model asked",
                         self.display_name, version)
                return {"checked": False, "why": "the same version", "version": version}
            found: Dict[str, str] = {}
            failed: Dict[str, str] = {}
            for alias in ALIASES:
                try:
                    answer = self.invoke(ModelRequest(
                        messages=[{"role": "user", "content": DISCOVERY_ASK}],
                        max_tokens=16, task="model_check",
                        language=in_english("the one word")), alias)
                except Exception as exc:
                    failed[alias] = str(exc)[:200]
                    continue
                if str(answer.model or "").startswith("claude-"):
                    found[alias] = str(answer.model)
            if not found:
                log.warning("%s %s: no alias named its model - %s", self.display_name,
                            version or "?", "; ".join(f"{a}: {w}" for a, w in failed.items()))
                return {"checked": False, "why": "no alias answered", "failed": failed,
                        "version": version}
            learned = self._learned()
            known = {one.id for one in MODELS} | {one["id"] for one in learned}
            new = [model for model in dict.fromkeys(found.values()) if model not in known]
            if new:
                stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
                learned = [{"id": model, "alias": next(a for a, m in found.items() if m == model),
                            "found": stamp, "version": version} for model in new] + learned
                self._keep("learned_models", learned[:20])
            if version:
                self._keep("models_checked", version)
            log.info("%s %s: its aliases mean %s%s", self.display_name, version or "?",
                     ", ".join(f"{a} -> {m}" for a, m in found.items()),
                     f"; added to the list: {', '.join(new)}" if new else "")
            return {"checked": True, "version": version, "found": found, "new": new,
                    "failed": failed}
        finally:
            self._asking.release()

    def clients(self) -> List[Dict[str, Any]]:
        """Every kind of client, and whether it is actually here.

        A client that is not installed is still listed: the user picks it and
        is told it is not installed, which is the answer they were looking
        for. Hiding it just means the option they expected is missing.
        """
        chosen, _, _ = self._resolve()
        rows = []
        for key, spec in CLIENTS.items():
            path = self._locate(key)
            rows.append({
                "client": key,
                "display_name": spec["display_name"],
                "note": spec["note"],
                "installed": path is not None,
                "path": path or "",
                "in_use": key == chosen and path is not None,
                "install_url": spec["install_url"],
                "detail": (f"installed at {path}" if path else
                           f"not installed on this machine - {spec['install_url']}"),
            })
        return rows

    @staticmethod
    def _locate(client: str, fresh: bool = False) -> Optional[str]:
        """Where a particular kind of client is installed, if it is -
        `fresh`: on the PATH as the system has it now first."""
        spec = CLIENTS.get(client)
        if not spec:
            return None
        if spec.get("search_path"):
            # Including one installed after this application started
            # (platform_layer/programs.py).
            from ...platform_layer.programs import find_program_where
            found = find_program_where(CLI_NAME, fresh=fresh)[0]
            if found:
                return found
        for candidate in spec["candidates"]:
            for path in _found_at(candidate):
                if path.is_file() and _named_exactly(path):
                    return str(path)
        return None

    def _choice(self) -> str:
        return self.client

    #: What to do when it is not signed in.
    # A BUTTON, NOT A COMMAND (the user, 2026-11-21: "你提示的Other message里也可以加上登录链接，而不是让我去claude auth
    # login"): wherever this is shown the page puts "Sign in to Claude Code" beside it (api/web/sign-in-link.js).
    SIGN_IN = "Claude Code is not signed in."            # (the link once per message: "写了两遍", 2026-11-21)

    def _chosen_path(self) -> str:
        getter = getattr(self, "settings", None)
        try:
            return str(getter.get("local_client_path") if getter else "") or ""
        except Exception:                                   # pragma: no cover
            return ""

    @staticmethod
    def _resolve_choice(choice: str, explicit_path: str = "", fresh: bool = False) -> tuple:
        """Which client answers, as (client key, path, why not).

        A choice the user made is honoured or reported - never quietly
        replaced by a different client that happens to be installed, which
        would make "signed in" refer to an account they did not pick.
        """
        if explicit_path:
            path = Path(explicit_path).expanduser()
            if path.is_file():
                return "custom", str(path), None
            return "custom", None, f"the client set here is not at {explicit_path}"
        if choice in CLIENTS:
            found = ClaudeCodeProvider._locate(choice, fresh)
            if found:
                return choice, found, None
            spec = CLIENTS[choice]
            return choice, None, (f"{spec['display_name']} is not installed on this "
                                  f"machine; install it from {spec['install_url']}, "
                                  f"or choose a different client")
        for key in CLIENT_ORDER:
            found = ClaudeCodeProvider._locate(key, fresh)
            if found:
                return key, found, None
        # THE COMMAND-LINE CLIENT'S ADDRESS, BY DEFAULT (the user, 2026-12-21, a new Mac with neither: "我现在没装CLI, 你要
        # 默认给我CLI的安装地址让我去装"): answers always come from a command-line client.
        return "auto", None, (f"no Claude client is installed on this machine; install Claude Code, its command-line "
                              f"client, from {CLIENTS['cli']['install_url']}")

    def _resolve(self) -> tuple:
        fresh, self._fresh = getattr(self, "_fresh", False), False
        return self._resolve_choice(self._choice(), self._chosen_path(), fresh)

    def _auth_status(self, force: bool = False) -> Dict[str, Any]:
        """Whether the client is signed in, asked at most once a minute.

        It is a local question, but answering it starts a process, and the
        panels that show provider state refresh on a timer.

        There are three answers here, not two: signed in, not signed in, and
        *could not ask*. The third used to be reported as the second, which
        told the user their client was signed out when in truth this
        application had failed to run it - so they went looking for a sign-in
        problem that did not exist. The reason is kept, and reported as itself.
        """
        now = time.time()
        cli = self.executable()
        # The cache is keyed on the client it describes: switching clients must
        # not inherit the previous one's answer, which would attribute one
        # account's sign-in to another.
        if (not force and self._status_cache is not None
                and self._status_client == cli
                and now - self._status_checked_at < STATUS_CACHE_SECONDS):
            return self._status_cache
        started = time.monotonic()
        status = self._ask_client(cli)
        seconds = time.monotonic() - started
        state = ("signed in" if status.get("loggedIn") else
                 "unreachable" if status.get(UNREACHABLE) else "signed out")
        if self._changed("sign-in", state):
            if state == "signed in":
                log.info("%s sign-in: signed in (%.1f s)", self.display_name, seconds)
            elif state == "unreachable":
                log.warning("%s sign-in could not be checked after %.1f s: %s",
                            self.display_name, seconds, status.get(UNREACHABLE))
            else:
                log.warning("%s sign-in: not signed in (%.1f s)", self.display_name, seconds)
        self._status_cache = status
        self._status_client = cli
        self._status_checked_at = now
        return status

    def _ask_client(self, cli: Optional[str]) -> Dict[str, Any]:
        """Run the sign-in probe once, recording why it failed if it did."""
        if not cli:
            return {}
        try:
            completed = children.run(
                [cli, "auth", "status", "--json"], capture_output=True, text=True,
                encoding="utf-8", errors="replace",
                timeout=STATUS_TIMEOUT_SECONDS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                if sys.platform.startswith("win") else 0,
            )
        except subprocess.TimeoutExpired:
            reason = (f"{cli} did not answer within "
                      f"{STATUS_TIMEOUT_SECONDS:.0f}s")
            log.warning("the sign-in probe timed out: %s", reason)
            return {UNREACHABLE: reason}
        except (OSError, subprocess.SubprocessError) as exc:
            reason = f"{cli} could not be run ({exc})"
            log.warning("the sign-in probe failed: %s", reason)
            return {UNREACHABLE: reason}
        if completed.returncode != 0:
            # A STATUS IS AN ANSWER, WHATEVER THE EXIT CODE. Signed out, the
            # client prints {"loggedIn": false, ...} and exits non-zero -
            # and that was read as "the probe failed", logged as a warning,
            # and treated as "could not check, so carry on". The agent then
            # called a model it was not signed in to, every call was
            # refused, and nobody was asked to sign in.
            try:
                parsed = json.loads(completed.stdout or "")
            except ValueError:
                parsed = None
            if isinstance(parsed, dict) and "loggedIn" in parsed:
                return parsed
            # Both streams: this client reports some failures on stdout.
            said = ((completed.stderr or "").strip()
                    or (completed.stdout or "").strip())[:200]
            lowered = said.lower()
            # A client that ran and said "not signed in" is an answer, not a
            # failure to ask - and it is the one the user can act on.
            if any(w in lowered for w in ("login", "logged in", "not authenticated")):
                return {}
            reason = said or f"{cli} exited with code {completed.returncode}"
            log.warning("the sign-in probe failed: %s", reason)
            return {UNREACHABLE: reason}
        try:
            parsed = json.loads(completed.stdout or "{}")
        except ValueError:
            reason = f"{cli} answered with something this application could not read"
            log.warning("the sign-in probe failed: %s", reason)
            return {UNREACHABLE: reason}
        return parsed if isinstance(parsed, dict) else {}

    # -- what takes its login over --------------------------------------------
    # A KEY SET ELSEWHERE, SAID AS ITSELF (the user, 2026-11-24: "要加"): a key or token in the environment or in a
    # settings file's "env" block takes precedence over the browser's sign-in, and when it is stale every call is
    # refused as "Not logged in" while the status still says loggedIn - signing in again changes nothing. Found by
    # name only (claude_login_override.py): no value is read out, logged, kept or shown, and no file of the user's is
    # changed - the fix is theirs.
    def login_overrides(self, force: bool = False) -> List[Dict[str, Any]]:
        """What takes the place of its browser login, by name (claude_login_override.login_overrides) - looked at
        at most once a minute, as the sign-in is."""
        status = getattr(self, "_status_cache", None) or {}
        key = (bool(status.get("loggedIn")), str(status.get("authMethod") or ""), str(self.workspace or ""))
        at, found, seen = getattr(self, "_overrides_seen", (0.0, [], None))
        if not force and at and seen == key and time.time() - at < STATUS_CACHE_SECONDS:
            return found
        try:
            found = login_override.login_overrides(status, workdir=self.workspace)
        except Exception:                                   # pragma: no cover - never a reason to fail a call
            log.debug("what takes %s's login over could not be looked at", self.display_name, exc_info=True)
            found = []
        self._overrides_seen = (time.time(), found, key)
        if found and self._changed("login override", login_override.log_line(found)):
            log.info("%s: set in place of its Claude login, by name: %s", self.display_name,
                     login_override.log_line(found))
        return found

    @staticmethod
    def _overrides_signature(found: List[Dict[str, Any]]) -> tuple:
        return tuple(sorted((str(one.get("where")), str(one.get("name"))) for one in found
                            if one.get("kind") != login_override.CONTEXT))

    def _user_settings_path(self) -> str:
        status = getattr(self, "_status_cache", None) or {}
        return str(login_override.settings_files(status, managed=[])[0][0])

    def _login_refusal(self) -> str:
        """The words said when a call was refused for what takes its login over - for as long as that is found still
        (removed, or "Check again" pressed - `forget` - and it is let go)."""
        kept = getattr(self, "_login_refused", None)
        if not kept:
            return ""
        message, signature = kept
        if self._overrides_signature(self.login_overrides()) != signature:
            self._login_refused = None
            (getattr(self, "_said", None) or {}).pop("login refused", None)
            log.info("%s: what took its login over is not found any more", self.display_name)
            return ""
        return message

    def _explained(self, exc: ModelInvocationError) -> ModelInvocationError:
        """A sign-in refusal that a key set elsewhere explains, said as that: where, which name, how to remove it - in
        place of "Not logged in", which sent the user to sign in again for nothing. Any other failure as it was."""
        verdict = getattr(exc, "availability", None)
        if verdict is None or verdict.state not in (AvailabilityState.AUTHENTICATION_REQUIRED,
                                                    AvailabilityState.CREDENTIAL_INVALID):
            return exc
        found = self.login_overrides(force=True)
        message = login_override.refused_message(
            found, precedence=login_override.PRECEDENCE in str(verdict.reason or "").lower(),
            settings_path=self._user_settings_path())
        if not message:
            return exc                                      # nothing found: said as ever
        if self._changed("login refused", message):
            log.warning("%s: %s", self.display_name, message)   # names and paths only, as the message
        self._login_refused = (message, self._overrides_signature(found))
        explained = ModelInvocationError(message, replace(
            verdict, state=AvailabilityState.CREDENTIAL_INVALID, reason=message,
            failure_class=FailureClass.USER_ACTION_REQUIRED))
        explained.__dict__.update({k: v for k, v in exc.__dict__.items() if k != "availability"})
        return explained

    def list_models(self) -> List[ModelDescriptor]:
        # The ones the client named by an alias first: they are the newest.
        known = {one.id for one in MODELS}
        added = [ModelDescriptor(one["id"], _display_name(one["id"]), 1_000_000, 128_000,
                                 reasoning_efforts=list(EFFORTS))
                 for one in self._learned() if one["id"] not in known]
        return added + list(MODELS)

    def accepts_model_id(self, model: str) -> bool:
        # A name of the list, one the client named, or an alias it still takes.
        return (model in ALIASES or any(one.id == model for one in MODELS)
                or any(one["id"] == model for one in self._learned()))

    def get_auth_methods(self) -> List[AuthMethod]:
        # The tool holds its own sign-in; this application stores nothing.
        return [AuthMethod.NONE]

    def get_auth_status(self) -> AuthStatus:
        client, path, problem = self._resolve()
        if not path:
            return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.NONE,
                              detail=problem
                              or f"{CLI_NAME} is not installed on this machine")
        status = self._auth_status()
        if status.get("loggedIn"):
            account = status.get("email") or status.get("orgName")
            plan = status.get("subscriptionType")
            # Which client is signed in matters: two clients on one machine can
            # be signed in to different accounts, and the bill follows this one.
            name = CLIENTS.get(client, {}).get("display_name", "the chosen client")
            # Signed in, by its own word - but its calls refused for a key set elsewhere: that said, not "signed in"
            # (the user, 2026-11-24: "要加"). Still AUTHENTICATED: signing in again would change nothing.
            refused = self._login_refusal()
            return AuthStatus(
                CredentialState.AUTHENTICATED, AuthMethod.NONE, account=account,
                detail=refused or (f"signed in to {name}"
                                   + (f" ({plan})" if plan else "")
                                   + "; this application stores no credential for it"),
            )
        unreachable = status.get(UNREACHABLE)
        if unreachable:
            name = CLIENTS.get(client, {}).get("display_name", "the chosen client")
            return AuthStatus(
                CredentialState.ERROR, AuthMethod.NONE,
                detail=f"could not ask {name} whether it is signed in: {unreachable}. "
                       f"It will still be tried.")
        # Which client is not signed in, named (as the reports name it): "Claude Code (command line) is not signed in."
        name = CLIENTS.get(client, {}).get("display_name", "")
        return AuthStatus(CredentialState.AUTHENTICATION_REQUIRED, AuthMethod.NONE,
                          detail=f"{name} is not signed in." if name else self.SIGN_IN)

    def authenticate(self, config: Dict[str, Any]) -> AuthStatus:
        # There is nothing to authenticate here: the tool owns its sign-in.
        return self.get_auth_status()

    def logout(self) -> AuthStatus:
        return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.NONE,
                          detail=f"sign out with `{CLI_NAME} auth logout`")

    def check_availability(self, model: str) -> ModelAvailability:
        now = datetime.now(timezone.utc)
        _, path, problem = self._resolve()
        if not path:
            # The reason names the client the user actually chose: "claude is
            # not installed" is not an answer to "use the desktop application".
            return ModelAvailability(
                available=False, state=AvailabilityState.PROVIDER_UNAVAILABLE,
                reason=problem or f"{CLI_NAME} is not installed on this machine",
                checked_at=now, failure_class=FailureClass.USER_ACTION_REQUIRED)
        status = self._auth_status()
        if status.get(UNREACHABLE):
            # We could not ask. That is not grounds to refuse the user an
            # answer: the client itself is the authority, so let it decide,
            # and classify this as temporary so nothing is blocked on it.
            log.info("proceeding without a sign-in check: %s", status[UNREACHABLE])
            return ModelAvailability(
                available=True, state=AvailabilityState.AVAILABLE,
                authentication_valid=False, checked_at=now,
                reason=f"the sign-in state could not be checked: {status[UNREACHABLE]}",
                failure_class=FailureClass.TEMPORARY)
        if not status.get("loggedIn"):
            return ModelAvailability(
                available=False, state=AvailabilityState.AUTHENTICATION_REQUIRED,
                reason=self.SIGN_IN,
                checked_at=now, failure_class=FailureClass.USER_ACTION_REQUIRED)
        # A KEY SET ELSEWHERE, NOT ACCEPTED (claude_login_override.py; the user, 2026-11-24): said till it is removed
        # or "Check again" is pressed - not tried again and again behind a "signed in".
        refused = self._login_refusal()
        if refused:
            return ModelAvailability(
                available=False, state=AvailabilityState.CREDENTIAL_INVALID, reason=refused,
                checked_at=now, failure_class=FailureClass.USER_ACTION_REQUIRED)
        return ModelAvailability(available=True, state=AvailabilityState.AVAILABLE,
                                 authentication_valid=True, checked_at=now,
                                 failure_class=FailureClass.TEMPORARY)

    # -- invocation ---------------------------------------------------------
    def _prompt(self, request: ModelRequest) -> str:
        """Render the conversation as one prompt.

        The tool takes a prompt, not a message list, so the roles are named in
        the text; dropping them would leave the model unable to tell what it
        said from what the user said.
        """
        parts: List[str] = []
        for message in request.messages:
            role = str(message.get("role", "user"))
            content = message.get("content")
            speaker = {"user": "User", "assistant": "Assistant"}.get(role, role.title())
            if isinstance(content, list):           # tool results and blocks
                results = self._tool_results(content)
                if results is not None:
                    # What a tool returned is not the user speaking. The API
                    # carries a tool result on a user turn, which is its
                    # convention and invisible there; rendered into a
                    # transcript it reads as the user pasting a block of JSON,
                    # and an answer built on it gets disowned - "these are
                    # from my own records, not from checking just now".
                    parts.append(results)
                    continue
                # Text, a picture said where it was - never its bytes.
                from ..vision import text_of
                content = text_of(content)
            parts.append(f"{speaker}: {content}")
        parts.append("Assistant:")
        # The pictures themselves go with the prompt (`with_pictures`).
        return "\n\n".join(parts).replace("[a picture]", "[a picture, shown with this message]")

    @staticmethod
    def _tool_results(blocks: List[Any]) -> Optional[str]:
        """The blocks rendered as tool output, or None if that is not what they are."""
        return tool_results(blocks)

    def _system(self, request: ModelRequest, native: bool = False) -> str:
        pieces = [request.system] if request.system else []
        if request.tools and native:
            pieces.append(NATIVE_TOOLS)
            if request.own_commands:
                pieces.append(OWN_COMMANDS_NOTE)
        elif request.tools:
            # Each tool with its whole argument schema, not only its name:
            # see describe_tools for why a name alone was not enough.
            pieces.append(TOOL_PROTOCOL.format(tools=describe_tools(request.tools)))
        return "\n\n".join(piece for piece in pieces if piece)

    def _command(self, request: ModelRequest, model: str,
                 session_id: Optional[str] = None, bridge: Any = None) -> List[str]:
        if request.unconfined:
            return self._unconfined_command(request, model, session_id, bridge)
        # ITS OWN COMMANDS AND FILES, IN ITS OWN AUTO MODE (`ModelRequest.own_commands`; the user, 2026-12-21).
        own = bool(request.own_commands) and bridge is not None
        command = [
            self.executable() or CLI_NAME,
            # The prompt is written to stdin, not passed as an argument: a
            # conversation grows with every turn and tool result, and a command
            # line has a hard length limit that it would eventually cross -
            # silently, and only for the users who had talked longest.
            "-p",
            # Read as it comes: what the client is doing - thinking, writing,
            # calling a tool - arrives as it does it, so a call is ended when
            # it falls SILENT, not when a clock runs out (see
            # DEFAULT_TIMEOUT_SECONDS); and its last line is the envelope.
            "--output-format", "stream-json", "--verbose", "--include-partial-messages",
            "--model", model,
            # How hard it thinks, as chosen for this model on the list.
            *(["--effort", request.reasoning_effort]
              if request.reasoning_effort in EFFORTS else []),
            # It is asked to answer, not to act. The guarantee is the absence
            # of --permission-mode bypassPermissions: under -p nothing can
            # approve a tool, so a tool that needs approval is refused. The
            # deny list is a second layer.
            "--disallowed-tools", *[one for one in DENIED_TOOLS
                                    if not (request.builtin_web and one in BUILTIN_WEB)
                                    and not (request.native_read is not None
                                             and one in NATIVE_READ)
                                    and not (own and one in OWN_COMMAND_TOOLS)],
            # Its own reading tools denied every place the agents may not read.
            *[read_rule(one) for one in request.native_read or []],
            # And no MCP servers at all, since none are passed with it.
            #
            # Without this the client inherits whatever the *user* has
            # configured in their own Claude Code - document connectors, issue
            # trackers, anything. Those are tools this application never chose
            # to grant, cannot see, and does not sandbox, and the model
            # reaches for them: asked to set a reminder it answered in terms
            # of the connectors it had found, having tried to call the agent's
            # own scheduler as if it were one of them. What the agent may do
            # is decided by the agent's tool layer (sections 31, 107), and
            # that decision is worth nothing if another program's
            # configuration can add to it.
            "--strict-mcp-config",
            # Nothing kept of the call in the user's own ~/.claude: every
            # call of the application's was written there as a session of
            # theirs - thousands of them, outside the application's folders.
            # The application keeps its own record of every call (the run's
            # transcript, the model-call log).
            "--no-session-persistence",
        ]
        # The client writes a transcript of this run into its own session
        # store, and that store is what the assistant listener reads. Left
        # unnamed, every model call came back a moment later as activity at
        # the user's desk - the agent hearing its own voice. Naming the
        # session with a mark the listener recognises closes that loop, and
        # the mark travels on the id itself, so it still reads as ours in a
        # transcript found by a later process (section 18, as amended).
        if session_id:
            command += ["--session-id", session_id]
        # ITS OWN WEB TOOLS ARE NEVER ALLOWED HERE: not denied either, each
        # search and page is let through by the hook alone, when the agent's
        # checks pass (`ToolBridge.hook_settings`) - so a hook that cannot
        # run lets nothing through: under -p nothing else can approve it.
        web: List[str] = []
        if request.native_read is not None:
            web += list(NATIVE_READ)
        # THE USER'S CHROME, EACH STEP CHECKED (runtime/chrome_guard.py; the user, 2026-12-21): Claude in Chrome alone of
        # what is theirs (--strict-mcp-config above keeps the rest out), each of its steps let through by the hook.
        chrome = bridge is not None and getattr(bridge, "chrome", None) is not None
        checked_web = request.builtin_web and getattr(bridge, "guard", None) is not None
        if checked_web or chrome or own:
            # ITS OWN WEB TOOLS, CHECKED: the hooks before and after each
            # search and page, answered by this call's server - in a file
            # of its own when the call runs (`_settings_to_file`) - and, with
            # its own commands, before each of them and each file it touches.
            command += ["--settings", json.dumps(bridge.hook_settings(unconfined=own, web=checked_web,
                                                                      chrome=chrome))]
        if own:
            # what its own auto mode would ask a person about, asked on a card (`own_runner`); the rest it decides
            from .mcp_bridge import tool_name
            command += ["--permission-mode", "auto", "--permission-prompt-tool", tool_name(ASK_TOOL)]
        if chrome:
            from ...runtime.chrome_guard import allowed as chrome_tools
            command += ["--chrome"]
            web += chrome_tools()
        # The tools allowed by name - never the flag with none after it: it
        # takes the next word for its own, and an option after it is lost
        # (measured: the settings above, so no hook ran).
        allowed = [*(bridge.allowed() if bridge is not None else []), *web]
        if bridge is not None:
            # The agent's tools, natively: this call's server and nothing
            # else (--strict-mcp-config above), its tools allowed by name.
            command += ["--mcp-config", bridge.config()]
        if allowed:
            command += ["--allowedTools", *allowed]
        system = self._system(request, native=bridge is not None)
        # LEAN WHEN NONE OF ITS OWN TOOLS ARE WANTED (the user, 2026-11-22: "每次调用模型都要经过 Claude Code 命令行，光启动就
        # 要几秒 ... 这个才是问题呀"): measured, a one-word answer took 5.9-7.6 s with the client's own instructions and
        # tools (~28k tokens sent each time) and 2.7-3.5 s without - the model itself 0.6-0.7 s either way. A call that
        # uses no tool of the client's (no agent tools through it, no web of its own, no reading of its own) gets only
        # the app's instructions in place of the client's, no tools, none of the user's settings, plugins or hooks.
        lean = bridge is None and not request.builtin_web and request.native_read is None
        # And a call of a kind measured to answer as well so (LEAN_WITH_ITS_TOOLS, 2026-11-24) whose tools are the
        # agent's alone, over its server: they stay - "--tools=" takes away only the client's own.
        lean = lean or (bridge is not None and request.task in LEAN_WITH_ITS_TOOLS and not request.builtin_web
                        and request.native_read is None and not request.unconfined and not request.live)
        if lean:
            # "--flag=" for an empty value: an empty argument can be lost on its way through a launcher script.
            command += ["--tools=", "--setting-sources=", "--disable-slash-commands",
                        "--system-prompt", system or "Answer what is asked."]
        elif request.task in OWN_WORDS_TASKS and not request.unconfined:
            given = [*(NATIVE_READ if request.native_read is not None else ()),
                     *(BUILTIN_WEB if request.builtin_web else ()), *(OWN_COMMAND_TOOLS if own else ())]
            command += [f"--tools={','.join(given)}", "--system-prompt", system or "Answer what is asked."]
        elif system:
            command += ["--append-system-prompt", system]
        return command

    def _unconfined_command(self, request: ModelRequest, model: str,
                            session_id: Optional[str], bridge: Any) -> List[str]:
        """WITHOUT THE SANDBOX (agent/work/unconfined.py): its own tools - all
        but those that reach anyone, arrange for later or publish - in its
        "auto" permission mode, with NOBODY to answer a permission prompt:
        whatever would need one is refused at once. Never the places listed
        (deny rules for its file tools; its hook, answered by the agent, for
        every command and file before it runs). It works from the work's
        folder. Otherwise as any call: no MCP server but the agent's, no
        session kept in the user's ~/.claude."""
        from ...agent.work.unconfined import CLAUDE_STILL_DENIED
        spec = request.unconfined or {}
        places = [str(one) for one in spec.get("places") or []]
        denied = list(CLAUDE_STILL_DENIED)
        for place in places:
            rule = read_rule(place)
            denied += [rule, rule.replace("Read(", "Edit(", 1),
                       rule.replace("Read(", "Write(", 1)]
        command = [
            self.executable() or CLI_NAME, "-p",
            "--output-format", "stream-json", "--verbose", "--include-partial-messages",
            "--model", model,
            *(["--effort", request.reasoning_effort]
              if request.reasoning_effort in EFFORTS else []),
            "--permission-mode", "auto", "--permission-prompts", "none",
            "--disallowed-tools", *denied,
            "--strict-mcp-config", "--no-session-persistence",
        ]
        if spec.get("workdir"):
            command += ["--add-dir", str(spec["workdir"])]
        if session_id:
            command += ["--session-id", session_id]
        if bridge is not None:
            command += ["--settings", json.dumps(bridge.hook_settings(
                unconfined=True, web=bool(request.builtin_web and bridge.guard is not None)))]
            command += ["--mcp-config", bridge.config(), "--allowedTools", *bridge.allowed()]
        system = self._system(request, native=bridge is not None)
        if system:
            command += ["--append-system-prompt", system]
        return command

    def invoke(self, request: ModelRequest, model: str) -> ModelResponse:
        # Every way a call is made - one-time, a process kept ready, the live session - refused for a key set
        # elsewhere is said as that (`_explained`; the user, 2026-11-24: "要加"); one that answers lets it go.
        try:
            response = self._answer(request, model)
        except ModelInvocationError as exc:
            explained = self._explained(exc)
            if explained is exc:
                raise
            raise explained from exc
        if getattr(self, "_login_refused", None):
            self._login_refused = None
            (getattr(self, "_said", None) or {}).pop("login refused", None)    # a later refusal logged again
            log.info("%s answers again: what took its login over is accepted now", self.display_name)
        return response

    def _answer(self, request: ModelRequest, model: str) -> ModelResponse:
        cli = self.executable()
        if not cli:
            verdict = self.check_availability(model)
            raise ModelInvocationError(verdict.reason or "Claude Code is unavailable",
                                       verdict)
        # ONE LIVE SESSION FOR THE CONVERSATION (models/providers/claude_live.py; the user, 2026-11-22): its own system
        # text - without what changes from turn to turn, which goes with the message - and its tools served for as long
        # as it lives. Only with tools run by the agent (its server's), never without the sandbox.
        live = bool(request.live) and callable(request.tool_runner) and not request.unconfined
        if live and request.live.get("system"):
            request = replace(request, system=request.live["system"])
        # Its own reading only where the places it is denied fit on the
        # command line (Windows ends one at 32,767 characters): past that it
        # is not offered - never offered with a place left out.
        if request.native_read is not None and sum(
                len(read_rule(one)) + 1 for one in request.native_read) > READ_RULES_CHARS:
            request = replace(request, native_read=None)
        # NEVER THE APP'S SEARCH BESIDE ITS OWN (the user, 2026-10-27): it
        # has search of its own, so web_search is not offered it - anywhere.
        # Its own is used where the agent's checks hold it (the hooks the
        # call's server answers); where they cannot, it has no search at all,
        # and the app's page readers alone.
        wanted = any(tool.name in WEB_TOOL_NAMES for tool in request.tools or [])
        request = replace(request, tools=[tool for tool in request.tools or []
                                          if tool.name != "web_search"])
        web = wanted and request.web_guard is not None and callable(request.tool_runner)
        if web:
            # Its own search in place of the agent's web tools.
            request = replace(request, tools=[tool for tool in request.tools
                                              if tool.name not in WEB_TOOL_NAMES])
            request = replace(request, system="\n\n".join(
                one for one in (request.system, BUILTIN_WEB_NOTE) if one))
        # On the request, not the provider: calls run at once (a round's two
        # searches) and each is its own.
        request = replace(request, builtin_web=web)
        if request.native_read is not None:
            request = replace(request, system="\n\n".join(
                one for one in (request.system, NATIVE_READ_NOTE) if one))
        if live:
            from .claude_live import pool_of
            return pool_of(self).turn(self, request, model, cli, web)
        # A PROCESS KEPT READY FOR IT (models/providers/claude_warm.py; the user, 2026-11-24: "为什么这个也花了10秒" -
        # "都做"): a call that asks for one by its kind (metadata "warm", the quick voice's) and is lean - no tools, no
        # web or reading of the client's own, the sandbox kept - is answered by the process started for it beforehand
        # with the very command of this one; none ready, or any trouble before its answer, and the call is made as ever.
        warm = str((request.metadata or {}).get("warm") or "") if isinstance(request.metadata, dict) else ""
        if warm and self._lean_call(request, web):
            from .claude_warm import pool_of as warm_pool
            pool = warm_pool(self)
            try:
                answered = pool.turn(self, request, model, cli, warm)
                return answered if answered is not None else self._invoke(request, model, cli, None)
            finally:
                pool.again(warm)                    # the next made ready once this call is over, either way
        # A server for the call when it has tools to serve - or its own web
        # tools to check: without it, no hook could ask.
        if (request.tools or web) and callable(request.tool_runner):
            from .mcp_bridge import ToolBridge
            with ToolBridge(own_tools(request), own_runner(request, request.tool_runner),
                            guard=request.web_guard if web else None,
                            checks=_unconfined_checks(request) or own_checks(request),
                            chrome=request.chrome_guard) as bridge:
                return self._invoke(request, model, cli, bridge)
        return self._invoke(request, model, cli, None)

    @staticmethod
    def _lean_call(request: ModelRequest, web: bool = False) -> bool:
        """A call with nothing of the client's own or the agent's tools - the lean command (`_command`): what a process
        kept ready may answer (claude_warm.py)."""
        return (not request.tools and not web and not request.builtin_web and request.native_read is None
                and not request.unconfined and not request.live)

    def prepare(self, request: ModelRequest, model: str) -> bool:
        """A PROCESS MADE READY for calls like `request` (ModelManager.prepare; claude_warm.py) - only for a lean call
        that asks for one by its kind (metadata "warm"). True when one is ready or being started."""
        warm = str((request.metadata or {}).get("warm") or "") if isinstance(request.metadata, dict) else ""
        cli = self.executable()
        if not warm or not cli or not self._lean_call(request):
            return False
        from .claude_warm import pool_of as warm_pool
        return warm_pool(self).prepare(self, request, model, cli, warm)

    def _invoke(self, request: ModelRequest, model: str, cli: str,
                bridge: Any) -> ModelResponse:
        started = time.perf_counter()
        command = self._command(request, model, new_session_id(), bridge=bridge)
        # THE SYSTEM PROMPT IN A FILE, not on the command line: Windows ends a
        # command line at 32,767 characters, and experience learning's prompt
        # alone is past 26,000 - the call never ran ("The filename or
        # extension is too long"). Removed once the call is over.
        system, system_file = _system_to_file(command)
        settings_file = _settings_to_file(command)
        prompt = self._prompt(request)
        from ..vision import pictures_in
        command, given = with_pictures(command, prompt, pictures_in(request.messages))
        cwd = str(self.workspace) if self.workspace else None
        if request.unconfined and (request.unconfined or {}).get("workdir"):
            # Without the sandbox, its own tools work from the work's folder.
            cwd = str(request.unconfined["workdir"])
        # Exactly what the client is handed, for a debugger watching this
        # call - the command, the system prompt it reads from its file, the
        # prompt on stdin, where it runs. Nothing is copied when nobody is
        # watching.
        request.emit_debug("provider_request", {
            "provider": self.provider_id, "model": model,
            "command": command, "system": system, "input": prompt, "cwd": cwd,
        })
        stream = _Stream(request, bridge, self.timeout_seconds)
        env = dict(os.environ)
        # The agent's tools listed to the model at once, not looked up
        # through a tool of the client's own (a wasted round, and denied);
        # and a tool of the agent's not cut off by the client: the agent
        # runs it, may wait for the user in it, and ends it itself.
        env["ENABLE_TOOL_SEARCH"] = "false"
        env.update(tool_waits())
        task = str(request.task or "")
        # By its kind - "play_world_room:new" as "play_world_room" (a cause after the colon) - its own first.
        ttl = CACHE_TTL_BY_TASK.get(task) or CACHE_TTL_BY_TASK.get(task.split(":", 1)[0] if not
                                                                    task.startswith("heartbeat:") else task)
        if ttl == CACHE_OFF:
            env["DISABLE_PROMPT_CACHING"] = "1"                # nothing of this call kept (CACHE_TTL_BY_TASK)
        elif ttl or CACHE_TTL_DEFAULT:
            # Its kind's own lifetime (CACHE_TTL_BY_TASK); any other, Claude Code's own (CACHE_TTL_DEFAULT: none set).
            env["CLAUDE_CODE_PROMPT_CACHE_TTL"] = ttl or CACHE_TTL_DEFAULT
        try:
            completed = children.run(
                command,
                input=given,
                capture_output=True, text=True,
                encoding="utf-8", errors="replace",
                cwd=cwd, env=env,
                on_line=stream.line, watch=stream.watch,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                if sys.platform.startswith("win") else 0,
            )
        except children.Ended as exc:
            if exc.reason == "cancelled":
                message = "the call was ended: the run was stopped"
                raise ModelInvocationError(message, ModelAvailability(
                    available=False, state=AvailabilityState.UNKNOWN_ERROR,
                    reason=message, failure_class=FailureClass.UNKNOWN)) from exc
            message = f"Claude Code {exc.reason}"
            raise ModelInvocationError(message, ModelAvailability(
                available=False, state=AvailabilityState.PROVIDER_UNAVAILABLE,
                reason=message, failure_class=FailureClass.TEMPORARY)) from exc
        except subprocess.TimeoutExpired as exc:   # pragma: no cover - no clock here now
            message = f"Claude Code did not answer within {int(self.timeout_seconds)}s"
            raise ModelInvocationError(message, ModelAvailability(
                available=False, state=AvailabilityState.PROVIDER_UNAVAILABLE,
                reason=message, failure_class=FailureClass.TEMPORARY)) from exc
        except OSError as exc:
            message = f"could not run {CLI_NAME}: {exc}"
            raise ModelInvocationError(message, ModelAvailability(
                available=False, state=AvailabilityState.PROVIDER_UNAVAILABLE,
                reason=message, failure_class=FailureClass.USER_ACTION_REQUIRED)) from exc
        finally:
            for made in (system_file, settings_file):
                if made is not None:
                    try:
                        made.unlink()
                    except OSError:
                        pass

        if completed.returncode != 0:
            # The envelope is on stdout even when the exit code is not zero,
            # and it carries the client's own sentence about what went wrong.
            # Read without it, the reason became the raw JSON - truncated
            # mid-field on its way to the log, so what the user saw of "you
            # have hit your session limit" was a wall of zeroed telemetry.
            verdict = self._translate(completed, self._envelope(completed.stdout))
            raise ModelInvocationError(verdict.reason or "Claude Code failed", verdict)
        try:
            payload = _result_of(completed.stdout)
        except ValueError as exc:
            message = "Claude Code returned output this application could not read"
            raise ModelInvocationError(message, ModelAvailability(
                available=False, state=AvailabilityState.UNKNOWN_ERROR,
                reason=message, failure_class=FailureClass.UNKNOWN)) from exc
        # Valid JSON is not necessarily the envelope: a bare string or list
        # parses without complaint and then fails on the first field read.
        if not isinstance(payload, dict):
            message = "Claude Code returned output this application could not read"
            raise ModelInvocationError(message, ModelAvailability(
                available=False, state=AvailabilityState.UNKNOWN_ERROR,
                reason=message, failure_class=FailureClass.UNKNOWN))
        response = self._from_payload(completed, payload, request, model, bridge)
        # The lifetime this call was run with, as its own environment said (the Debugger's cache record, 2026-11-24).
        response.usage.details["cache_setting"] = cache_setting_of(env)
        response.usage.details["per_turn"] = stream.turns()
        response.usage.details["client_tools"] = stream.client_tools()
        response.usage.details["client_calls"] = stream.client_calls()
        response.usage.details["agent_tools"] = stream.agent_tools()
        # Sent lean (its own words and tools left out, `_command`) or not - the cache check says which.
        response.usage.details["lean"] = "--tools=" in command
        log.debug("claude code answered in %.0f ms", (time.perf_counter() - started) * 1000)
        return response

    def _from_payload(self, completed: subprocess.CompletedProcess, payload: Dict[str, Any],
                      request: ModelRequest, model: str, bridge: Any) -> ModelResponse:
        """The client's envelope read as the answer - a one-time call's and a ready process's alike
        (claude_warm.py): an error said as one, else the words, what was used, who answered."""
        if payload.get("is_error"):
            verdict = self._translate(completed, payload)
            if self._changed("call", verdict.reason or "failed"):
                log.warning("%s call failed: %s", self.display_name,
                            str(verdict.reason or "")[:300])
            raise ModelInvocationError(verdict.reason or "Claude Code failed", verdict)
        if self._changed("call", "answered"):
            log.info("%s calls answer", self.display_name)

        text = str(payload.get("result") or "")
        # Its tools were run during the call: none is left to run.
        tool_calls = [] if bridge is not None else self._tool_calls(text, request)
        usage = self._usage_of(payload)
        # The model that answered, by its own name: "opus" is whichever Opus
        # the client means by it today.
        answered = self._answered_by(payload) or model
        # Only what the tool actually reported (section 81).
        self._usage = UsageSnapshot(
            request_count=self._usage.request_count + 1,
            input_tokens=self._usage.input_tokens + usage.input_tokens,
            output_tokens=self._usage.output_tokens + usage.output_tokens,
            total_tokens=self._usage.total_tokens + usage.total_tokens,
            estimated_cost=(self._usage.estimated_cost or 0.0)
            + float(payload.get("total_cost_usd") or 0.0),
        )
        return ModelResponse(
            text="" if tool_calls else text,
            tool_calls=tool_calls,
            usage=usage,
            stop_reason=str(payload.get("stop_reason") or "end_turn"),
            # What goes back into the transcript as "what you said last turn".
            #
            # When the reply was a call, that is the call and nothing else. The
            # parser already discards anything the model wrote after it - but
            # this is the other half: left as the whole reply, a result the
            # model invented would be read back to it next turn as its own
            # words, immediately above the real result. Teaching it, turn by
            # turn, that writing results is what it does here.
            raw_content=self._as_written(text, tool_calls),
            model=answered,
            provider=self.provider_id,
            tool_exchanges=list(bridge.calls) if bridge is not None else [],
        )

    @staticmethod
    def _as_written(text: str, tool_calls: List[ToolCall]) -> str:
        """The assistant's turn as it should be remembered (local_tools.as_written)."""
        return as_written(text, tool_calls)

    @staticmethod
    def _usage_of(payload: Dict[str, Any]) -> ModelUsage:
        usage = payload.get("usage") or {}
        try:
            input_tokens = int(usage.get("input_tokens") or 0)
            output_tokens = int(usage.get("output_tokens") or 0)
            # Read FROM the cache is old input the model had already
            # processed; written TO it is new input on its way in. Adding
            # them was the first version and it said the opposite of the
            # truth: a call sending a thousand new tokens and re-reading
            # fourteen thousand old ones came out as "fifteen thousand
            # cached", which reads as though nothing new was sent.
            cached = int(usage.get("cache_read_input_tokens") or 0)
            written = int(usage.get("cache_creation_input_tokens") or 0)
        except (TypeError, ValueError):
            input_tokens = output_tokens = cached = written = 0
        try:
            # What the client says the call cost, at list price.
            cost = (float(payload["total_cost_usd"])
                    if payload.get("total_cost_usd") is not None else None)
        except (TypeError, ValueError):
            cost = None
        return ModelUsage(input_tokens=input_tokens,
                          output_tokens=output_tokens,
                          cached_input_tokens=cached,
                          cache_written_tokens=written,
                          cost_usd=cost, details=_envelope_details(payload))

    @staticmethod
    def _answered_by(payload: Dict[str, Any]) -> str:
        """The model that did the call's work - of those the client names in
        `modelUsage`, the one that cost the most."""
        named = payload.get("modelUsage")
        if not isinstance(named, dict) or not named:
            return ""
        def cost(item):
            try:
                return float((item[1] or {}).get("costUSD") or 0)
            except (TypeError, ValueError, AttributeError):
                return 0.0
        return str(max(named.items(), key=cost)[0])

    def _tool_calls(self, text: str, request: ModelRequest) -> List[ToolCall]:
        """A tool call, when the reply holds one: the first JSON object that
        names a tool this request offered, with the reason before it kept out
        and anything after it discarded (local_tools.leading_tool_call)."""
        return leading_tool_call(text, request, "claude_code")

    @staticmethod
    def _envelope(stdout: Optional[str]) -> Dict[str, Any]:
        """The client's JSON envelope, if that is what it printed - the
        stream's last "result" line, or the whole of its output."""
        try:
            payload = _result_of(stdout)
        except ValueError:
            return {}
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def _translate(completed: subprocess.CompletedProcess,
                   payload: Optional[Dict[str, Any]] = None) -> ModelAvailability:
        # The CLI reports some failures on stdout with a non-zero exit, so both
        # streams have to be read before calling the failure empty.
        payload = payload if isinstance(payload, dict) else {}
        # The envelope's own sentence first, then the error stream, then
        # anything printed plainly - but never the envelope itself, which is
        # telemetry and says nothing a reader can act on.
        printed = (completed.stdout or "").strip()
        detail = (str(payload.get("result") or "").strip()
                  or (completed.stderr or "").strip()
                  or ("" if payload or printed.startswith(("{", "[")) else printed)
                  ).strip()[:300]
        if not detail:
            # Anything rather than the envelope itself. Printed as the reason
            # it is a wall of zeroed telemetry, cut off mid-field by the
            # length limits between here and the log, and it says nothing a
            # reader can act on - not even that there was no answer.
            detail = (f"Claude Code exited with code {completed.returncode} "
                      f"and no message")
        lowered = detail.lower()
        # An expired sign-in is the one failure here the user can actually fix,
        # so it is worth recognising in the several shapes the client says it.
        #
        # "authenticat", not "authentication": the client says "Failed to
        # authenticate: OAuth session expired and could not be refreshed",
        # which the longer word does not match. That one sentence was filed
        # as an unknown error, so the prompt to sign in again - which exists
        # and waits for exactly this - was never shown, and every part of
        # the agent failed quietly for as long as nobody looked at the log.
        needs_sign_in = ("not logged in", "please run /login", "run /login",
                         "invalid api key", "unauthorized", "authenticat",
                         "oauth", "session expired", "sign in again",
                         "log in again", '"loggedin": false')
        # NOT ENOUGH TOKENS IS NOT "NO MODEL" (the user, 2026-11-22: "token不够的时候和没有subscription处理的情况应该分开"):
        # a window used up first - it waits, and is never the user's to fix; then no subscription; then a sign-in.
        if ("rate" in lowered and "limit" in lowered) or _limit_reached(lowered):
            # "You've hit your session limit · resets 11:50pm
            # (Europe/Lisbon)" - which says "limit" without saying "rate",
            # and was therefore an unknown error: the one class of failure
            # that is certain to end by itself, filed as the one nobody knows
            # what to do about. It waits, and it says how long for.
            state = AvailabilityState.RATE_LIMITED
            failure = FailureClass.TEMPORARY
            from .. import usage_budget
            usage_budget.seen_limit_hit(detail)      # closed till it resets; the room learned (models/usage_budget.py)
        elif _plan_missing(lowered):
            state = AvailabilityState.SUBSCRIPTION_REQUIRED
            failure = FailureClass.USER_ACTION_REQUIRED
        elif any(phrase in lowered for phrase in needs_sign_in):
            state = AvailabilityState.AUTHENTICATION_REQUIRED
            failure = FailureClass.USER_ACTION_REQUIRED
        elif "usage limit" in lowered or "quota" in lowered:
            # A window used up, its reset not said ("Your usage limit has been reached"): it waits all the same - it
            # was filed as the user's to fix, and every part of the agent said "the model is unavailable".
            state = AvailabilityState.RATE_LIMITED
            failure = FailureClass.TEMPORARY
            from .. import usage_budget
            usage_budget.seen_limit_hit(detail)
        else:
            state = AvailabilityState.UNKNOWN_ERROR
            failure = FailureClass.UNKNOWN
        # ITS WARNING THAT ANOTHER SOURCE WINS kept with a sign-in refusal (the user, 2026-11-24: "要加"): "... is set
        # and takes precedence over your claude.ai login" comes before "Not logged in", on either stream - read after
        # the class is settled, so it changes nothing of that; ClaudeCodeProvider._explained says what it means.
        if state is AvailabilityState.AUTHENTICATION_REQUIRED and login_override.PRECEDENCE not in lowered:
            warned = next((line.strip() for line in ((completed.stderr or "") + "\n" + printed).splitlines()
                           if login_override.PRECEDENCE in line.lower()), "")
            if warned:
                detail = f"{detail[:150]} ({warned[:140]})"
        return ModelAvailability(
            available=False, state=state,
            reason=detail or f"{CLI_NAME} exited with code {completed.returncode}",
            failure_class=failure,
            # When it comes back, where a caller deciding whether to wait can
            # read it rather than parse the sentence again.
            rate_limit_status=(_resets_at(detail)
                               if state is AvailabilityState.RATE_LIMITED else None),
        )

    def usage(self) -> UsageSnapshot:
        return self._usage

    def capability_model(self) -> Dict[str, Any]:
        status = self._auth_status()
        model = super().capability_model()
        model.update({
            "runs_locally": True,
            "stores_no_credential": True,
            "signed_in_as": status.get("email"),
            "subscription": status.get("subscriptionType"),
            # WHAT TAKES ITS LOGIN OVER, BY NAME (the user, 2026-11-24: "要加"): shown quietly in Settings while its
            # calls work (a key chosen on purpose, a relay); refused, its own words are the status's (`_explained`).
            "login_overrides": [{"where": one["where"], "name": one["name"], "kind": one["kind"]}
                                for one in self.login_overrides()],
            "login_override_note": ("" if self._login_refusal()
                                    else login_override.info_message(self.login_overrides())),
            # WHETHER A CLIENT IS HERE AT ALL, AND THE COMMAND-LINE ONE'S ADDRESS (2026-12-21): with none, Settings >
            # Models gives its install link in place of a Sign in that cannot work.
            "claude_client": {"installed": bool(self._resolve_choice(self._choice(), self._chosen_path())[1]),
                              "install_url": CLIENTS["cli"]["install_url"], "install_command": INSTALL_COMMAND},
            "note": "Answers come from Claude Code on this machine, using its own "
                    "sign-in and billed to its account. It is run with no tools, so "
                    "it cannot read or write anything on your behalf.",
        })
        return model


def _result_of(stdout: Optional[str]) -> Any:
    """The client's envelope: the last "result" line of its stream - or, a
    client answering with one JSON object, that object. ValueError when
    there is neither."""
    text = (stdout or "").strip()
    # THE CLIENT'S OWN WORD ON THE PLAN'S WINDOWS (its rate_limit_event), told to the room kept (models/usage_budget.py).
    if '"rate_limit_event"' in text:
        from .. import usage_budget
        for line in text.splitlines():
            if '"rate_limit_event"' not in line:
                continue
            try:
                event = json.loads(line.strip())
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("type") == "rate_limit_event":
                usage_budget.seen_rate_limit(dict(event.get("rate_limit_info") or {}))
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            return event
    return json.loads(text or "{}")


class _Stream:
    """One call's stream, watched: when it last said anything, what it has
    used so far, and whether it is to be ended - silent too long, working
    too long in all, or the run stopped."""

    def __init__(self, request: ModelRequest, bridge: Any, silent_seconds: float) -> None:
        self.request = request
        self.bridge = bridge
        self.silent_seconds = float(silent_seconds)
        self.last = time.monotonic()
        self.working = 0.0
        self.mark = time.monotonic()
        self.usage: Dict[str, Dict[str, int]] = {}
        #: Each tool the model asked for, by its use's id: the agent's (over its server, "mcp__...") or the client's
        #: own (Read, Glob, Grep, Bash ...) - the Debugger's cache check counts the client's (call_cache.py).
        self.tool_uses: Dict[str, str] = {}
        #: THE CLIENT'S OWN CALLS, WHOLE (the user, 2026-11-28: "这个能加上吗 ... 可以的，这个记录下来"): by its use's id, its
        #: name, what it was given and the start of what came back - kept with the agent's own tools' (`client_calls`).
        self.client_uses: Dict[str, Dict[str, Any]] = {}
        #: The tools under way, for who is told of each (`request.on_tool_begun`).
        self.under_way: set = set()
        self.text = ""

    def _said(self, line: str) -> None:
        """THE REPLY AS IT IS WRITTEN (the user, 2026-11-04): told to whoever
        waits - the client gives each piece as it comes."""
        try:
            event = json.loads(line).get("event") or {}
        except (ValueError, AttributeError):
            return
        kind = event.get("type")
        if kind == "message_start":
            self.text = ""
        elif kind == "content_block_delta" and (event.get("delta") or {}).get("type") == "text_delta":
            self.text += str(event["delta"].get("text") or "")
        else:
            return
        try:
            self.request.on_text(self.text)
        except Exception:                    # pragma: no cover - the caller's display
            log.debug("could not tell the reply so far", exc_info=True)

    def _tell_begun(self, name: str, given: Dict[str, Any]) -> None:
        try:
            self.request.on_tool_begun(name, given)
        except Exception:                    # pragma: no cover - the caller's display
            log.debug("could not tell a tool begun", exc_info=True)

    def line(self, line: str) -> None:
        self.last = time.monotonic()
        if '"stream_event"' in line and callable(self.request.on_text):
            self._said(line)
        if self.request.unconfined and '"tool_result"' in line:
            self._refusals(line)
        if '"tool_result"' in line and (self.client_uses or self.under_way):
            self._client_results(line)
        # Each turn's usage kept whether or not anyone waits for it - the Debugger's cache check reads it per turn
        # (models/call_cache.py, the user, 2026-11-25: "所有有model call的地方都检查").
        if '"usage"' not in line:
            return
        try:
            event = json.loads(line)
        except ValueError:
            return
        message = event.get("message") if isinstance(event, dict) else None
        if event.get("type") != "assistant" or not isinstance(message, dict):
            return
        for block in message.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                ident = str(block.get("id") or len(self.tool_uses))
                name = str(block.get("name") or "")
                self.tool_uses[ident] = name
                tool_rounds.replied(block.get("id"), message.get("id"))
                if name and not name.startswith("mcp__"):
                    given = block.get("input") if isinstance(block.get("input"), dict) else {}
                    self.client_uses[ident] = {"name": name, "input": given, "result": ""}
                if callable(getattr(self.request, "on_tool_begun", None)):    # (a request made before it had one)
                    self.under_way.add(ident)
                    if ident in self.client_uses:      # (the caller's own are told by whoever runs them)
                        self._tell_begun(name, self.client_uses[ident]["input"])
        usage = message.get("usage") or {}
        self.usage[str(message.get("id") or len(self.usage))] = {
            key: int(usage.get(key) or 0) for key in
            ("input_tokens", "output_tokens", "cache_read_input_tokens",
             "cache_creation_input_tokens")}
        if not callable(self.request.on_usage):
            return
        total = {key: sum(one[key] for one in self.usage.values())
                 for key in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                             "cache_creation_input_tokens")}
        try:
            self.request.on_usage(ModelUsage(
                input_tokens=total["input_tokens"], output_tokens=total["output_tokens"],
                cached_input_tokens=total["cache_read_input_tokens"],
                cache_written_tokens=total["cache_creation_input_tokens"]))
        except Exception:                    # pragma: no cover - the caller's count
            log.debug("could not report a call's usage so far", exc_info=True)

    def turns(self) -> List[Dict[str, int]]:
        """EACH TURN'S CACHE, in order: new input, read from the cache, written to it, put out."""
        return [{"input": one["input_tokens"], "read": one["cache_read_input_tokens"],
                 "written": one["cache_creation_input_tokens"], "output": one["output_tokens"]}
                for one in self.usage.values()]

    def client_tools(self) -> Dict[str, int]:
        """THE CLIENT'S OWN TOOLS THE MODEL USED (not the agent's, which come over its server as "mcp__..."), by name."""
        out: Dict[str, int] = {}
        for name in self.tool_uses.values():
            if name and not name.startswith("mcp__"):
                out[name] = out.get(name, 0) + 1
        return out

    def _client_results(self, line: str) -> None:
        """What came back to each of the client's own calls - its start (a file's first lines, the paths a Glob found)."""
        try:
            event = json.loads(line)
        except ValueError:
            return
        message = event.get("message") if isinstance(event, dict) else None
        if not isinstance(message, dict) or event.get("type") != "user":
            return
        for part in message.get("content") or []:
            if not isinstance(part, dict) or part.get("type") != "tool_result":
                continue
            ident = str(part.get("tool_use_id") or "")
            if ident in self.under_way:
                self.under_way.discard(ident)
                if not self.under_way:
                    self._tell_begun("", {})
            one = self.client_uses.get(ident)
            if one is None:
                continue
            content = part.get("content")
            text = content if isinstance(content, str) else "\n".join(
                str(piece.get("text") or "") for piece in content or [] if isinstance(piece, dict))
            one["result"] = ("(refused) " if part.get("is_error") else "") + " ".join(str(text).split())[:600]
            # ITS LINES AS THEY CAME (the user, 2026-12-12: the work's panel shows it as the CLI does) - its start.
            one["output"] = ("(refused) " if part.get("is_error") else "") + str(text)[:CLIENT_OUTPUT_CHARS]
            told = getattr(self.request, "on_client_call", None)
            if callable(told):
                try:
                    told(dict(one))
                except Exception:            # pragma: no cover - the caller's record
                    log.debug("could not tell a client's own call", exc_info=True)

    def client_calls(self) -> List[Dict[str, Any]]:
        """THE CLIENT'S OWN CALLS, IN ORDER: [{name, input, result}] - for the agent's record of what it did."""
        return [dict(one) for one in self.client_uses.values()]

    def agent_tools(self) -> int:
        return sum(1 for name in self.tool_uses.values() if name.startswith("mcp__"))

    def _refusals(self, line: str) -> None:
        """WITHOUT THE SANDBOX: each of its own tools refused for want of
        permission, told as it comes back (`ModelRequest.unconfined`)."""
        from ...agent.work.unconfined import is_denial
        told = (self.request.unconfined or {}).get("on_denied")
        if not callable(told):
            return
        try:
            event = json.loads(line)
        except ValueError:
            return
        message = event.get("message") if isinstance(event, dict) else None
        if not isinstance(message, dict) or event.get("type") != "user":
            return
        for part in message.get("content") or []:
            if not isinstance(part, dict) or part.get("type") != "tool_result" \
                    or not part.get("is_error"):
                continue
            content = part.get("content")
            text = content if isinstance(content, str) else " ".join(
                str(one.get("text") or "") for one in content or [] if isinstance(one, dict))
            if is_denial(text):
                try:
                    told("client", {"tool_use_id": part.get("tool_use_id")}, text[:400])
                except Exception:            # pragma: no cover - the caller's record
                    log.debug("could not tell a refusal", exc_info=True)

    def watch(self) -> Optional[str]:
        now = time.monotonic()
        busy = self.bridge is not None and self.bridge.busy
        if not busy:
            self.working += now - self.mark
        self.mark = now
        if callable(self.request.cancelled):
            try:
                if self.request.cancelled():
                    return "cancelled"
            except Exception:                # pragma: no cover
                pass
        if busy:
            self.last = now                  # a tool of the agent's is working
            return None
        heard = max(self.last, self.bridge.last_activity if self.bridge is not None else 0.0)
        if now - heard > self.silent_seconds:
            return f"was silent for {int(self.silent_seconds)}s"
        if self.working > MOST_WORKING_SECONDS:
            return f"worked for more than {int(MOST_WORKING_SECONDS // 60)} min"
        return None


class ClaudeDesktopProvider(ClaudeCodeProvider):
    """THE CLAUDE DESKTOP APPLICATION'S CLIENT: the Claude Code that comes
    with the desktop application, signed in with it. Found where the
    application keeps it (`CLIENTS["desktop"]`); never the command line's."""

    provider_id = "claude_desktop"
    display_name = "Claude desktop app"
    client = "desktop"
    SIGN_IN = "The Claude desktop application is not signed in: open it and sign in."

    def _chosen_path(self) -> str:
        # A program chosen by hand is the command line's (local_client_path).
        return ""
