"""WHAT TAKES CLAUDE CODE'S LOGIN OVER (the user, 2026-11-24: "要加").

Claude Code signs in through the browser (`claude auth login`, its "claude.ai" sign-in) - but a key or token set
elsewhere takes precedence over that sign-in, and when that key is stale every call is refused as "Not logged in ·
Please run /login" while `claude auth status` still says loggedIn. Met on a friend's Windows PC (Claude Code 2.1.331):
nothing in the environment, the culprit an old "ANTHROPIC_AUTH_TOKEN" in the "env" block of ~/.claude/settings.json;
the application said only "Claude Code is not signed in", and signing in again in the browser changed nothing.

So this looks, by NAME ONLY, at where such a key can be set, and says it plainly - where, which name, and how to take it
away. It never reads a value out, never logs, keeps or shows one (a value is looked at only to tell set from empty),
and never changes the user's files: the fix is theirs to make.

Where it looks (what Claude Code 2.1.331 itself reads - its own strings name the managed files and their drop-ins):

* the environment this application runs in, which every call of Claude Code inherits: ANTHROPIC_API_KEY,
  ANTHROPIC_AUTH_TOKEN, CLAUDE_CODE_OAUTH_TOKEN; ANTHROPIC_BASE_URL as context (a relay), never as the fault;
* Claude Code's settings files - each one's "env" block (the same names) and its "apiKeyHelper": the user's
  (~/.claude/settings.json and settings.local.json, or under CLAUDE_CONFIG_DIR / the configDirectory the status names),
  the workspace's (.claude/ in the folder its calls run in), and the managed ones an administrator puts down (Windows
  C:\\Program Files\\ClaudeCode, macOS /Library/Application Support/ClaudeCode, Linux /etc/claude-code - each a
  managed-settings.json and a managed-settings.d folder of drop-ins). Not looked at: the managed policy in the Windows
  registry (HKLM/HKCU SOFTWARE\\Policies\\ClaudeCode) and on a Mac by MDM - its value would have to be read whole;
* how `claude auth status --json` says it signs in (authMethod): anything but "claude.ai" (the browser's) is not the
  user's Claude login.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

log = logging.getLogger(__name__)

#: Names that put a key or token in place of the browser's sign-in.
KEY_NAMES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")
#: Names said beside them, never the fault by themselves: where the calls are sent.
CONTEXT_NAMES = ("ANTHROPIC_BASE_URL",)
#: The settings key of a program that makes the key (its command is never read out).
HELPER = "apiKeyHelper"
#: How the status names the browser's own sign-in.
BROWSER_LOGIN = ("claude.ai", "claudeai", "claude_ai")
#: Its own words when another source wins: "claude.ai connectors are disabled because ANTHROPIC_API_KEY or another auth
#: source is set and takes precedence over your claude.ai login · Unset it ...".
PRECEDENCE = "takes precedence over your claude.ai login"

ENVIRONMENT = "environment"
AUTH_STATUS = "claude auth status"
#: Kinds of what is found: a key by name, a key-making program, the address only, how the status says it signs in.
KEY, HELPER_KIND, CONTEXT, METHOD = "key", "helper", "context", "method"


def _platform(system: Optional[str] = None) -> str:
    system = system or sys.platform
    return "windows" if system.startswith("win") else "macos" if system == "darwin" else "linux"


def managed_dirs(system: Optional[str] = None, environ: Optional[Mapping[str, str]] = None) -> List[Path]:
    """The folders of the administrator's managed settings, for this machine."""
    kind = _platform(system)
    if kind == "windows":
        environ = os.environ if environ is None else environ
        return [Path(environ.get("ProgramFiles") or "C:\\Program Files") / "ClaudeCode"]
    if kind == "macos":
        return [Path("/Library/Application Support/ClaudeCode")]
    return [Path("/etc/claude-code")]


