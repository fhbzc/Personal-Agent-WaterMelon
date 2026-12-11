"""A FILE ON THIS COMPUTER FROM THE ADDRESS A BROWSER SHOWS IT BY (the user, 2026-12-08: "修 %20 的问题"):
`file:///C:/Users/me/My%20Documents/cv.pdf` is `C:\\Users\\me\\My Documents\\cv.pdf` - its %20s and the like turned
back into what they stand for. A step given only the address copied it into what it kept, %20 and all, and a path
with a space in it was then taken for one not on this computer."""

from __future__ import annotations

from pathlib import Path
from typing import Optional


def path_of_file_url(url: str) -> Optional[Path]:
    """The file a file:// address names - None for any other address, and for one on another computer's share."""
    if not str(url or "").lower().startswith("file:"):
        return None
    from urllib.parse import urlparse
    from urllib.request import url2pathname
    parsed = urlparse(str(url))
    if parsed.netloc not in ("", "localhost"):
        return None
    try:
        found = url2pathname(parsed.path)
    except (OSError, ValueError):
        return None
    return Path(found) if found else None


__all__ = ["path_of_file_url"]
