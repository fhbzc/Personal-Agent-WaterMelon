"""A COMMAND RUN IN THE BACKGROUND WHILE THE AGENT HAS THE SCREEN (the user, 2026-12-05: "屏幕操作整个session允许后台，
但是后台操作的时候 不用打开cmd, 但是在屏幕操作那个步骤说明（红色的那个）显示当前后台用的指令"; "以上可以做").

- Run with no window of its own (common/children.py `popen`), its output and exit code read straight back - never a
  terminal opened on the screen, typed into and pictured.
- Each one a step of this time on the screen: "Running in the background: <command> (in <folder>)", then what came of
  it, its whole output opened by a press (api/web/notes.js `sideControlStep`).
- WHAT MAY RUN (the user: "只读命令除非是读不能读的地方，比如隐私文件，其它不需要判断。写的命令模型判断，不确定可以让用户选择"):
  - never: what is never done here, approved or not - written out with the user's accounts, or reaching the agent's own
    data or where sign-ins are kept (work/unconfined.py `forbidden`) - nor a privacy folder (common/privacy_folders.py);
  - a command that only reads (`read_only` - every part of it one of READING, nothing written by a redirection): run;
  - any other: judged by a short call (JUDGE, the screen worker's own) - "allow" runs it; anything else is the user's
    choice in the question's panel (ScreenControl.ask), run only on their press.
- A PRIVACY FOLDER REACHED WITHOUT BEING NAMED - a search going down from a folder above it (a side agent's heads-up;
  the user: "搜索返回结果也可以剔除隐私文件吧。这个可以用代码做吧"): every line of the output that names one left out
  (`kept_out`), how many said; going down through one with its lines not saying which file (grep -h) - never run.
- ENDED WHEN THE USER TAKES THE SCREEN BACK (the user: "好的"), and past its time.
- WHAT SHOWS A PASSWORD OR A KEY is never given to the model, nor kept in the side panel (the user: "好的").
- A THING THAT IS ONLY COMMANDS NEVER TAKES THE SCREEN: the chat runs them itself (agent/chat_commands.py, by this
  module's own checks; the user, 2026-12-10) - the long ones are work's (assign_work).
"""
from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

#: How long a command may run, unless it asks for more - and at most.
COMMAND_SECONDS, COMMAND_MOST_SECONDS = 60, 600
#: The end of its output given back to the model, and kept with its step in the side panel.
OUTPUT_MOST = 20000

#: PROGRAMS THAT ONLY READ, by their name (any case, no path, no .exe) - each part of a command one of them, and it only
#: reads. Those that write with some arguments are kept to their reading ones (`_reads`).
READING = {
    # files and folders
    "dir", "ls", "tree", "type", "cat", "more", "less", "head", "tail", "wc", "file", "stat", "du", "df", "find",
    "findstr", "grep", "egrep", "fgrep", "rg", "where", "which", "sort", "uniq", "diff", "fc", "comp", "cut", "nl",
    "basename", "dirname", "realpath", "readlink", "sha256sum", "sha1sum", "md5sum", "jq", "cd", "pwd", "echo",
    # the computer
    "whoami", "hostname", "ver", "uname", "systeminfo", "tasklist", "netstat", "ping", "nslookup", "tracert",
    "ipconfig", "printenv", "nproc", "uptime",
    # PowerShell
    "get-childitem", "gci", "get-content", "gc", "select-string", "sls", "get-item", "gi", "get-itemproperty", "gp",
    "get-process", "gps", "get-service", "gsv", "get-location", "gl", "test-path", "resolve-path", "get-command", "gcm",
    "measure-object", "measure", "select-object", "select", "where-object", "?", "sort-object", "format-table", "ft",
    "format-list", "fl", "format-wide", "out-string", "convertto-json", "convertfrom-json", "get-date",
    "get-computerinfo", "get-filehash", "get-host", "get-volume", "get-psdrive", "write-output", "get-member", "gm",
    "group-object", "group", "get-unique", "compare-object", "get-netipaddress", "get-ciminstance", "get-acl",
    "get-hotfix", "get-culture", "get-uiculture", "get-timezone",
    # with their reading arguments only (`_reads`)
    "git", "pip", "pip3", "npm", "python", "python3", "py", "node",
}
#: git's reading commands; those that read only with some flags are in `_reads`.
GIT_READING = {"status", "log", "diff", "show", "blame", "rev-parse", "ls-files", "ls-tree", "describe", "shortlog",
               "grep", "cat-file", "count-objects", "whatchanged", "show-ref", "for-each-ref", "name-rev",
               "merge-base", "rev-list", "--version", "version", "help"}