def settings_files(status: Optional[Mapping[str, Any]] = None, *, home: Optional[Path] = None,
                   environ: Optional[Mapping[str, str]] = None, workdir: Any = None,
                   managed: Optional[Iterable[Path]] = None, system: Optional[str] = None) -> List[tuple]:
    """Every settings file Claude Code may read, as (path, managed) - whether or not it is there."""
    environ = os.environ if environ is None else environ
    dirs: List[Path] = []
    said = str((status or {}).get("configDirectory") or "").strip()
    if said:
        dirs.append(Path(said).expanduser())
    if environ.get("CLAUDE_CONFIG_DIR"):
        dirs.append(Path(environ["CLAUDE_CONFIG_DIR"]).expanduser())
    dirs.append(Path(home if home is not None else Path.home()) / ".claude")
    files: List[tuple] = []
    for folder in dict.fromkeys(dirs):
        files += [(folder / "settings.json", False), (folder / "settings.local.json", False)]
    if workdir:
        folder = Path(str(workdir)) / ".claude"
        files += [(folder / "settings.json", False), (folder / "settings.local.json", False)]
    for folder in (managed_dirs(system, environ) if managed is None else list(managed)):
        files.append((folder / "managed-settings.json", True))
        drop_ins = folder / "managed-settings.d"
        try:
            files += [(one, True) for one in sorted(drop_ins.glob("*.json"))]
        except OSError:                                     # pragma: no cover - an unreadable folder
            pass
    seen, unique = set(), []
    for path, is_managed in files:
        key = os.path.normcase(str(path))
        if key not in seen:
            seen.add(key)
            unique.append((path, is_managed))
    return unique


def _set(value: Any) -> bool:
    """Whether a name holds anything at all - the value looked at for that alone, never kept or said."""
    return value is not None and str(value).strip() != ""


def _names_in(path: Path) -> Dict[str, Any]:
    """The names a settings file sets that matter here - {"env": [names], "helper": bool}; nothing if unreadable."""
    try:
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, UnicodeError):
        log.debug("Claude Code settings not readable for names: %s", path)
        return {}
    if not isinstance(data, dict):
        return {}
    env = data.get("env") if isinstance(data.get("env"), dict) else {}
    return {"env": [name for name in KEY_NAMES + CONTEXT_NAMES if _set(env.get(name))],
            "helper": _set(data.get(HELPER))}


def login_overrides(status: Optional[Mapping[str, Any]] = None, *, home: Optional[Path] = None,
                    environ: Optional[Mapping[str, str]] = None, workdir: Any = None,
                    managed: Optional[Iterable[Path]] = None, system: Optional[str] = None) -> List[Dict[str, Any]]:
    """What takes Claude Code's browser login over, by name only: [{"where": "environment" | a settings file's path |
    "claude auth status", "name": "ANTHROPIC_AUTH_TOKEN", "kind": "key" | "helper" | "context" | "method",
    "managed": bool}]. Empty when nothing is set."""
    environ = os.environ if environ is None else environ
    found: List[Dict[str, Any]] = []
    for name in KEY_NAMES + CONTEXT_NAMES:
        if _set(environ.get(name)):
            found.append({"where": ENVIRONMENT, "name": name, "managed": False,
                          "kind": CONTEXT if name in CONTEXT_NAMES else KEY})
    for path, is_managed in settings_files(status, home=home, environ=environ, workdir=workdir,
                                           managed=managed, system=system):
        names = _names_in(path)
        for name in names.get("env") or []:
            found.append({"where": str(path), "name": name, "managed": is_managed,
                          "kind": CONTEXT if name in CONTEXT_NAMES else KEY})
        if names.get("helper"):
            found.append({"where": str(path), "name": HELPER, "kind": HELPER_KIND, "managed": is_managed})
    method = str((status or {}).get("authMethod") or "").strip()
    if (status or {}).get("loggedIn") and method and method.lower() not in BROWSER_LOGIN:
        found.append({"where": AUTH_STATUS, "name": method, "kind": METHOD, "managed": False})
    return found


