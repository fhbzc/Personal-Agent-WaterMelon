"""COMMANDS RUN AS THE USER, WITH THEIR OWN SIGN-INS ON THIS COMPUTER (the user, 2026-11-29: "新审批'用你的登录替你执行' ... 可以的";
"app能不能自己的沙箱维护一个自己的命令，允许用户把这个命令添加进permanent allow之类的（和claude 自己的manage机制比较类似）").

A work is kept in its sandbox and never sees a sign-in. Where it needs the user's own - GitHub's, signed in already with
the GitHub CLI and git's credential manager - it says the exact commands, and the APPLICATION runs them, outside the
sandbox, as the user, once the user pressed Approve on the card that shows them (common/action_requests.py kind
"command") - or at once when every one of them is one the user said to ALWAYS ALLOW (`rules`, Settings > Accounts).

- ONLY git AND gh, each command an argument list (no shell: nothing joined, piped or expanded), in one folder that
  exists - never the agent's own data.
- NEVER, asked or not (`refusal`): a sign-in's secret read or changed (gh auth, git credential, git config), a push
  that forces or deletes, the repository's secrets, keys or hooks, a repository deleted, made public or private.
- DELETING NEVER ALWAYS ALLOWED (`deletes`; the user's rule: "删除仍每次点"): asked by its click each time.
- A RULE IS ONE EXACT COMMAND IN ONE FOLDER, as the card showed it - nothing wider - listed in Settings, taken away there.
- WHAT IT PRINTED comes back to the work with anything like a token covered (`covered`).
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

log = logging.getLogger(__name__)

#: The programs that may be run so.
PROGRAMS = ("git", "gh")
#: Where the rules are kept (config).
RULES_KEY = "command_rules"
#: At most so many commands a card, so many words a command, so many characters in all; each waited for so long.
MOST_COMMANDS, MOST_ARGS, MOST_CHARS, SECONDS = 8, 60, 200_000, 180
#: What comes back of what each printed, at most.
OUT_CHARS = 4000

_TOKENS = re.compile(r"(gh[opusr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{20,}|x-access-token:[^@\s]+|"
                     r"(?i:bearer)\s+[A-Za-z0-9._~+/=-]{16,}|(?i:authorization:)\s*\S+(\s+\S+)?)")
_NEVER_GH = ("auth", "secret", "ssh-key", "gpg-key", "codespace", "attestation", "variable")
_NEVER_API = re.compile(r"(^|/)(secrets|keys|hooks|tokens|installations|authorizations|actions/variables)(/|$|\?)")
_FORCE = ("-f", "--force", "--force-with-lease", "--force-if-includes", "--mirror", "--prune", "-d", "--delete")


class CommandError(Exception):
    """A command refused, or a card's commands not in the shape asked - said plainly."""


def _program(argv: Sequence[str]) -> str:
    return Path(str(argv[0] if argv else "")).name.lower().removesuffix(".exe")


def _method(argv: Sequence[str]) -> str:
    for n, one in enumerate(argv):
        if one in ("-X", "--method") and n + 1 < len(argv):
            return str(argv[n + 1]).upper()
        if one.startswith("--method="):
            return one.split("=", 1)[1].upper()
        if one.startswith("-X") and len(one) > 2:
            return one[2:].upper()
    return "GET"


def _words(argv: Sequence[str]) -> List[str]:
    """Its words that are not flags."""
    return [one for one in argv[1:] if not one.startswith("-")]


