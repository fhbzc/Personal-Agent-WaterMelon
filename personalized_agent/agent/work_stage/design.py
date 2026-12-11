"""THE DESIGN LOOP for a deliverable that needs complex design (the user, 2026-11-22, the redesign's section 17 -
agreed): slides, a poster, a report's layout, a website, a complex figure. The work agent of a session enters it
itself (the tool `design_loop`, `SPEC`) and goes through it:

  1. "begin" - PRECISE EXAMPLES chosen by content and occasion (audience, venue, formality, length): the user's own
     first (how_the_user_writes / their folders - their own win on style) and online exemplars it searches for
     (web_search, then `render` with a url to look at one), 2-4, each with why and what it borrows (structure,
     layout, colour, density, tone); and A DESIGN SPEC - written into the session's OWN folder (design/spec.md) and,
     by the work stage, the project's change log - never into the project's md: that is the user's rules;
  2. the draft, made as any deliverable is;
  3. "render" - the deliverable drawn as pictures and looked at: a deck or a Word file by PowerPoint / Word (Windows)
     or LibreOffice, a PDF as it is, an HTML page by a browser (Playwright) - only with what is installed here
     (`renderers`); with none, the loop goes on without seeing it and says so. It is checked against the spec and
     the examples, for CONTENT ACCURACY (numbers, names, claims traced to the project's sources) and for the
     occasion: a fix list;
  4. "save" - each version kept (design/versions/), with the fixes it made: the draft, then at most MOST_ROUNDS
     redesign rounds (agreed: 4) - the code refuses a fifth;
  5. "end" - then the final reviewer (reviewer.py) as for any deliverable.

Everything it draws and keeps is in the session's own folder; the user's files are read, never written.
"""

from __future__ import annotations

import logging
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ...models.base import ToolSpec

log = logging.getLogger(__name__)

#: At most this many redesign rounds after the draft, each a saved version (the user, 2026-11-22: "max 4").
MOST_ROUNDS = 4
DESIGN_DIR = "design"
#: Of the pages drawn, so many are shown to the model at once.
SHOWN_PAGES = 6
KINDS = ("slides", "poster", "report", "website", "figure", "other")
HTML = (".html", ".htm")
#: What is drawn as an image as it is.
IMAGES = (".png", ".jpg", ".jpeg", ".gif", ".webp")
PAGE_WIDTH, PAGE_HEIGHT = 1440, 900

SPEC = ToolSpec(
    "design_loop",
    "THE DESIGN LOOP, for a deliverable that needs real design - slides, a poster, a report's layout, a website, a "
    "complex figure. action \"begin\": say the deliverable (path), its kind, the occasion (audience, venue, formality, "
    "length), the 2-4 examples you chose - the user's own first (find_examples, their example library; then their "
    "folders), then online exemplars you searched for - each with where it is, why, and what it borrows (structure, "
    "layout, colour, "
    "density, tone), and your design spec; the spec is kept in your folder. action \"render\": the deliverable (path) "
    "- or an example page (url) - drawn as pictures for you to look at: against the spec and the examples, for its "
    "content's accuracy (every number, name and claim traced to the project's sources) and for the occasion; make "
    "a fix list. action \"save\": keep the version as it is now, with the fixes it made - first the draft, then at "
    "most 4 redesign rounds. action \"end\": the loop done, in a line. Drawing needs PowerPoint, Word or LibreOffice "
    "(decks, documents), nothing for a PDF, a browser for a web page - with none, you are told, and look by reading.",
    {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["begin", "render", "save", "end"]},
        "path": {"type": "string", "description": "the deliverable (a file in your folder) - or, for render, any "
                                                  "file you may read"},
        "url": {"type": "string", "description": "render only: a web page to look at (an online exemplar)"},
        "kind": {"type": "string", "enum": list(KINDS)},
        "occasion": {"type": "object", "properties": {
            "audience": {"type": "string"}, "venue": {"type": "string"}, "formality": {"type": "string"},
            "length": {"type": "string"}}},
        "examples": {"type": "array", "items": {"type": "object", "properties": {
            "where": {"type": "string"}, "why": {"type": "string"}, "borrows": {"type": "string"},
            "whose": {"type": "string", "description": "the user's own, or online"}}}},
        "spec": {"type": "string", "description": "begin: the design spec"},
        "fixes": {"type": "array", "items": {"type": "string"},
                  "description": "save: the fixes this version made (from the fix list)"},
        "note": {"type": "string"}},
     "required": ["action"], "additionalProperties": False})


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _words(value: Any, most: int = 400) -> str:
    return " ".join(str(value or "").split())[:most]


