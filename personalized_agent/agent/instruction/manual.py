"""THE USER MANUAL, AS THE INSTRUCTION CHAT READS IT (the user, 2026-12-03: "这个要实时兼容update的功能，所以你需要maintain一
个dynamically更新的手册" - "开发时写手册+测试").

One file a feature in resources/manual/ (NN-slug.md, its head between "---" lines: id, title, summary, places,
settings; then its body), written by the developer in the same commit as any change the user can see -
tests/test_instruction_manual.py holds every file to its head and every place it names to the page. Read here, never
written: the chat's own notes are its instruction.md (common/step_notes.py "instruction").
"""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

#: A file of the manual: "NN-slug.md".
FILE = re.compile(r"^\d{2}-[a-z0-9-]+\.md$")
#: The head's keys, each as it is kept.
LISTS = ("places", "settings")
#: The longest of a section given whole at once.
MOST_BODY = 12000


def folder() -> Path:
    from ...common.paths import resource_path
    return resource_path("resources", "manual")


def _head(text: str) -> Dict[str, Any]:
    """The head between the first two "---" lines: `key: value`, `key: [a, b]`, or `key:` with "- item" lines under it."""
    out: Dict[str, Any] = {}
    key = ""
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].rstrip() if not raw.lstrip().startswith("- ") else raw.rstrip()
        if not line.strip():
            continue
        if line.lstrip().startswith("- ") and key in LISTS:
            out.setdefault(key, []).append(line.lstrip()[2:].strip())
            continue
        name, sep, value = line.partition(":")
        if not sep:
            continue
        key, value = name.strip(), value.strip()
        if key in LISTS:
            inner = value.strip("[]").strip()
            out[key] = [part.strip().strip("\"'") for part in inner.split(",") if part.strip()] if inner else []
        else:
            quoted = len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'"
            out[key] = value[1:-1] if quoted else value
    return out


def parse(text: str, name: str = "") -> Optional[Dict[str, Any]]:
    """A manual file read - its head's fields and its body; None for one without a head."""
    text = text.replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return None
    head, sep, body = text[4:].partition("\n---\n")
    if not sep:
        return None
    one = _head(head)
    if not one.get("id"):
        return None
    one.setdefault("places", [])
    one.setdefault("settings", [])
    one.update(body=body.strip(), file=name)
    return one


def place_parts(place: str) -> Dict[str, str]:
    """A place as the page needs it: "side|<selector>" - in the side panel; "main:<tab>|<selector>" - in the main
    window, on that tab."""
    where, _, selector = str(place or "").partition("|")
    window, _, tab = where.partition(":")
    return {"window": window.strip(), "tab": tab.strip(), "selector": selector.strip()}


class Manual:
    """Every section of the manual, read once and again whenever its files changed."""

    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root) if root is not None else folder()
        self._sections: Dict[str, Dict[str, Any]] = {}
        self._stamp = ""

    def _files(self) -> List[Path]:
        try:
            return sorted(path for path in self.root.iterdir() if FILE.match(path.name))
        except OSError:
            return []

    def stamp(self) -> str:
        """What the manual is now, as one value: changed when any file is added, taken away or changed."""
        digest = hashlib.sha1()
        for path in self._files():
            try:
                digest.update(path.name.encode("utf-8") + b"\0" + path.read_bytes())
            except OSError:
                continue
        return digest.hexdigest()[:16]

    def sections(self) -> Dict[str, Dict[str, Any]]:
        stamp = self.stamp()
        if stamp != self._stamp:
            found: Dict[str, Dict[str, Any]] = {}
            for path in self._files():
                try:
                    one = parse(path.read_text(encoding="utf-8"), path.name)
                except OSError:
                    one = None
                if one is None:
                    log.info("the manual's %s has no head - left out", path.name)
                    continue
                found[str(one["id"])] = one
            self._sections, self._stamp = found, stamp
        return self._sections

    def index(self) -> List[Dict[str, str]]:
        """Each section's id, title and summary - in the order of its files."""
        return [{"id": one["id"], "title": str(one.get("title") or ""), "summary": str(one.get("summary") or "")}
                for one in self.sections().values()]

    def read(self, ident: str) -> Optional[Dict[str, Any]]:
        one = self.sections().get(str(ident or "").strip())
        if one is None:
            return None
        body = one["body"] if len(one["body"]) <= MOST_BODY else one["body"][:MOST_BODY] + "\n…"
        return {"id": one["id"], "title": one.get("title") or "", "summary": one.get("summary") or "",
                "places": list(one.get("places") or []), "settings": list(one.get("settings") or []), "body": body}

    def places(self) -> Dict[str, List[str]]:
        """Every place the manual names, by its section."""
        return {ident: list(one.get("places") or []) for ident, one in self.sections().items()}


__all__ = ["Manual", "parse", "place_parts", "folder", "FILE"]