def refusal(argv: Sequence[str]) -> str:
    """Why this command is never run so - "" when it may be asked."""
    if not argv:
        return "an empty command"
    program = _program(argv)
    if program not in PROGRAMS:
        return f"only {' and '.join(PROGRAMS)} run with the user's sign-ins - not {program or argv[0]}"
    words = _words(argv)
    sub = words[0] if words else ""
    if program == "git":
        if sub in ("credential", "credential-manager", "config", "filter-branch", "filter-repo"):
            return f"git {sub} is never run so: it reads or rewrites what is the user's alone"
        if sub == "push":
            if any(one in _FORCE or one.startswith("--force") for one in argv[2:]):
                return "a push that forces or deletes is never run so"
            if any(one.startswith((":", "+")) for one in words[1:]):
                return "a push that deletes or forces a branch (a refspec with : or +) is never run so"
        if sub == "remote" and len(words) > 1 and words[1] in ("add", "set-url", "rename", "remove", "rm"):
            return "the repository's remotes are not changed so"
        if any(one.startswith(("-c", "--config-env", "--exec-path")) for one in argv[1:2]):
            return "git's own settings are not changed on its command line"
        return ""
    if sub in _NEVER_GH:
        return f"gh {sub} is never run so: it reads or changes the user's sign-ins and secrets"
    if sub == "repo" and len(words) > 1 and words[1] == "delete":
        return "a repository is never deleted so"
    if sub == "repo" and len(words) > 1 and words[1] == "edit" and any(
            one.startswith("--visibility") for one in argv):
        return "a repository is never made public or private so"
    if sub == "api":
        path = next((one for one in words[1:] if "/" in one or one.startswith("repos")), "")
        if _NEVER_API.search(path):
            return "the repository's secrets, keys, hooks and tokens are never touched so"
        if any(one in ("--hostname",) for one in argv):
            return "only github.com"
    return ""


def deletes(argv: Sequence[str]) -> bool:
    """Whether it deletes something - asked by its click each time, never always allowed."""
    program, words = _program(argv), _words(argv)
    sub = words[0] if words else ""
    if program == "git":
        return (sub in ("rm", "clean") or (sub == "branch" and any(one in ("-d", "-D", "--delete") for one in argv))
                or (sub == "tag" and any(one in ("-d", "--delete") for one in argv))
                or (sub == "reset" and "--hard" in argv))
    if sub == "api":
        return _method(argv) == "DELETE"
    return any(one in ("delete", "close", "archive") for one in words[1:3])


def checked(commands: Any, folder: Any, forbidden: Sequence[Any] = ()) -> tuple:
    """The commands as lists of words and the folder - or CommandError. `forbidden`: folders it may never be in (the
    agent's own data)."""
    if not isinstance(commands, list) or not commands:
        raise CommandError("commands: a list of commands, each a list of its words - [\"git\", \"push\", ...]")
    out: List[List[str]] = []
    for one in commands[:MOST_COMMANDS + 1]:
        if isinstance(one, str):
            raise CommandError("each command a list of its words, never one string - no shell runs it")
        if not isinstance(one, list) or not one or len(one) > MOST_ARGS:
            raise CommandError(f"each command a list of 1 to {MOST_ARGS} words")
        out.append([str(word) for word in one])
    if len(out) > MOST_COMMANDS:
        raise CommandError(f"at most {MOST_COMMANDS} commands on one card")
    if sum(len(word) for one in out for word in one) > MOST_CHARS:
        raise CommandError("too long - put a file's contents in a file and name it (gh api --input FILE)")
    where = Path(str(folder or "")).expanduser()
    if not str(folder or "").strip() or not where.is_absolute() or not where.is_dir():
        raise CommandError("folder: the folder they run in, whole, that exists")
    resolved = where.resolve()
    for root in forbidden:
        try:
            if root and (resolved == Path(str(root)).resolve() or Path(str(root)).resolve() in resolved.parents):
                raise CommandError("never in the agent's own data")
        except (OSError, ValueError):
            continue
    for one in out:
        why = refusal(one)
        if why:
            raise CommandError(f"{' '.join(one)[:120]}: {why}")
    return out, str(where.resolve())


def _same_folder(one: str, two: str) -> bool:
    norm = (lambda p: os.path.normcase(os.path.normpath(str(p or ""))))
    return norm(one) == norm(two)