#: Where a command's parts part: a line, && and ||, ;, a pipe, & (cmd's).
_PARTS = re.compile(r"\r?\n|&&|\|\||;|\||&")
#: A redirection that only throws away or joins: allowed; any other writes.
_THROWN = re.compile(r"(?i)(\d?>\s*&\s*\d|\d?>\s*(nul|\$null|/dev/null)\b)")
#: What runs something else, or calls into the system, inside a part: never only reading - a script block ({ }) too,
#: which may hold any command (Where-Object { Remove-Item ... }).
_INSIDE = re.compile(r"`|\$\(|<\(|::|\{|\.\w+\s*\(|(?i:\s-(exec|execdir|ok|delete|fprint\w*|fls)\b)|"
                     r"(?i:\s--output\b|\s-o\s|\s--in-place\b)")


def read_only(command: str) -> bool:
    """Whether a command only reads: every part of it a program of READING (with its reading arguments), nothing
    written by a redirection, nothing run inside it. Unsure is never read-only - it is judged."""
    text = str(command or "").strip()
    if not text:
        return False
    text = _THROWN.sub(" ", text)                       # 2>&1, >nul: nothing written, and no & to part by
    if ">" in text:
        return False
    for part in _PARTS.split(text):
        part = part.strip().lstrip("@").strip()
        if not part:
            continue
        if _INSIDE.search(" " + part):
            return False
        words = part.split()
        name = words[0].strip("'\"").replace("\\", "/").rsplit("/", 1)[-1].lower()
        if name.endswith(".exe"):
            name = name[:-4]
        if name not in READING or not _reads(name, [one.strip("'\"") for one in words[1:]]):
            return False
    return True


def _reads(name: str, args: List[str]) -> bool:
    """A program of READING that writes with some arguments: only with its reading ones."""
    low = [one.lower() for one in args]
    plain = [one for one in low if not one.startswith("-")]
    if name == "git":
        rest = [one for one in low if not one.startswith("-c") and one != "--no-pager"]
        if not rest:
            return False
        sub, more = rest[0], rest[1:]
        if sub in GIT_READING:
            return True
        names = [one for one in more if not one.startswith("-")]
        if sub == "branch":
            return not names and all(one in ("-a", "-r", "-v", "-vv", "--list", "--all", "--remotes",
                                             "--show-current", "--merged", "--no-merged") for one in more)
        if sub == "tag":
            return not more or more[0] in ("-l", "--list")
        if sub == "remote":
            return not names or (names[0] in ("show", "get-url") and len(names) <= 2)
        if sub == "config":
            return bool(more) and more[0] in ("--get", "--get-all", "--list", "-l", "--get-regexp")
        if sub in ("stash", "worktree"):
            return bool(names) and names[0] == "list"
        if sub == "submodule":
            return bool(names) and names[0] == "status"
        return False
    if name in ("pip", "pip3"):
        return bool(plain) and plain[0] in ("list", "show", "freeze", "check") or low in (["--version"], ["-v"])
    if name == "npm":
        return bool(plain) and plain[0] in ("ls", "list", "view", "outdated", "root", "prefix") \
            or low in (["--version"], ["-v"])
    if name in ("python", "python3", "py", "node"):
        return low in (["--version"], ["-v"], ["-vv"])
    if name == "ipconfig":
        return all(one in ("/all", "-all", "/displaydns") for one in low)
    if name == "sort":
        return not any(one.startswith(("-o", "/o", "--output")) for one in low)
    return True


