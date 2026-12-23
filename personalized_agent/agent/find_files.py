"""FINDING A FILE BY ITS NAME, WHEREVER THE USER'S FILES ARE KEPT (the user, 2026-11-23: "然后为什么你不能找到这个sop, 分析一下"
- a Statement of Purpose received in WeChat sat in xwechat_files\\<account>\\msg\\file\\2026-11, and the chat had no way to
look for a file outside the workspace but to guess its path; "这个tool 感觉work 也需要").

Searched, newest first: the desktop, documents and downloads, the workspace, and where chat programs keep the files sent
to the user - WeChat 4 (`xwechat_files/<account>/msg/file/<year-month>`), WeChat 3 (`WeChat Files/<account>/FileStorage/
File/<year-month>`), QQ, DingTalk and Feishu/Lark. A name matches by its words (any order, any case) or an abbreviation
by the words' first letters ("SOP" - "Statement of Purpose"). Names and places only - nothing is opened here; reading is
read_file's, under its rules. What the read rules refuse (a privacy folder, a protected or sealed place, the app's own
code) is never listed.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

#: At most so many files looked at in one search, and so many given back.
MOST_LOOKED, MOST_FOUND = 60_000, 25
#: Folders never gone into (an application's own workings, caches).
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "appdata", ".cache", "cache", "temp", "tmp", "log", "logs",
             "db_storage", "avatar", "emoji", "sns", "config", "plugin", "applet", "backup"}


def places(home: Optional[Path] = None, workspace: Optional[Path] = None) -> List[Tuple[str, Path, int]]:
    """(what it is, the folder, how deep to look) - those that are there."""
    home = home or Path.home()
    out: List[Tuple[str, Path, int]] = []

    def add(kind: str, folder: Path, depth: int) -> None:
        if folder.is_dir() and all(folder != one[1] for one in out):
            out.append((kind, folder, depth))

    for name in ("Desktop", "Documents", "Downloads"):
        add(name.lower(), home / name, 4)
        add(name.lower(), home / "OneDrive" / name, 4)
    if workspace is not None:
        add("workspace", Path(workspace), 5)
    # WeChat 4: xwechat_files/<account>/msg/file/<year-month>/  (and its own Downloads)
    for root in (home / "xwechat_files", home / "Documents" / "xwechat_files"):
        if root.is_dir():
            for account in root.iterdir():
                add("wechat", account / "msg" / "file", 2)
    # WeChat 3: WeChat Files/<account>/FileStorage/File/<year-month>/
    for root in (home / "Documents" / "WeChat Files", home / "WeChat Files"):
        if root.is_dir():
            for account in root.iterdir():
                add("wechat", account / "FileStorage" / "File", 2)
    # QQ: Tencent Files/<number>/FileRecv/ ; macOS-like and Windows' Documents both
    for root in (home / "Documents" / "Tencent Files", home / "Tencent Files"):
        if root.is_dir():
            for account in root.iterdir():
                add("qq", account / "FileRecv", 2)
    add("dingtalk", home / "Documents" / "DingTalk", 3)
    add("dingtalk", home / "Downloads" / "DingTalk", 3)
    add("feishu", home / "Documents" / "Feishu", 3)
    add("feishu", home / "Downloads" / "Lark", 3)
    add("feishu", home / "Downloads" / "Feishu", 3)
    return out


def _words(text: str) -> List[str]:
    return [one for one in re.split(r"[\s_\-.,()（）【】\[\]]+", text.lower()) if one]


def matches(name: str, asked: str) -> bool:
    """Every word asked is in the name - or the asked word is the name's words' first letters (an abbreviation)."""
    stem = name.lower()
    words = _words(Path(name).stem)
    initials = "".join(one[0] for one in words if one and one[0].isalnum())
    for want in _words(asked):
        if want in stem:
            continue
        if len(want) >= 2 and want.isalpha() and want in initials:
            continue
        return False
    return True


def _matched(name: str, path: Path, asked: str, over: Dict[str, Dict[str, str]]) -> bool:
    """`matches`, by the name the search was given for the file when it was (overlay.py)."""
    fields = over.get(str(path).replace("\\", "/")) if over else None
    if not fields:
        return matches(name, asked)
    said = " ".join([fields.get("title") or Path(name).stem, fields.get("description") or "",
                     fields.get("category") or "", fields.get("keywords") or ""])
    return matches(said + Path(name).suffix, asked)


def search(asked: str, *, days: float = 0, kinds: Iterable[str] = (), home: Optional[Path] = None,
           workspace: Optional[Path] = None, allowed: Optional[Callable[[Path], bool]] = None) -> Dict[str, Any]:
    """Files whose names match `asked` - newest first; `days` > 0: changed within so many days; `kinds`: only those
    places (wechat, qq, dingtalk, feishu, desktop, documents, downloads, workspace)."""
    asked = " ".join(str(asked or "").split())
    since = time.time() - float(days) * 86400 if days and float(days) > 0 else 0.0
    # THE SEARCH'S OWN WORDS OF A FILE (agent/search/overlay.py; the user, 2026-12-14): its name for the search the
    # title written (its own name when none), with the description, the category and the keywords - by its path.
    from .search.overlay import of_type
    over = of_type("file")
    wanted = {str(one).lower() for one in kinds or () if str(one).strip()}
    found: List[Dict[str, Any]] = []
    looked = 0
    searched = []
    for kind, folder, depth in places(home, workspace):
        if wanted and kind not in wanted:
            continue
        searched.append(f"{kind}: {folder}")
        base = len(folder.parts)
        for root, dirs, files in os.walk(folder):
            here = Path(root)
            if len(here.parts) - base >= depth:
                dirs[:] = []
            dirs[:] = [one for one in dirs if one.lower() not in SKIP_DIRS and not one.startswith(".")]
            for name in files:
                looked += 1
                if looked > MOST_LOOKED:
                    break
                path = here / name
                if asked and not _matched(name, path, asked, over):
                    continue
                try:
                    info = path.stat()
                except OSError:
                    continue
                if since and info.st_mtime < since:
                    continue
                if allowed is not None:
                    try:
                        if not allowed(path):
                            continue
                    except Exception:
                        continue
                found.append({"path": str(path), "name": name, "where": kind, "size": info.st_size,
                              "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(info.st_mtime)),
                              "_at": info.st_mtime})
            if looked > MOST_LOOKED:
                break
    found.sort(key=lambda one: -one["_at"])
    for one in found:
        one.pop("_at", None)
    return {"asked": asked, "found": found[:MOST_FOUND], "more": max(0, len(found) - MOST_FOUND),
            "searched": searched, "looked_at": min(looked, MOST_LOOKED),
            "note": ("Names and places only. Read one with read_file. A word asked may also be the first letters of "
                     "the name's words (SOP - Statement of Purpose).")}


#: The tool's own words, the same for the chat and a work session.
DESCRIPTION = ("Find a file by its name on the user's computer - the desktop, documents, downloads, the workspace, and "
               "where chat programs keep files sent to the user (WeChat 4: xwechat_files\\<account>\\msg\\file\\<year-"
               "month>; WeChat 3: WeChat Files\\<account>\\FileStorage\\File; QQ, DingTalk, Feishu). Use it whenever the "
               "user speaks of a file you do not have the path of - one on their screen, one received in a chat - "
               "before saying you cannot find it. `name`: words of its name, or an abbreviation of them (\"SOP\" finds "
               "\"Statement of Purpose.docx\"); `days`: only those changed within so many days (0: any); `where`: "
               "places to look in only. Newest first; names and places only - read one with read_file.")
SCHEMA = {"type": "object", "properties": {
    "name": {"type": "string"}, "days": {"type": "number"},
    "where": {"type": "array", "items": {"type": "string"}}}, "required": ["name"]}


__all__ = ["search", "places", "matches", "DESCRIPTION", "SCHEMA", "MOST_FOUND"]
