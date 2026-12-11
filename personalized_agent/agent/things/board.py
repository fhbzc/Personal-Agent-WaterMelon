"""WHAT THE WORK CODE READS OF THE THINGS, in the shape it read of a project (v4-light, the user, 2026-11-25).

The work stage, its sessions and reviewer, the notification model, the chat and the question agent read "projects"
through one interface - `projects()`, `picture(id)`, `context(id)`, `search`, `append`, `notes`, `folder`. With no
grouping, each THING is what they get in a project's place:

  * `projects()` - the things not done or closed (and anything a test or an old copy left as a picture folder);
  * `picture(id)` - its record: title, status, who, what it waits for - and ITS ONE TO-DO, itself (same id), with
    its deadline and the items it was made of;
  * `context(id)`, `search`, `append` - ITS LOG, one folder each under the things' root (as a project's change log
    was): every item that was news of it, each class it was given, each step of its work, each wait begun and ended;
  * `notes(id)` - its own md and history doc (kept, never asked for: the user's rules are the steps' mds).

Nothing here calls a model.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from ...heartbeat.pictures.store import ProjectFolders
from .store import ACTIVE, Things, now_iso
from ...common.times import shown as time_shown

#: A thing's to-do state, from its status. CLOSED IS NOT DONE (the user, 2026-11-26: "关闭"和"完成"分开显示): closed -
#: nothing more is to be done, not done.
TODO_STATE = {"open": "open", "waiting": "waiting", "done": "done", "closed": "closed"}


def _deadline(due: str) -> Dict[str, str]:
    import re
    due = str(due or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", due):
        return {"kind": "estimate", "date": due[:10], "source": "", "reason": f"said: {due}"}
    return {"kind": "unknown", "date": "", "source": "", "reason": ""}


#: WHAT THE USER DID TO ONE OF A THING'S NOTIFICATIONS - paused, turned back on, deleted (all, from a day on, or one
#: day alone) or changed, with why if they said (api/routes.py `_told_its_thing`; the user, 2026-12-03): the `data`
#: kind of those entries in its log, shown to the work step every time it keeps the thing (`by_user_on_notices`).
BY_USER_KIND = "notification_by_user"
#: Of them, the latest shown.
BY_USER_SHOWN = 6


class ThingsBoard:
    """The things as the work code reads projects."""

    def __init__(self, things: Things, root: Path) -> None:
        self.things = things
        self.folders = ProjectFolders(Path(root))
        #: The work stage's round after each heartbeat: set by the application (as the pictures' was).
        self.after_round: Any = None

    # -- the folders ------------------------------------------------------------------------------------------------
    def folder(self, project_id: str) -> Path:
        return self.folders.folder(project_id)

    def notes(self, project_id: str) -> Any:
        return self.folders.notes(project_id)

    def project_md(self, project_id: str) -> str:
        return self.folders.project_md(project_id)

    def context(self, project_id: str) -> Dict[str, Any]:
        return self.folders.context(project_id).view()

    def by_user_on_notices(self, project_id: str, most: int = BY_USER_SHOWN) -> List[Dict[str, Any]]:
        """What the user did to its notifications (BY_USER_KIND), the latest `most`, oldest first - however far back
        in its log, never pushed out by later news."""
        found = [one for one in self.folders.context(project_id).entries()
                 if isinstance(one.get("data"), dict) and one["data"].get("kind") == BY_USER_KIND]
        return found[-most:]

    def search(self, project_id: str, words: str = "", since: str = "", until: str = "",
               sources: Sequence[str] = (), most: int = 50) -> List[Dict[str, Any]]:
        return self.folders.context(project_id).search(words, since, until, sources, most)

    def append(self, project_id: str, source: str, what: str, words: str = "", ref: str = "",
               data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return self.folders.context(project_id).append(source, what, words=words, ref=ref, data=data)

    # -- the things as projects -------------------------------------------------------------------------------------
    def projects(self) -> List[Dict[str, Any]]:
        out = [{"id": one["id"], "title": one["title"], "updated_at": one["updated_at"], "flag": "", "joined_into": ""}
               for one in self.things.active(ACTIVE)]
        seen = {one["id"] for one in out}
        # What was written as a picture folder - a test's, a copy's - read as it was.
        for ident in self.folders.known():
            if ident not in seen and self.things.get(ident) is None:
                said = self.folders.picture(ident)
                if said:
                    out.append({"id": ident, "title": said.get("title", ""), "updated_at": said.get("updated_at", ""),
                                "flag": said.get("flag", ""), "joined_into": said.get("joined_into", "")})
        return out

    def todo_of(self, thing: Dict[str, Any]) -> Dict[str, Any]:
        """A thing as the one to-do it is (its own id)."""
        items = []
        try:
            items = [row["id"] for row in self.things.db.query(
                "SELECT id FROM state_items WHERE thing_id = ? ORDER BY seen_at", (thing["id"],))]
        except Exception:
            items = []
        todo: Dict[str, Any] = {"id": thing["id"], "text": thing["title"], "state": TODO_STATE.get(thing["status"], "open"),
                                "where": thing["id"], "deadline": _deadline(thing.get("due") or ""),
                                "size": "", "difficulty": "unknown", "basis": thing.get("why") or "",
                                "items": items}
        if thing["status"] == "waiting":
            todo["waiting"] = dict(thing.get("waiting") or {})
            if thing.get("prepare"):
                todo["prepare"] = True
        return todo

    def names(self, who: Sequence[Any]) -> List[str]:
        """WHO, AS THE USER CALLS THEM - NEVER AN ID (the user, 2026-11-27: "with XX, 给的是person id, 这个要给name,
        都不要给id(用户读不了id)"): the name kept with the thing, else the person's name in Connections; one with
        neither is left out."""
        out: List[str] = []
        for one in who or []:
            if not isinstance(one, dict):
                continue
            name = str(one.get("name") or "").strip()
            ident = str(one.get("id") or "").strip()
            if not name and ident:
                try:
                    row = self.things.db.query_one(
                        "SELECT name FROM connection_people WHERE id = ? AND COALESCE(deleted_at, '') = ''", (ident,))
                    name = str(row["name"] or "").strip() if row else ""
                except Exception:
                    name = ""
            if name and name not in out:
                out.append(name)
        return out

    def _from(self, said: Any) -> str:
        """Who a wait is from - a person's id said as their name; nothing when no name is known."""
        said = str(said or "").strip()
        if said.startswith("person_"):
            return ", ".join(self.names([{"id": said}]))
        return said

    def picture(self, project_id: str) -> Dict[str, Any]:
        thing = self.things.get(project_id)
        if thing is None:
            said = self.folders.picture(project_id)
            structured = None if (not said or said.get("unstructured_only")) else said
            return {"structured": structured, "md": self.folders.picture_md(project_id),
                    "flag": str(said.get("flag") or ""), "updated_at": str(said.get("updated_at") or "")}
        who = ", ".join(self.names(thing.get("who") or []))
        waits = thing.get("waiting") or {}
        state = {"open": "active", "waiting": "waiting", "done": "finished",
                 "closed": "closed"}.get(thing["status"], "active")
        text = thing.get("why") or thing["title"]
        if thing["status"] == "waiting" and waits.get("for"):
            source = self._from(waits.get("from"))
            text = f"waiting for {waits.get('for')}" + (f" from {source}" if source else "")
        structured = {"v": 1, "project_id": thing["id"], "title": thing["title"], "updated_at": thing["updated_at"],
                      "one_line": thing["title"] + (f" (with {who})" if who else ""),
                      "status": {"state": state, "text": text}, "activity": [], "resources": [], "linked": [],
                      "todos": [self.todo_of(thing)], "changes": [], "questions": [], "folders": [],
                      "type": thing.get("type") or "", "who": thing.get("who") or []}
        md = "\n".join(filter(None, [f"# {thing['title']}", "", f"Kind: {thing.get('type') or '-'}",
                                     f"Status: {thing['status']}" + (f" - {text}" if text else ""),
                                     f"With: {who}" if who else "", f"Due: {time_shown(thing['due'])}" if thing.get("due") else ""]))
        return {"structured": structured, "md": md, "flag": "", "updated_at": thing["updated_at"]}

    def view(self, project_id: str) -> Dict[str, Any]:
        """WHAT A CARD'S PROJECT LINK OPENS (/api/projects/view; the user, 2026-11-25: "为什么我点project 会是attributeerror"):
        the thing as words - what it is, its status, who, when, what it waits for and why - with its latest entries;
        a project from before the things, its picture as it was written."""
        drawn = self.picture(project_id)
        try:
            context = self.folders.context(project_id).view()
        except Exception:
            context = {"summary": "", "recent": [], "count": 0}
        thing = self.things.get(project_id)
        md = drawn.get("md") or ""
        if thing is not None:
            waits = thing.get("waiting") or {}
            source = self._from(waits.get("from"))
            extra = [f"Why: {thing['why']}" if thing.get("why") else "",
                     f"Waiting for: {waits.get('for')}" + (f" (from {source})" if source else "")
                     if waits.get("for") else "",
                     "Its work may be made now, and handed over when what it waits for comes."
                     if thing.get("prepare") else "",
                     f"Agent's instruction: {thing['instruction']}" if thing.get("instruction") else "",
                     f"Question for you: {thing['question']}" if thing.get("question") else ""]
            md = "\n".join([md, ""] + [one for one in extra if one])
        recent = [{key: one.get(key, "") for key in ("at", "source", "what", "words", "ref")}
                  for one in reversed((context.get("recent") or [])[-8:])]
        return {"id": project_id, "has_picture": bool(md), "md": md, "language": "en",
                "summary": str(context.get("summary") or ""), "summary_in_md": False,
                "flag": str(drawn.get("flag") or ""), "updated_at": str(drawn.get("updated_at") or ""),
                "recent": recent, "count": int(context.get("count") or 0)}

    # -- what the pictures' round did, done by nothing now ----------------------------------------------------------
    def begin(self) -> None:
        return None

    def stop(self) -> None:
        return None

    def after_state_round(self) -> bool:
        return False

    def status(self) -> Dict[str, Any]:
        return {"things": len(self.things.active(ACTIVE)), "at": now_iso()}


__all__ = ["ThingsBoard"]
