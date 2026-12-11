"""THE BROWSER EXTENSION, OFFERED WHEN IT WOULD HELP (the user, 2026-11-23: "现在agent读不了整个email, 但是有了extension是不是
应该可以读了。如果是这样的话agent可以在提示的时候主动提醒user安装extension(对应浏览器的）并且提供链接").

  context_line   what the chat agent is told with every message: for Chrome, Edge and Firefox, whether the WaterMelon
                 extension is in it (platform_layer/browser_extension.py `browsers()`: installed / quiet / absent), the
                 browser in front now, and how to use it - installed: what it captured is read with web_records_search;
                 not: when what is needed is on a web page it cannot read, say so in a line with that browser's store
                 link (extension_link).
  extension_link the store's link for one browser, to give in that line - AT MOST ONCE A DAY FOR THE SAME BROWSER (no
                 nagging, held by code: a mark kept in the database's kv table, `chat.extension_offered.<browser>`).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from ...models.base import ToolSpec

log = logging.getLogger(__name__)

NAME = "extension_link"
MARK = "chat.extension_offered.{0}"
#: How the line to the user goes - its words the agent's own, in the user's language.
SAY = "Install the WaterMelon extension for {name} ({link}) and I can read the whole thread"
STATES = {"installed": "installed", "quiet": "installed once but not heard from lately (paused or removed)",
          "absent": "not installed"}


def _today() -> str:
    return datetime.now(timezone.utc).astimezone().date().isoformat()


def offered_today(db: Any, browser: str) -> bool:
    try:
        row = db.query_one("SELECT value FROM kv WHERE key = ?", (MARK.format(browser),))
    except Exception:
        return False
    return bool(row) and str(row["value"] or "") == _today()


def _mark(db: Any, browser: str) -> None:
    try:
        db.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                   (MARK.format(browser), _today()))
    except Exception:
        log.debug("the extension's offer could not be marked", exc_info=True)


def _browsers(data_dir: Any) -> List[Dict[str, Any]]:
    from ...platform_layer import browser_extension
    try:
        return list(browser_extension.browsers(data_dir))
    except Exception:
        log.debug("the extension's state could not be read", exc_info=True)
        return []


def in_front(front: Optional[Callable[[], Dict[str, Any]]]) -> str:
    """"chrome" / "edge" / "firefox" when that browser is the window in front now, else ""."""
    try:
        seen = (front() if callable(front) else {}) or {}
    except Exception:
        return ""
    app = str(seen.get("application") or "").casefold()
    if "firefox" in app:
        return "firefox"
    # Windows' msedge.exe, a Mac's "Microsoft Edge".
    if "msedge" in app or "microsoft edge" in app:
        return "edge"
    if any(one in app for one in ("chrome", "brave", "vivaldi", "opera", "chromium")):
        return "chrome"
    return ""


def context_line(db: Any, data_dir: Any, front: Optional[Callable[[], Dict[str, Any]]] = None) -> str:
    rows = _browsers(data_dir)
    if not rows:
        return ""
    now = in_front(front)
    parts = []
    for one in rows:
        state = str(one.get("state") or "absent")
        line = f"{one.get('name')}: {STATES.get(state, state)}"
        # ITS VERSION AND WHAT IT CAN DO (the user, 2026-11-30: "是不是也得告诉agent在哪些browser下现在已经安装了extension
        # (和对应安装的版本？）")
        if state == "installed":
            version = str(one.get("version") or "")
            line += (f", version {version}" if version else ", version before 0.0.12 (it says none)")
            line += (" - reads pages, reads and fills boxes, changes a passage in a box (edit_web_text)"
                     if _can(version, "text-edit") else
                     " - reads pages, reads and fills boxes; changing a passage needs 0.0.12 (its store's update)")
        if one.get("key") == now:
            line += " (the browser in front now)"
        if state != "installed":
            line += (" - offered today already: do not offer it again today" if offered_today(db, one["key"])
                     else " - its store link: extension_link")
        parts.append(line)
    return ("\n\n[THE BROWSER EXTENSION - " + "; ".join(parts) + ". ON A WEB PAGE IN A BROWSER THAT HAS IT, USE IT "
            "FIRST - read_web_form, fill_web_form, edit_web_text where its version can - never the screen; take the "
            "screen only where it cannot (not a browser page, none there, too old, or it failed). In a browser that "
            "has it, what the user read and "
            "wrote there - whole mail threads, pages, their chats with AIs - is kept: read it with web_records_search. "
            "When what you need is on a web page you cannot read and the browser the user uses lacks it, say so in ONE "
            "line with that browser's store link (extension_link gives it): \"" + SAY.format(name="<browser>",
                                                                                              link="<link>")
            + "\" - in the user's language; once a day at most for the same browser.]")


def _can(version: str, what: str) -> bool:
    from ...platform_layer.browser_extension import can
    return can(version, what)


def link(db: Any, data_dir: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    browser = str((args or {}).get("browser") or "").strip().lower()
    rows = {str(one.get("key")): one for one in _browsers(data_dir)}
    if browser not in rows:
        return {"error": f"browser: one of {', '.join(rows) or 'chrome, edge, firefox'}"}
    one = rows[browser]
    if one.get("state") == "installed":
        return {"error": f"it is installed in {one.get('name')} already - read what it captured with web_records_search"}
    if offered_today(db, browser):
        return {"error": f"offered for {one.get('name')} today already - not again today; go on without it"}
    _mark(db, browser)
    return {"browser": one.get("name"), "link": one.get("store") or "",
            "say": SAY.format(name=one.get("name"), link=one.get("store") or "")
            + " - one line, in the user's language, then go on with what you can do"}


def add_tools(registry: Any, db: Any, data_dir: Any) -> None:
    if registry.has(NAME):
        return
    registry.add(ToolSpec(
        NAME, "THE STORE LINK OF THE WATERMELON BROWSER EXTENSION for one browser - to say in ONE line when what you "
              "need is on a web page you cannot read and that browser lacks the extension. Once a day at most for the "
              "same browser (refused after).",
        {"type": "object", "properties": {"browser": {"type": "string", "enum": ["chrome", "edge", "firefox"]}},
         "required": ["browser"]}), lambda args: link(db, data_dir, args))


__all__ = ["NAME", "SAY", "context_line", "link", "offered_today", "in_front", "add_tools"]
