"""Where a place the tasks keep is on disk, and whether a folder holds
everything rather than one piece of work (learning/places.py and the
notification model's context read these).

THE PROJECTS THE USER MADE OF THEIR FOLDERS, AND THE READING OF A FOLDER FOR
ITS STAGES, WENT (the user, 2026-12-15: "你检查一下能不能删", after "我现在没有work
页面了，删掉"): no page made one any more, and none was left - the workspace
classes, the reading tools and the folder's id went with them.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

#: Folders that hold everything, not one piece of work.
CONTAINERS = ("", "users", "desktop", "documents", "downloads", "dropbox",
              "onedrive", "appdata", "pictures", "videos", "music")


def real_path(place: str) -> Optional[Path]:
    """A place as the tasks keep it - lower case, forward slashes, "-" and
    "_" as one, perhaps "..." in the middle - found on disk as it really is."""
    from .materials import Materials
    text = str(place or "").strip()
    if not re.match(r"^[a-z]:/|^/", text):
        return None
    if "..." in text or "…" in text:
        # Cut short: found whole, or not at all - Windows reads "..." as a
        # folder that exists, and a place that is half a guess is not one.
        found = Materials.whole_path(text.replace("/", os.sep))
        return real_path(found.replace(os.sep, "/").lower()) if found else None
    # A path that exists as written - perhaps in Windows's short form,
    # PROGRA~1 - in its long form first.
    try:
        if Path(text).exists():
            text = str(Path(text).resolve()).replace("\\", "/").lower()
    except OSError:
        pass
    # Segment by segment, matching each as the tasks spell it - so the path
    # comes back as it is really spelt, not in the tasks' lower case.
    parts = [one for one in text.split("/") if one]
    here = Path(parts[0] + os.sep) if re.match(r"^[a-z]:$", parts[0]) else Path("/")
    for part in parts[1:]:
        want = part.replace("-", "_").lower()
        try:
            match = next((child for child in here.iterdir()
                          if child.name.replace("-", "_").lower() == want), None)
        except OSError:
            return None
        if match is None:
            return None
        here = match
    return here


def is_container(path: Path) -> bool:
    """The home folder and the folders that hold everything in it."""
    home = Path.home().resolve()
    try:
        resolved = path.resolve()
    except OSError:
        return True
    if resolved == home or resolved in home.parents or len(resolved.parts) <= 2:
        return True
    try:
        rel = resolved.relative_to(home)
    except ValueError:
        return False
    return len(rel.parts) == 1 and rel.parts[0].lower() in CONTAINERS
