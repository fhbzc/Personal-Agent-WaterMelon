"""THE WHOLE CHAIN OF A RECOMMENDATION, in a line for its lesson (the user, 2026-11-05).

Kept from the reserve, taken out with the Newspaper (the user, 2026-11-22): a recommendation the
Monitor sends - and one the reserve sent before, still answered - is learned with how it came.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


def chain_line(metadata: Optional[Dict[str, Any]]) -> str:
    """How a recommendation was made, what set it off, which of the day it was."""
    metadata = metadata or {}
    chain = metadata.get("chain") or {}
    monitor = metadata.get("monitor") or {}
    parts: List[str] = []
    if chain.get("source"):
        parts.append(f"It was prepared ahead, from {chain['source']}.")
    if chain.get("angle"):
        parts.append(f"The angle: {chain['angle']}")
    if chain.get("why"):
        parts.append(f"Why it was thought worth telling: {chain['why']}")
    keywords = chain.get("keywords") or {}
    words = [word for kind in ("proper", "zh", "en") for word in keywords.get(kind) or []]
    if words:
        parts.append(f"The words set to trigger it: {', '.join(words)}.")
    if chain.get("hit"):
        parts.append(f"The words that did: {', '.join(str(one) for one in chain['hit'])}.")
        how = "judged by the model" if chain.get("judged") else "sent without the model"
        parts.append(f"Score {chain.get('score')}, {how}.")
    elif monitor.get("activator"):
        parts.append(f"The moment that set it off: {monitor['activator']}.")
    if metadata.get("reason"):
        parts.append(f"The reason shown: {metadata['reason']}")
    if metadata.get("nth_today"):
        parts.append(f"It was number {metadata['nth_today']} recommended that day.")
    if metadata.get("level"):
        parts.append("It interrupted them." if metadata["level"] == "pop"
                     else "It waited in the list until they opened it.")
    return " ".join(parts)


__all__ = ["chain_line"]