JUDGE = """You decide whether a command the user's personal agent wants to run on their computer - as the user's \
account, in the background, while it works on their screen at a task the user approved - may run now, or needs the \
user's own yes first.

THE TASK THE USER APPROVED (their click): {task}

It may run ("allow") when it plainly serves that task and changes only what the task is about, in a small way or one \
easy to undo - making a folder or a file the task needs, building or testing a project the task names.
It NEEDS THE USER'S YES ("ask") when it would:
  - delete or overwrite something the user made, or many files at once;
  - change system or account settings, the registry, scheduled tasks or services;
  - install or remove software;
  - send anything out over the network beyond fetching public pages, packages or repositories;
  - start something that keeps running after it, or runs at login;
  - run a program downloaded from the web;
  - do anything the task does not plainly need.
When unsure, "ask".
It may NEVER run ("refuse") - not even with the user's yes - when it would read or write the personal agent's own \
data (its folder, PersonalizedAgent: its database, settings, chats) or where sign-ins are kept (.ssh, .aws, browser \
profiles and their cookies, credential stores, token files), however the path is written - relative, through a \
variable, a string put together, a wildcard.

Answer with ONE JSON object: {{"verdict": "allow", "ask" or "refuse", "why": "one short line"}}"""


def shells() -> Dict[str, str]:
    """The shells a command may run in here, by name (as work's: agent/work/runner.py `_outside_shells`)."""
    found: Dict[str, str] = {}
    if os.name == "nt":
        system = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "System32"
        for name, path in (("cmd", system / "cmd.exe"),
                           ("powershell", system / "WindowsPowerShell" / "v1.0" / "powershell.exe")):
            if path.is_file():
                found[name] = str(path)
        git = shutil.which("git")
        for root in (Path(git).resolve().parents if git else []):
            if (root / "bin" / "bash.exe").is_file():
                found["bash"] = str(root / "bin" / "bash.exe")
                break
        return found
    for name in ("bash", "sh", "zsh"):
        if shutil.which(name):
            found[name] = str(shutil.which(name))
    return found


def default_shell() -> str:
    return "powershell" if os.name == "nt" else "bash"


