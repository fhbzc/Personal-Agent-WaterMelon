"""DELEGATE WORK IS GONE FROM OUTSIDE THE AGENT (the user, 2026-11-23: "现在没有delegate work
这个按钮了 ... 全部在chat里说就行", then, of every other way in: "Remove them all"). Work is
started only by saying it in the chat.

What an earlier version put on this computer for it is taken out ONCE, at the first start
of this one (`clean_once`), and by the uninstaller (`--explorer-menu off`, `clean`) - each
by the uninstall an earlier version had, kept here for that alone, and nothing else is
touched:

* WINDOWS' EXPLORER MENU (once explorer_menu.py): the "Delegate work" verb - and the older
  "Add to learning" - in the user's own part of the registry (HKCU\\Software\\Classes).
* macOS' SERVICES MENU (once system_menus.py): its two workflows in ~/Library/Services.
* THE LINUX FILE MANAGERS' (once system_menus.py): Nautilus' and Caja's script, Nemo's
  action, Dolphin's service menu, Thunar's custom action - only the ones that are ours.
* THE EDITORS (once editor_menus.py): VS Code and its kin's extension (by the editor's own
  `--uninstall-extension`), Sublime Text's package, the JetBrains IDEs' tool group.
* The agent's own leftovers in its data folder: the editor extension's package, the file
  managers' script, Explorer's icon, the inbox of what was handed over.

Nothing is put in place again: the browser extension, the selection's button, the shortcut
and the quick box went with it (browser_extension.py 0.0.8; ui/desktop.py).
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from xml.etree import ElementTree

log = logging.getLogger(__name__)

#: Kept in the data folder once the cleanup is done: not done again.
DONE_FILE = "delegate_menus_gone.json"

# -- Windows: Explorer's menu ------------------------------------------------------------------
#: The verbs an earlier version put on Explorer's menu, and where.
VERB = "PersonalizedAgent.Delegate"
PLACES = (r"Software\Classes\*\shell", r"Software\Classes\Directory\shell",
          r"Software\Classes\Directory\Background\shell",
          r"Software\Classes\DesktopBackground\Shell")
LEARN_VERB = "PersonalizedAgent.Learn"
LEARN_PLACES = PLACES[:2]


def explorer_keys() -> List[str]:
    """Each key to take out, the deepest first."""
    keys: List[str] = []
    for place, verb in [(place, VERB) for place in PLACES] + [(place, LEARN_VERB) for place in LEARN_PLACES]:
        keys += [f"{place}\\{verb}\\command", f"{place}\\{verb}"]
    return keys


def _delete_key(key: str) -> bool:
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        return True
    except FileNotFoundError:
        return False


def remove_explorer(delete: Optional[Callable[[str], bool]] = None) -> bool:
    """Explorer's entries taken out of HKCU: whether any was there."""
    delete = delete or _delete_key
    found = False
    for key in explorer_keys():
        try:
            found = bool(delete(key)) or found
        except OSError:
            log.debug("could not remove %s", key, exc_info=True)
    return found


# -- macOS: the Services menu ------------------------------------------------------------------
TEXT_WORKFLOW = "Personal Agent - Delegate work.workflow"
FILES_WORKFLOW = "Personal Agent - Delegate work (files).workflow"


def remove_mac(home: Path) -> bool:
    found = False
    for name in (TEXT_WORKFLOW, FILES_WORKFLOW):
        where = home / "Library" / "Services" / name
        if where.exists():
            shutil.rmtree(where, ignore_errors=True)
            found = True
    return found


# -- Linux: the file managers ------------------------------------------------------------------
THUNAR_ID = "personal-agent-watermelon-delegate"
NAME = "personal-agent-delegate"


def linux_places(home: Path, which: Callable[[str], Optional[str]] = shutil.which) -> Dict[str, Path]:
    """Each file manager on this computer, and where an earlier version put its entry."""
    share = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    found: Dict[str, Path] = {}
    if which("nautilus") or (share / "nautilus").is_dir():
        found["nautilus"] = share / "nautilus" / "scripts"
    if which("nemo") or (share / "nemo").is_dir():
        found["nemo"] = share / "nemo" / "actions" / f"{NAME}.nemo_action"
    if which("dolphin"):
        found["dolphin"] = share / "kio" / "servicemenus" / f"{NAME}.desktop"
    if which("caja") or (config / "caja").is_dir():
        found["caja"] = config / "caja" / "scripts"
    if which("thunar") or (config / "Thunar").is_dir():
        found["thunar"] = config / "Thunar" / "uca.xml"
    return found


