"""THE TOOL TO SEE WHAT IS INSTALLED ON THIS COMPUTER (platform_layer/installed.py; the user, 2026-12-15: "那你给这个工具
吧"), offered to the work step - as it keeps a thing that is to install or update something - and to the notification
model - before it tells the user to. Read only."""

from __future__ import annotations

from typing import Any, Dict

from ..models.base import ToolSpec
from ..platform_layer import installed as _installed

NAME = "installed_version"
TOOL = ToolSpec(
    NAME, "WHAT IS INSTALLED ON THIS COMPUTER NOW, by name - read only: a program's installed version, publisher and "
    "install date (\"Firefox\"); a system update by its number (\"KB5000001\"): installed or not, when, and how "
    "each try ended; and whether the computer waits for a restart for an update to take effect. An update installed "
    "in the background shows nothing on the screen - look here before telling the user to install or update "
    f"something. Names of at least {_installed.MIN_CHARS} characters, at most {_installed.MOST_NAMES}.",
    {"type": "object", "properties": {"names": {"type": "array", "items": {"type": "string"}}}, "required": ["names"]})


def run(args: Dict[str, Any]) -> Dict[str, Any]:
    names = args.get("names")
    return _installed.look_up(names if isinstance(names, list) else [args.get("name") or names or ""])


__all__ = ["NAME", "TOOL", "run"]
