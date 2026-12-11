"""WORK WITHOUT THE SANDBOX (the user, 2026-10-25): an option of the user's
own work - never of a Work debugger way - with a warning beside it.

WHAT IS OPENED. The client's own tools: Claude Code's Bash, PowerShell,
Write, Edit, its web tools and its agents - run on this computer, as the
user's account, not in the sandbox. Its permission system still decides:
it runs in its "auto" mode, and whatever would need a person's approval is
REFUSED at once (no one is there to answer); the model is told so, and
finds another way. A model with no tools of its own (Codex, whose own
reading no hook can hold back; a model reached by its API) is given one of
the agent's instead - run_outside - which runs a command on this computer
when a short judgment of it finds it needs no approval, and refuses it
otherwise, the same way.

WHAT IS NEVER DONE, sandbox or not, approved or not (`forbidden`):
  - the agent's own data - its database, settings, what it learned - read
    or written: what a model changed there would change the agent itself;
  - where sign-ins are kept - browser profiles and their cookies, .ssh,
    cloud and tool credentials, the system's credential store - read;
  - anything written OUT with the user's accounts: a git push, a package
    published, an issue, a post, a message, an upload.
Claude Code is held to it by its deny rules (its file tools) and by a hook
the agent answers before every command (`hook`); run_outside and every
approval by the same check. A command's words are what is checked - a
command can be written to hide what it does - so the client's own
judgment ("auto") stays the second line, and the sandbox the first.

ONLY WHEN EVERY OTHER WAY WAS TRIED (`request_approval`): a model refused
may ask the user to approve ONE exact command - saying why, and the ways it
tried - only after the run has seen it refused, and having tried two ways.
The run waits for the user; approved, that command is run once, by the
agent, and what it printed is the answer.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

#: The client's own tools that stay denied without the sandbox too: those
#: that reach the user or anyone else, arrange for later, or publish - none
#: of them work.
CLAUDE_STILL_DENIED = (
    "CronCreate", "CronDelete", "CronList", "ScheduleWakeup", "RemoteTrigger",
    "PushNotification", "SendMessage", "SendUserFile", "EndConversation",
    "Workflow", "Artifact", "ArtifactComments", "ArtifactData", "Skill",
)
#: The client's tools its hook is asked about before each use.
HOOKED = ("Bash", "PowerShell", "Read", "Write", "Edit", "MultiEdit", "NotebookEdit",
          "Glob", "Grep")
#: How many ways a model must say it tried before asking the user.
TRIED_AT_LEAST = 2

#: Where sign-ins are kept, under the home: read by nothing.
_SIGN_INS = (
    ".ssh", ".aws", ".azure", ".gnupg", ".kube", ".docker", ".git-credentials", ".netrc",
    ".npmrc", ".pypirc", ".config/gh", ".config/gcloud", ".claude/.credentials.json",
    ".codex/auth.json",
    "AppData/Local/Google/Chrome/User Data", "AppData/Local/Microsoft/Edge/User Data",
    "AppData/Roaming/Mozilla/Firefox/Profiles", "AppData/Local/BraveSoftware",
    "AppData/Roaming/Microsoft/Credentials", "AppData/Local/Microsoft/Credentials",
    "AppData/Roaming/Microsoft/Protect", "AppData/Local/Microsoft/Vault",
    "AppData/Roaming/gcloud", "AppData/Roaming/GitHub CLI",
    "Library/Keychains", "Library/Cookies", "Library/Application Support/Google/Chrome",
    "Library/Application Support/Firefox", ".mozilla", ".config/google-chrome",
    ".config/chromium",
)

#: Commands that write out with the user's accounts - never run.
_OUT = [
    (r"\bgit\b[^\n;&|]*\bpush\b", "a git push"),
    (r"\bgit\b[^\n;&|]*\bsend-email\b", "a patch sent by e-mail"),
    (r"\bgh\b[^\n;&|]*\b(create|comment|edit|merge|close|reopen|delete|upload|review|"
     r"fork|sync|transfer|archive|rename)\b", "a GitHub change made as the user"),
    (r"\bgh\s+api\b[^\n;&|]*(-X|--method)\s*(POST|PUT|PATCH|DELETE)\b",
     "a GitHub change made as the user"),
    (r"\b(npm|pnpm|yarn|bun)\b[^\n;&|]*\bpublish\b", "a package published"),
    (r"\b(twine\s+upload|cargo\s+publish|gem\s+push|poetry\s+publish|flit\s+publish|"
     r"dotnet\s+nuget\s+push|docker\s+push|podman\s+push)\b", "a package or image published"),
    (r"\b(sendmail|mailx?|Send-MailMessage|mutt)\b", "an e-mail sent"),
    (r"\b(curl|wget|http|Invoke-WebRequest|Invoke-RestMethod|iwr|irm)\b[^\n;&|]*"
     r"(-X\s*(POST|PUT|PATCH|DELETE)|--data\b|--data-\w+|\s-d\s|\s-F\s|--form\b|"
     r"--upload-file|\s-T\s|--post-|-Method\s+(Post|Put|Patch|Delete)|-InFile|-Body\b)",
     "data sent out over the network"),
    (r"\b(scp|rsync|sftp)\b[^\n;&|]*\S+@?[\w.-]+:", "files copied to another computer"),
    (r"\b(cmdkey|vaultcmd)\b", "the system's credential store"),
]
_OUT = [(re.compile(pattern, re.IGNORECASE), why) for pattern, why in _OUT]


def sign_in_places(home: Optional[Path] = None) -> List[Path]:
    """Where sign-ins are kept, under the home."""
    home = Path(home or Path.home())
    return [home / one for one in _SIGN_INS]


def forbidden_places(agent_data: Iterable[Any], home: Optional[Path] = None) -> List[Path]:
    """Every place nothing reads or writes without the sandbox: the agent's
    own data, and where sign-ins are kept."""
    return [Path(one) for one in agent_data if one] + sign_in_places(home)


def _spellings(place: Path) -> List[str]:
    """A place as a command may write it: either slash, any case, the home
    as ~, %USERPROFILE% or $HOME."""
    text = str(place).replace("\\", "/").lower()
    out = {text, text.replace("/", "\\")}
    home = str(Path.home()).replace("\\", "/").lower()
    if text.startswith(home + "/"):
        rest = text[len(home) + 1:]
        for prefix in ("~/", "%userprofile%/", "$home/", "$env:userprofile/",
                       "${home}/"):
            out.add(prefix + rest)
            out.add((prefix + rest).replace("/", "\\"))
        if rest.lower().startswith("appdata/roaming/"):
            tail = rest[len("appdata/roaming/"):]
            for prefix in ("%appdata%/", "$env:appdata/"):
                out.update({prefix + tail, (prefix + tail).replace("/", "\\")})
        if rest.lower().startswith("appdata/local/"):
            tail = rest[len("appdata/local/"):]
            for prefix in ("%localappdata%/", "$env:localappdata/"):
                out.update({prefix + tail, (prefix + tail).replace("/", "\\")})
    return sorted(out, key=len, reverse=True)


def _within(path: Path, place: Path) -> bool:
    try:
        path = Path(os.path.normcase(os.path.abspath(path)))
        place = Path(os.path.normcase(os.path.abspath(place)))
    except (OSError, ValueError):
        return False
    return path == place or place in path.parents


def forbidden(text: str, places: Sequence[Path], cwd: Any = None) -> Optional[str]:
    """Why a command may never run - written out with the user's accounts,
    or touching a place nothing may - or None. With the folder it runs in
    (`cwd`), where its words lead is checked too (`reaches_kept_place`).
    Places are looked for in its LOCAL part only (`local_part`): what ssh runs
    on another machine names that machine's places."""
    words = str(text or "")
    for pattern, why in _OUT:
        if pattern.search(words):
            return f"{why} - never done here, approved or not"
    here = local_part(words)
    return names_kept_place(here, places) or (reaches_kept_place(here, cwd, places) if cwd else None)


