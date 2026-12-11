"""A QUESTION LAID OUT IN MARKDOWN, KEPT SO (the user, 2026-12-10, of a work's question with four commands in one
paragraph: "这个的内容能不能更structured一点，比如md格式之类"): its lines kept as written (`md_kept`) and drawn in the Work
panel (api/web/notes.js sideMdHtml); where words are shown as they are - a popup, a title, a line of the chat - the same
words without the marks (`md_plain`)."""

from __future__ import annotations

import re
from typing import Any

_FENCE = re.compile(r"^\s*```")


def md_kept(text: Any) -> str:
    """The text's lines as written - their ends trimmed, one blank line at most between two."""
    lines = [line.rstrip() for line in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def md_plain(text: Any) -> str:
    """The same words without markdown's marks: headings, bold, code - its lines and its lists kept, a command as it is."""
    out, fenced = [], False
    for line in md_kept(text).split("\n"):
        if _FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced:
            line = re.sub(r"^#{1,4}\s+", "", line)
            line = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
            line = re.sub(r"`([^`]+)`", r"\1", line)
        out.append(line)
    return md_kept("\n".join(out))


def md_line(text: Any) -> str:
    """The same in one line: a title, a line of a list."""
    return " ".join(md_plain(text).split())


__all__ = ["md_kept", "md_plain", "md_line"]