# -- what can draw here -------------------------------------------------------------------------------------------
def _module(name: str) -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _powerpoint() -> bool:
    """Office's PowerPoint registered here (Windows) - not started to find out."""
    if not sys.platform.startswith("win"):
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"PowerPoint.Application\CLSID"):
            return True
    except OSError:
        return False


def _word() -> bool:
    if not sys.platform.startswith("win"):
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID"):
            return True
    except OSError:
        return False


def _libreoffice() -> str:
    from ...runtime.document_pages import LIBREOFFICE
    return shutil.which("soffice") or shutil.which("libreoffice") or next(
        (one for one in LIBREOFFICE if Path(one).is_file()), "") or ""


def renderers() -> Dict[str, Any]:
    """WHAT CAN DRAW A DELIVERABLE HERE, without starting any of it: {"pdf" (pypdfium2), "powerpoint", "word",
    "libreoffice" (its program or ""), "browser" (Playwright)}."""
    pdf = _module("pypdfium2")
    return {"pdf": pdf, "powerpoint": pdf and _powerpoint(), "word": pdf and _word(),
            "libreoffice": _libreoffice() if pdf else "", "browser": _module("playwright")}


def can_draw(path: str, found: Dict[str, Any]) -> str:
    """What would draw this file here - "" when nothing can."""
    suffix = Path(str(path)).suffix.lower()
    if suffix in IMAGES:
        return "as it is"
    if suffix == ".pdf":
        return "pdf" if found.get("pdf") else ""
    if suffix in (".pptx", ".ppt"):
        return "powerpoint" if found.get("powerpoint") else ("libreoffice" if found.get("libreoffice") else "")
    if suffix in (".docx", ".doc"):
        return "word" if found.get("word") else ("libreoffice" if found.get("libreoffice") else "")
    if suffix in HTML or str(path).startswith(("http://", "https://")):
        return "browser" if found.get("browser") else ""
    return ""


def _html_pages(where: str, folder: Path, url: bool) -> List[str]:
    """A page drawn by a fresh, headless browser of its own (no profile, no sign-in): a local file with nothing
    fetched from outside it; a web page as it loads."""
    from playwright.sync_api import sync_playwright
    folder.mkdir(parents=True, exist_ok=True)
    target = where if url else Path(where).resolve().as_uri()
    shot = folder / "page-001.png"
    with sync_playwright() as play:
        try:
            browser = play.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = play.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": PAGE_WIDTH, "height": PAGE_HEIGHT})
            if not url:
                # A deliverable on this computer: nothing fetched from the network for it.
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith("file:")
                           else route.abort())
            page.goto(target, wait_until="load", timeout=30_000)
            page.screenshot(path=str(shot), full_page=True)
        finally:
            browser.close()
    return [str(shot)]


def draw(where: str, folder: Path, url: bool = False) -> Dict[str, Any]:
    """THE DELIVERABLE AS PICTURES, in `folder`: {"pages": [paths], "by": what drew them, "of": pages it has} - "by"
    "" when nothing here could draw it, with "why"."""
    found = renderers()
    by = can_draw(where, found)
    if not by:
        have = [name for name, value in (("PowerPoint", found.get("powerpoint")), ("Word", found.get("word")),
                                         ("LibreOffice", found.get("libreoffice")), ("a PDF reader", found.get("pdf")),
                                         ("a browser", found.get("browser"))) if value]
        return {"pages": [], "by": "", "of": 0,
                "why": "nothing installed here can draw this kind of file - "
                       + (f"there is only {', '.join(have)}" if have else
                          "there is no PowerPoint, Word, LibreOffice, PDF reader or browser")}
    try:
        if by == "as it is":
            folder.mkdir(parents=True, exist_ok=True)
            copy = folder / Path(where).name
            shutil.copy2(where, copy)
            return {"pages": [str(copy)], "by": by, "of": 1}
        if by == "browser":
            return {"pages": _html_pages(where, folder, url), "by": by, "of": 1}
        from ...runtime.document_pages import draw_pages
        said = draw_pages(where, folder)
        if not said.get("by"):
            return {"pages": [], "by": "", "of": 0, "why": f"{by} could not draw it"}
        return {"pages": list(said.get("pages") or []), "by": str(said.get("by")), "of": int(said.get("of") or 0)}
    except Exception as exc:
        log.info("a deliverable could not be drawn: %s", exc, exc_info=True)
        return {"pages": [], "by": "", "of": 0, "why": f"it could not be drawn ({type(exc).__name__}: {exc})"[:300]}


