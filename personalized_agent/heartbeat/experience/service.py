"""The experience, as one service: kept up after each state round, built
on request, drawn for the panel, and searched for a step of work."""

from __future__ import annotations

import re
import logging
import threading
from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional

from .natures import NatureSorter, kind_of, kinds_of
from .patterns import PatternBuilder, nature_records
from .store import NATURE_KINDS, ExperienceStore, LIVE

#: The Build now test's scope: its stages, natures and patterns, kept apart.
BUILD = "build"


def scoped_key(scope: str, name: str) -> str:
    """A setting a scope keeps: the live experience's under its own name, the
    Build now test's with the scope in it - asked here by everything that
    reads one, so they cannot disagree about where it is."""
    if scope == LIVE:
        return name
    return name.replace("experience_", f"experience_{scope}_", 1)


log = logging.getLogger(__name__)

#: The most of a nature's examples sent when it is opened - all of them, as
#: a nature has so far been seen in one to a few; the total is said with it.
EXAMPLES_SHOWN = 200


def _locations(references: List[Any]) -> List[Dict[str, str]]:
    """Where a case can be opened - each place once, as text."""
    out: Dict[str, Dict[str, str]] = {}
    for one in references:
        if not isinstance(one, dict):
            continue
        where = str(one.get("location") or "").strip()
        if not where:
            continue
        said = {"location": where[:600], "what": str(one.get("what") or "")[:300],
                "kind": str(one.get("kind") or ""), "access": str(one.get("access") or "")}
        if where in out:
            # The same place named twice: what the first left blank, the
            # second may say.
            out[where].update({k: v for k, v in said.items() if v and not out[where][k]})
        else:
            out[where] = said
    return list(out.values())[:24]


