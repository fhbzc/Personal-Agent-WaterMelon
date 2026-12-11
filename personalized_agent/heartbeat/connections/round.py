"""THE CONNECTIONS STEP - once a day at the times the user chose (schedule.py), or when they ask (Connections' own
button): the contacts kept easy to find, from what is known of them already. Nothing is looked up on the web (the
user, 2026-11-25: "就做已有信息的maintain就行"); only the people step (people.py) writes who someone is.

In order:

  1. The labels of profiles and the organisations, each written one way ("UCL" and "University College London").
  2. What the contacts know and their tags, each wording filed under a category (the user, 2026-12-04: "connections
     是不是要对knows 做一个grouping, 或者对tag也是" - plan 2, "可以"): only the wordings new since the last round,
     beside the categories made so far - never all of them again. A search by a category finds every wording in it
     (agent/people_ask.py `find_people`). Nothing new, no call.

THE STEP'S OWN md (connections.md - common/step_notes.py "connections"; the user, 2026-12-04: "connections.md想记的是如何
group人"): read by both calls; the grouping's answer may add to it what the round showed worth keeping (`own_edits`).
The chat writes into it too. It is this step's alone - no other step reads it.

The old round's other stages - the user's own changes summarised, the user and their contacts looked up on the web,
their pictures fetched - were taken out on 2026-12-04 (the user: "可以的"), unused since 2026-11-25.
Only a runaway is stopped - `RUNAWAY_CALLS` model calls in a round. Its progress is shown in the panels as a bar.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

from ...models.base import ModelRequest
from ...common.languages import in_english
from .store import ConnectionsStore, now

log = logging.getLogger(__name__)

#: A round that has asked the model this many times is ended: not a budget, a guard against one that never stops.
RUNAWAY_CALLS = 40
#: The round's stages, for the panels' bar.
STAGES = 2
#: At most this many of each kind of name are given to be tidied.
MOST_NAMES = 120
#: The most new wordings filed in one call - the answer names each again, and must not be cut off.
GROUP_BATCH = 400
#: What the round's calls are for: Connections' (common/modules.py).
MODEL_TASK = "connections"

TIDY = """Below are the LABELS the user's public profiles and their contacts' accounts
carry, and the ORGANISATIONS their contacts are at - each with how many use it.
Some may be ONE THING WRITTEN DIFFERENTLY: "UCL" and "University College
London", "Twitter" and "X", "Google" and "Google LLC". Group only those
that mean the same; leave apart what merely looks alike (two universities of
one city, a company and its parent). For each group, the name to keep: the
clearest and most usual one.

LABELS:
{labels}

ORGANISATIONS:
{orgs}

YOUR NOTES (connections.md - how names and people are grouped here; follow them):
{notes}

Return ONLY this JSON object - an empty list when nothing is written twice:
{{"groups": [{{"kind": "label|org", "keep": "the name kept", "same": ["each other name of it"]}}]}}"""

GROUP = """You keep the user's contacts easy to search. A contact may have what they KNOW (fields, skills) and TAGS \
(where they were met or seen, what they are). Many are one thing written differently ("ML", "machine learning", \
"机器学习"), and a search must find them all - so each wording is filed under a CATEGORY: a short, general name in \
English, one to four words, that someone looking for such a person would search for ("machine learning", "visa and \
immigration", "WeChat group").

THE CATEGORIES SO FAR - knows and tags apart, each with how many wordings it holds:
{categories}

THE NEW WORDINGS, NOT FILED YET - each with how many contacts have it:
{new}

File EVERY new wording: under a category already there, named exactly as it is written, whenever one fits; a new \
category only when none does. Neither too broad ("science", "people") nor one category for each wording. A wording in \
another language goes where its meaning does. What they know goes under a knows category, a tag under a tag category.

