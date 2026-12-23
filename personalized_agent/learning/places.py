"""WHERE LEARNING READS - and where Play looks for a project's files by name
(agent/playworld.py `files_by_name`): THE USER'S OWN WORK, as the state
heartbeat wrote it down.

The user, 2026-11-22: "所有的learning只从user自己的work (就是开始存heartbeat 数据里的
task)和对应directory的代码学习，不允许用户自己指定directory." No place is listed by the
user any more - no folder, no record folder, nothing handed over.

THE USER'S RECENT WORK (2026-11-28: the state heartbeat's projects and tasks went
with the grouping - "那你要把旧的停掉呀"): ITS FOLDERS ARE THOSE OF THE FILES THEIR
OWN STATES OF THE LAST DAYS REST ON, and the folders they gave a piece of work
(`work_projects`, `recent_folders`), taken up to the root of its piece of work
(`project_root`) - never a page, never a folder that holds everything (the home
folder, the desktop). With each
folder come the conversations with coding agents that worked in it - started
there, or reading and editing its files (`sessions_in`; "对话记录 ... 算进来").

Never the application's own folders: its data, and the agent's workspace (its
own runs are not the user's work); never what the user deleted from the
learning (the never list, never.py).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import records
from .never import NeverList

#: What marks a folder as a project's own root (beside the experience's).
ROOT_MARKS = (".git", ".claude", "CLAUDE.md", "AGENTS.md", "README.md", "README.txt",
              "README", "pyproject.toml", "setup.py", "package.json", ".Rproj.user",
              "renv.lock", "Makefile", ".vscode", "main.tex")
#: A task's resources whose FILE stands for its folder: a file of code, data or a document is
#: in the folder of its work. A file of another kind (a chat, a page, "other") says nothing of one.
FILE_KINDS = ("code", "data", "document")
#: The tasks of a project its folders are read from, newest first, at most.
TASKS_READ = 200
#: THE USER'S RECENT WORK (`work_projects`, 2026-11-28): the days of their states read for its folders, at most so
#: many states, and the one entry's id.
RECENT_DAYS, RECENT_STATES, RECENT_WORK = 30, 2000, "recent_work"
_URL = re.compile(r"(?i)^[a-z][a-z0-9+.-]*://")
#: A page's address and a file's path written in a state's sources and evidence (moved here from
#: heartbeat/states/task_projects.py when the old task grouping was deleted - the user, 2026-12-15: "删掉可以的").
_PLACE_URL = re.compile(r"""https?://[^\s<>"'|)\]]+""")
_PLACE_PATH = re.compile(r"""(?i)(?:\b[a-z]:[\\/]|(?<![\w.])/(?:users|home|volumes)/)[^\s<>"'|*?]+""")
#: The kinds of a resource, the main one first.
RESOURCE_KINDS = ("main", "code", "data", "document", "page", "chat", "other")


def state_places(state: Any) -> List[str]:
    """The files, folders and pages a state rests on."""
    import json
    metadata = getattr(state, "metadata", None) or {}
    found: List[str] = []
    for key in ("sources", "evidence"):
        for one in metadata.get(key) or []:
            text = one if isinstance(one, str) else json.dumps(one, ensure_ascii=False)
            for hit in _PLACE_URL.findall(text) + _PLACE_PATH.findall(text):
                hit = hit.rstrip(".,;:'")
                if hit not in found:
                    found.append(hit)
    return found[:12]


def _comparable(place: str) -> str:
    return re.sub(r"[\/]+$", "", str(place or "").strip().replace("\\", "/")).lower()