# -- the user's rules ------------------------------------------------------------------------------------------------
def rules(config: Any) -> List[Dict[str, Any]]:
    try:
        kept = config.get(RULES_KEY, []) if config is not None else []
    except Exception:
        kept = []
    return [dict(one) for one in kept or [] if isinstance(one, dict) and isinstance(one.get("argv"), list)]


def allowed(config: Any, argv: Sequence[str], folder: str) -> bool:
    """Whether the user said to always allow exactly this command in this folder - never one that deletes, nor one
    refused."""
    if deletes(argv) or refusal(argv):
        return False
    return any(list(one["argv"]) == list(argv) and _same_folder(one.get("folder", ""), folder) for one in rules(config))


def add_rule(config: Any, argv: Sequence[str], folder: str, why: str = "") -> bool:
    """ALWAYS ALLOW this exact command in this folder - the user's press alone (api/routes.py). Whether it was added."""
    if deletes(argv) or refusal(argv) or allowed(config, argv, folder):
        return False
    kept = rules(config)
    kept.append({"argv": [str(one) for one in argv], "folder": str(folder),
                 "why": " ".join(str(why or "").split())[:300],
                 "added_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    config.set(RULES_KEY, kept)
    return True


def remove_rule(config: Any, index: int) -> bool:
    kept = rules(config)
    if not 0 <= int(index) < len(kept):
        return False
    kept.pop(int(index))
    config.set(RULES_KEY, kept)
    return True


# -- run --------------------------------------------------------------------------------------------------------------
def covered(text: Any) -> str:
    """What it printed, a token in it covered."""
    return _TOKENS.sub("[covered]", str(text or ""))


def shown(argv: Sequence[str], most: int = 400) -> str:
    """A command as the card shows it - quoted where a word has spaces, a long word cut."""
    def one(word: str) -> str:
        word = word if len(word) <= 160 else word[:150] + f"…(+{len(word) - 150})"
        # Quoted where it has spaces - its backslashes as they are (a Windows path read as written, 2026-11-29).
        return '"' + word.replace('"', '\\"') + '"' if (not word or re.search(r"\s|\"", word)) else word
    text = " ".join(one(str(word)) for word in argv)
    return text if len(text) <= most else text[:most - 1] + "…"


def run(commands: Iterable[Sequence[str]], folder: str, seconds: int = SECONDS) -> Dict[str, Any]:
    """Each in turn, in `folder`, as the user - the first that fails ends it. {"ok", "steps": [{"command", "code",
    "out"}]}; nothing typed into any (no prompt waits)."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1", GCM_INTERACTIVE="never", NO_COLOR="1")
    steps: List[Dict[str, Any]] = []
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    for argv in commands:
        argv = [str(one) for one in argv]
        why = refusal(argv)
        if why:
            steps.append({"command": shown(argv), "code": -1, "out": f"refused: {why}"})
            return {"ok": False, "steps": steps}
        found = shutil.which(argv[0])
        if not found:
            steps.append({"command": shown(argv), "code": -1, "out": f"{argv[0]} is not on this computer"})
            return {"ok": False, "steps": steps}
        try:
            done = subprocess.run([found, *argv[1:]], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=seconds, creationflags=flags)
            code, out = done.returncode, (done.stdout or "") + (("\n" + done.stderr) if done.stderr else "")
        except subprocess.TimeoutExpired:
            code, out = -1, f"stopped after {seconds} s"
        except OSError as exc:
            code, out = -1, str(exc)
        out = covered(out).strip()
        steps.append({"command": shown(argv), "code": code,
                      "out": out if len(out) <= OUT_CHARS else out[:OUT_CHARS - 1] + "…"})
        if code != 0:
            return {"ok": False, "steps": steps}
    return {"ok": True, "steps": steps}


# -- WHAT A PUSH SENDS, READ BEFORE IT IS APPROVED (the user, 2026-12-01: "git 改动摘要" - "好的你做吧"): the commits it
# carries and the files they change, as this computer last knew the remote - read-only git, nothing fetched; and the
# commit pushed, so that a branch moved after the click is not pushed on it.
#: Commits and changed files said at most.
PUSH_COMMITS_MOST, PUSH_STAT_MOST = 30, 40


def _git(folder: str, *argv: str, seconds: int = 10) -> str:
    found = shutil.which("git")
    if not found:
        return ""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", NO_COLOR="1")
    try:
        done = subprocess.run([found, *argv], cwd=folder, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=seconds, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return (done.stdout or "").strip() if done.returncode == 0 else ""


def _push_target(argv: Sequence[str], folder: str) -> tuple:
    """A git push's remote and the local branch it sends (its first refspec's source, else the branch checked out)."""
    words = _words(argv)[1:]                      # after "push"
    spec = words[1] if len(words) > 1 else ""
    local = spec.split(":", 1)[0].lstrip("+") if spec else _git(folder, "rev-parse", "--abbrev-ref", "HEAD")
    remote = words[0] if words else (_git(folder, "config", "--get", f"branch.{local}.remote") or "origin")
    remote_branch = (spec.split(":", 1)[1] if ":" in spec else local) if local else ""
    return remote, local, remote_branch


def push_summary(commands: Iterable[Sequence[str]], folder: str) -> List[Dict[str, Any]]:
    """Each git push among the commands: {"command", "ref", "base", "head", "new_branch", "commits": [line],
    "stat": [line], "more_commits"} - read now, read-only."""
    out: List[Dict[str, Any]] = []
    for argv in commands or []:
        argv = [str(one) for one in argv]
        if _program(argv) != "git" or "push" not in _words(argv)[:1]:
            continue
        remote, local, remote_branch = _push_target(argv, folder)
        head = _git(folder, "rev-parse", local) if local else ""
        if not head:
            continue
        base = f"{remote}/{remote_branch}"
        known = bool(_git(folder, "rev-parse", "--verify", "--quiet", base))
        span = [f"{base}..{local}"] if known else [local, "--not", "--remotes"]
        commits = [line for line in _git(folder, "log", "--oneline", "--no-decorate", *span).splitlines() if line]
        stat = [line for line in _git(folder, "diff", "--stat=100", f"{base}...{local}").splitlines() if line]             if known else []
        out.append({"command": shown(argv), "ref": local, "base": base if known else "", "head": head,
                    "new_branch": not known, "commits": commits[:PUSH_COMMITS_MOST],
                    "more_commits": max(0, len(commits) - PUSH_COMMITS_MOST),
                    "stat": (stat[:PUSH_STAT_MOST - 1] + [stat[-1]]) if len(stat) > PUSH_STAT_MOST else stat})
    return out


def moved_since(pushes: Iterable[Dict[str, Any]], folder: str) -> str:
    """A branch to be pushed that moved since its card was read: said, else ""."""
    for one in pushes or []:
        now = _git(folder, "rev-parse", str(one.get("ref") or ""))
        if one.get("head") and now and now != one["head"]:
            return (f"{one['ref']} moved since you approved it ({str(one['head'])[:10]} then, {now[:10]} now) - not "
                    "pushed; asked again with what it now carries")
    return ""


def said(result: Dict[str, Any]) -> str:
    """What came of it, in a few lines - for the card and the work."""
    lines = []
    for one in result.get("steps") or []:
        lines.append(f"$ {one['command']}\n(exit {one['code']}) {str(one.get('out') or '')[:600]}")
    return ("All ran." if result.get("ok") else "Stopped at a step that failed.") + ("\n" + "\n".join(lines)
                                                                                    if lines else "")


__all__ = ["PROGRAMS", "RULES_KEY", "CommandError", "refusal", "deletes", "checked", "rules", "allowed", "add_rule",
           "remove_rule", "run", "covered", "shown", "said"]
