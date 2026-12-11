"""WHAT WAS OPEN IN THE PROJECTS, BROUGHT IN ONCE AS THINGS (v4-light, the user, 2026-11-25) - by code, no model.

Each project picture's open and waiting to-dos (in <data>/projects/<id>/picture.json, written by v0.4.1) becomes a
thing of its own - its text the title, waiting ones still waiting (what for, from whom), the project's title in its
first log line - with NO CLASS: the work step's next look classes them all. The pictures themselves are left as they
are, read-only history. Done once (`IMPORTED`); a thing already brought in from the same to-do is not made twice.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict

log = logging.getLogger(__name__)

IMPORTED = "things_imported_from_projects"


def import_from_pictures(things: Any, board: Any, projects_root: Path, config: Any = None) -> Dict[str, int]:
    if config is not None and config.get(IMPORTED, ""):
        return {"skipped": 1}
    made = seen = 0
    root = Path(projects_root)
    for folder in sorted(root.iterdir()) if root.is_dir() else []:
        picture_file = folder / "picture.json"
        if not picture_file.is_file():
            continue
        try:
            picture = json.loads(picture_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(picture, dict) or picture.get("joined_into") or picture.get("unstructured_only"):
            continue
        title = str(picture.get("title") or folder.name)
        for todo in picture.get("todos") or []:
            if not isinstance(todo, dict) or todo.get("state") not in ("open", "waiting"):
                continue
            seen += 1
            mark = f"imported from project {folder.name}, to-do {todo.get('id')}"
            if things.db.query_one("SELECT id FROM things WHERE source = ?", (mark,)):
                continue
            waiting = dict(todo.get("waiting") or {}) if todo.get("state") == "waiting" else {}
            deadline = todo.get("deadline") if isinstance(todo.get("deadline"), dict) else {}
            thing = things.add(str(todo.get("text") or "(a to-do)"), status=todo["state"], waiting=waiting,
                               prepare=bool(todo.get("prepare")), due=str(deadline.get("date") or ""), source=mark)
            board.append(thing["id"], "work", f"Brought in from the project “{title}”: {todo.get('text')}",
                         ref=str(todo.get("where") or ""),
                         data={"project": folder.name, "todo": todo.get("id"), "basis": todo.get("basis") or "",
                               "where": todo.get("where") or ""})
            made += 1
    if config is not None:
        try:
            from datetime import datetime, timezone
            config.set(IMPORTED, datetime.now(timezone.utc).isoformat())
        except Exception:
            log.debug("the import could not be marked done", exc_info=True)
    return {"made": made, "seen": seen}


__all__ = ["import_from_pictures", "IMPORTED"]