# -- the loop, in a session's run ---------------------------------------------------------------------------------
class DesignLoop:
    """The `design_loop` tool of a session's run. `folder` - the run's own; `book` - its plan["design"], kept with
    the run; `readable(path)` - a path the agent may read, or an error; `own(path)` - whether it is in the run's own
    folder; `check_url(url)` - why a page may not be opened ("" or None when it may); `save()` - the run kept."""

    def __init__(self, folder: Path, book: Dict[str, Any], readable: Callable[[str], Path],
                 own: Callable[[Path], bool], check_url: Callable[[str], Optional[str]],
                 save: Callable[[], None], draw_with: Callable[..., Dict[str, Any]] = draw,
                 examples: Any = None) -> None:
        self.folder = Path(folder) / DESIGN_DIR
        self.book, self.readable, self.own, self.check_url, self.save = book, readable, own, check_url, save
        self.draw = draw_with
        #: THE USER'S EXAMPLE LIBRARY, as the run has it (learning/examples.py `ExampleFinder`, item 9) - None: none.
        self.examples = examples
        self.book.setdefault("versions", [])
        self.book.setdefault("renders", 0)

    def __call__(self, args: Dict[str, Any]) -> Dict[str, Any]:
        action = str(args.get("action") or "").strip()
        handler = {"begin": self._begin, "render": self._render, "save": self._save, "end": self._end}.get(action)
        if handler is None:
            return {"error": "action: begin, render, save or end"}
        said = handler(args)
        self.save()
        return said

    def _begin(self, args: Dict[str, Any]) -> Dict[str, Any]:
        spec = str(args.get("spec") or "").strip()
        examples = [{key: _words(one.get(key), 400) for key in ("where", "why", "borrows", "whose")}
                    for one in args.get("examples") or [] if isinstance(one, dict) and one.get("where")][:6]
        if not spec:
            return {"error": "the design spec, please (spec) - what it will look like, and why, from the examples"}
        if len(examples) < 2:
            return {"error": "choose 2-4 examples first, by content and occasion - the user's own first "
                             "(find_examples, then their folders), then online exemplars you search for - each "
                             "with where, why and what it borrows"}
        occasion = {key: _words((args.get("occasion") or {}).get(key), 200)
                    for key in ("audience", "venue", "formality", "length")} if isinstance(args.get("occasion"),
                                                                                         dict) else {}
        self.folder.mkdir(parents=True, exist_ok=True)
        lines = [f"# Design spec: {args.get('path') or 'the deliverable'}", "",
                 f"Kind: {args.get('kind') or 'other'}", "", "## The occasion"]
        lines += [f"- {key}: {value}" for key, value in occasion.items() if value] or ["- (not said)"]
        lines += ["", "## The examples"]
        lines += [f"- {one['where']} ({one.get('whose') or 'online'}) - why: {one['why']}; borrows: {one['borrows']}"
                  for one in examples]
        lines += ["", "## The spec", spec, ""]
        path = self.folder / "spec.md"
        path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
        found = renderers()
        drawn = can_draw(str(args.get("path") or ""), found) if args.get("path") else ""
        self.book.update(begun_at=_now(), kind=str(args.get("kind") or "other"), deliverable=str(args.get("path") or ""),
                         spec=str(path), examples=examples, occasion=occasion,
                         renderers={key: bool(value) for key, value in found.items()})
        out = {"begun": True, "spec": str(path), "rounds_most": MOST_ROUNDS,
               "drawn_by": drawn or "nothing here - the loop goes on without seeing it: look by reading the file "
                                    "(and, for a deck, its layout) and say in your report that it was not seen drawn",
               "next": "make the draft, render it, look, make a fix list, then save it as the draft"}
        # THE USER'S OWN WIN ON STYLE (the redesign's section 17): none of theirs chosen, and their library has some that
        # match - they are given, to look at before the draft (begin again if they change the spec).
        theirs = [one for one in examples if "online" not in str(one.get("whose") or "").lower()]
        if self.examples is not None and not theirs:
            try:
                matched = self.examples.find(" ".join(filter(None, [str(args.get("kind") or ""),
                                                                     Path(str(args.get("path") or "")).stem,
                                                                     spec[:600]])),
                                             " ".join(value for value in occasion.values() if value))
            except Exception:
                matched = []
            if matched:
                out["the_users_own_examples"] = matched
                out["said"] = ("None of the user's own examples was chosen, and these of theirs match: their own win "
                               "on style - open them, and begin again with them if they change the spec.")
        return out

    def _render(self, args: Dict[str, Any]) -> Dict[str, Any]:
        url = str(args.get("url") or "").strip()
        if url:
            why = self.check_url(url) if self.check_url is not None else None
            if why:
                return {"error": why}
            where, is_url = url, True
        else:
            try:
                where, is_url = str(self.readable(str(args.get("path") or ""))), False
            except Exception as exc:
                return {"error": f"cannot read it: {exc}"[:300]}
            if not Path(where).is_file():
                return {"error": f"no such file: {where}"}
        self.book["renders"] = int(self.book.get("renders") or 0) + 1
        folder = self.folder / f"render-{self.book['renders']:02d}"
        said = self.draw(where, folder, url=is_url)
        if not said.get("by"):
            self.book["unseen"] = True
            out: Dict[str, Any] = {"rendered": False, "why": said.get("why") or "it could not be drawn",
                                   "said": "Not seen drawn: the loop goes on without rendering - check it by reading "
                                           "it, and say in your report that it was not seen drawn."}
            if Path(where).suffix.lower() == ".pptx":
                from ...runtime.document_pages import slide_layout
                out["layout"] = slide_layout(where)[:20000]
            return out
        pages = [str(one) for one in said.get("pages") or []]
        out = {"rendered": True, "by": said["by"], "pages": pages, "of": said.get("of") or len(pages),
               "said": "Look at each page: against the spec and the examples, its content's accuracy, the occasion - "
                       "then your fix list. More pages: read_file each."}
        from ...runtime.documents import picture_for_model
        shown = [picture_for_model(one) for one in pages[:SHOWN_PAGES]]
        shown = [one for one in shown if one is not None]
        if shown:
            out["_pictures"] = shown
        return out

    def _save(self, args: Dict[str, Any]) -> Dict[str, Any]:
        versions = self.book["versions"]
        if len(versions) > MOST_ROUNDS:
            return {"error": f"the {MOST_ROUNDS} redesign rounds are spent - no more versions. End the loop "
                             "(action end) and finish: the final reviewer looks next."}
        try:
            path = Path(self.readable(str(args.get("path") or self.book.get("deliverable") or "")))
        except Exception as exc:
            return {"error": f"cannot read it: {exc}"[:300]}
        if not path.is_file():
            return {"error": f"no such file: {path}"}
        if not self.own(path):
            return {"error": "only a deliverable in your own folder is saved as a version"}
        fixes = [_words(one, 300) for one in args.get("fixes") or [] if _words(one, 300)][:20]
        n = len(versions)
        if n and not fixes:
            return {"error": "say the fixes this round made (fixes), from your fix list"}
        where = self.folder / "versions" / f"v{n}"
        where.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, where / path.name)
        versions.append({"n": n, "round": n, "draft": n == 0, "file": str(where / path.name), "of": str(path),
                         "fixes": fixes, "note": _words(args.get("note"), 300), "at": _now()})
        left = MOST_ROUNDS - n
        return {"saved": f"v{n}", "file": str(where / path.name),
                "said": ("the draft kept" if n == 0 else f"redesign round {n} of {MOST_ROUNDS} kept")
                + (f" - {left} more round(s) at most" if left > 0 else " - the last: end the loop now")}

    def _end(self, args: Dict[str, Any]) -> Dict[str, Any]:
        self.book["ended_at"] = _now()
        self.book["ended"] = _words(args.get("note"), 400)
        return {"ended": True, "versions": len(self.book["versions"]),
                "said": "Finish now; the final reviewer looks at it as at any deliverable."}


def summary(book: Dict[str, Any]) -> Dict[str, Any]:
    """What the work stage keeps of a run's design loop: its spec, its versions, whether it was seen drawn."""
    if not isinstance(book, dict) or not book.get("begun_at"):
        return {}
    versions = [one for one in book.get("versions") or [] if isinstance(one, dict)]
    return {"spec": book.get("spec") or "", "kind": book.get("kind") or "", "deliverable": book.get("deliverable") or "",
            "versions": [{"n": one.get("n"), "file": one.get("file"), "fixes": one.get("fixes") or []}
                         for one in versions],
            "rounds": max(0, len(versions) - 1), "unseen": bool(book.get("unseen")),
            "examples": [one.get("where") for one in book.get("examples") or [] if isinstance(one, dict)]}


__all__ = ["DesignLoop", "SPEC", "MOST_ROUNDS", "renderers", "can_draw", "draw", "summary"]
