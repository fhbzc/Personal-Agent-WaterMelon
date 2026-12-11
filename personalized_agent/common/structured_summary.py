"""EVERY SUMMARY THE USER READS IN THE SAME PARTS (the user, 2026-11-23: "所有的summary要给structured output, 你给几个example
给他"): what is shown in the side panel's card - a headline, parts each named for what it holds, each point's head in
bold - and the plain lines everything else reads. Used by agent/briefing.py and agent/notify_model/summaries.py."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

#: Told to the model after its own task: the JSON it answers with.
SHAPE_RULES = """ANSWER IN PARTS, as JSON only - the user reads it in a card, at a glance:
{"title": "<a short title, at most 8 words>",
 "headline": "<one short sentence: the whole of it>",
 "parts": [{"label": "<1-4 words saying what this part holds - its heading>",
            "points": [{"head": "<2-4 words naming the point: shown in bold>", "text": "<the point, at most about \
15 words (about 25 characters in Chinese)>"}]}],
 "asked": "<what is asked of the user or due, one short sentence - \"\" when nothing is; never say nothing is>"}
Every word in the user's language (the display language given), the labels too. 1 to 3 parts, 1 to 4 points each, \
one fact a point; no preamble, no sign-off, nothing outside the JSON."""


def _words(value: Any, most: int) -> str:
    return " ".join(str(value or "").split())[:most]


def read(written: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    """(the parts kept for the card - {} when it wrote none - , the plain lines) from the model's answer."""
    parts: List[Dict[str, Any]] = []
    for part in written.get("parts") or []:
        if not isinstance(part, dict):
            continue
        # A POINT WITH NOTHING IN IT, NOT DRAWN (2026-11-25: two empty dots under "Up next"): what is left once cleaned.
        points = [one for one in ({"head": _words(one.get("head"), 60), "text": _words(one.get("text"), 300)}
                                  for one in part.get("points") or [] if isinstance(one, dict))
                  if one["head"] or one["text"]][:4]
        if points:
            parts.append({"label": _words(part.get("label"), 60), "points": points})
    kept = {"headline": _words(written.get("headline"), 300), "parts": parts[:3], "asked": _words(written.get("asked"), 300)}
    if not (kept["headline"] or kept["parts"]):
        return {}, ""
    lines = [kept["headline"]] if kept["headline"] else []
    for part in kept["parts"]:
        lines.append(f"{part['label']}:" if part["label"] else "")
        lines += [f"- {one['head']}: {one['text']}" if one["head"] and one["text"] else f"- {one['head'] or one['text']}"
                  for one in part["points"]]
    if kept["asked"]:
        lines.append(f"→ {kept['asked']}")
    return kept, "\n".join(one for one in lines if one)


__all__ = ["SHAPE_RULES", "read"]