def resources_of(tasks: Sequence[Dict[str, Any]], most: int = 14) -> List[Dict[str, Any]]:
    """The resources of these tasks, newest first: each place once, as its latest task said it, with how many
    tasks used it; the main folder first, then by kind and use."""
    found: Dict[str, Dict[str, Any]] = {}
    for task in tasks:
        for one in task.get("resources") or []:
            if not isinstance(one, dict) or not one.get("where"):
                continue
            key = _comparable(one["where"])
            if key in found:
                found[key]["tasks"] += 1
                if not found[key]["what"] and one.get("what"):
                    found[key]["what"] = str(one["what"])
                continue
            found[key] = {"kind": str(one.get("kind") or "other"), "where": str(one["where"]),
                          "what": str(one.get("what") or ""), "tasks": 1,
                          "last": str(task.get("ends_at") or task.get("written_at") or "")}
    # The one most tasks were in; of those, the newest (the tasks come newest first).
    mains = sorted((one for one in found.values() if one["kind"] == "main"),
                   key=lambda one: -one["tasks"])
    for extra in mains[1:]:
        extra["kind"] = "other"
    order = {kind: at for at, kind in enumerate(RESOURCE_KINDS)}
    return sorted(found.values(), key=lambda one: (order.get(one["kind"], 99), -one["tasks"],
                                                   one["where"].lower()))[:most]


def _norm(path: Any) -> str:
    try:
        return os.path.normcase(os.path.abspath(str(path)))
    except (TypeError, ValueError):
        return ""


def _is_container(path: Path) -> bool:
    from ..heartbeat.experience.workspace import is_container
    return is_container(path)


def project_root(path: Path) -> Path:
    """The nearest folder at or above `path` that marks a piece of work,
    short of the folders that hold everything; or the folder itself."""
    here = path if path.is_dir() else path.parent
    for candidate in [here, *here.parents]:
        if _is_container(candidate):
            break
        try:
            if any((candidate / mark).exists() for mark in ROOT_MARKS):
                return candidate
        except OSError:
            break
    return here


def on_disk(where: Any) -> Optional[Path]:
    """A place as a task or a project keeps it - as written, or in the tasks' lower case with
    forward slashes - found on this computer; None for a page, or what is not there."""
    text = str(where or "").strip()
    if not text or _URL.match(text):
        return None
    try:
        path = Path(text).expanduser()
        if path.is_absolute() and path.exists():
            return path
    except (OSError, ValueError):
        pass
    try:
        from ..heartbeat.experience.workspace import real_path
        found = real_path(text.replace("\\", "/").lower())
    except Exception:                          # pragma: no cover - not found, then
        return None
    try:
        return found if found is not None and found.exists() else None
    except OSError:
        return None


