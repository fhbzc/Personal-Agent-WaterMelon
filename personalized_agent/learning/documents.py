"""THE USER'S DOCUMENTS IN THEIR FOLDERS, AS A WALK MAY READ THEM - for the example library (learning/examples.py,
example_sources.py). Once agent/work/like_this.py's, which also looked through them for "their writing on the same
matter" for how_the_user_writes - that part went (the user, 2026-11-28: "为什么不是example给出，还需要like_this这种东西
吗"): it takes their pieces of the same kind from the example library now.

Never a privacy folder's or file, one named like a secret, one only in the cloud, a folder a walk leaves alone
(common/walk_rules.py), nor what the caller does not let be read (`allowed`).
"""

from __future__ import annotations

import os
import re
import zipfile
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, List, Optional, Tuple

#: Documents a person writes, and how their text is read: as it is, or out of the zipped XML of Word and PowerPoint.
PLAIN = frozenset({".md", ".txt", ".tex", ".rst", ".org", ".html", ".htm", ".markdown"})
ZIPPED = {".docx": ("word/document.xml",), ".pptx": ("ppt/slides/slide",)}
#: At most so many files looked at by name, and so much of each read.
LOOKED_MOST, READ_MOST = 20_000, 200_000
#: A file larger than this is not a piece of writing (a log, a dump).
BIGGEST = 25 * 1024 * 1024
_TAGS = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"\s+")


def text_of(path: Path, suffix: str) -> str:
    """The beginning of a document's text - "" when it cannot be read."""
    try:
        if suffix in PLAIN:
            with open(path, "rb") as handle:
                text = handle.read(READ_MOST).decode("utf-8", errors="ignore")
            return _SPACES.sub(" ", _TAGS.sub(" ", text)) if suffix in (".html", ".htm") else text
        parts = ZIPPED.get(suffix)
        if parts:
            out: List[str] = []
            with zipfile.ZipFile(path) as archive:
                names = sorted(name for name in archive.namelist() if any(name.startswith(p) for p in parts))
                for name in names:
                    out.append(_TAGS.sub(" ", archive.read(name)[:READ_MOST].decode("utf-8", errors="ignore")))
                    if sum(len(one) for one in out) >= READ_MOST:
                        break
            return _SPACES.sub(" ", " ".join(out))[:READ_MOST]
    except (OSError, zipfile.BadZipFile, KeyError, RuntimeError, ValueError):
        return ""
    return ""


def _within_any(path: Path, folders: Iterable[Path]) -> bool:
    """A folder at or inside one of these (a walk's start in the agent's own folders is never walked)."""
    try:
        here = os.path.normcase(os.path.abspath(str(path)))
    except (TypeError, ValueError):
        return False
    for one in folders:
        there = os.path.normcase(os.path.abspath(str(one)))
        if here == there or here.startswith(there.rstrip("\\/") + os.sep):
            return True
    return False


def documents(folders: Iterable[Any], *, allowed: Optional[Callable[[Path], bool]] = None, config: Any = None,
              never: Iterable[Any] = (), most: int = LOOKED_MOST) -> Iterator[Tuple[int, Path, os.stat_result, str]]:
    """EVERY DOCUMENT A WALK MAY READ in these folders, the first folder first - (its folder's order, its path, its
    stat, its suffix). THE WALKING RULES (the user, 2026-11-22):
    never a privacy folder's or file, one named like a secret, one only in the cloud, a folder a walk leaves alone
    (common/walk_rules.py - the agent's own folders in `never` among them), nor what `allowed` refuses; at most `most`
    files looked at by name."""
    from ..common.privacy_folders import is_private, roots as private_roots
    from ..common.walk_rules import cloud_only, secret_name, skipped_folder
    kept_out = [Path(str(one)) for one in never or ()]
    private = (lambda path: is_private(path, config)) if private_roots(config) else (lambda path: False)
    may = allowed or (lambda path: True)
    seen: set = set()
    looked = 0
    for order, folder in enumerate(folders or []):
        root = Path(str(folder))
        try:
            if not root.is_dir() or private(root) or not may(root) or _within_any(root, kept_out):
                continue
        except OSError:
            continue
        for current, dirs, names in os.walk(root):
            here = Path(current)
            dirs[:] = [d for d in dirs if not skipped_folder(here / d, kept_out) and not private(here / d)]
            for name in names:
                looked += 1
                if looked > most:
                    return
                suffix = Path(name).suffix.lower()
                if (suffix not in PLAIN and suffix not in ZIPPED) or secret_name(name) or name.startswith("~$"):
                    continue
                path = here / name
                key = str(path).casefold()
                if key in seen:
                    continue
                seen.add(key)
                try:
                    info = path.stat()
                except OSError:
                    continue
                if info.st_size > BIGGEST or cloud_only(info, name) or private(path) or not may(path):
                    continue
                yield order, path, info, suffix


__all__ = ["documents", "text_of", "PLAIN", "ZIPPED"]
