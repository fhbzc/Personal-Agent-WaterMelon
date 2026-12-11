"""THE DOCUMENT OPEN IN WORD OR WPS, READ AND POINTED AT BY THEIR OWN OBJECT MODEL (the user, 2026-11-29: "比如我在本地edit
docx, 他也应该可以edit"; "我两个都可以，你要考虑用户的不同习惯"; "所有模型的操作都是在焦点屏幕上完成的，而且打字要一个个出来，这样人
可以实时monitor").

Only READ and POINTED AT here - never changed: the document's paragraphs, numbered, and a place in it selected in its own
window, brought to the front, where the user sees it. The change itself is typed there, letter by letter, by the agent's
hands (agent/screen_control.py, screen_act type) - so the user watches every word go in, and Word's own Undo, track
changes as the user has them, and saving (ctrl+s) are as when they type.

- Windows: COM (comtypes, already the application's for UI Automation) - Word ("Word.Application") and WPS Writer
  ("KWPS.Application", older "WPS.Application"), each only if it is running; never started here.
- macOS: Microsoft Word by AppleScript (osascript); WPS on a Mac has no such word - said so.
"""
from __future__ import annotations

import logging
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

#: The writers asked for, by their COM names (Windows): the one whose window is in front is taken first.
WRITERS: Tuple[Tuple[str, str], ...] = (("Word", "Word.Application"), ("WPS", "KWPS.Application"),
                                        ("WPS", "WPS.Application"))
#: Word's "collapse to the start" / "to the end" of a range.
COLLAPSE_START, COLLAPSE_END = 1, 0
#: How long an AppleScript is waited for.
SCRIPT_SECONDS = 20


class DocumentError(Exception):
    """Said plainly: no writer open, no such paragraph, words not found."""


def _clean(text: Any) -> str:
    """A paragraph's words without Word's marks: its end, a table cell's end, a line break shown as a space."""
    return str(text or "").replace("\r", "").replace("\x07", "").replace("\x0b", " ").replace("\x0c", " ")


# -- Windows ---------------------------------------------------------------------------------------------------------
def _running(prog_id: str) -> Any:
    import comtypes.client
    try:
        return comtypes.client.GetActiveObject(prog_id, dynamic=True)
    except Exception:
        return None


def _writers() -> List[Tuple[str, Any]]:
    """The writers running now with a document open."""
    found = []
    for name, prog_id in WRITERS:
        app = _running(prog_id)
        try:
            if app is not None and int(app.Documents.Count) > 0:
                found.append((name, app))
        except Exception:
            log.debug("%s did not say its documents", prog_id, exc_info=True)
    return found


def _document(front_title: str = "") -> Tuple[str, Any, Any]:
    """(the writer's name, it, its active document) - the one whose window's caption is in the front window's title
    first."""
    writers = _writers()
    if not writers:
        raise DocumentError("no document is open in Word or WPS")
    title = str(front_title or "").casefold()
    for name, app in writers:
        try:
            doc = app.ActiveDocument
            caption = str(app.ActiveWindow.Caption or doc.Name or "").casefold()
            if title and caption and (caption in title or str(doc.Name).casefold() in title):
                return name, app, doc
        except Exception:
            continue
    name, app = writers[0]
    return name, app, app.ActiveDocument


def _read_windows(front_title: str) -> Dict[str, Any]:
    name, app, doc = _document(front_title)
    text = str(doc.Content.Text or "")
    paragraphs = [_clean(one) for one in text.split("\r")]
    if paragraphs and not paragraphs[-1]:
        paragraphs.pop()
    selection = ""
    try:
        selection = _clean(app.Selection.Text)
    except Exception:
        pass
    tracking = None
    try:
        tracking = bool(doc.TrackRevisions)
    except Exception:
        pass
    return {"writer": name, "name": str(doc.Name or ""), "path": str(doc.FullName or ""),
            "saved": bool(doc.Saved), "track_changes": tracking, "selection": selection, "paragraphs": paragraphs}


def _select_windows(front_title: str, paragraph: Optional[int], find: str, at: str) -> Dict[str, Any]:
    name, app, doc = _document(front_title)
    count = int(doc.Paragraphs.Count)
    if paragraph is not None:
        if not 1 <= paragraph <= count:
            raise DocumentError(f"no paragraph {paragraph}: it has {count}")
        rng = doc.Paragraphs(paragraph).Range
    else:
        rng = doc.Content
    if find:
        searched = rng.Duplicate
        finder = searched.Find
        finder.ClearFormatting()
        if not finder.Execute(FindText=find[:255], MatchCase=True, Forward=True, Wrap=0):
            raise DocumentError(f"the words \"{find[:80]}\" are not " + (f"in paragraph {paragraph}" if paragraph
                                                                       else "in the document"))
        rng = searched
    elif paragraph is not None and at == "whole":
        # The paragraph's words, not its end mark: typing over it keeps the paragraph.
        rng = doc.Range(rng.Start, max(rng.Start, rng.End - 1))
    if at == "start":
        rng.Collapse(COLLAPSE_START)
    elif at == "end":
        if paragraph is not None and not find:
            rng = doc.Range(max(rng.Start, rng.End - 1), max(rng.Start, rng.End - 1))
        else:
            rng.Collapse(COLLAPSE_END)
    try:
        doc.Activate()
        doc.ActiveWindow.Activate()
    except Exception:
        log.debug("the document's window could not be activated", exc_info=True)
    rng.Select()
    try:
        app.Activate()
    except Exception:
        pass
    try:
        caption = str(doc.ActiveWindow.Caption or doc.Name or "")
    except Exception:
        caption = str(doc.Name or "")
    return {"writer": name, "name": str(doc.Name or ""), "selected": _clean(rng.Text)[:2000], "caption": caption}