class Places:
    def __init__(self, config: Any, never: Sequence[Any] = ()) -> None:
        self.config = config
        self.never = [_norm(one) for one in never if one]

    # -- what is never read -----------------------------------------------------
    def excluded(self) -> List[str]:
        """What the user deleted from the learning (the never list, never.py)."""
        return NeverList(self.config).never() if self.config is not None else []

    def is_never(self, path: Any) -> bool:
        """One of the application's own folders."""
        return any(records.is_within(str(path), one) for one in self.never)

    def _left_out(self, path: Any) -> bool:
        return self.is_never(path) or any(records.is_within(str(path), one)
                                          for one in self.excluded())

    # -- the conversations with coding agents ---------------------------------------
    def sessions(self, tools: Sequence[str] = ("claude", "codex")) -> List[records.Session]:
        """Every conversation of the user's with these agents - never one a
        program started (this application, any copy of it, a test, a
        script: `by_program`), one the application's own agent had (its
        workspace), or one started in the system's folder for passing files."""
        return [one for one in records.all_sessions(tools)
                if not one.by_program
                and not (one.cwd and (self.is_never(one.cwd) or records.in_temp(one.cwd)))]

    def sessions_in(self, folder: Any, sessions: Optional[Sequence[records.Session]] = None
                    ) -> List[records.Session]:
        """The conversations that worked in a folder: started in it, or
        reading and editing files in it."""
        sessions = sessions if sessions is not None else self.sessions()
        folder = str(folder)
        out = []
        for session in sessions:
            if session.cwd and records.is_within(session.cwd, folder):
                out.append(session)
            elif any(records.is_within(one, folder) for one in session.touched):
                out.append(session)
        return out

    # -- the user's Work projects -----------------------------------------------------
    def _folder(self, path: Optional[Path], out: List[str]) -> None:
        """A folder of the user's work kept once - the root of its piece of work - never one
        that holds everything, one of the application's own, nor one deleted."""
        if path is None or self._left_out(path):
            return
        try:
            if not path.is_dir() or _is_container(path):
                return
            root = str(project_root(path))
        except OSError:
            return
        # The root it is lifted to as well (what is within it of the application's own is never
        # walked into: reading.py `_walk_files`).
        if self._left_out(root):
            return
        if all(_norm(one) != _norm(root) for one in out):
            out.append(root)

    def task_folders(self, tasks: Sequence[Dict[str, Any]]) -> List[str]:
        """THE DIRECTORIES THE TASKS NAME (the user, 2026-11-22): each resource of theirs that is
        a folder, or a file of code, data or a document - its folder - as it is on disk. Not a
        page, nor a folder within another one kept."""
        out: List[str] = []
        for one in resources_of(tasks, most=10_000):
            path = on_disk(one.get("where"))
            if path is None:
                continue
            try:
                if path.is_file():
                    if str(one.get("kind") or "") not in FILE_KINDS:
                        continue
                    path = path.parent
            except OSError:
                continue
            self._folder(path, out)
        return [one for one in out
                if not any(other != one and records.is_within(one, other) for other in out)]

    def work_projects(self, db: Any, folders: bool = True) -> List[Dict[str, Any]]:
        """THE USER'S RECENT WORK, AS ONE (the user, 2026-11-28 - the state heartbeat's projects and tasks went with
        the grouping): its folders those of the files the user's own states of the last RECENT_DAYS days rest on,
        and the folders the user gave a piece of work (`recent_folders`). `folders` False: nothing looked for on
        disk. One entry, as the projects were given - [] when there is no database."""
        if db is None:
            return []
        return [{"id": RECENT_WORK, "title": "Recent work", "summary": "",
                 "folders": self.recent_folders(db) if folders else [], "last_seen": ""}]

    def recent_folders(self, db: Any, days: float = None) -> List[str]:
        """WHERE THE USER HAS BEEN WORKING: the folder of each file their own states of the last `days` days rest on
        (their sources and evidence - `state_places`; never the agent's own
        states, nor a retired one), then each folder the user gave a piece of work (work_folders) - each lifted to
        the root of its piece of work, never a folder that holds everything, one of the application's own, nor one
        deleted from the learning (`_folder`). A folder within another kept is left out."""
        import json
        from datetime import datetime, timedelta, timezone
        from types import SimpleNamespace
        since = (datetime.now(timezone.utc) - timedelta(days=RECENT_DAYS if days is None else days)).isoformat()
        places: List[str] = []
        try:
            rows = db.query("SELECT metadata FROM states WHERE about = 'user' AND status != 'retired' "
                            "AND created_at >= ? ORDER BY created_at DESC LIMIT ?", (since, RECENT_STATES))
        except Exception:
            rows = []
        for row in rows:
            try:
                metadata = json.loads(row["metadata"] or "{}")
            except (TypeError, ValueError):
                continue
            places += state_places(SimpleNamespace(metadata=metadata if isinstance(metadata, dict) else {}))
        try:
            places += [str(row["path"]) for row in db.query("SELECT path FROM work_folders ORDER BY added_at DESC")]
        except Exception:
            pass
        out: List[str] = []
        for where in dict.fromkeys(places):
            path = on_disk(where)
            if path is None:
                continue
            try:
                if path.is_file():
                    path = path.parent
            except OSError:
                continue
            self._folder(path, out)
        return [one for one in out
                if not any(other != one and records.is_within(one, other) for other in out)]