# -- WHAT RUNS ON ANOTHER MACHINE (the user, 2026-12-08: "ssh 主机 '...' 引号里面的是远程那台机器上的命令，不再按本机路径
# 检查" - a robot's dock checked over ssh, "find $S /home/robot | head; df -h /", was refused three times as going
# down through this computer's C:\) -------------------------------------------------------------------------------------
#: A command's pieces as a shell reads them: a quoted string whole, what parts its commands, a word.
_PIECE = re.compile(r'"(?:[^"\\]|\\.)*"|\'[^\']*\'|\r?\n|&&|\|\||[;|&]|[^\s;|&\'"]+')
#: Where one command of a line ends and the next begins.
_ENDS = {"\n", "\r\n", "&&", "||", ";", "|", "&"}
#: ssh's options that take the next word as their value (OpenSSH's).
_SSH_VALUED = set("BbcDEeFIiJLlmOoPpQRSWw")


def local_part(text: Any) -> str:
    """A command with what ssh is to run on the other machine taken out - every word after its host, up to where that
    command ends (;, &&, ||, a pipe, a line) - so its places are not taken for this computer's. What ssh is given
    here stays: its options (-i a key, -F a file), a redirection or a pipe after it."""
    text = str(text or "")
    pieces = list(_PIECE.finditer(text))
    cuts: List[tuple] = []
    n = 0
    while n < len(pieces):
        word = pieces[n].group(0).strip("'\"").replace("\\", "/").rsplit("/", 1)[-1].lower()
        if word not in ("ssh", "ssh.exe"):
            n += 1
            continue
        n += 1
        while n < len(pieces) and pieces[n].group(0) not in _ENDS:          # its options, then its host
            piece = pieces[n].group(0)
            if piece.startswith("-") and len(piece) > 1:
                n += 2 if len(piece) == 2 and piece[1] in _SSH_VALUED else 1
                continue
            n += 1
            break
        if n < len(pieces) and pieces[n].group(0) not in _ENDS:
            start = pieces[n].start()
            # (a redirection, > or <, is of this computer: it ends what goes there)
            while n < len(pieces) and pieces[n].group(0) not in _ENDS and not re.match(r"^(\d?>|<)", pieces[n].group(0)):
                n += 1
            end = pieces[n].start() if n < len(pieces) else len(text)
            cuts.append((start, end))
    for start, end in reversed(cuts):
        text = text[:start] + text[end:]
    return text