# -- macOS (Microsoft Word) ----------------------------------------------------------------------------------------
def _script(lines: str) -> str:
    done = subprocess.run(["osascript", "-e", lines], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=SCRIPT_SECONDS)
    if done.returncode != 0:
        said = (done.stderr or "").strip()
        if "-600" in said or "isn't running" in said or "not running" in said:
            raise DocumentError("no document is open in Word (WPS on a Mac cannot be read this way)")
        raise DocumentError(f"Word did not answer: {said[:200]}")
    return done.stdout


def _read_mac(_front_title: str) -> Dict[str, Any]:
    script = ('tell application "Microsoft Word"\n'
              'if (count of documents) is 0 then error "no document" number -600\n'
              'set d to active document\n'
              'return (name of d) & (ASCII character 30) & (full name of d) & (ASCII character 30) & (saved of d as text) '
              '& (ASCII character 30) & (content of text object of d)\n'
              'end tell')
    name, path, saved, text = (_script(script).rstrip("\n").split("\x1e", 3) + ["", "", "", ""])[:4]
    paragraphs = [_clean(one) for one in text.split("\r")]
    if paragraphs and not paragraphs[-1]:
        paragraphs.pop()
    return {"writer": "Word", "name": name, "path": path, "saved": saved.strip() == "true", "track_changes": None,
            "selection": "", "paragraphs": paragraphs}


def _select_mac(front_title: str, paragraph: Optional[int], find: str, at: str) -> Dict[str, Any]:
    said = _read_mac(front_title)
    paragraphs = said["paragraphs"]
    if paragraph is not None and not 1 <= paragraph <= len(paragraphs):
        raise DocumentError(f"no paragraph {paragraph}: it has {len(paragraphs)}")
    # Character places counted as Word counts them: each paragraph and its end mark.
    starts, at_char = [], 0
    for one in paragraphs:
        starts.append(at_char)
        at_char += len(one) + 1
    lo = starts[paragraph - 1] if paragraph else 0
    hi = (starts[paragraph - 1] + len(paragraphs[paragraph - 1])) if paragraph else at_char
    if find:
        body = "\r".join(paragraphs)
        spot = body.find(find, lo)
        if spot < 0 or spot + len(find) > hi:
            raise DocumentError(f"the words \"{find[:80]}\" are not " + (f"in paragraph {paragraph}" if paragraph
                                                                       else "in the document"))
        lo, hi = spot, spot + len(find)
    if at == "start":
        hi = lo
    elif at == "end":
        lo = hi
    _script('tell application "Microsoft Word"\nactivate\n'
            f'select (create range active document start {lo} end {hi})\nend tell')
    body = "\r".join(paragraphs)
    return {"writer": "Word", "name": said["name"], "selected": body[lo:hi][:2000], "caption": said["name"]}


# -- for the agent ----------------------------------------------------------------------------------------------------
def supported() -> str:
    """"" when a writer's document can be read here, else why not."""
    if sys.platform == "win32":
        try:
            import comtypes.client  # noqa: F401
        except Exception:
            return "comtypes is not installed here"
        return ""
    if sys.platform == "darwin":
        return ""
    return "only on Windows (Word, WPS) and the Mac (Word)"


def read(front_title: str = "") -> Dict[str, Any]:
    """The document open in Word or WPS - the one in front first: its name, where it is, whether it is saved, whether
    its changes are tracked, what is selected, its paragraphs."""
    why = supported()
    if why:
        raise DocumentError(why)
    return (_read_windows if sys.platform == "win32" else _read_mac)(front_title)


def select(front_title: str = "", paragraph: Optional[int] = None, find: str = "", at: str = "whole") -> Dict[str, Any]:
    """A place in it selected in its own window, that window brought to the front: a paragraph (1 is the first), words
    in it (or in the document), the whole of it, or the caret at its start or end."""
    why = supported()
    if why:
        raise DocumentError(why)
    at = at if at in ("whole", "start", "end") else "whole"
    if paragraph is None and not find:
        raise DocumentError("say where: a paragraph, words to find, or both")
    return (_select_windows if sys.platform == "win32" else _select_mac)(front_title, paragraph, str(find or ""), at)


__all__ = ["DocumentError", "WRITERS", "read", "select", "supported"]
