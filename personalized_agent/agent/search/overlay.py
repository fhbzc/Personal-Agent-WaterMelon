"""WHAT THE SEARCH SHORTENING CHANGED, FOR THE SEARCH ALONE (the old reflection's; the user, 2026-12-14: "把原始
entity ... 修改一个search property, 比如可以修改category, title, description之类，这个不会改变原始信息，但是在搜索的时候是用
这个 ... （每次修改记录都要留下来)"; "建立一个新的entity, 里面可以link to 其它entity").

  * AN ENTITY'S OWN WORDS FOR THE SEARCH (table search_overlays): a title, a description, a category, keywords. A
    FIELD WRITTEN REPLACES ITS OWN; ONE NOT WRITTEN IS ITS OWN (the user: "模型改过的覆盖的地方用新的，没有用原文，比如
    模型只改了标题，没有改正文，就用新标题和正文原文") - the description is its body, the category and the keywords are
    words more. What is shown of it, anywhere, is its own; only the matching uses these (`apply`).
  * A LINK (table search_links): an entity of its own, of entities wanted together - its title and description found
    by the search, its members given with it, each by its type, id and title; nothing of theirs copied. ITS FACETS
    (the user, 2026-12-16: "人，来源，标签让reflection建立的时候打上，时间...根据他建立的字段的时间打上" - "好的"): its
    members' people, sources and tags put together, and the span of their times, by code when it is made (`facets_of`,
    the search's own reading of each member - set once by the application, `facets_by`) - a search by a person, a
    source, a tag or a time finds it as it finds its members.
  * EVERY CHANGE KEPT (table search_changes): what it was before and after, why, the searches it rests on - and each
    can be undone (`undo`).

The searches that use them (each with its own matching): search_context (the
index and the things, contacts and items read from their own tables - agent/search/index.py), find_people
(agent/people_ask.py), find_user_files (agent/find_files.py), find_examples (learning/examples.py), list_items' type
(agent/states/lookups.py). Entities by the types and ids common/used_results.py gives them.

The store in use is set once (`use`) by the application; with none, nothing is changed. Nothing here judges.

(The search shortening that wrote them was deleted with the old 12-hour reflection, 2026-12-20: what it wrote
is still in use by every search, and nothing writes more.)
"""

from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

log = logging.getLogger(__name__)

FIELDS = ("title", "description", "category", "keywords")
#: Each field written is kept to this length.
FIELD_CHARS = {"title": 200, "description": 1500, "category": 120, "keywords": 400}
#: A link's members, at most.
MEMBERS_MOST = 20


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean(fields: Any) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for key in FIELDS:
        value = " ".join(str((fields or {}).get(key) or "").split()) if isinstance(fields, dict) else ""
        if value:
            out[key] = value[:FIELD_CHARS[key]]
    return out


def apply(own: Dict[str, Any], over: Optional[Dict[str, str]], title: str = "title") -> Dict[str, Any]:
    """THE FIELDS A SEARCH MATCHES, with what was written for it: the title written for its title (`title`: the key
    its title is under), the description for all else of it (its body), the category and the keywords as words more;
    what was not written, its own."""
    if not over:
        return dict(own)
    out = dict(own)
    if over.get("title"):
        out[title] = over["title"]
    if over.get("description"):
        out = {key: value for key, value in out.items() if key == title}
        out["body"] = over["description"]
    if over.get("category"):
        out["category"] = over["category"]
    if over.get("keywords"):
        out["keywords"] = over["keywords"]
    return out


