"""A THING'S FOLDER AND ITS LOG (store.py): each thing's own folder in the application's data, its change log
(context.jsonl) with a rolling summary, its own md - read and written through the things' board
(agent/things/board.py).

Once the project pictures' (the redesign of 2026-11-22): the picture of each work project, gathered by code and
written by a model after the state heartbeat's rounds (picture.py, gather.py, service.py). Not made since v4-light and
deleted with the state heartbeat (the user, 2026-11-28: "那你删掉").
"""

from .store import SOURCES, ProjectContext, ProjectFolders

__all__ = ["ProjectFolders", "ProjectContext", "SOURCES"]
