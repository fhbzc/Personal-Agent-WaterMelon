"""A WORD OR WPS DOCUMENT, EDITED ON THE USER'S SCREEN (the user, 2026-11-29: "比如我在本地edit docx, 他也应该可以edit"; "我
两个都可以，你要考虑用户的不同习惯"; "用户界面是什么就是什么样，模型也可以保存"; "所有模型的操作都是在焦点屏幕上完成的，而且打字要一个个出
来，这样人可以实时monitor").

While the agent has the screen (agent/screen_control.py) - never otherwise:

  document_read    the document open in Word or WPS, by their own object model (platform_layer/office_docs.py): its
                   paragraphs numbered, what is selected, whether it is saved, whether changes are tracked - read, not
                   scrolled through and pictured.
  document_select  a place in it SELECTED IN ITS OWN WINDOW, brought to the front - said first, as every step: a
                   paragraph, words in it, or the caret at its start or end. The user sees where.

The change is then TYPED there by screen_act, letter by letter - what is selected replaced as typing replaces it, Delete
to take it out, the writer's own keys for the rest (ctrl+b, ctrl+s to save) - so the user watches every word. Track
changes stay as the user has them. Nothing in a private folder, nothing while private.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict

from ..models.base import ToolSpec

log = logging.getLogger(__name__)

#: How much of a document's words document_read gives at a time.
READ_MOST = 30000


def _held(control: Any) -> str:
    if not getattr(control, "on", False):
        return "you do not have the screen - a document is edited on it, while you have it"
    from ..common.privacy_folders import why_no_picture
    held = why_no_picture(control.config)
    return f"not while private: {held}" if held else ""


def _front_title(control: Any) -> str:
    try:
        return str((control.read_front() or {}).get("title") or "")
    except Exception:
        return ""


def _private(control: Any, path: str) -> bool:
    from ..common.privacy_folders import is_private
    try:
        return bool(path) and is_private(path, control.config)
    except Exception:
        return False


def read(control: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    from ..platform_layer import office_docs
    from ..runtime.documents import shows_credentials
    held = _held(control)
    if held:
        return {"error": held}
    try:
        said = office_docs.read(_front_title(control))
    except office_docs.DocumentError as err:
        return {"error": str(err)}
    except Exception as err:
        log.info("the document could not be read", exc_info=True)
        return {"error": f"the document could not be read: {err}"}
    if _private(control, said.get("path", "")):
        return {"error": "that document is in one of the user's private folders - not read"}
    try:
        first = max(1, int(args.get("from_paragraph") or 1))
    except (TypeError, ValueError):
        first = 1
    lines, size, last = [], 0, first - 1
    for number, words in enumerate(said["paragraphs"][first - 1:], first):
        line = f"¶{number}: {words}"
        if size + len(line) > READ_MOST and lines:
            break
        lines.append(line)
        size += len(line) + 1
        last = number
    body = "\n".join(lines)
    if shows_credentials(body):
        return {"error": "it shows a password or a key - not read"}
    out = {key: said[key] for key in ("writer", "name", "path", "saved", "track_changes") if said.get(key) is not None}
    out.update({"paragraphs": len(said["paragraphs"]), "selected": said.get("selection", "")[:500], "text": body})
    if last < len(said["paragraphs"]):
        out["more"] = f"paragraphs {first}-{last} of {len(said['paragraphs'])}: from_paragraph {last + 1} reads on"
    return out


def select(control: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    from ..platform_layer import office_docs
    from . import screen_control as sc
    held = _held(control)
    if held:
        return {"error": held}
    words = " ".join(str(args.get("say") or "").split())
    if not words:
        return {"error": "say first what you are about to do (\"say\")"}
    try:
        paragraph = int(args["paragraph"]) if args.get("paragraph") not in (None, "") else None
    except (TypeError, ValueError):
        return {"error": "paragraph: its number (1 is the first)"}
    try:
        path = str(office_docs.read(_front_title(control)).get("path") or "")
    except Exception:
        path = ""
    if _private(control, path):
        return {"error": "that document is in one of the user's private folders - not touched"}
    control.said(words[:300])
    time.sleep(sc.SAY_PAUSE)
    if not control.on:
        return {"error": "the user took the screen back before this step", "stopped": True}
    try:
        said = office_docs.select(_front_title(control), paragraph, str(args.get("find") or ""),
                                  str(args.get("at") or "whole"))
    except office_docs.DocumentError as err:
        return {"error": str(err)}
    except Exception as err:
        log.info("a place in the document could not be selected", exc_info=True)
        return {"error": f"it could not be selected: {err}"}
    time.sleep(sc.AFTER_PAUSE)
    front = _front_title(control)
    in_front = bool(said.get("caption")) and str(said["caption"]).casefold()[:40] in front.casefold()
    return {"selected": said["selected"], "writer": said["writer"], "document": said["name"], "in_front": in_front,
            "next": ("Now type with screen_act (type): it replaces what is selected, letter by letter as the user "
                     "watches; keys [\"delete\"] takes it out; the writer's own keys for the rest - ctrl+s saves."
                     + ("" if in_front else " ITS WINDOW IS NOT IN FRONT: click into it first (screen_look)."))}


def add_tools(registry: Any, control: Any) -> None:
    registry.add(ToolSpec(
        "document_read",
        "While you have the screen: the document open in Word or WPS (the one in front first), read by the writer itself "
        "- its paragraphs numbered (¶1, ¶2 ...), what is selected, whether it is saved and whether changes are tracked. "
        "Read it so, never by scrolling and looking. from_paragraph reads on in a long one.",
        {"type": "object", "properties": {"from_paragraph": {"type": "integer"}}}, read_only=True),
        lambda args: read(control, args))
    registry.add(ToolSpec(
        "document_select",
        "While you have the screen: select a place in the Word or WPS document, in its own window brought to the front, "
        "where the user sees it - said first (\"say\", one short sentence in their language). paragraph: its number; "
        "find: words in it (or in the whole document); at: whole (default - the words, ready to be typed over), start "
        "or end (the caret there, to type in). Then TYPE THE CHANGE with screen_act, letter by letter: never pasted, "
        "never changed out of sight. Save with ctrl+s when the change is done, if it should be kept.",
        {"type": "object", "properties": {
            "say": {"type": "string"}, "paragraph": {"type": "integer"}, "find": {"type": "string"},
            "at": {"type": "string", "enum": ["whole", "start", "end"]}},
         "required": ["say"]}), lambda args: select(control, args))


__all__ = ["add_tools", "read", "select", "READ_MOST"]