YOUR NOTES (connections.md - how you grouped before, and the user's word on it; follow them):
{notes}

{own_rule}

Return ONLY this JSON object:
{{"knows": {{"<category>": ["<a new wording, exactly as given>", ...]}}, "tags": {{"<category>": ["...", ...]}}, \
"md_edits": []}}"""


def _days_ago(value: Any) -> Optional[float]:
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - when).total_seconds() / 86400.0


class ConnectionsRound:
    """One round of it at a time, on a thread of its own; its progress for the panels' bar."""

    def __init__(self, store: ConnectionsStore, models: Any, db: Any) -> None:
        self.store = store
        self.models = models
        self.db = db
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._count_lock = threading.RLock()
        self.progress: Dict[str, Any] = {"running": False}
        #: THE STEP'S OWN md (common/step_notes.py "connections"), set by the app - None: none read or written.
        self.notes: Optional[Callable[[], Any]] = None

    # -- starting --------------------------------------------------------------
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, going: Callable[[], bool] = lambda: True) -> bool:
        """A round, on its own thread - False when one is going already."""
        with self._lock:
            if self.running():
                return False
            self.progress = {"running": True, "stage": "starting", "done": 0,
                             "total": STAGES, "started_at": now(), "calls": 0}
            self._thread = threading.Thread(target=self._run, args=(going,),
                                            name="connections-round", daemon=True)
            self._thread.start()
        return True

    def wait(self, timeout: Optional[float] = None) -> None:
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def _stage(self, done: int, stage: str) -> None:
        self.progress.update(done=done, stage=stage)

    def _run(self, going: Callable[[], bool]) -> None:
        try:
            said = self.run(going)
            if said.get("whole"):
                # When it last ran: the clock's next round is due after it (schedule.py).
                from .schedule import LAST_ROUND
                self.store.meta(LAST_ROUND, now())
            self.progress.update(running=False, done=STAGES,
                                 stage="done" if said.get("whole") else "stopped", finished_at=now())
        except Exception as exc:
            log.warning("the connections round failed", exc_info=True)
            self.progress.update(running=False, stage="failed", error=str(exc)[:300], finished_at=now())

    # -- the round ----------------------------------------------------------------
    #: Whether Connections is on (the app sets it from the module's switch; on when nothing says).
    people_on: Callable[[], bool] = staticmethod(lambda: True)

    def run(self, going: Callable[[], bool] = lambda: True) -> Dict[str, Any]:
        """One round (module docstring): "whole" in what it says when it went to its end."""
        used = {"calls": 0, "tokens_in": 0, "tokens_out": 0}
        if not self.people_on():
            return {"skipped": "Connections is off", "used": used}
        self._stage(0, "one spelling for each label and organisation")
        tidied = self._tidy_names(used)
        if not going():
            return {}
        self._stage(1, "what your contacts know and their tags, grouped")
        grouped = self._group(used, going)
        if not going():
            return {}
        return {"whole": True, "used": used, "tidied": tidied, "grouped": grouped}

    def _notes(self) -> Any:
        try:
            return self.notes() if callable(self.notes) else None
        except Exception:
            log.debug("connections.md could not be opened", exc_info=True)
            return None

    def _notes_text(self) -> str:
        notes = self._notes()
        try:
            return str(notes.context() or "").strip() if notes is not None else ""
        except Exception:
            log.debug("connections.md could not be read", exc_info=True)
            return ""

    # -- one spelling for each thing -----------------------------------------------
    def _tidy_names(self, used: Dict[str, int]) -> Dict[str, Any]:
        """THE LABELS OF PROFILES AND THE ORGANISATIONS, each written one way:
        the model is shown every one in use and groups those that are one
        thing written differently ("UCL", "University College London"); each
        group is then written as one - the user's own spelling when one of
        them is theirs - and learned, so it is written so from then on.
        Asked only when the names have changed since they were last tidied."""
        store = self.store
        names = {kind: store.names_in_use(kind)[:MOST_NAMES] for kind in ("label", "org")}
        names["label"] = [one for one in names["label"] if one["count"]]
        if all(len(one) < 2 for one in names.values()):
            return {"skipped": "fewer than two of each"}
        seen = json.dumps({kind: sorted(one["name"] for one in got)
                           for kind, got in names.items()}, ensure_ascii=False, sort_keys=True)
        print_ = hashlib.sha256(seen.encode("utf-8")).hexdigest()
        if store.meta("names_tidied") == print_:
            return {"skipped": "nothing new since they were last tidied"}
        if not self._room(used):
            return {"skipped": "no room left this round"}

        def listed(kind: str) -> str:
            return "\n".join(f"- {one['name']} ({one['count']})" for one in names[kind]) \
                or "(none)"

        response = self._ask([{"role": "user", "content": TIDY.format(
            labels=listed("label"), orgs=listed("org"), notes=self._notes_text() or "None yet.")}], used,
            # Labels are found by, in one language; an organisation keeps its
            # own name, as it writes it.
            language=in_english("each label's one spelling - an organisation keeps its "
                                "own name as it writes it"))
        read = _read(response, wants=("groups",))
        # A FAILED TIDYING MERGES NOTHING, AND IS NOT ASKED AGAIN THE SAME WAY (the user,
        # 2026-11-07): the names as they were are marked seen, and asked about again only when
        # they change; the failure is said.
        if not read.ok:
            log.info("the names were not tidied: %s", read.why_not)
            store.meta("names_tidied", print_)
            return {"failed": read.why_not}
        said = read.data or {}
        merged = []
        for group in said.get("groups") or []:
            if not isinstance(group, dict) or group.get("kind") not in ("label", "org"):
                continue
            kind = group["kind"]
            known = {one["name"]: one for one in names[kind]}
            members = [str(one) for one in group.get("same") or [] if str(one) in known]
            keep = str(group.get("keep") or "").strip()
            if keep in known and keep not in members:
                members.append(keep)
            if len(members) < 2 or not keep:
                continue
            # The user's own spelling, when one of them is theirs.
            theirs = sorted((one for one in members if known[one]["user"]),
                            key=lambda one: -known[one]["user"])
            if theirs:
                keep = theirs[0]
            changed = store.merge_names(kind, keep, [one for one in members if one != keep])
            merged.append({"kind": kind, "keep": keep,
                           "same": [one for one in members if one != keep], "changed": changed})
        # What was just merged is part of what was seen: the next round
        # looks again only when something new comes.
        after = json.dumps({kind: sorted(one["name"] for one in store.names_in_use(kind)
                                         [:MOST_NAMES] if kind == "org" or one["count"])
                            for kind in ("label", "org")}, ensure_ascii=False, sort_keys=True)
        store.meta("names_tidied", hashlib.sha256(after.encode("utf-8")).hexdigest())
        return {"merged": merged}

    # -- what they know and their tags, under categories ----------------------------
    def _group(self, used: Dict[str, int], going: Callable[[], bool]) -> Dict[str, Any]:
        """THE NEW WORDINGS FILED (module docstring, 2.): each call given the categories so far and at most
        GROUP_BATCH wordings not filed yet - the first round, all there are, a batch at a time; after it, the few new
        ones of a day. Each wording offered once a round: one the answer left out waits for the next round."""
        from ...common.step_notes import OWN_EDITS_RULE, own_edits
        store = self.store
        kinds = {"knows": "knows", "tags": "tag"}
        offered: set = set()
        filed = {"knows": 0, "tags": 0}
        calls = 0
        while going() and self._room(used):
            new = {said: [one for one in store.uncategorised(kind) if (kind, one["name"].casefold()) not in offered]
                   for said, kind in kinds.items()}
            batch: Dict[str, List[Dict[str, Any]]] = {}
            left = GROUP_BATCH
            for said in kinds:
                batch[said] = new[said][:left]
                left -= len(batch[said])
            if not any(batch.values()):
                break
            for said, kind in kinds.items():
                offered.update((kind, one["name"].casefold()) for one in batch[said])

            def categories(kind: str) -> str:
                return "\n".join(f"- {name} ({len(wordings)})"
                                 for name, wordings in store.categories(kind).items()) or "(none yet)"

            def listed(rows: List[Dict[str, Any]]) -> str:
                return "\n".join(f"- {one['name']} ({one['count']})" for one in rows) or "(none)"

            prompt = GROUP.format(
                categories=f"KNOWS:\n{categories('knows')}\n\nTAGS:\n{categories('tag')}",
                new=f"KNOWS:\n{listed(batch['knows'])}\n\nTAGS:\n{listed(batch['tags'])}",
                notes=self._notes_text() or "None yet.", own_rule=OWN_EDITS_RULE)
            response = self._ask([{"role": "user", "content": prompt}], used, max_tokens=12000,
                                 language=in_english("the categories, and your md"))
            calls += 1
            read = _read(response, wants=("knows", "tags"))
            if not read.ok:
                log.info("the contacts' wordings were not grouped: %s", read.why_not)
                break
            answer = read.data or {}
            for said, kind in kinds.items():
                asked = {one["name"].casefold(): one["name"] for one in batch[said]}
                for category, wordings in (answer.get(said) or {}).items() \
                        if isinstance(answer.get(said), dict) else []:
                    for wording in wordings if isinstance(wordings, list) else []:
                        name = asked.get(" ".join(str(wording or "").split()).casefold())
                        if name and store.file_under(kind, name, str(category)):
                            filed[said] += 1
            own_edits(self._notes(), answer.get("md_edits"), "the Connections step")
        if calls:
            log.info("the contacts' wordings grouped in %d call(s): %d knows, %d tags", calls, filed["knows"],
                     filed["tags"])
        return {"calls": calls, **filed}

    def _room(self, used: Dict[str, int]) -> bool:
        """Room for another model call: only a runaway is stopped."""
        return used["calls"] < RUNAWAY_CALLS

    def _ask(self, messages: List[Dict[str, Any]], used: Dict[str, int], language: Any = None,
             max_tokens: int = 6000) -> Any:
        response = self.models.invoke(ModelRequest(
            messages=messages, system="", max_tokens=max_tokens, task=MODEL_TASK, language=language),
            role="primary")
        usage = getattr(response, "usage", None)
        with self._count_lock:
            used["calls"] += 1
            used["tokens_in"] += int(getattr(usage, "input_tokens", 0) or 0) + int(
                getattr(usage, "cached_input_tokens", 0) or 0) + int(
                getattr(usage, "cache_written_tokens", 0) or 0)
            used["tokens_out"] += int(getattr(usage, "output_tokens", 0) or 0)
        self.progress.update(calls=used["calls"])
        return response


class _Said(str):
    """AN ANSWER'S WORDS WITH WHY IT STOPPED (2026-11-07): one cut off at the limit is known."""
    stop_reason = ""


def _said(response: Any) -> "_Said":
    out = _Said(str(getattr(response, "text", "") or ""))
    out.stop_reason = str(getattr(response, "stop_reason", "") or "")
    return out


def _read(said: Any, wants: Sequence[str] = ()) -> Any:
    """An answer read (models/answers.py)."""
    from types import SimpleNamespace
    from ...models import answers
    if not isinstance(said, str):
        said = _said(said)
    return answers.read(SimpleNamespace(text=str(said), stop_reason=getattr(said, "stop_reason", "")),
                        parse=answers.json_of, wants=wants)


__all__ = ["ConnectionsRound", "TIDY", "GROUP", "GROUP_BATCH", "STAGES"]