def _is_ours(path: Path) -> bool:
    try:
        return f"# {NAME}" in path.read_text(encoding="utf-8", errors="replace")[:200]
    except OSError:
        return False


def remove_linux(home: Path, which: Callable[[str], Optional[str]] = shutil.which) -> bool:
    found = False
    for manager, where in linux_places(home, which).items():
        if manager in ("nautilus", "caja") and where.is_dir():
            for old in where.glob("*"):
                if old.is_file() and _is_ours(old):
                    old.unlink()
                    found = True
        elif manager in ("nemo", "dolphin") and where.exists():
            where.unlink(missing_ok=True)
            found = True
        elif manager == "thunar" and where.exists():
            try:
                tree = ElementTree.parse(where)
            except ElementTree.ParseError:
                continue
            ours = [action for action in tree.getroot().findall("action")
                    if (action.findtext("unique-id") or "") == THUNAR_ID]
            for action in ours:
                tree.getroot().remove(action)
            if ours:
                tree.write(where, encoding="unicode", xml_declaration=True)
                found = True
    return found


# -- the editors -------------------------------------------------------------------------------
VSCODE_ID = "watermelon.personal-agent-delegate"
#: Each editor: its name, its command, and where that command is when it is not on the PATH.
VSCODE_KIN = (
    ("Visual Studio Code", "code", {
        "win32": ["%LOCALAPPDATA%/Programs/Microsoft VS Code/bin/code.cmd",
                  "%PROGRAMFILES%/Microsoft VS Code/bin/code.cmd"],
        "darwin": ["/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"],
        "linux": ["/usr/bin/code", "/usr/share/code/bin/code", "/snap/bin/code"]}),
    ("Cursor", "cursor", {
        "win32": ["%LOCALAPPDATA%/Programs/cursor/resources/app/bin/cursor.cmd"],
        "darwin": ["/Applications/Cursor.app/Contents/Resources/app/bin/cursor"],
        "linux": ["/usr/bin/cursor", "/opt/Cursor/resources/app/bin/cursor"]}),
    ("VSCodium", "codium", {
        "win32": ["%LOCALAPPDATA%/Programs/VSCodium/bin/codium.cmd"],
        "darwin": ["/Applications/VSCodium.app/Contents/Resources/app/bin/codium"],
        "linux": ["/usr/bin/codium"]}),
    ("Windsurf", "windsurf", {
        "win32": ["%LOCALAPPDATA%/Programs/Windsurf/bin/windsurf.cmd"],
        "darwin": ["/Applications/Windsurf.app/Contents/Resources/app/bin/windsurf"],
        "linux": ["/usr/bin/windsurf"]}),
)
#: Where each keeps its extensions, under the home folder.
VSCODE_EXTENSIONS = {"Visual Studio Code": ".vscode", "Cursor": ".cursor",
                     "VSCodium": ".vscode-oss", "Windsurf": ".windsurf"}
SUBLIME_PACKAGE = "Personal Agent WaterMelon"
JETBRAINS_TOOLS = "Personal Agent WaterMelon.xml"
JETBRAINS_FOLDER = re.compile(r"^(PyCharm|IntelliJIdea|IdeaIC|WebStorm|PhpStorm|GoLand|"
                              r"CLion|RubyMine|Rider|DataGrip|DataSpell|RustRover|"
                              r"AndroidStudio|Aqua|Fleet|PyCharmCE)\d{4}\.\d+$")


def _app_data(platform: str, home: Path) -> Path:
    if platform == "win32":
        return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    if platform == "darwin":
        return home / "Library" / "Application Support"
    return Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")


def _vscode_command(name: str, platform: str,
                    which: Callable[[str], Optional[str]] = shutil.which) -> Optional[str]:
    for one, command, places in VSCODE_KIN:
        if one != name:
            continue
        found = which(command)
        if found:
            return found
        for place in places.get("linux" if platform.startswith("linux") else platform, []):
            path = Path(os.path.expandvars(place))
            if "%" not in str(path) and path.exists():
                return str(path)
    return None


