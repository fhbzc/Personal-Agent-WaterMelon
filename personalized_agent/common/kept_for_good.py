"""WHAT IS KEPT FOR GOOD (the user, 2026-12-15: "所有用过的都永久保存"; "被搜到且标为used 就续期（或者被reflection改过），
否则就删掉，没有续期"; "所有永久保存都是既在索引里，也是在原始数据里").

The screen's and the browser's raw records - and the application's copy of a coding assistant's talk - go thirty days
from when each was made (the user, 2026-12-15: "要不统一改成30天删除这样好了"), in the database
(raw_activity_keep_days; data_manage/storage/raw_store.py `prune_older_than`) and in the search
(agent/search/index.py `forget_older`) by the one judgement ("都从记录产生算，统一一个判断"); a search finding one keeps
it no longer. Never, in either place, one that is

  * USED: named by a task as a search result that helped it - in the chat, a work, any place (common/used_results.py,
    table used_entities);
  * TOUCHED BY THE REFLECTION: given words of its own for the search (search_overlays), or a member of a link it made
    (search_links) - agent/search/overlay.py;

and a kept record's whole page (long_texts, its "full") stays with it. The user's own deletions and the noise rules
(raw_store `prune_noise`) are not held back by this.

IN THE SEARCH ALONE, A STATE'S MATERIAL (`ids(db, materials=True)`): a record the state step took as what a state
rests on (heartbeat/experience/materials.py, table state_materials) is found by its own words for good (the user,
2026-12-15: "可以的" - about half of what the screen gives). Its raw row still goes: its copy is kept for good in a
file already, and read from there (agent/states/lookups.py `read_events`).

States, the chats with the agent, WeChat and the Agents Society's letters are not raw records here: kept for good
anyway, in the database and in the search (the user: "另外state 什么的都是永久保存的").
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Set

#: Where a record is named as kept, each read as (sql, the column holding it, how its ids are read).
_PLACES = (
    ("SELECT entities FROM used_entities", "entities", "list"),
    ("SELECT id, doc FROM search_overlays", "", "row"),
    ("SELECT members FROM search_links", "members", "list"),
)
#: A state's materials - kept for good in the search alone.
_MATERIALS = ("SELECT DISTINCT event_id AS id FROM state_materials", "", "row")


def _of_list(value: Any) -> Iterable[str]:
    try:
        said = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    return [str(one.get("id") or "") for one in said if isinstance(one, dict)] if isinstance(said, list) else []


def ids(db: Any, materials: bool = False) -> Set[str]:
    """The id of every record kept for good - and, `materials`, of every state's material (the search's). A table not
    made yet names none; any other failure is raised - nothing is let go on a reading that may have missed what is
    kept."""
    out: Set[str] = set()
    for sql, column, how in _PLACES + ((_MATERIALS,) if materials else ()):
        try:
            rows = db.query(sql)
        except Exception as exc:
            if "no such table" in str(exc):
                continue
            raise
        for row in rows:
            if how == "list":
                out.update(_of_list(row.get(column)))
            else:
                out.update((str(row.get("id") or ""), str(row.get("doc") or "")))
    out.discard("")
    return out


__all__ = ["ids"]
