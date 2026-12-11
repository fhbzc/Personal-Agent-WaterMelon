"""ONE THING READ BY ITS ID, IN PAGES - NEVER CUT (the user, 2026-12-02: "上限字数截断...统一删掉"; "open_by_id 不设
上限：特别长的原文改成分页"). A thing read by id was cut at a fixed length - its end, often what was asked for, never
reached. Now one longer than a page is given a page at a time, each saying which of how many and how to ask for the
next; read together, the pages are the whole of it. And the most read in one answer is bounded too, an id left for
then saying so - asked for again, it is read."""

from __future__ import annotations

import json
from typing import Any, Dict, Sequence

#: One page of one thing, in characters of what is given back.
PAGE = 30_000
#: The most given back in one answer; past it an id is left for the next ask, and says so.
MOST_AT_ONCE = 150_000


def paged(found: Dict[str, Any], page: Any = 1, again: str = "open_by_id") -> Dict[str, Any]:
    """`found` ({id: what it is}) with each one longer than PAGE given as its page `page`, saying how to ask for the
    next, and what does not fit in MOST_AT_ONCE left, saying so."""
    try:
        page = max(1, int(page or 1))
    except (TypeError, ValueError):
        page = 1
    out: Dict[str, Any] = {}
    used = 0
    for ident, value in found.items():
        said = json.dumps(value, ensure_ascii=False, default=str)
        if len(said) > PAGE:
            pages = -(-len(said) // PAGE)
            at = min(page, pages)
            value = {"page": f"{at} of {pages}", "part": said[(at - 1) * PAGE:at * PAGE],
                     **({"next": f"{again} with ids [\"{ident}\"] and page {at + 1}"} if at < pages else {}),
                     "note": "the whole of it, as written, a page at a time - read on for the rest"}
            said = json.dumps(value, ensure_ascii=False, default=str)
        if out and used + len(said) > MOST_AT_ONCE:
            out[ident] = {"not_read_yet": f"too much at once - ask {again} for it again"}
            continue
        used += len(said)
        out[ident] = value
    return out


__all__ = ["PAGE", "MOST_AT_ONCE", "paged"]
