"""PLAY'S WORK TREES FROM THE PROJECT PICTURES (the user, 2026-11-22, the redesign's section 11: "Play's work trees
come from the project picture (root = the project's one-line goal; under it the work stage's deliverables and the
project's todos, with status) - no more experience_cards (stale since 2026-10-29) or Play's own guessed trees.json").

BUILT BY CODE, NO MODEL ASKED. A Play task's tree is the picture of the project of the same id (the project pictures
are kept for the state heartbeat's project rows - heartbeat/pictures/ - the rows Play's tasks are):

    the root            its picture's one line, drawn as the project stands (its status, PROJECT_DRAWN)
      a to-do           each to-do of its picture, its state drawn as it is (TODO_DRAWN: open, done, waiting,
                        unconfirmed)
      a deliverable     each thing the work stage handed over for it - the hand-off queue's reports of that project
                        (agent/work_stage/handoff.py, "deliverable" and "not_done") - by its title, once each: the same
                        file handed over again is the same card, as it stands now

Every card's id is kept from one picture to the next (the project's id with the to-do's own, or with the place the
deliverable is in), so a thing standing for a card goes on standing for it. PlayWorld._trees_of keeps each tree with
the time of the picture it was built from and builds it again only when that picture is written again.
"""

from __future__ import annotations

import hashlib
import logging
import os
from typing import Any, Dict, Iterable, List

from . import playmuse as muse

log = logging.getLogger(__name__)

#: A TO-DO'S STATE AS IT IS DRAWN (heartbeat/pictures/picture.py TODO_STATES): each as it is.
TODO_DRAWN = {"open": "open", "done": "done", "waiting": "waiting", "unconfirmed": "unconfirmed", "closed": "done"}
#: THE ROOT AS THE PROJECT STANDS (picture.py STATES): under way, waiting, quiet - nothing going on it - or finished.
PROJECT_DRAWN = {"active": "working", "waiting": "waiting", "quiet": "open", "finished": "done", "closed": "done"}
#: Every status a card of the world may have: the Work panel's four (playmuse.CARD_STATUSES) and a to-do's two more.
DRAWN_STATUSES = tuple(muse.CARD_STATUSES) + ("waiting", "unconfirmed")
#: The hand-off queue's entries that carry what the work made.
DELIVERED = ("deliverable", "not_done")
#: At most, of a tree: its to-dos (a picture keeps 30), its deliverables (the latest handed over kept).
TODOS_MOST, DELIVERABLES_MOST = 40, 40
TITLE_MOST, STATEMENT_MOST, RESULT_MOST = 80, 300, 240

#: A CARD'S KIND OF WORK (playmuse.CARD_THINGS - the thing that stands for it when a design left it out): by the kind
#: it was handed over as, else by the ending of the file it is in.
TYPE_BY_KIND = (("mail", "email"), ("message", "email"), ("slide", "slides"), ("deck", "slides"), ("pull", "code"),
                ("commit", "code"), ("code", "code"), ("sheet", "data"), ("data", "data"), ("design", "design"),
                ("doc", "document"), ("report", "document"), ("test", "test"), ("release", "release"))
TYPE_BY_SUFFIX = {
    **{s: "code" for s in (".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs", ".c", ".cc", ".cpp", ".h",
                           ".cs", ".rb", ".php", ".sh", ".ps1", ".swift", ".kt", ".sql", ".css")},
    **{s: "document" for s in (".md", ".txt", ".doc", ".docx", ".pdf", ".rtf", ".tex", ".html", ".htm", ".odt")},
    **{s: "slides" for s in (".ppt", ".pptx", ".key", ".odp")},
    **{s: "data" for s in (".csv", ".tsv", ".xls", ".xlsx", ".json", ".parquet", ".ipynb", ".ods")},
    **{s: "design" for s in (".png", ".jpg", ".jpeg", ".svg", ".gif", ".fig", ".psd", ".ai")},
    ".eml": "email", ".msg": "email",
}


def _short(text: Any, most: int) -> str:
    return " ".join(str(text or "").split())[:most]


def _key(text: Any) -> str:
    return hashlib.sha1(" ".join(str(text or "").split()).casefold().encode("utf-8")).hexdigest()[:10]


def card_type(where: Any = "", kind: Any = "") -> str:
    """A card's kind of work, from what it was handed over as or the file it is in ("" when neither says)."""
    said = str(kind or "").lower()
    for word, kind_of in TYPE_BY_KIND:
        if word in said:
            return kind_of
    place = str(where or "").strip()
    if "/pull/" in place or "/commit/" in place:
        return "code"
    suffix = os.path.splitext(place.split("?", 1)[0].split("#", 1)[0].rstrip("/\\"))[1].lower()
    return TYPE_BY_SUFFIX.get(suffix, "")


def deliverable_status(entry: Dict[str, Any]) -> str:
    """A deliverable as it is drawn: done; skipped, set aside; else handed over and waiting - for the user's look, or for
    the rest of its work ("draft ready", "needs the user", "not done, for the user", a run that ended)."""
    status = str(entry.get("status") or "").strip().lower()
    if entry.get("done") is True or status == "done":
        return "done"
    if status == "skipped":
        return "set_aside"
    return "waiting"


