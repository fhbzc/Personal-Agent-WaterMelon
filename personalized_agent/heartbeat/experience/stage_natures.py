"""What a work nature already written keeps: its examples, the stages it was
written from, and its earlier versions - as the nature page and the search
read them.

WRITING NATURES FROM STAGES WENT (StageNatures, NatureWriter, write_nature,
add_example, revise_nature and their prompts): nothing called them once the
projects the user made of their folders went, and with them the merging of
natures that rewrote them (nature_merge). The user, 2026-12-15: "你检查一下能不能删";
"删掉吧，work 运行也别读这个了".
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List


def _said_of(value: Any) -> str:
    """The user's own words in an example, as one text - a list of quotes
    is kept as its quotes, one to a line."""
    if isinstance(value, (list, tuple)):
        value = "\n".join(str(one).strip() for one in value if str(one).strip())
    return str(value or "").strip()


def examples_of(record: Any) -> List[Dict[str, Any]]:
    """Every case a nature was seen in, as its record keeps them, oldest
    first. A record written before it kept more than one has its one
    example, with the stage it was written from."""
    meta = getattr(record, "metadata", None) or {}
    said = meta.get("examples")
    if isinstance(said, str):
        try:
            said = json.loads(said)
        except ValueError:
            said = None
    if isinstance(said, list):
        return [dict(one) for one in said if isinstance(one, dict)]
    one = example_of(record)
    if not (one.get("what") or one.get("said") or one.get("references")):
        return []
    stages = stages_of(record)
    written = getattr(record, "created_at", None)
    return [{"stage": stages[0] if stages else "",
             "at": written.isoformat() if hasattr(written, "isoformat")
             else str(written or ""),
             "said": _said_of(one.get("said")), "what": str(one.get("what") or ""),
             "references": [dict(r) for r in one.get("references") or []
                            if isinstance(r, dict)]}]


def example_of(record: Any) -> Dict[str, Any]:
    """The case a nature was seen in, as its record keeps it - {} for a
    record written without one."""
    said = (getattr(record, "metadata", None) or {}).get("example") or {}
    if isinstance(said, str):
        try:
            said = json.loads(said)
        except ValueError:
            return {}
    return said if isinstance(said, dict) else {}


def stages_of(record: Any) -> List[str]:
    """The stages a nature was written from, as its record keeps them. The
    front matter is one line per key, so a list written there comes back
    as its text - "['stage_a', 'stage_b']" - and is read back from it."""
    said = (getattr(record, "metadata", None) or {}).get("stages") or []
    if isinstance(said, str):
        text = said.strip()
        try:
            said = json.loads(text)
        except ValueError:
            said = re.findall(r"stage_[A-Za-z0-9_-]+", text)
    if not isinstance(said, (list, tuple)):
        return []
    return list(dict.fromkeys(str(one).strip() for one in said if str(one).strip()))


def history_of(record: Any) -> List[Dict[str, Any]]:
    """A nature's earlier versions, newest first - [] for one never
    rewritten. Kept in its record, as JSON on one line of the front matter."""
    said = (getattr(record, "metadata", None) or {}).get("history") or []
    if isinstance(said, str):
        try:
            said = json.loads(said)
        except ValueError:
            return []
    if not isinstance(said, list):
        return []
    out = [dict(one) for one in said if isinstance(one, dict)]
    # Newest first by when each was replaced - and, written in the same
    # instant, the later written first: they are kept in the order made.
    order = sorted(enumerate(out), key=lambda pair: (
        str(pair[1].get("replaced_at") or pair[1].get("at") or ""), pair[0]), reverse=True)
    return [one for _at, one in order]
