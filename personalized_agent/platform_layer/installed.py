"""WHAT IS INSTALLED ON THIS COMPUTER, LOOKED UP BY NAME - READ ONLY (the user, 2026-12-15: a reminder to install an
update the user had told the update service to install that morning - "这个我点了确定更新的，模型能capture到这个消息吗" - then "那你给这个
工具吧"). An update installed in the background shows nothing on the screen, so the screen alone never says it is done.

  * A PROGRAM by its name: its version, its publisher and when it was installed - on Windows from the system's list of
    installed programs (the registry's Uninstall keys: the machine's, 64- and 32-bit, and the user's); on a Mac from
    the apps' own version (Info.plist) in /Applications and ~/Applications.
  * A SYSTEM UPDATE by its number ("KB5000001"): whether it is installed and when - Windows: the installed updates
    (Get-HotFix) and the update history, with how each try ended; a Mac: its update history by name.
  * WHETHER THE COMPUTER WAITS FOR A RESTART for an update to take effect - Windows.

NEVER EVERYTHING: a name of at least MIN_CHARS is asked, at most MOST_NAMES at once and MOST_FOUND found each - the
list of all that is installed is never given. NOTHING CHANGED: nothing installed, removed or restarted.
"""

from __future__ import annotations

import json
import logging
import plistlib
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

log = logging.getLogger(__name__)