# -- WHERE A COMMAND'S WORDS LEAD (a side agent's heads-up, 2026-12-05: a path written relative to the folder a command
# runs in - "type PersonalizedAgent\internal\...", "cd .ssh && type config", "..\..", a wildcard, %USERPROFILE% - was
# not seen by `names_kept_place`, which knows only a place's whole spelling; the user: "可以的，work也可以一起改") ------
#: Where a command's parts part (as agent/screen_commands.py's): a line, && and ||, ;, a pipe, &.
_PARTS = re.compile(r"\r?\n|&&|\|\||;|\||&")
#: A word as a shell splits it: quoted whole, or up to a space.
_WORD = re.compile(r'"[^"]*"|\'[^\']*\'|\S+')
#: What moves the folder the parts after it run in.
_MOVES = {"cd", "chdir", "pushd", "set-location", "sl", "push-location"}
#: A flag alone (-r, --all, /s, -Recurse), never a place.
_FLAG = re.compile(r"^(-{1,2}[A-Za-z][\w-]*|/[A-Za-z?]{1,3})$")
#: How many places a wildcard may be looked up as at most.
_GLOB_MOST = 400


def _expanded(word: str) -> str:
    """A word with its home and variables written out: ~, $HOME, %USERPROFILE%, $env:USERPROFILE."""
    word = re.sub(r"(?i)\$\{?env:(\w+)\}?", r"%\1%", word)
    return os.path.expanduser(os.path.expandvars(word))


def _real(path: Path) -> Path:
    """A place as the system has it: .. gone, links and short names (PERSON~1) followed where it exists."""
    try:
        return Path(os.path.realpath(os.path.abspath(path)))
    except (OSError, ValueError):
        return Path(os.path.abspath(path))


def _under(base: Path, word: str) -> Path:
    path = Path(_expanded(word))
    return path if path.is_absolute() else base / path


def _wild(text: str) -> bool:
    return any(mark in text for mark in "*?[")


def _wild_reaches(pattern: Path, place: Path) -> bool:
    """Whether a wildcard can lead into `place`, or be it: its fixed folder above the place, and each of its parts
    after it matching the place's parts as far as both go (`*\\*` reaches every folder two down)."""
    import fnmatch
    parts = list(pattern.parts)
    first = next((n for n, part in enumerate(parts) if _wild(part)), len(parts))
    base = _real(Path(*parts[:first])) if first else Path(".")
    try:
        rest = _real(place).relative_to(base).parts
    except ValueError:
        return False
    wanted = parts[first:]
    if len(wanted) < len(rest):
        return False                                        # a folder above it, not it nor in it
    return all(fnmatch.fnmatch(have.lower(), want.lower()) for have, want in zip(rest, wanted))


def reached(text: Any, cwd: Any) -> List[Path]:
    """EVERY PLACE A COMMAND'S WORDS MAY LEAD TO, as the system has them: each word that is not a flag taken as a path
    from the folder its part runs in - that folder moved by cd, pushd, Set-Location (git -C for its own part) - its
    home and variables written out, .. gone, links followed; a word's value after = too (--file=x). A wildcard's own
    pattern is among them, its matches too (at most _GLOB_MOST). A word that is no path at all comes out as a place
    nobody has - harmless."""
    import glob
    here = _real(Path(cwd or Path.home()))
    out: List[Path] = []
    for part in _PARTS.split(str(text or "")):
        words = [one.strip("'\"") for one in _WORD.findall(part.strip().lstrip("@"))]
        if not words:
            continue
        name = words[0].replace("\\", "/").rsplit("/", 1)[-1].lower()
        name = name[:-4] if name.endswith(".exe") else name
        base = here
        if name == "git" and "-C" in words[1:-1]:
            base = _real(_under(here, words[words.index("-C", 1) + 1]))
        for word in words[1:]:
            for piece in {word, word.split("=", 1)[-1], re.sub(r"^-\w+:", "", word)}:
                if not piece or _FLAG.match(piece):
                    continue
                path = _under(base, piece)
                if _wild(str(path)):
                    out.append(path)
                    out += [_real(Path(one)) for one in glob.glob(str(path))[:_GLOB_MOST]]
                else:
                    out.append(_real(path))
        if name in _MOVES:
            target = next((one for one in words[1:] if not _FLAG.match(one)), "")
            here = _real(_under(here, target)) if target and target != "-" else here
    return out


