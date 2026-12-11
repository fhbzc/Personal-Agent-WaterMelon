"""THE USER'S EDITS OF WHAT THE AGENT HANDED OVER (the user, 2026-11-22, the redesign's section 18) - found and kept as
BEFORE/AFTER PAIRS, with no model call.

Each deliverable is SNAPSHOT AT HAND-OVER (`Snapshots.take` - a copy and its hash, in the work stage's own folder);
the minute's look compares cheaply - its size and time first, its hash only when those moved (`Snapshots.edits`) -
and an edit gives a DIFF and a BEFORE/AFTER PAIR kept in the project's own folder (`keep_pair`, its examples/), which
the example library reads (learning/example_sources.py).

THE FEEDBACK ROUTER IS CUT (the user, 2026-11-23: "cut the feedback router"): its two jobs are done elsewhere - the
pairs feed the example library, and what the user says in the chat of a piece of work is written by the chat's
post-answer call at its own level (agent/chat_writes.py, item 7b: an item -> the project's change log on that to-do,
a lasting rule -> the md, a redo -> the to-do back to the scheduler's next round). No call decides a scope here, no
md, history doc or work.md is written, nothing is redone and the user is told nothing.

A deliverable whose project's session is working is not compared (the agent may be changing it); after each report
of a project the snapshots of its deliverables are taken again - what changed while it worked is its own.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import logging
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

log = logging.getLogger(__name__)

INDEX, COPIES = "snapshots.json", "copies"
#: A deliverable kept at hand-over only below this size; of a folder handed over, so many of its files.
MOST_BYTES, MOST_IN_FOLDER = 20 * 2 ** 20, 20
#: Of a diff, kept beside the pair.
DIFF_CHARS = 12000
TEXT = (".md", ".txt", ".tex", ".html", ".htm", ".csv", ".json", ".py", ".js", ".ts", ".css", ".yaml", ".yml",
        ".rst", ".xml", ".r", ".java", ".c", ".cpp", ".h", ".go", ".rs", ".sh", ".ini", ".toml", ".bib")
OFFICE = (".docx", ".pptx", ".pdf", ".xlsx")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def text_of(path: Path) -> str:
    """A file's words, to compare: a text file as it is; a document by its reading (runtime/documents.py)."""
    path = Path(path)
    suffix = path.suffix.lower()
    try:
        if suffix in OFFICE:
            from ...runtime.documents import extract
            return str(extract(path).get("text") or "")
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def diff_text(before: str, after: str, name: str = "") -> str:
    lines = difflib.unified_diff(before.splitlines(), after.splitlines(), fromfile=f"{name} (the agent's)",
                                 tofile=f"{name} (the user's)", lineterm="", n=2)
    out = "\n".join(lines)
    return out if len(out) <= DIFF_CHARS else out[:DIFF_CHARS] + "\n… (more of it in the pair kept)"


