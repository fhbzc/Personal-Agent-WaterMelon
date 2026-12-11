"""THE JSON OBJECT IN A MODEL'S REPLY, whatever it is wrapped in - once the state heartbeat's (heartbeat.py), kept here
when it went (the user, 2026-11-28: "那你要把旧的停掉呀"): every step that reads a model's JSON answer reads it so."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional


def _as_json(text: str) -> Optional[Dict[str, Any]]:
    """The JSON object in a reply, whatever it is wrapped in."""
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:]
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        found = json.loads(raw[start:end + 1])
    except (ValueError, TypeError):
        return None
    return found if isinstance(found, dict) else None


as_json = _as_json

__all__ = ["as_json", "_as_json"]