def _vscode_has(name: str, home: Path) -> bool:
    """Whether the extension is in that editor - by its folder, not by asking the editor."""
    folder = home / VSCODE_EXTENSIONS.get(name, ".vscode") / "extensions"
    return folder.is_dir() and any(one.name.lower().startswith(VSCODE_ID + "-")
                                   for one in folder.iterdir())


def _quiet() -> Dict[str, Any]:
    if sys.platform == "win32":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {}


def remove_editors(platform: str, home: Path,
                   which: Callable[[str], Optional[str]] = shutil.which,
                   run: Callable[..., Any] = subprocess.run) -> List[str]:
    """The editors Delegate work was taken out of."""
    out: List[str] = []
    for name, _command, _places in VSCODE_KIN:
        if not _vscode_has(name, home):
            continue                                    # never put in: the editor not asked
        cli = _vscode_command(name, platform, which)
        if cli:
            try:
                run([cli, "--uninstall-extension", VSCODE_ID], capture_output=True, text=True,
                    timeout=120, **_quiet())
                out.append(name)
            except (OSError, subprocess.SubprocessError):
                log.debug("could not take the extension out of %s", name, exc_info=True)
    base = _app_data(platform, home)
    names = ("sublime-text", "sublime-text-3") if platform.startswith("linux") \
        else ("Sublime Text", "Sublime Text 3")
    for one in names:
        package = base / one / "Packages" / SUBLIME_PACKAGE
        if package.is_dir():
            shutil.rmtree(package, ignore_errors=True)
            out.append("Sublime Text")
    for parent in (base / "JetBrains", base / "Google"):
        if not parent.is_dir():
            continue
        for folder in sorted(parent.iterdir()):
            tools = folder / "tools" / JETBRAINS_TOOLS
            if folder.is_dir() and JETBRAINS_FOLDER.match(folder.name) and tools.exists():
                tools.unlink(missing_ok=True)
                out.append(folder.name)
    return out


# -- all of it -----------------------------------------------------------------------------------
#: The agent's own leftovers, in its data folder.
LEFTOVERS = ("editor_menus", "system_menus", "delegate.ico", "delegate_inbox")


def clean(data_dir: Path, platform: str = sys.platform, home: Optional[Path] = None,
          which: Callable[[str], Optional[str]] = shutil.which,
          run: Callable[..., Any] = subprocess.run,
          delete_key: Optional[Callable[[str], bool]] = None) -> List[str]:
    """Every Delegate work an earlier version put on this computer, taken out: what was found."""
    home = Path(home or Path.home())
    out: List[str] = []
    steps: List[tuple] = []
    if platform == "win32":
        steps.append(("Explorer", lambda: remove_explorer(delete_key)))
    elif platform == "darwin":
        steps.append(("Services", lambda: remove_mac(home)))
    elif platform.startswith("linux"):
        steps.append(("file managers", lambda: remove_linux(home, which)))
    for name, step in steps:
        try:
            if step():
                out.append(name)
        except Exception:                               # pragma: no cover - the system's own
            log.warning("Delegate work could not be taken out of %s", name, exc_info=True)
    try:
        out += remove_editors(platform, home, which, run)
    except Exception:                                   # pragma: no cover - the system's own
        log.warning("Delegate work could not be taken out of the editors", exc_info=True)
    for name in LEFTOVERS:
        where = Path(data_dir) / name
        try:
            if where.is_dir():
                shutil.rmtree(where, ignore_errors=True)
            elif where.exists():
                where.unlink()
        except OSError:
            log.debug("could not remove %s", where, exc_info=True)
    return out


def clean_once(data_dir: Path, **kwargs: Any) -> Optional[List[str]]:
    """`clean`, at the first start of this version only - None when it was done before."""
    done = Path(data_dir) / DONE_FILE
    if done.exists():
        return None
    out = clean(data_dir, **kwargs)
    try:
        done.parent.mkdir(parents=True, exist_ok=True)
        done.write_text(json.dumps({"at": time.time(), "taken_out": out}), encoding="utf-8")
    except OSError:
        log.debug("could not keep that Delegate work's menus were taken out", exc_info=True)
    if out:
        log.info("Delegate work taken out of: %s", ", ".join(out))
    return out


__all__ = ["clean", "clean_once", "remove_explorer", "remove_mac", "remove_linux", "remove_editors",
           "explorer_keys", "DONE_FILE"]