class Overlays:
    """The store: the entities' own words for the search, the links, every change."""

    def __init__(self, db: Any) -> None:
        self.db = db
        self._lock = threading.Lock()
        self._cache: Optional[Dict[Tuple[str, str], Dict[str, Any]]] = None
        self._links: Optional[List[Dict[str, Any]]] = None

    # -- read --------------------------------------------------------------------------------------------------------
    def _all(self) -> Dict[Tuple[str, str], Dict[str, Any]]:
        with self._lock:
            if self._cache is None:
                cache: Dict[Tuple[str, str], Dict[str, Any]] = {}
                for row in self.db.query("SELECT type, id, doc, fields, at, why FROM search_overlays"):
                    try:
                        fields = _clean(json.loads(row["fields"] or "{}"))
                    except ValueError:
                        fields = {}
                    if fields:
                        cache[(row["type"], row["id"])] = {"type": row["type"], "id": row["id"], "doc": row["doc"],
                                                           "fields": fields, "at": row["at"], "why": row["why"]}
                self._cache = cache
            return self._cache

    def get(self, kind: str, ident: str) -> Dict[str, str]:
        one = self._all().get((str(kind), str(ident)))
        return dict(one["fields"]) if one else {}

    def of_type(self, kind: str) -> Dict[str, Dict[str, str]]:
        return {ident: dict(one["fields"]) for (each, ident), one in self._all().items() if each == kind}

    def by_doc(self) -> Dict[str, Dict[str, str]]:
        """Every entity's words by the id the search gives it (its `doc`, else its id)."""
        return {(one["doc"] or one["id"]): dict(one["fields"]) for one in self._all().values()}

    def overlays(self) -> List[Dict[str, Any]]:
        return [dict(one) for one in self._all().values()]

    def links(self) -> List[Dict[str, Any]]:
        with self._lock:
            held = self._links
        if held is None:
            # Read with no lock held: a link's facets are put together by the search, which reads the links again.
            held = [_read_link(dict(row)) for row in self.db.query(
                "SELECT id, title, description, members, at, made_at, why, facets FROM search_links ORDER BY made_at")]
            for one in held:
                # ONE MADE BEFORE THERE WERE FACETS: given them once, now.
                if not one["facets"] and one["members"]:
                    one["facets"] = facets_of(one["members"])
                    if one["facets"]:
                        self.db.execute("UPDATE search_links SET facets = ? WHERE id = ?",
                                        (json.dumps(one["facets"], ensure_ascii=False), one["id"]))
            with self._lock:
                self._links = held
        return [dict(one, members=list(one["members"])) for one in held]

    def link(self, ident: str) -> Optional[Dict[str, Any]]:
        return next((one for one in self.links() if one["id"] == ident), None)

    def changes(self, since: str = "", most: int = 300) -> List[Dict[str, Any]]:
        rows = self.db.query("SELECT * FROM search_changes WHERE at >= ? ORDER BY at DESC LIMIT ?", (since, most))
        out = []
        for row in rows:
            one = dict(row)
            for key in ("before", "after", "evidence"):
                try:
                    one[key] = json.loads(one[key]) if one[key] else None
                except ValueError:
                    pass
            out.append(one)
        return out

    def _forget(self) -> None:
        with self._lock:
            self._cache = None
            self._links = None

    def _change(self, op: str, target: str, before: Any, after: Any, why: str, evidence: Sequence[str],
                run: str) -> str:
        ident = f"sc_{uuid.uuid4().hex[:12]}"
        self.db.execute("INSERT INTO search_changes (id, at, run, op, target, before, after, why, evidence) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (ident, _now(), run, op, target,
                         json.dumps(before, ensure_ascii=False) if before is not None else "",
                         json.dumps(after, ensure_ascii=False) if after is not None else "",
                         " ".join(str(why or "").split())[:600],
                         json.dumps([str(one) for one in evidence or []][:30], ensure_ascii=False)))
        return ident

    # -- write -------------------------------------------------------------------------------------------------------
    def set(self, kind: str, ident: str, fields: Dict[str, Any], why: str = "", evidence: Sequence[str] = (),
            run: str = "", doc: str = "") -> Optional[str]:
        """AN ENTITY'S WORDS FOR THE SEARCH, written: each field given replaces what was written of it before - one
        given empty ("") is its own again; one not given stays as it was. The change's id - None when nothing
        changed."""
        kind, ident = str(kind or "").strip(), str(ident or "").strip()
        if not kind or not ident or not isinstance(fields, dict):
            return None
        before = self.get(kind, ident)
        after = dict(before)
        for key in FIELDS:
            if key in fields:
                value = " ".join(str(fields.get(key) or "").split())[:FIELD_CHARS[key]]
                if value:
                    after[key] = value
                else:
                    after.pop(key, None)
        if after == before:
            return None
        old = self._all().get((kind, ident))
        doc = str(doc or (old or {}).get("doc") or "")
        if after:
            self.db.execute("INSERT INTO search_overlays (type, id, doc, fields, at, why) VALUES (?, ?, ?, ?, ?, ?) "
                            "ON CONFLICT(type, id) DO UPDATE SET doc = excluded.doc, fields = excluded.fields, "
                            "at = excluded.at, why = excluded.why",
                            (kind, ident, doc if doc != ident else "", json.dumps(after, ensure_ascii=False), _now(),
                             " ".join(str(why or "").split())[:600]))
        else:
            self.db.execute("DELETE FROM search_overlays WHERE type = ? AND id = ?", (kind, ident))
        made = self._change("overlay", f"{kind}|{ident}", {"fields": before, "doc": doc},
                            {"fields": after, "doc": doc}, why, evidence, run)
        self._forget()
        return made

    def make_link(self, title: str, description: str, members: Sequence[Dict[str, Any]], why: str = "",
                  evidence: Sequence[str] = (), run: str = "", ident: str = "") -> Optional[str]:
        """A LINK made - or, with `ident`, one changed (what is given replaces it). Its id - None with no title or
        fewer than two members."""
        title = " ".join(str(title or "").split())[:FIELD_CHARS["title"]]
        description = " ".join(str(description or "").split())[:FIELD_CHARS["description"]]
        kept, seen = [], set()
        for one in members or []:
            if not isinstance(one, dict):
                continue
            key = (str(one.get("type") or "").strip(), str(one.get("id") or "").strip())
            if key[0] and key[1] and key not in seen:
                seen.add(key)
                kept.append({"type": key[0], "id": key[1], "title": " ".join(str(one.get("title") or "").split())[:120]})
        if not title or len(kept) < 2:
            return None
        kept = kept[:MEMBERS_MOST]
        before = self.link(ident) if ident else None
        if ident and before is None:
            return None
        ident = ident or f"link_{uuid.uuid4().hex[:12]}"
        at = _now()
        self.db.execute("INSERT INTO search_links (id, title, description, members, at, made_at, why, facets) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET title = excluded.title, "
                        "description = excluded.description, members = excluded.members, at = excluded.at, "
                        "why = excluded.why, facets = excluded.facets",
                        (ident, title, description, json.dumps(kept, ensure_ascii=False), at,
                         (before or {}).get("made_at") or at, " ".join(str(why or "").split())[:600],
                         json.dumps(facets_of(kept), ensure_ascii=False)))
        self._change("link", ident, _link_said(before) if before else None,
                     {"title": title, "description": description, "members": kept}, why, evidence, run)
        self._forget()
        return ident

    def unlink(self, ident: str, why: str = "", evidence: Sequence[str] = (), run: str = "") -> bool:
        before = self.link(ident)
        if before is None:
            return False
        self.db.execute("DELETE FROM search_links WHERE id = ?", (ident,))
        self._change("unlink", ident, _link_said(before), None, why, evidence, run)
        self._forget()
        return True

    def undo(self, change: str, why: str = "", run: str = "") -> bool:
        """A CHANGE UNDONE: what it changed made as it was before it (a link made is taken away; one taken away or
        changed is as it was). False when there is no such change, it was undone already, or it cannot be."""
        row = self.db.query_one("SELECT * FROM search_changes WHERE id = ?", (str(change or ""),))
        if row is None or row["undone_at"]:
            return False
        try:
            before = json.loads(row["before"]) if row["before"] else None
        except ValueError:
            return False
        op, target = row["op"], row["target"]
        said = f"undo {change}: {why}"
        if op == "overlay":
            kind, _, ident = target.partition("|")
            fields = (before or {}).get("fields") or {}
            self.set(kind, ident, {key: fields.get(key, "") for key in FIELDS}, why=said, run=run,
                     doc=(before or {}).get("doc") or "")
            done = self.get(kind, ident) == fields
        elif op == "link" and before is None:
            done = self.unlink(target, why=said, run=run)
        elif op == "link":
            if self.link(target):
                done = self.make_link(before.get("title"), before.get("description"), before.get("members") or [],
                                      why=said, run=run, ident=target) is not None
            else:
                done = self._relink(target, before, why, change, run)
        elif op == "unlink" and before:
            done = self._relink(target, before, why, change, run)
        else:
            return False
        if done:
            self.db.execute("UPDATE search_changes SET undone_at = ? WHERE id = ?", (_now(), change))
        return bool(done)

    def _relink(self, ident: str, said: Dict[str, Any], why: str, change: str, run: str) -> bool:
        """A link taken away, made again under its own id."""
        if self.link(ident):
            return True
        at = _now()
        self.db.execute("INSERT INTO search_links (id, title, description, members, at, made_at, why, facets) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (ident, said.get("title") or "", said.get("description") or "",
                         json.dumps(said.get("members") or [], ensure_ascii=False), at, at, f"undo {change}: {why}",
                         json.dumps(facets_of(said.get("members") or []), ensure_ascii=False)))
        self._change("link", ident, None, said, f"undo {change}: {why}", (), run)
        self._forget()
        return True