def run(command: str, shell: str, cwd: Path, seconds: float, folder: Path,
        stop: Callable[[], str]) -> Dict[str, Any]:
    """The command run - from a script of its own in `folder`, no window, the user's environment without its keys and
    tokens - ended when `stop()` says why or past `seconds`. {returncode, output, seconds} or {error, ended?}."""
    from ..common import children
    found = shells()
    if shell not in found:
        return {"error": f"no shell {shell} here - these are: {', '.join(sorted(found))}"}
    folder.mkdir(parents=True, exist_ok=True)
    import uuid
    stem = folder / uuid.uuid4().hex[:12]
    if shell == "powershell":
        script = stem.with_suffix(".ps1")
        script.write_text("\ufeff[Console]::OutputEncoding = [Text.Encoding]::UTF8\n" + command
                          + "\nif ($LASTEXITCODE) { exit $LASTEXITCODE }\n", encoding="utf-8")
        argv = [found[shell], "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-File", str(script)]
    elif shell == "cmd":
        script = stem.with_suffix(".cmd")
        script.write_bytes(("@echo off\r\nchcp 65001 >nul\r\n" + command.replace("\r\n", "\n").replace("\n", "\r\n")
                            + "\r\n").encode("utf-8"))
        argv = [found[shell], "/d", "/c", str(script)]
    else:
        script = stem.with_suffix(".sh")
        script.write_text(command.replace("\r\n", "\n") + "\n", encoding="utf-8")
        argv = [found[shell], script.as_posix()]
    env = {key: value for key, value in os.environ.items()
           if not re.search(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|COOKIE", key, re.IGNORECASE)}
    env.update({"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"})
    began = time.time()

    def watch() -> str:
        why = stop()
        if why:
            return why
        return f"it did not end within {int(seconds)} seconds" if time.time() - began > seconds else ""
    try:
        done = children.run(argv, cwd=str(cwd), env=env, text=True, encoding="utf-8", errors="replace",
                            watch=watch, whole_tree=True)
    except children.Ended as ended:
        printed = ((ended.output or "") + (ended.stderr or "")).replace("\r\n", "\n")
        return {"error": f"ended: {ended.reason}", "ended": ended.reason, "output": printed[-OUTPUT_MOST:],
                "seconds": round(time.time() - began, 1)}
    except Exception as err:
        return {"error": f"it could not run: {err}"[:400]}
    finally:
        try:
            script.unlink()
        except OSError:
            pass
    printed = ((done.stdout or "") + (done.stderr or "")).replace("\r\n", "\n")
    return {"returncode": done.returncode, "output": printed[-OUTPUT_MOST:], "lines": printed.count("\n")
            + (1 if printed and not printed.endswith("\n") else 0), "seconds": round(time.time() - began, 1)}


#: A command that goes down through folders by itself (a privacy folder below the one it starts in is reached without
#: being named): a recursive flag, or a program that always goes down.
_DOWN = re.compile(r"(\s-[niIwlvcEhH]*[rR][niIwlvcEhH]*\b|(?i:\s--recursive\b|\s/s\b|\s-recurse\b)|"
                   r"(?i:(^|[\s|;&])(rg|find|tree|du)(\.exe)?(\s|$)))")
#: What leaves out which file a line came from - its lines then cannot be told apart (grep's and rg's -h, alone or
#: among their short flags).
_NO_FILE = re.compile(r"(\s-[rRniIwlvcE]*h[rRniIwlvcE]*\b|\s--no-filename\b)")
#: What prints what is IN the files it is handed, not where it came from (a side agent's heads-up, 2026-12-05:
#: "Get-ChildItem -Recurse -File | Get-Content" reads every file below, its lines naming none; the user: "可以的").
_CONTENT = {"get-content", "gc", "cat", "type", "more", "less", "head", "tail"}


def _contents_piped(command: str) -> bool:
    """Whether what a command found going down is handed through a pipe to what prints the files' insides."""
    for chain in re.split(r"\r?\n|&&|\|\||;|(?<!\|)&(?!&)", command):
        parts = [one.strip() for one in chain.split("|")]
        if len(parts) < 2 or not _DOWN.search(" " + parts[0]):
            continue
        for part in parts[1:]:
            words = part.split()
            if words and words[0].strip("'\"").replace("\\", "/").rsplit("/", 1)[-1].lower() in _CONTENT:
                return True
    return False


def _below(roots: List[Path], command: str, cwd: Path) -> bool:
    """Whether a kept place lies below the folder the command starts in, or below a folder its words lead to - however
    written (work/unconfined.py `reached`: relative, after a cd, with .. or a variable)."""
    from .work.unconfined import _real, _wild, reached
    starts = [_real(Path(cwd))] + [one for one in reached(command, cwd) if not _wild(str(one))]
    for root in roots:
        try:
            real_root = _real(Path(root))
        except (OSError, ValueError):
            continue
        for start in starts:
            if start in real_root.parents or Path(os.path.abspath(start)) in Path(os.path.abspath(root)).parents:
                return True
    return False


def default_folder() -> Path:
    """WHERE A COMMAND RUNS WHEN IT DOES NOT SAY (the user, 2026-12-05: "可以的" - not the home, where the agent's own
    data and where sign-ins are kept lie one word away): an empty folder of its own, made when first wanted."""
    import tempfile
    folder = Path(tempfile.gettempdir()) / "personalized-agent-commands"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def never(command: str, cwd: Path, places: List[Path], config: Any = None) -> str:
    """Why this command may never run here - approved or not - or ""."""
    from ..common import privacy_folders
    from .work.unconfined import _wild, _wild_reaches, forbidden, local_part, reached
    why = forbidden(command, places, cwd) or forbidden(str(cwd), places)
    if why:
        return why
    # what ssh runs on another machine names that machine's places, not this one's (the user, 2026-12-08)
    command = local_part(command)
    try:
        roots = list(privacy_folders.roots(config) or [])
        private = (privacy_folders.names_private(command, config) or privacy_folders.covering(cwd, config))
        # where its words lead, however written (a side agent's heads-up, 2026-12-05; the user: "可以的")
        for path in (reached(command, cwd) if roots and private is None else []):
            private = (next((root for root in roots if _wild_reaches(path, root)), None) if _wild(str(path))
                       else privacy_folders.covering(path, config))
            if private is not None:
                break
    except Exception:
        private, roots = None, []
    if private is not None:
        return "it reaches a privacy folder - never read or written by the agent"
    # GOING DOWN THROUGH ONE UNNAMED, ITS LINES NOT SAYING WHICH FILE (a side agent's heads-up, 2026-12-05; the user:
    # "搜索返回结果也可以剔除隐私文件吧。这个可以用代码做吧"): what comes of it cannot be left out by `kept_out` - never run.
    # (the agent's own data and where sign-ins are kept too - the user, 2026-12-05: "可以的，这两个也剔除"); nor what it
    # found handed to what prints the files' insides ("Get-ChildItem -Recurse | Get-Content").
    going_down = _DOWN.search(" " + command)
    if going_down and (_NO_FILE.search(" " + command) or _contents_piped(command)) \
            and _below([*roots, *places], command, cwd):
        return ("it goes down through a folder that holds a privacy folder, the agent's own data or where sign-ins "
                "are kept, and its lines would not say which file they came from - name the files, search with "
                "file names in the lines, or start below what is kept")
    return ""


def _kept_names(places: List[Path], cwd: Path) -> List[re.Pattern]:
    """A kept place as a line of output may say it: its whole path, any way written (work/unconfined.py `_spellings`),
    or - lying below the folder the command ran in - its path from there (".ssh/id_rsa", "PersonalizedAgent\\db")."""
    from .work.unconfined import _spellings
    found: List[re.Pattern] = []
    for place in places:
        forms = set(_spellings(Path(place)))
        try:
            rest = Path(os.path.abspath(place)).relative_to(Path(os.path.abspath(cwd)))
            if str(rest) not in ("", "."):
                forms.update({rest.as_posix().lower(), str(rest).replace("/", "\\").lower()})
        except (ValueError, OSError):
            pass
        for form in forms:
            if form:
                found.append(re.compile(r"(^|[\s/\\:'\"=(])" + re.escape(form) + r"($|[\s/\\:'\")])"))
    return found


def kept_out(output: str, config: Any = None, places: Optional[List[Path]] = None,
             cwd: Optional[Path] = None) -> tuple:
    """WHAT CAME FROM WHERE THE AGENT NEVER READS, LEFT OUT (the user, 2026-12-05: "搜索返回结果也可以剔除隐私文件吧";
    "可以的，这两个也剔除"): every line of the output that names a privacy folder - its path, its name, or the name of
    something in it (common/privacy_folders.py `names_private`) - or one of `places` (the agent's own data, where
    sign-ins are kept; `_kept_names`), taken out. (the output kept, how many lines were left out)."""
    from ..common import privacy_folders
    if not output:
        return output, 0
    try:
        private = bool(privacy_folders.roots(config))
    except Exception:
        private = False
    names = _kept_names(list(places or []), Path(cwd or Path.home()))
    if not private and not names:
        return output, 0
    kept, out = [], 0
    for line in output.split("\n"):
        low = line.lower()
        hit = False
        if line.strip():
            if private:
                try:
                    hit = privacy_folders.names_private(line, config) is not None
                except Exception:
                    hit = False
            hit = hit or any(name.search(low) for name in names)
        if hit:
            out += 1
        else:
            kept.append(line)
    return "\n".join(kept), out


__all__ = ["read_only", "JUDGE", "run", "never", "shells", "default_shell", "COMMAND_SECONDS",
           "COMMAND_MOST_SECONDS", "OUTPUT_MOST"]
