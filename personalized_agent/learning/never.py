"""THE NEVER LIST: what the user deleted from the learning - never read nor
searched again, until they take it off.

Kept in the learning's settings: the folders (and, from before, web
addresses) deleted (`learning_excluded`), and the units of the user's own put
on it whole (`learning_never_units`: {"id", "title", "at"} each). Out of the
learning list's code (items.py) when that list was taken out (the user,
2026-11-22: "现在那个active learning的功能直接取消"): the list is gone, the
never list stays.
"""

from __future__ import annotations

import os
import re
import urllib.parse
from typing import Any, Dict, List

from .store import now

#: The never list, in the learning's settings: paths (and old web addresses).
NEVER = "learning_excluded"
#: Units of the user's own put on the never list: {"id", "title"} each.
NEVER_UNITS = "learning_never_units"


def norm_url(url: str) -> str:
    """An address as compared: its scheme and site in lower case, no
    fragment, no trailing slash."""
    url = str(url or "").strip()
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return url.lower()
    if not parts.scheme or not parts.netloc:
        return url.lower()
    path = parts.path.rstrip("/")
    return urllib.parse.urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path,
                                    parts.query, ""))


def is_url(text: str) -> bool:
    return bool(re.match(r"(?i)^https?://\S+$", str(text or "").strip()))


def norm_path(path: Any) -> str:
    try:
        return os.path.normcase(os.path.abspath(str(path)))
    except (TypeError, ValueError):
        return ""


def under(source: str, listed: str) -> bool:
    """Whether a source lies at or under one on the never list: an address
    under an address, a path under a path."""
    if is_url(source) or is_url(listed):
        if not (is_url(source) and is_url(listed)):
            return False
        a, b = norm_url(source), norm_url(listed)
        return a == b or a.startswith(b + "/")
    a, b = norm_path(source), norm_path(listed)
    return bool(b) and (a == b or a.startswith(b.rstrip(os.sep) + os.sep))


class NeverList:
    def __init__(self, config: Any) -> None:
        self.config = config

    def never(self) -> List[str]:
        return [str(one) for one in (self.config.get(NEVER, []) or []) if str(one).strip()]

    def never_units(self) -> List[Dict[str, Any]]:
        return [dict(one) for one in (self.config.get(NEVER_UNITS, []) or [])
                if isinstance(one, dict) and one.get("id")]

    def on_never(self, source: str) -> bool:
        source = str(source or "")
        return bool(source) and any(under(source, one) for one in self.never())

    def put_never(self, source: str) -> None:
        if not source or self.on_never(source):
            return
        self.config.set(NEVER, self.never() + [source], internal=True)

    def put_never_unit(self, unit_id: str, title: str) -> None:
        kept = [one for one in self.never_units() if one["id"] != unit_id]
        self.config.set(NEVER_UNITS, kept + [{"id": unit_id, "title": title, "at": now()}],
                        internal=True)

    def unit_never(self, unit_id: str) -> bool:
        return any(one["id"] == unit_id for one in self.never_units())


__all__ = ["NeverList", "NEVER", "NEVER_UNITS", "norm_url", "is_url", "under"]