def _read_link(one: Dict[str, Any]) -> Dict[str, Any]:
    """A link's row with its members and facets read."""
    for key, empty in (("members", []), ("facets", {})):
        try:
            value = json.loads(one.get(key) or json.dumps(empty))
        except (TypeError, ValueError):
            value = empty
        one[key] = [m for m in value if isinstance(m, dict)] if key == "members" and isinstance(value, list) \
            else value if isinstance(value, type(empty)) else empty
    return one


# -- a link's facets: its members' people, sources, tags and span of time ---------------------------------------------
_FACETS_OF: Optional[Callable[[Sequence[Dict[str, Any]]], Dict[str, Any]]] = None


def facets_by(reader: Optional[Callable[[Sequence[Dict[str, Any]]], Dict[str, Any]]]) -> None:
    """How a link's facets are put together (app.py: the search's `Searcher.facets`) - None: none."""
    global _FACETS_OF
    _FACETS_OF = reader


_PUTTING = threading.local()


def facets_of(members: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Its members' {people, sources, tags, from, to} - {} with no way to read them, or none read. Never within
    itself: reading a member may read the links again."""
    if _FACETS_OF is None or not members or getattr(_PUTTING, "on", False):
        return {}
    _PUTTING.on = True
    try:
        said = _FACETS_OF(list(members))
    except Exception:
        log.debug("a link's facets could not be put together", exc_info=True)
        return {}
    finally:
        _PUTTING.on = False
    return said if isinstance(said, dict) else {}


def _link_said(link: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not link:
        return None
    return {"title": link.get("title"), "description": link.get("description"), "members": link.get("members") or []}


class Preview:
    """WHAT A SEARCH WOULD FIND WITH CHANGES NOT MADE (the search shortening's try_search; the user, 2026-12-14): the
    store's words with those proposed over them, its links with those proposed (a proposed one with no id is new; one
    named in `gone` is away). Read-only; on the one thread that tries (`preview`)."""

    def __init__(self, base: Optional[Overlays], overlays: Sequence[Dict[str, Any]] = (),
                 links: Sequence[Dict[str, Any]] = (), gone: Sequence[str] = ()) -> None:
        self.base = base
        self._over: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for one in overlays or []:
            if not isinstance(one, dict):
                continue
            key = (str(one.get("type") or ""), str(one.get("id") or ""))
            if not key[0] or not key[1]:
                continue
            mine = base.get(*key) if base is not None else {}
            for field in FIELDS:
                if field in (one.get("fields") or {}):
                    value = " ".join(str(one["fields"].get(field) or "").split())[:FIELD_CHARS[field]]
                    if value:
                        mine[field] = value
                    else:
                        mine.pop(field, None)
            self._over[key] = {"type": key[0], "id": key[1], "doc": str(one.get("doc") or ""), "fields": mine}
        self._links = [one for one in (base.links() if base is not None else []) if one["id"] not in set(gone or ())]
        for place, one in enumerate(links or []):
            if not isinstance(one, dict):
                continue
            ident = str(one.get("id") or "") or f"link_tried{place + 1}"
            self._links = [two for two in self._links if two["id"] != ident]
            members = [m for m in one.get("members") or [] if isinstance(m, dict)]
            self._links.append({"id": ident, "title": str(one.get("title") or ""),
                                "description": str(one.get("description") or ""), "members": members,
                                "at": _now(), "made_at": _now(), "why": "", "facets": facets_of(members)})

    def _all(self) -> Dict[Tuple[str, str], Dict[str, Any]]:
        out = {key: dict(one) for key, one in (self.base._all().items() if self.base is not None else [])}
        out.update(self._over)
        return {key: one for key, one in out.items() if one.get("fields")}

    def get(self, kind: str, ident: str) -> Dict[str, str]:
        one = self._all().get((str(kind), str(ident)))
        return dict(one["fields"]) if one else {}

    def of_type(self, kind: str) -> Dict[str, Dict[str, str]]:
        return {ident: dict(one["fields"]) for (each, ident), one in self._all().items() if each == kind}

    def by_doc(self) -> Dict[str, Dict[str, str]]:
        return {(one["doc"] or one["id"]): dict(one["fields"]) for one in self._all().values()}

    def links(self) -> List[Dict[str, Any]]:
        return [dict(one, members=list(one["members"])) for one in self._links]


# -- the store in use ---------------------------------------------------------------------------------------------------
_CURRENT: Optional[Overlays] = None
_LOCAL = threading.local()


def use(store: Optional[Overlays]) -> None:
    global _CURRENT
    _CURRENT = store


def current() -> Optional[Overlays]:
    return _CURRENT


def _store() -> Any:
    return getattr(_LOCAL, "preview", None) or _CURRENT


class preview:
    """`with preview(Preview(...)):` - on this thread alone, searches see the changes tried."""

    def __init__(self, store: Preview) -> None:
        self.store = store

    def __enter__(self) -> Preview:
        _LOCAL.preview = self.store
        return self.store

    def __exit__(self, *_: Any) -> None:
        _LOCAL.preview = None


def links_now(db: Any) -> List[Dict[str, Any]]:
    """The links as the search sees them now (a preview's on its thread) - read from their table with no store."""
    store = _store()
    if store is not None:
        try:
            return store.links()
        except Exception:
            log.debug("the links could not be read", exc_info=True)
            return []
    rows = []
    try:
        rows = db.query("SELECT id, title, description, members, at, made_at, facets FROM search_links")
    except Exception:
        log.debug("the links could not be read", exc_info=True)
    return [_read_link(dict(row)) for row in rows]


def get(kind: str, ident: str) -> Dict[str, str]:
    """An entity's words for the search - {} with none, or no store."""
    store = _store()
    if store is None:
        return {}
    try:
        return store.get(kind, ident)
    except Exception:
        log.debug("the search's own words could not be read", exc_info=True)
        return {}


def of_type(kind: str) -> Dict[str, Dict[str, str]]:
    store = _store()
    if store is None:
        return {}
    try:
        return store.of_type(kind)
    except Exception:
        log.debug("the search's own words could not be read", exc_info=True)
        return {}


def by_doc() -> Dict[str, Dict[str, str]]:
    store = _store()
    if store is None:
        return {}
    try:
        return store.by_doc()
    except Exception:
        log.debug("the search's own words could not be read", exc_info=True)
        return {}


def searched(kind: str, ident: str, own: Dict[str, Any], title: str = "title") -> Dict[str, Any]:
    """The fields of one entity a search matches - its own with what was written for it (`apply`)."""
    return apply(own, get(kind, ident), title=title)


def ids_with(kind: str, field: str, value: str) -> List[str]:
    """The entities of a type whose written field is this value (a category asked for: list_items' type)."""
    wanted = " ".join(str(value or "").split()).casefold()
    if not wanted:
        return []
    return [ident for ident, fields in of_type(kind).items()
            if " ".join(str(fields.get(field) or "").split()).casefold() == wanted]


__all__ = ["FIELDS", "Overlays", "Preview", "preview", "apply", "use", "current", "get", "of_type", "by_doc", "searched",
           "ids_with", "links_now"]