MIN_CHARS, MOST_NAMES, MOST_FOUND = 3, 5, 10
#: A GUARD, NOT A LIMIT: how long the update history may take to read (seconds).
WAIT_SECONDS = 45
#: A system update's number.
KB = re.compile(r"^KB\d{6,8}$", re.IGNORECASE)
#: How a try of an update ended (the update history's ResultCode).
RESULTS = {0: "not started", 1: "in progress", 2: "succeeded", 3: "succeeded with errors", 4: "failed", 5: "aborted"}
#: Where Windows says an update waits for a restart (each a key that is there only then).
RESTART_KEYS = (r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired",
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending")
UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
MAC_APPS = ("/Applications", "~/Applications")

#: The update history of one KB, as PowerShell reads it - the number checked against KB before it is put in.
_KB_SCRIPT = """$id = '{kb}'
$out = @{{hotfix = $null; history = @()}}
try {{ $h = Get-HotFix -Id $id -ErrorAction Stop | Select-Object -First 1
       $out.hotfix = @{{id = [string]$h.HotFixID; installed_on = [string]$h.InstalledOn}} }} catch {{}}
try {{ $s = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher()
       $n = $s.GetTotalHistoryCount()
       if ($n -gt 0) {{ $s.QueryHistory(0, [Math]::Min($n, 1000)) | Where-Object {{ $_.Title -like ('*' + $id + '*') }} |
           Select-Object -First 5 | ForEach-Object {{ $out.history += @{{title = [string]$_.Title;
           date = $_.Date.ToString('o'); result = [int]$_.ResultCode}} }} }} }} catch {{}}
$out | ConvertTo-Json -Depth 4 -Compress"""


def _run(args: Sequence[str]) -> str:
    """A program's output - read only, no window; "" when it could not be had."""
    try:
        done = subprocess.run(list(args), capture_output=True, text=True, timeout=WAIT_SECONDS,
                              encoding="utf-8", errors="replace",
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as exc:
        log.info("installed: %s could not be read: %s", args[0] if args else "", exc)
        return ""
    return done.stdout or ""


# -- Windows ----------------------------------------------------------------------------------------------------------
def windows_programs() -> List[Dict[str, str]]:
    """Every program in the system's list of installed programs: its name, version, publisher and install date."""
    import winreg

    out: List[Dict[str, str]] = []
    places = ((winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
              (winreg.HKEY_CURRENT_USER, 0))
    for hive, view in places:
        try:
            root = winreg.OpenKey(hive, UNINSTALL, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with root:
            for index in range(winreg.QueryInfoKey(root)[0]):
                try:
                    with winreg.OpenKey(root, winreg.EnumKey(root, index)) as one:
                        def value(name: str) -> str:
                            try:
                                return str(winreg.QueryValueEx(one, name)[0] or "").strip()
                            except OSError:
                                return ""
                        name = value("DisplayName")
                        if name:
                            date = value("InstallDate")
                            out.append({"name": name, "version": value("DisplayVersion"),
                                        "publisher": value("Publisher"),
                                        "installed": f"{date[:4]}-{date[4:6]}-{date[6:8]}"
                                        if re.fullmatch(r"\d{8}", date) else ""})
                except OSError:
                    continue
    return out


def windows_update(kb: str) -> Dict[str, Any]:
    """A system update by its number: installed (Get-HotFix) and its tries (the update history)."""
    if not KB.match(kb):
        return {"error": "not an update's number"}
    said = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _KB_SCRIPT.format(kb=kb.upper())])
    try:
        got = json.loads(said) if said.strip() else {}
    except ValueError:
        got = {}
    history = got.get("history") or []
    history = history if isinstance(history, list) else [history]
    tries = [{"title": str(one.get("title") or ""), "date": str(one.get("date") or ""),
              "result": RESULTS.get(int(one.get("result") or 0), str(one.get("result")))}
             for one in history if isinstance(one, dict)]
    hotfix = got.get("hotfix") if isinstance(got.get("hotfix"), dict) else None
    return {"update": kb.upper(), "installed": bool(hotfix) or any(one["result"].startswith("succeeded")
                                                                    for one in tries),
            **({"installed_on": hotfix.get("installed_on", "")} if hotfix else {}), "tries": tries}


def windows_restart() -> Dict[str, Any]:
    """Whether Windows waits for a restart for an update to take effect."""
    import winreg

    waiting = []
    for key in RESTART_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key):
                waiting.append(key.rsplit("\\", 1)[-1])
        except OSError:
            continue
    return {"waits_for_restart": bool(waiting), **({"says_so": waiting} if waiting else {})}


# -- a Mac ------------------------------------------------------------------------------------------------------------
def mac_programs() -> List[Dict[str, str]]:
    """The apps in /Applications and ~/Applications (one folder deep): their name and their own version."""
    out: List[Dict[str, str]] = []
    for place in MAC_APPS:
        root = Path(place).expanduser()
        for app in list(root.glob("*.app")) + list(root.glob("*/*.app")) if root.is_dir() else []:
            try:
                with open(app / "Contents" / "Info.plist", "rb") as handle:
                    info = plistlib.load(handle)
            except (OSError, ValueError, plistlib.InvalidFileException):
                info = {}
            out.append({"name": str(info.get("CFBundleName") or app.stem),
                        "version": str(info.get("CFBundleShortVersionString") or info.get("CFBundleVersion") or ""),
                        "publisher": str(info.get("CFBundleIdentifier") or ""), "installed": ""})
    return out


def mac_updates(name: str) -> Dict[str, Any]:
    """The Mac's update history, the lines naming `name`."""
    lines = [" ".join(line.split()) for line in _run(["softwareupdate", "--history"]).splitlines()]
    found = [line for line in lines if name.lower() in line.lower()][:MOST_FOUND]
    return {"update": name, "installed": bool(found), "tries": found}


# -- by name ----------------------------------------------------------------------------------------------------------
def look_up(names: Sequence[Any], programs: Optional[Callable[[], List[Dict[str, str]]]] = None,
            update: Optional[Callable[[str], Dict[str, Any]]] = None,
            restart: Optional[Callable[[], Dict[str, Any]]] = None) -> Dict[str, Any]:
    """WHAT IS INSTALLED BY THESE NAMES: {"found": {name: [programs...] or an update's}, "restart": ...}. The readers
    given (`programs`, `update`, `restart`) are this computer's unless a test gives its own."""
    asked = [" ".join(str(one or "").split()) for one in (names or [])]
    asked = [one for one in asked if len(one) >= MIN_CHARS][:MOST_NAMES]
    if not asked:
        return {"error": f"give one name or more, each at least {MIN_CHARS} characters"}
    windows, mac = sys.platform.startswith("win"), sys.platform == "darwin"
    if programs is None and not (windows or mac):
        return {"error": "not read on this system"}
    programs = programs or (windows_programs if windows else mac_programs)
    update = update or (windows_update if windows else mac_updates)
    restart = restart if restart is not None else (windows_restart if windows else None)
    every: Optional[List[Dict[str, str]]] = None
    found: Dict[str, Any] = {}
    for name in asked:
        if KB.match(name) or (mac and name.lower().startswith("macos")):        # a system update
            found[name] = update(name)
            continue
        if every is None:
            try:
                every = programs()
            except Exception as exc:
                log.info("installed: the programs could not be read: %s", exc)
                every = []
        matched = [one for one in every if name.lower() in one["name"].lower()]
        found[name] = matched[:MOST_FOUND] or "not installed (no program by this name)"
    out: Dict[str, Any] = {"found": found}
    if restart is not None:
        try:
            out["restart"] = restart()
        except Exception as exc:
            log.info("installed: whether a restart waits could not be read: %s", exc)
    return out


__all__ = ["look_up", "MIN_CHARS", "MOST_NAMES", "MOST_FOUND"]
