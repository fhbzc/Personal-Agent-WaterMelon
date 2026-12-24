"""EVERY WATERMELON ON THIS COMPUTER, FOR THE BROWSER EXTENSION (the user, 2026-12-23: "为什么不是所有personal agent都可以
共用extension" - "可以都送", "都存吧，每个打开都可以收到").

A browser knows one host of the extension's name (browser_extension.py: the registry on Windows, a browser's folder
elsewhere), so one installation's program answers it. That program hands what the extension says to every
installation on this computer (native_host.py): each running one at once, over its own local API; each one that is
off, into its own queue, taken in at its next start - each by its own settings (its private mode, its private
addresses). They are known here: each installation's data folder, noted as it starts, in one file of the user's own,
outside every installation (`list_file`). One whose folder is gone is let go of.

Safari's extension reaches the running agent's API (safari_extension.py), which hands it on the same way.

Tests set PA_NO_SHARED_LIST: none of theirs noted, nothing of the computer's read.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

LIST_NAME = "installs.json"
#: The folder of the user's own the list is kept in - none of the installations' data folders.
FOLDERS = {"win32": "WaterMelon", "darwin": "Library/Application Support/WaterMelon", "other": "watermelon"}


def _off() -> bool:
    return bool(os.environ.get("PA_NO_SHARED_LIST"))


def list_file(platform: str = sys.platform, home: Optional[Path] = None) -> Path:
    """Where the list is: Windows' local application data, a Mac's Application Support (where the Safari extension's
    link is too), elsewhere the user's data home."""
    home = Path(home or Path.home())
    if platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or str(home / "AppData" / "Local"))
        return base / FOLDERS["win32"] / LIST_NAME
    if platform == "darwin":
        return home / FOLDERS["darwin"] / LIST_NAME
    base = Path(os.environ.get("XDG_DATA_HOME") or str(home / ".local" / "share"))
    return base / FOLDERS["other"] / LIST_NAME


def _key(data_dir: Any) -> str:
    try:
        return str(Path(data_dir).resolve())
    except OSError:
        return str(Path(data_dir))


def _read(path: Path) -> List[Dict[str, Any]]:
    try:
        said = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    listed = said.get("installs") if isinstance(said, dict) else None
    return [one for one in listed or [] if isinstance(one, dict) and one.get("data_dir")]


def _kept(listed: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Those whose data folder is still there, each once."""
    out, seen = [], set()
    for one in listed:
        key = _key(one["data_dir"])
        if key in seen or not Path(key).is_dir():
            continue
        seen.add(key)
        out.append({**one, "data_dir": key})
    return out


def note(data_dir: Any, platform: str = sys.platform, home: Optional[Path] = None) -> bool:
    """This installation's data folder on the list (at each start) - and those whose folder is gone let go of."""
    if _off():
        return False
    path = list_file(platform, home)
    key = _key(data_dir)
    listed = [one for one in _kept(_read(path)) if one["data_dir"] != key]
    listed.append({"data_dir": key, "seen": round(time.time())})
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fresh = path.with_name(f"{LIST_NAME}.{os.getpid()}.new")
        fresh.write_text(json.dumps({"installs": listed}, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(fresh, path)
        return True
    except OSError:
        log.debug("this installation could not be put on the shared list", exc_info=True)
        return False


def others(data_dir: Any, platform: str = sys.platform, home: Optional[Path] = None) -> List[Path]:
    """The other installations' data folders, as the list has them now - their folders still there."""
    if _off():
        return []
    key = _key(data_dir)
    return [Path(one["data_dir"]) for one in _kept(_read(list_file(platform, home))) if one["data_dir"] != key]


__all__ = ["list_file", "note", "others", "LIST_NAME"]