class Snapshots:
    """EACH DELIVERABLE AS IT WAS HANDED OVER - a copy and its hash, in `folder` - and the user's edits of it found."""

    def __init__(self, folder: Path, clock: Optional[Callable[[], datetime]] = None) -> None:
        self.folder = Path(folder)
        self.clock = clock or _now
        self._lock = threading.RLock()

    def _read(self) -> Dict[str, Dict[str, Any]]:
        try:
            said = json.loads((self.folder / INDEX).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(k): v for k, v in said.items() if isinstance(v, dict)} if isinstance(said, dict) else {}

    def _write(self, index: Dict[str, Dict[str, Any]]) -> None:
        from ...heartbeat.pictures.store import write_atomically
        write_atomically(self.folder / INDEX, json.dumps(index, ensure_ascii=False, indent=1, default=str))

    def all(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._read().values())

    @staticmethod
    def files_of(where: str, base: str = "") -> List[Path]:
        """The files a deliverable is: the file, or - a folder - its files (at most MOST_IN_FOLDER, none of its
        hidden or the run's own logs). A path relative to `base` is read from there."""
        path = Path(str(where or "").strip())
        if not str(path) or str(path) == ".":
            return []
        if not path.is_absolute() and base:
            path = Path(base) / path
        try:
            if path.is_file():
                return [path]
            if path.is_dir():
                found = [one for one in sorted(path.rglob("*")) if one.is_file()
                         and not any(part.startswith(".") or part in ("runs", "run logs", "evidence")
                                     for part in one.relative_to(path).parts)]
                return found[:MOST_IN_FOLDER]
        except OSError:
            return []
        return []

    def take(self, files: Sequence[Path], about: Dict[str, Any]) -> int:
        """SNAPSHOT AT HAND-OVER: each file copied as it is now, with its hash, size and time - `about` the project,
        its title, the to-dos and the hand-off entry it came with. A file kept before is taken again (the agent's
        newer version). How many were kept."""
        count = 0
        with self._lock:
            index = self._read()
            for path in files:
                path = Path(path)
                try:
                    stat = path.stat()
                    if stat.st_size > MOST_BYTES:
                        continue
                    sha = _sha(path)
                except OSError:
                    continue
                copy = self.folder / COPIES / f"{sha[:24]}{path.suffix.lower()}"
                if not copy.exists():
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, copy)
                key = str(path.resolve()).casefold()
                index[key] = {"path": str(path), "sha": sha, "size": stat.st_size, "mtime": stat.st_mtime,
                              "copy": str(copy), "at": self.clock().isoformat(),
                              "project": str(about.get("project") or ""),
                              "project_title": str(about.get("project_title") or ""),
                              "todos": list(about.get("todos") or []), "entry": str(about.get("entry") or ""),
                              "title": str(about.get("title") or path.name)}
                count += 1
            self._write(index)
        return count

    def rebase(self, project: str) -> int:
        """A project's report came: what changed in its deliverables while its session worked is the agent's own -
        each taken again as it is now."""
        mine = [Path(one["path"]) for one in self.all() if one.get("project") == project]
        about = {one["path"]: one for one in self.all()}
        count = 0
        for path in mine:
            was = about.get(str(path)) or {}
            if path.exists():
                count += self.take([path], {"project": project, "project_title": was.get("project_title"),
                                            "todos": was.get("todos"), "entry": was.get("entry"),
                                            "title": was.get("title")})
        return count

    def edits(self, busy: Sequence[str] = ()) -> List[Dict[str, Any]]:
        """THE USER'S EDITS SINCE HAND-OVER, found cheaply: only a file whose size or time moved is hashed; a hash
        that differs is an edit - its diff made, the snapshot taken again from the user's version (an edit is told
        once). `busy` - the projects whose session is working now: theirs are left for later."""
        out: List[Dict[str, Any]] = []
        busy = set(busy or ())
        for one in self.all():
            if one.get("project") in busy:
                continue
            path = Path(str(one.get("path") or ""))
            try:
                stat = path.stat()
            except OSError:
                continue                          # moved or deleted: nothing to compare
            if stat.st_size == one.get("size") and stat.st_mtime == one.get("mtime"):
                continue
            try:
                sha = _sha(path)
            except OSError:
                continue
            if sha == one.get("sha"):
                with self._lock:
                    index = self._read()
                    key = str(path.resolve()).casefold()
                    if key in index:
                        index[key].update(size=stat.st_size, mtime=stat.st_mtime)
                        self._write(index)
                continue
            before = text_of(Path(one.get("copy") or ""))
            after = text_of(path)
            edit = dict(one, before_copy=one.get("copy"), after_sha=sha,
                        diff=diff_text(before, after, path.name) if (before or after) else "",
                        seen_at=self.clock().isoformat())
            self.take([path], one)                # the user's version is the one compared with next
            out.append(edit)
        return out


def keep_pair(project_folder: Path, edit: Dict[str, Any], now: datetime) -> Path:
    """THE BEFORE/AFTER PAIR, for the example library (item 9) - in the project's own folder for now: the agent's
    version, the user's, the diff, and what they are."""
    path = Path(str(edit.get("path") or "file"))
    safe = re.sub(r"[^\w .-]+", " ", path.stem).strip(" .")[:40] or "deliverable"
    where = Path(project_folder) / "examples" / f"{now:%Y-%m-%d %H%M%S} {' '.join(safe.split())}"
    where.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(str(edit.get("before_copy") or ""), where / f"before{path.suffix.lower()}")
    except OSError:
        pass
    try:
        shutil.copy2(path, where / f"after{path.suffix.lower()}")
    except OSError:
        pass
    (where / "diff.txt").write_text(str(edit.get("diff") or "(no words to compare)"), encoding="utf-8",
                                    newline="\n")
    (where / "pair.json").write_text(json.dumps({
        "file": str(path), "project": edit.get("project"), "todos": edit.get("todos") or [],
        "handed_at": edit.get("at"), "edited_seen_at": edit.get("seen_at"), "author": "user-edited agent draft",
        "before": f"before{path.suffix.lower()}", "after": f"after{path.suffix.lower()}"},
        ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return where


__all__ = ["Snapshots", "keep_pair", "diff_text", "text_of"]
