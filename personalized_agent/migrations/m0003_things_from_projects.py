"""WHAT WAS OPEN IN THE PROJECTS, BROUGHT IN AS THINGS (v4-light, the user, 2026-11-25) - agent/things/migrate.py, once.
Kept to its own mark (`things_imported_from_projects`): where it ran before the migrations were, nothing runs again."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

PHASE = "app"
SUMMARY = "The open to-dos of v0.4.1's project pictures, brought in as things."


def run(ctx: Any) -> Dict[str, Any]:
    app = ctx.app
    if app is None or getattr(app, "things", None) is None:
        return {"note": "no things here"}
    from ..agent.things.migrate import import_from_pictures
    return dict(import_from_pictures(app.things, app.things_board, Path(app.paths.data_dir) / "projects", app.config))
