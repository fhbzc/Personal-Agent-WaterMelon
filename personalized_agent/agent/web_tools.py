"""THE WEB FROM THE CHAT (the user, 2026-11-23: "浏览器extension做更aggresively的content retrieval ... 你给我个方案（包括
要支持在线填报之类的）"; "Multi-page Next: 可以的").

  web_records_search  what the user read or wrote on the web, kept on this computer (heartbeat/activity/web_records.py):
                      a mail thread, a conversation with an AI, a page - by its words.
  read_web_form       the form on the page in front of the user, as the browser extension reads it: each box's label,
                      type, options, whether it is required, its hint; page N of M.
  edit_web_text       A PASSAGE CHANGED IN THE ONE BOX OF THE PAGE THAT HOLDS IT (the user, 2026-11-30: "为什么不能借用
                      extension直接edit text换呢" - "改"): an email draft's sentence, a comment's word - as if typed there,
                      its lines and formatting kept, nothing sent; the extension 0.0.12 on (edit.js).
  fill_web_form       its boxes filled as drafted - text, choices, radios, checkboxes, dates, rich text, and a local
                      file the user NAMED attached; Next/Continue pressed between its pages when asked; NEVER the final
                      submit, send, pay or delete (the extension holds it, by code), never a password, a card or an id
                      number. What was filled, what is missing and what is unsure is listed at the top of the page.

What is unsure is asked of the user ONCE, in the chat, before it is filled (the tool's words say so)."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Dict, List

from ..models.base import ToolSpec
from ..common.times import shown as time_shown

#: A file attached to a form: at most this large, and at most so many.
FILE_MOST_BYTES, FILES_MOST = 10 * 1024 * 1024, 5
#: How long the page in front is waited for: a read, and a fill of every page.
READ_WAIT, FILL_WAIT = 20.0, 120.0

SEARCH_WORDS = ("WHAT THE USER READ OR WROTE ON THE WEB, kept on this computer by their browser extension: mail threads "
                "(Gmail, Outlook), their conversations with ChatGPT, Claude and Gemini, and the pages they read - "
                "searched by words; older than 30 days only a summary. Each with its site, address, when, and text.")
READ_WORDS = ("THE BOXES ON THE PAGE IN FRONT OF THE USER - a form, an email draft, a comment box - read by their "
              "browser extension: each box's label, type, "
              "options, whether it is required, its hint, whether it has words in it already; and which page of how "
              "many. Use it before fill_web_form. Draft the answers from what you know of the user (their profile, "
              "files, web records); ask the user, ONCE and in one message, everything you are unsure of.")
FILL_WORDS = ("FILL THE BOXES ON THE PAGE IN FRONT OF THE USER (a form's, a new message's) with their browser "
              "extension - each box's WHOLE content set; to change only a passage of what is there, edit_web_text. "
              "parts: each box by its label "
              "and the words or the choice for it (a checkbox: \"yes\"/\"no\"; a date: YYYY-MM-DD); unsure: true for "
              "one you are not sure of (filled and marked so). files: a local file THE USER NAMED in the chat, for a "
              "file box, by its label. next: true to press Next/Continue between pages and fill each page - the final "
              "submit, send, pay or delete is NEVER pressed: the user checks and submits it. Never a password, a card "
              "or an id number (refused by the extension). Tell the user what was filled, what is missing and unsure.")


EDIT_WORDS = ("CHANGE A PASSAGE IN A BOX ON THE PAGE IN FRONT OF THE USER with their browser extension - an email "
              "draft's sentence (Gmail, Outlook), a comment, any text or rich-text box - as if typed there: only those "
              "words replaced, the box's lines, formatting, signature and quoted mail kept, the page's own saving as "
              "after typing; NOTHING IS SENT, SUBMITTED OR PRESSED. find: the exact words now there (enough of them to "
              "be found once); replace: what they become (\n for a new line); field: the box's label, when the words "
              "may be in more than one. USE IT BEFORE THE SCREEN for any text on a web page - the screen only where it "
              "cannot (not a browser page, the extension not there or older than 0.0.12 - the context line says each "
              "browser's - or it failed). Say what was changed.")
#: How long a text's change is waited for - an extension older than 0.0.12 never answers it.
EDIT_WAIT = 15.0


def _edit(data_dir: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    from ..platform_layer import browser_extension, web_forms
    find, replace = str(args.get("find") or ""), str(args.get("replace") or "")
    if not find.strip():
        return {"error": "find: the words now in the box"}
    # NONE THAT CAN (0.0.12 on): said at once - the screen, or the store's update
    rows = [one for one in browser_extension.browsers(data_dir) if one.get("installed")]
    if not rows:
        return {"error": "the extension is in no browser - change it on the screen (screen_control_start), or offer "
                         "its store link (extension_link)"}
    if not any(browser_extension.can(one.get("version") or "", "text-edit") for one in rows):
        return {"error": "the extension in " + ", ".join(f"{one['name']} ({one.get('version') or 'before 0.0.12'})"
                                                          for one in rows)
                + " cannot change text yet - it can from 0.0.12, once the browser takes the store's update. Change it "
                  "on the screen (screen_control_start) for now."}
    ident = web_forms.ask(data_dir, "text-edit", {"find": find[:4000], "replace": replace[:20000],
                                                  "field": str(args.get("field") or "")[:200]})
    said = web_forms.wait(data_dir, ident, EDIT_WAIT)
    if said is None:
        return {"error": "the browser extension did not answer - the page in front is not in a browser with it, or that "
                         "browser's is older than 0.0.12. Change it on the screen (screen_control_start)."}
    if isinstance(said, dict) and said.get("replaced"):
        said["sent"] = "nothing - the page keeps it as its own draft; the user sends it themselves"
    return said


def _read(data_dir: Any) -> Dict[str, Any]:
    from ..platform_layer import web_forms
    ident = web_forms.ask(data_dir, "form-read")
    said = web_forms.wait(data_dir, ident, READ_WAIT)
    if said is None:
        return {"error": "the browser extension did not answer - no browser with it is open, or the page is not a "
                         "web page. Tell the user to open the form in Chrome or Firefox with the agent's extension."}
    return said


def _files(given: Any, config: Any) -> Any:
    from ..common import privacy_folders as private
    out: List[Dict[str, Any]] = []
    for one in (given or [])[:FILES_MOST]:
        if not isinstance(one, dict):
            continue
        path = Path(str(one.get("path") or "")).expanduser()
        if not path.is_file():
            return {"error": f"no such file: {path}"}
        if private.is_private(str(path), config):
            return {"error": f"{path.name} is in one of the user's privacy folders: it is never read"}
        size = path.stat().st_size
        if size > FILE_MOST_BYTES:
            return {"error": f"{path.name} is larger than {FILE_MOST_BYTES // (1024 * 1024)} MB: the user attaches it"}
        out.append({"field": str(one.get("field") or "")[:200], "name": path.name,
                    "data": base64.b64encode(path.read_bytes()).decode("ascii")})
    return out


def _fill(data_dir: Any, config: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    from ..platform_layer import web_forms
    parts = [{"field": str(one.get("field") or "")[:200], "text": str(one.get("text") or "")[:20000],
              "unsure": bool(one.get("unsure"))}
             for one in (args.get("parts") or []) if isinstance(one, dict) and one.get("field")][:500]
    files = _files(args.get("files"), config)
    if isinstance(files, dict):
        return files
    if not parts and not files:
        return {"error": "no parts to fill"}
    ident = web_forms.ask(data_dir, "form-fill", {"parts": parts, "files": files, "next": bool(args.get("next"))})
    said = web_forms.wait(data_dir, ident, FILL_WAIT)
    if said is None:
        return {"error": "the browser extension did not answer - no browser with it is open."}
    said["submit"] = "never pressed - the user checks the page and submits it themselves"
    return said


def add_tools(registry: Any, db: Any, data_dir: Any, config: Any = None) -> None:
    from ..heartbeat.activity import web_records

    def search(args: Dict[str, Any]) -> Any:
        found = web_records.find(db, str(args.get("words") or ""), most=min(10, int(args.get("most") or 5)))
        return {"found": [{"site": one["site"], "url": one["url"], "kind": one["kind"], "title": one["title"],
                           "fields": one["fields"], "read_at": time_shown(one["last_at"]),
                           "summary_only": one["summarised"], "text": str(one["text"] or "")[:12000]}
                          for one in found]}

    registry.add(ToolSpec("web_records_search", SEARCH_WORDS, {"type": "object", "properties": {
        "words": {"type": "string"}, "most": {"type": "integer"}}, "required": ["words"]}, read_only=True), search)
    registry.add(ToolSpec("read_web_form", READ_WORDS, {"type": "object", "properties": {}, "required": []},
                          read_only=True), lambda _args: _read(data_dir))
    registry.add(ToolSpec("fill_web_form", FILL_WORDS, {"type": "object", "properties": {
        "parts": {"type": "array", "items": {"type": "object", "properties": {
            "field": {"type": "string"}, "text": {"type": "string"}, "unsure": {"type": "boolean"}},
            "required": ["field", "text"]}},
        "files": {"type": "array", "items": {"type": "object", "properties": {
            "field": {"type": "string"}, "path": {"type": "string"}}, "required": ["field", "path"]}},
        "next": {"type": "boolean"}}, "required": ["parts"]}), lambda args: _fill(data_dir, config, args))
    registry.add(ToolSpec("edit_web_text", EDIT_WORDS, {"type": "object", "properties": {
        "find": {"type": "string"}, "replace": {"type": "string"}, "field": {"type": "string"}},
        "required": ["find", "replace"]}), lambda args: _edit(data_dir, args))


__all__ = ["add_tools", "FILE_MOST_BYTES"]