class Experience:
    """Stage graphs, patterns and principles, and the search across them."""

    def __init__(self, db: Any, config: Any, states: Any, library: Any,
                 embedder: Any, models: Any, scope: str = LIVE) -> None:
        self.db = db
        self.config = config
        #: The one pool everything side by side takes its places in
        #: (common/pool.py); none, as many as `room` allows of its own.
        self.pool: Any = None
        self.states = states
        self.library = library
        self.embedder = embedder
        self.models = models
        # WHERE IT WRITES: the live experience the live tables, a test its own scope.
        self.scope = scope
        self.store = ExperienceStore(db, scope)
        # (The projects the user made of their folders went - their descriptions kept once at the start, and how
        # each was being processed - the user, 2026-12-15: "你检查一下能不能删": none was left, no page made one.)
        self._building = threading.Lock()
        self.progress: Dict[str, Any] = {"running": False}
        # How many may go at once - given by the state heartbeat, which owns it (common/room.py). (One writer at a
        # time per project, _unit_held and its locks, went - nothing held one, 2026-12-15: "删掉吧，work 运行也别读这个了".)
        self.room: Any = None

    # -- the parts -----------------------------------------------------------
    # (stages_writer, backfill_materials and repin_references - a stage writer with materials, and the past states
    # and stages given materials and references ONCE - went: nothing called them, 2026-12-15: "删掉吧，work 运行也别读这个了".
    # And on_spent and _spent, what a part of a round cost: only the
    # merging of natures told it, and nothing was told.)

    def language(self) -> str:
        """The user's display language, by name - what a run of Work writes
        for the user to read. (The stages, cards and natures learned are in
        English.)"""
        from ...common.languages import display_language, name_of
        return name_of(display_language(self.config))

    # -- workspaces ------------------------------------------------------------
    def _units(self) -> List[Dict[str, Any]]:
        """Every unit: the projects made for the agents. (The projects and tasks of the old task grouping went
        with it - the user, 2026-12-15: "删掉可以的"; and the projects the user made of their folders, with their
        adding, reading and processing - "你检查一下能不能删", after "我现在没有work 页面了，删掉": none was left.)"""
        return self.work_units()

    def _shown_units(self) -> List[Dict[str, Any]]:
        """Every unit the panel shows: the projects made for the agents, but one the user removed. (The learned
        projects and tasks of the old task grouping went with it, and the folders the user added, 2026-12-15.)"""
        removed = self.removed()
        return [unit for unit in self._units() if unit["id"] not in removed]

    def work_units(self) -> List[Dict[str, Any]]:
        """The projects the user made for the agents to work on. Never read
        for stages - nothing of the user's is in them."""
        return [{"id": one["unit_id"], "kind": "new project",
                 "name": one.get("name") or "a new project", "why": "",
                 "status": "", "tasks": [], "workspace": "",
                 # (Its description - always empty once nothing wrote one - went, 2026-12-15: "删掉吧，work 运行也别读这个了".)
                 # Handed over by the user: listed under Delegated work.
                 "delegated": bool((one.get("summary") or {}).get("delegated"))}
                for one in self.store.workspaces(origin="work")]

    # (A folder the user added or made a project of - add_directory, create_project, process_project and its
    # thread, the folder's reading pass and its cutoff, the natures written from those stages - went, 2026-12-15:
    # "你检查一下能不能删", after "我现在没有work 页面了，删掉". The tables are left as they are.)

    def patterns_builder(self, going=None, kind: str = "work") -> PatternBuilder:
        return PatternBuilder(self.db, self.library, self.embedder,
                              self.models, self.scope, going=going, kind=kind)

    def sorter(self, builder: Optional[PatternBuilder] = None) -> NatureSorter:
        builder = builder or self.patterns_builder()
        return NatureSorter(self.db, self.models, self.scope,
                            lambda prompt, items, tokens: builder._ask(
                                prompt, items, tokens=tokens))

    # (retriever() - past stages and the rules they lead to, found for a step of work (retrieve.py) - went: no run
    # was given it since 2026-10-21, and the debugger's "Try the retrieval" went with it, 2026-12-16: "都删掉".)

    # -- built on request ---------------------------------------------------------
    # -- Build now: the test ------------------------------------------------------


    #: The projects the user removed, by id: never shown, learned or
    #: updated again - the record of them is gone with them.
    REMOVED_KEY = "experience_removed_units"

    def removed(self) -> Dict[str, Dict[str, Any]]:
        said = self.config.get(self.REMOVED_KEY) or {}
        return dict(said) if isinstance(said, dict) else {}

    def remove_unit(self, unit_id: str) -> Dict[str, Any]:
        """REMOVE A PROJECT, as the user asked (after confirming on the
        page): it is not listed, and its folders are not read for learning
        again. NOTHING IS DELETED (the user, 2026-10-22): its stages and
        cards are the old learning, kept as a backup though no longer used,
        and what the new learning took from it stays."""
        unit = next((u for u in self._shown_units() if u["id"] == unit_id), None)
        if unit is None:
            return {"error": "no such project"}
        removed = self.removed()
        removed[unit_id] = {"name": unit.get("name", ""), "kind": unit.get("kind", ""),
                            "at": datetime.now(timezone.utc).isoformat()}
        self.config.set(self.REMOVED_KEY, removed, internal=True)
        return {"removed": unit_id}


    # -- for the panel ---------------------------------------------------------------
    # (The old Work page's list of projects with their learning, each project's graph, every graph in one picture
    # and the counts beside them - units, learning_of, graph, all_graphs, cards_of, status - went with that page and
    # its routes, 2026-12-15: "我现在没有work 页面了，删掉"; "你检查一下能不能删".)
    def unit(self, unit_id: str) -> Optional[Dict[str, Any]]:
        """One unit, as a run is told about it."""
        found = next((u for u in self._units() if u["id"] == unit_id), None)
        if found is None:
            return None
        return {k: v for k, v in found.items() if k != "tasks"}

    def full_unit(self, unit_id: str) -> Optional[Dict[str, Any]]:
        """One unit with its tasks (none now) - what its tree is read through."""
        return next((u for u in self._units() if u["id"] == unit_id), None)

    # (stage_detail and _with_natures - a stage's natures and what it is found by, for a card's branch no view
    # takes - went with their route, 2026-12-16: "删".)

    def nature(self, record_id: str) -> Optional[Dict[str, Any]]:
        """One nature, whole, for when it is clicked: what it says, its
        example and where that can be opened, the pattern it was grouped
        into and the principle above it - each with when it was last
        active. (The lessons it is attached to, for a section no page
        shows, went, 2026-12-16: "删".)"""
        from .stage_natures import example_of
        from .patterns import folder_records
        # The nature folder is the first the library looks in, so a record
        # found there is the one `get` would return - from the kept reading
        # (patterns.folder_records), not by opening the 5,000 files of every
        # folder one by one: six seconds a click, measured.
        natures = folder_records(self.library, "user_nature")
        record = next((one for one in natures if one.id == record_id), None)
        if record is None:
            record = self.library.get(record_id)
        if record is None:
            return None
        pattern = next((p for p in self.store.patterns("pattern")
                        if record_id in p["members"]), None)
        principle = next((p for p in self.store.patterns("principle")
                          if pattern is not None and pattern["id"] in p["members"]), None)
        meta = getattr(record, "metadata", None) or {}

        def brief(row: Optional[Dict[str, Any]]) -> Dict[str, Any]:
            return {} if row is None else {
                "id": row["id"], "statement": row["statement"],
                "last_active": str(row.get("last_active") or ""),
                "support": row["support"]}

        examples = self.nature_examples(record)
        titles = {one.id: one.title for one in natures}

        def named(one: str) -> Dict[str, str]:
            return {"id": one, "title": titles.get(one, "")}

        from .stage_natures import history_of
        def merged_names(entry: Dict[str, Any]) -> List[Dict[str, str]]:
            # A merged nature's file is gone; its history keeps it whole, so
            # its title is read from there.
            kept = {str(m.get("id")): str(m.get("title") or "")
                    for m in entry.get("merged") or [] if isinstance(m, dict)}
            return [{"id": one, "title": titles.get(one) or kept.get(str(one), "")}
                    for one in entry.get("merged_from") or []]

        history = [dict(one, merged_from=merged_names(one),
                        split_from=named(one["split_from"]) if one.get("split_from") else {})
                   for one in history_of(record)]
        return {"id": record.id, "title": record.title,
                "summary": record.summary or "", "body": record.body or "",
                "kind": self.store.nature_kinds().get(record_id, ""),
                "aspect": str(meta.get("aspect") or ""),
                "source": record.source, "example": example_of(record),
                "written_by": str(meta.get("written_by") or ""),
                "created_at": record.created_at.isoformat()
                if hasattr(record.created_at, "isoformat") else str(record.created_at),
                "updated_at": record.updated_at.isoformat()
                if hasattr(record.updated_at, "isoformat") else str(record.updated_at or ""),
                "pattern": brief(pattern), "principle": brief(principle),
                # EVERY CASE IT WAS SEEN IN, newest first: each lesson it was
                # learned from or linked to, and each state linked to it.
                "examples": examples[:EXAMPLES_SHOWN],
                "examples_total": len(examples),
                # What it said before, newest first - [] when never rewritten.
                "history": history}

    # (merge_same_natures - natures of one trait merged into one, nature_merge - went with its two routes, no page
    # calling them, 2026-12-15: "删掉吧，work 运行也别读这个了".)

    def nature_examples(self, record: Any) -> List[Dict[str, Any]]:
        """Every case a nature was seen in, newest first.

        A case is each lesson (stage) it rests on - the ones its record
        names (metadata.stages) and the ones linked to it (stage_natures) -
        and each state linked to it (nature_links, from before natures were
        written from lessons). Each says what was done, in which project and
        task, when, what came of it, and where it can be opened. The cases
        the record itself keeps (metadata.examples - the user's own words, a
        short label and every place it touched) go with the lessons they
        were seen in; one kept with no lesson is a case of its own."""
        from .stage_natures import examples_of, stages_of
        kept = examples_of(record)
        by_stage: Dict[str, Dict[str, Any]] = {}
        loose: List[Dict[str, Any]] = []
        for one in kept:
            stage_id = str(one.get("stage") or "")
            if not stage_id:
                loose.append(one)
                continue
            mine = by_stage.setdefault(stage_id, {"said": "", "what": "",
                                                  "references": [], "at": ""})
            # Two cases from one lesson are shown as one, with both their
            # words and every place.
            mine["said"] = "\n".join(filter(None, [mine["said"], str(one.get("said") or "")]))
            mine["what"] = mine["what"] or str(one.get("what") or "")
            mine["references"] += list(one.get("references") or [])
            mine["at"] = mine["at"] or str(one.get("at") or "")
        named = stages_of(record)
        linked = [row["stage_id"] for row in self.db.query(
            "SELECT stage_id FROM stage_natures WHERE record_id = ?", (record.id,))]
        ids = list(dict.fromkeys(named + linked + list(by_stage)))
        rows: Dict[str, Dict[str, Any]] = {}
        for start in range(0, len(ids), 400):
            chunk = ids[start:start + 400]
            holes = ", ".join("?" for _ in chunk)
            for row in self.db.query(f"SELECT * FROM experience_stages WHERE id IN "
                                     f"({holes})", tuple(chunk)):
                rows[row["id"]] = self.store._stage(row)
        cards: Dict[str, Dict[str, Any]] = {}
        card_ids = [s["card_id"] for s in rows.values() if s.get("card_id")]
        for start in range(0, len(card_ids), 400):
            chunk = card_ids[start:start + 400]
            holes = ", ".join("?" for _ in chunk)
            for row in self.db.query(f"SELECT id, title, statement FROM "
                                     f"experience_cards WHERE id IN ({holes})",
                                     tuple(chunk)):
                cards[row["id"]] = dict(row)
        # (Which task and project each was in went with the old task grouping, 2026-12-15: none is named.)
        units: Dict[str, Dict[str, str]] = {}
        out: List[Dict[str, Any]] = []
        for stage_id in ids:
            stage = rows.get(stage_id)
            mine = by_stage.get(stage_id) or {}
            if stage is None:
                out.append({"source": "stage", "id": stage_id, "missing": True,
                            "title": "", "what": str(mine.get("what") or ""),
                            "said": str(mine.get("said") or ""),
                            "label": str(mine.get("what") or ""),
                            "summary": "", "kind": "", "project": "", "task": "",
                            "task_id": "", "began": str(mine.get("at") or ""),
                            "ended": "", "deliverable": "", "own_example": bool(mine),
                            "locations": _locations(mine.get("references") or [])})
                continue
            work = stage.get("work") or {}
            decision = work.get("decision") or {}
            output = work.get("output") or {}
            deliverable = stage.get("deliverable") or {}
            card = cards.get(stage.get("card_id") or "") or {}
            summary = str(stage.get("summary") or "")
            title = (card.get("title") or decision.get("about")
                     or re.split(r"(?<=[.!?。])\s", summary, maxsplit=1)[0])
            unit = units.get(stage["task_id"], {})
            out.append({
                "source": "stage", "id": stage_id, "missing": False,
                "kind": stage.get("kind") or "", "medium": stage.get("medium") or "",
                "title": str(title or "")[:240],
                "what": str(mine.get("what") or output.get("what")
                            or decision.get("chose") or "")[:800],
                # The user's own words in this case, and its short label.
                "said": str(mine.get("said") or ""),
                "label": str(mine.get("what") or ""),
                "summary": summary[:1200],
                "verdict": str((stage.get("evaluation") or {}).get("verdict") or ""),
                "project": unit.get("project", ""), "task": unit.get("task", ""),
                "task_id": stage["task_id"],
                "began": stage.get("began") or "", "ended": stage.get("ended") or "",
                "deliverable": str(deliverable.get("excerpt") or "")[:400]
                if isinstance(deliverable, dict) else "",
                "own_example": bool(mine),
                "locations": _locations(
                    list(mine.get("references") or [])
                    + list(work.get("references") or [])
                    + list((deliverable.get("references") or [])
                           if isinstance(deliverable, dict) else []))})
        # States linked to it - natures written before lessons were.
        states = [row["state_id"] for row in self.db.query(
            "SELECT state_id FROM nature_links WHERE record_id = ?", (record.id,))]
        for start in range(0, len(states), 400):
            chunk = states[start:start + 400]
            holes = ", ".join("?" for _ in chunk)
            try:
                found = self.db.query(f"SELECT id, title, detail, task_id, starts_at, "
                                      f"ends_at FROM states WHERE id IN ({holes})",
                                      tuple(chunk))
            except Exception:                 # pragma: no cover - an older database
                found = []
            for row in found:
                unit = units.get(str(row["task_id"] or ""), {})
                out.append({"source": "state", "id": row["id"], "missing": False,
                            "kind": "state", "title": str(row["title"] or "")[:240],
                            "what": "", "said": "", "label": "",
                            "summary": str(row["detail"] or "")[:1200],
                            "project": unit.get("project", ""),
                            "task": unit.get("task", ""),
                            "task_id": str(row["task_id"] or ""),
                            "began": str(row["starts_at"] or ""),
                            "ended": str(row["ends_at"] or ""), "deliverable": "",
                            "own_example": False, "locations": []})
        # A case kept with no lesson - a record with no stage - is still one.
        written = record.created_at
        for number, one in enumerate(loose):
            out.append({"source": "record",
                        "id": record.id if not number else f"{record.id}#{number}",
                        "missing": False, "kind": "", "title": "",
                        "what": str(one.get("what") or ""),
                        "said": str(one.get("said") or ""),
                        "label": str(one.get("what") or ""),
                        "summary": "", "project": str(one.get("project") or ""),
                        "task": str(one.get("task") or ""), "task_id": "",
                        "began": str(one.get("at") or "") or (
                            written.isoformat() if hasattr(written, "isoformat")
                            else str(written)),
                        "ended": "", "deliverable": "", "own_example": True,
                        "locations": _locations(one.get("references") or [])})
        out.sort(key=lambda one: str(one.get("ended") or one.get("began") or ""),
                 reverse=True)
        return out

    def pattern_tree(self) -> Dict[str, Any]:
        """The patterns and principles of each kind of nature, apart - read
        at most once a minute: the overview asks on every refresh, and the
        records are files."""
        held = getattr(self, "_pattern_tree", None)
        if held and time.time() - held[0] < 60:
            return held[1]
        said = self._pattern_tree_now()
        self._pattern_tree = (time.time(), said)
        return said

    def _pattern_tree_now(self) -> Dict[str, Any]:
        records = {r.id: r for r in nature_records(self.library)}
        kinds = self.store.nature_kinds()

        from .stage_natures import examples_of

        def pattern_row(p):
            return {**p, "members": [
                {"id": one, "title": records[one].title,
                 "written_by": (records[one].metadata or {}).get("written_by", ""),
                 # How many real cases it was seen in, for its row.
                 "examples": len(examples_of(records[one]))}
                for one in p["members"] if one in records]}

        stretches = self.store.active_stretches(self.library)

        def tree(kind: str) -> Dict[str, Any]:
            principles = [dict(pr, stretches=stretches.get(pr["id"], []))
                          for pr in self.store.patterns("principle", kind=kind)]
            patterns = {p["id"]: p for p in self.store.patterns("pattern",
                                                                 kind=kind)}
            placed = {one for pr in principles for one in pr["members"]}
            return {"kind": kind,
                    "records": sum(1 for r in records.values()
                                   if ((kind in kinds_of(r, kinds)) if kind
                                       else not kind_of(r, kinds))),
                    "principles": [{**pr, "patterns": [
                        pattern_row(patterns[one]) for one in pr["members"]
                        if one in patterns]} for pr in principles],
                    "unplaced": [pattern_row(p) for key, p in patterns.items()
                                 if key not in placed]}

        out = [tree(kind) for kind in NATURE_KINDS]
        if self.store.patterns(kind=""):
            out.append(tree(""))         # built before there were kinds
        return {"kinds": out, "records": len(records),
                "unsorted": sum(1 for r in records.values()
                                if not kind_of(r, kinds)),
                "links": self.store.link_count()}