def _concrete(found: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    return [one for one in found if one.get("kind") in (KEY, HELPER_KIND)]


def _places(found: Iterable[Mapping[str, Any]]) -> str:
    """ "C:\\...\\settings.json (ANTHROPIC_AUTH_TOKEN); your environment (ANTHROPIC_API_KEY)" - each place once."""
    by_place: Dict[str, List[str]] = {}
    for one in found:
        by_place.setdefault(str(one["where"]), []).append(str(one["name"]))
    return "; ".join(f"{'your environment' if where == ENVIRONMENT else where} ({', '.join(names)})"
                     for where, names in by_place.items())


def _fixes(found: Iterable[Mapping[str, Any]], system: Optional[str] = None) -> List[str]:
    """How to take each away - the user's own action; this application changes none of it."""
    by_place: Dict[str, List[Mapping[str, Any]]] = {}
    for one in found:
        by_place.setdefault(str(one["where"]), []).append(one)
    fixes: List[str] = []
    for where, ones in by_place.items():
        names = ", ".join(str(one["name"]) for one in ones if one.get("kind") != HELPER_KIND)
        helper = any(one.get("kind") == HELPER_KIND for one in ones)
        if where == ENVIRONMENT:
            if _platform(system) == "windows":
                fixes.append(f"Remove {names} from your environment: open Start, search \"Edit environment variables "
                             f"for your account\", select {names} and press Delete, then OK (not listed there: it is in "
                             f"\"Edit the system environment variables\"); then quit and start this application again, "
                             f"and press Check again.")
            else:
                fixes.append(f"Remove {names} from your environment: delete the line that sets it (export {names}=...) "
                             f"in your shell profile (~/.zshrc, ~/.bash_profile, ~/.bashrc or ~/.profile); then quit "
                             f"and start this application again, and press Check again.")
            continue
        managed = any(one.get("managed") for one in ones)
        if names:
            fixes.append(f"Remove {names} from {where}" + (" (a managed settings file: editing it needs "
                                                            "administrator rights)" if managed else "")
                         + ": delete its line in the file's \"env\" block, then press Check again.")
        if helper:
            fixes.append(f"Remove the \"apiKeyHelper\" line from {where}, then press Check again.")
    return fixes


def refused_message(found: Iterable[Mapping[str, Any]], *, precedence: bool = False,
                    settings_path: str = "~/.claude/settings.json", system: Optional[str] = None) -> str:
    """The words when calls are refused because of what was found - or "" when nothing explains it.

    Each sentence is one the interface's table holds whole, with places ({0}, {1}) - so it is shown in the display
    language (api/web/lang/zh.json)."""
    found = list(found)
    concrete = _concrete(found)
    if concrete:
        return (f"Claude Code is using a key set in {_places(concrete)} instead of your Claude login, and that key is "
                f"not accepted. " + " ".join(_fixes(concrete, system)))
    look = (f"Look for ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN and CLAUDE_CODE_OAUTH_TOKEN in your environment and in "
            f"the \"env\" block of {settings_path}, and an \"apiKeyHelper\" line there; remove what you find, then "
            f"press Check again.")
    method = next((one for one in found if one.get("kind") == METHOD), None)
    if method:
        return (f"Claude Code signs in with \"{method['name']}\" instead of your Claude login, and it is not "
                f"accepted. {look}")
    if precedence:
        return (f"Claude Code says a key or token set elsewhere takes precedence over your Claude login, and it is "
                f"not accepted. {look}")
    return ""


def info_message(found: Iterable[Mapping[str, Any]]) -> str:
    """The quiet words when calls work all the same (a key chosen on purpose, a relay): "" when nothing is set."""
    found = list(found)
    concrete = _concrete(found)
    context = [one for one in found if one.get("kind") == CONTEXT]
    if concrete:
        return f"Claude Code uses a key from {_places(concrete + context)}, not your Claude login."
    if context:
        return f"Claude Code sends its calls to the address set in {_places(context)}."
    method = next((one for one in found if one.get("kind") == METHOD), None)
    if method:
        return f"Claude Code signs in with \"{method['name']}\", not your Claude login."
    return ""


def log_line(found: Iterable[Mapping[str, Any]]) -> str:
    """For the log: places and names only."""
    return _places(list(found)) or "nothing found by name"