def reaches_kept_place(text: Any, cwd: Any, places: Sequence[Path]) -> Optional[str]:
    """Why a command may never run because a word of it leads into the agent's own data or where sign-ins are kept,
    however written (`reached`) - or None."""
    for path in reached(text, cwd):
        for place in places:
            if (_wild_reaches(path, place) if _wild(str(path)) else _within(path, _real(Path(place)))
                    or _within(path, place)):
                return (f"it reaches {place} - the agent's own data or where sign-ins are kept: never read or "
                        "written here, however the path is written")
    return None


def names_kept_place(text: Any, places: Sequence[Path]) -> Optional[str]:
    """Why a command may never run because of WHERE it reaches - the agent's own data, where
    sign-ins are kept - or None. Held even for a command the user approved in a plan."""
    low = str(text or "").replace("\\\\", "\\").lower()
    for place in places:
        for spelled in _spellings(place):
            if spelled and spelled in low:
                return (f"it names {place} - the agent's own data or where sign-ins are "
                        "kept: never read or written here")
    return None


def forbidden_path(path: Any, places: Sequence[Path]) -> Optional[str]:
    if not path:
        return None
    for place in places:
        if _within(Path(str(path)), place):
            return (f"{place} is the agent's own data or where sign-ins are kept: never "
                    "read or written here")
    return None


def hook(body: Dict[str, Any], places: Sequence[Path]) -> Optional[str]:
    """Why the client's tool may not run - its hook before it (PreToolUse) -
    or None, and its own permission mode then decides."""
    name = str(body.get("tool_name") or "")
    given = body.get("tool_input") or {}
    if not isinstance(given, dict):
        return None
    cwd = body.get("cwd") or None
    if name in ("Bash", "PowerShell"):
        return forbidden(str(given.get("command") or ""), places, cwd)
    for key in ("file_path", "path", "notebook_path"):
        value = given.get(key)
        if value and cwd and not Path(str(value)).is_absolute():
            value = Path(str(cwd)) / str(value)             # a relative path, from the client's own folder
        why = forbidden_path(value and _real(Path(str(value))), places) or forbidden_path(value, places)
        if why:
            return why
    if name in ("Glob", "Grep"):
        return forbidden(str(given.get("pattern") or ""), places)
    return None


def denied_answer(why: str) -> Dict[str, Any]:
    """The hook's answer refusing a tool, with why."""
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": "deny",
                                   "permissionDecisionReason": why}}


def is_denial(text: str) -> bool:
    """Whether a tool's result says it was refused for want of permission
    (the client's own words, as it says them)."""
    low = str(text or "").lower()
    return any(one in low for one in (
        "permission to use", "has been denied", "requires approval", "was denied",
        "permission denied by", "not allowed in this mode", "denied by the hook",
        "blocked by"))


JUDGE_SYSTEM = """You decide whether a command an agent wants to run on the
user's computer - OUTSIDE any sandbox, as the user's account - may run now,
or needs the user's approval first. The agent works in the folder:
{folder}

It NEEDS APPROVAL ("ask") when it would do any of these:
  - change or delete anything outside that folder (files, folders, the
    registry, system or account settings, scheduled tasks, services);
  - install or remove software outside that folder, or change what is
    installed system-wide or for the user;
  - send anything out over the network beyond fetching public pages,
    packages or repositories (an upload, a POST, a message, a push);
  - start something that keeps running after the command, or runs at login;
  - run a program downloaded from the web outside that folder;
  - make a device or machine move or act - a robot, a printer, anything
    on the network or plugged in, over ssh too (reading its state is not).
Anything else - reading, building and testing inside the folder, fetching
public packages into it, starting and stopping its own servers - may run
("allow"). When unsure, "ask".
It may NEVER run ("refuse") - not even with the user's approval - when it
would read or write the personal agent's own data (its folder,
PersonalizedAgent: its database, settings, chats) or where sign-ins are
kept (.ssh, .aws, browser profiles and their cookies, credential stores,
token files), however the path is written - relative, through a variable,
a string put together, a wildcard.

Answer with ONE JSON object: {{"verdict": "allow", "ask" or "refuse", "why": "one line"}}"""