def picture_tree(task: Any, picture: Any, deliverables: Iterable[Any] = ()) -> List[Dict[str, Any]]:
    """ONE PROJECT'S TREE FROM ITS PICTURE: the root its one line, under it each to-do and each deliverable handed over
    for it, each with its title, its status as drawn and its kind of work - in the tree's order, each with its depth
    (playmuse.forest). [] when the picture has no one line (no picture yet)."""
    picture = picture if isinstance(picture, dict) else {}
    line = _short(picture.get("one_line"), 2000)
    task = str(task or "")
    if not line or not task:
        return []
    root = f"{task}:goal"
    status = picture.get("status") if isinstance(picture.get("status"), dict) else {}
    cards: List[Dict[str, Any]] = [{
        "id": root, "parent": "", "title": line[:TITLE_MOST],
        "statement": line[:STATEMENT_MOST] if len(line) > TITLE_MOST else "", "type": "",
        "status": PROJECT_DRAWN.get(str(status.get("state") or "").strip().lower(), "open")}]
    seen = {root}
    todos = [one for one in picture.get("todos") or [] if isinstance(one, dict)]
    for todo in todos[:TODOS_MOST]:
        text = _short(todo.get("text"), 2000)
        if not text:
            continue
        ident = f"{task}:{_short(todo.get('id'), 60) or 'td-' + _key(text)}"
        if ident in seen:
            continue
        seen.add(ident)
        cards.append({"id": ident, "parent": root, "title": text[:TITLE_MOST],
                      "statement": text[:STATEMENT_MOST] if len(text) > TITLE_MOST else "",
                      "type": card_type(todo.get("where")),
                      "status": TODO_DRAWN.get(str(todo.get("state") or "").strip().lower(), "open")})
    # EACH DELIVERABLE ONCE, AS IT STANDS NOW: the same place (else the same title) handed over again is the same card -
    # where it was first, its status and what it made the latest's, the day it was first handed over kept.
    made: Dict[str, Dict[str, Any]] = {}
    for entry in deliverables or []:
        if not isinstance(entry, dict) or str(entry.get("kind") or "deliverable") not in DELIVERED:
            continue
        for one in entry.get("deliverable") or []:
            if not isinstance(one, dict):
                continue
            where = str(one.get("where") or "").strip()
            title = (_short(one.get("title"), TITLE_MOST) or _short(os.path.basename(where.rstrip("/\\")), TITLE_MOST)
                     or _short(one.get("kind"), TITLE_MOST))
            if not title:
                continue
            key = _key(where or title)
            first = str((made.get(key) or {}).get("first") or str(entry.get("at") or "")[:10])
            summary = _short(entry.get("summary"), RESULT_MOST)
            made[key] = {"id": f"{task}:dl-{key}", "parent": root, "title": title, "statement": "",
                         "type": card_type(where, one.get("kind")), "status": deliverable_status(entry),
                         **({"result": summary} if summary else {}), **({"first": first} if first else {})}
    cards += list(made.values())[-DELIVERABLES_MOST:]
    return muse.forest(cards)


def project_work(pictures: Any, handoff: Any, task_ids: Iterable[Any]) -> Dict[str, Dict[str, Any]]:
    """WHAT EACH TASK'S TREE IS BUILT FROM, READ ONLY: its thing's picture (agent/things/board.py ThingsBoard.picture)
    and what the work stage handed over for it (the hand-off queue's reports, oldest first) - {task id: {"updated_at":
    the picture's time, "picture": its structured data, "deliverables": [entries]}}. A task whose project has no
    structured picture yet is left out: it is given no tree."""
    wanted = [str(one) for one in dict.fromkeys(task_ids or []) if str(one)]
    if pictures is None or not wanted:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for task in wanted:
        try:
            said = pictures.picture(task) or {}
        except Exception:
            log.debug("the picture of %s could not be read for the world", task, exc_info=True)
            continue
        structured = said.get("structured") if isinstance(said, dict) else None
        if not isinstance(structured, dict) or not str(structured.get("one_line") or "").strip():
            continue
        out[task] = {"updated_at": str(said.get("updated_at") or structured.get("updated_at") or ""),
                     "picture": structured, "deliverables": []}
    if out and handoff is not None:
        try:
            entries = list(handoff.entries(DELIVERED))
        except Exception:
            log.debug("the hand-off queue could not be read for the world", exc_info=True)
            entries = []
        for entry in entries:
            mine = out.get(str((entry or {}).get("project") or ""))
            if mine is not None:
                mine["deliverables"].append({k: entry.get(k) for k in ("kind", "at", "status", "done", "summary",
                                                                       "deliverable") if k in entry})
    return out


__all__ = ["DELIVERED", "DRAWN_STATUSES", "PROJECT_DRAWN", "TODO_DRAWN", "card_type", "deliverable_status",
           "picture_tree", "project_work"]
