"""THE GROUPING THE SCENES ARE WRITTEN FROM (trial F, 2026-12-19/20: the user, "states+raw ... per-relation layers, random
floor + disparity filter"; daily only, no 2/4/6h). Nothing here calls a model.

THE RECORDS: the search index's screen events, chats, WeChat and Society letters (agent/search/index.py), the states,
the calendar's reminders (at their own time, joined by no time or source layer), and the scenes the reflection wrote
before (kind "E", their members as their links).

SIX LAYERS, each its own graph (`build`):
- text: likeness of words (TF-IDF of character 2-3 grams, 256 dimensions), every pair over the floor of random pairs of
  the same kinds (99%), weighed by how far over it, then the disparity filter (alpha 0.2); the same words kept once;
- time: one after another within 15 minutes; a state to the records inside its span;
- source: the same source one after another within two hours, weaker with the gap; the same app at the same moment;
- belong: a state and its materials, a scene and its members, a reminder and its sources;
- person, thing: states of the same person / matter chained in time.
Each layer's communities (Louvain - igraph's, as fast as networkx's is slow: the user, 2026-12-20, bench_igraph). A pair
of records is scored by the layers they share a community in (`features`: the rarer the community, the more), the
layers weighed alike, each by its spread over the pairs the agent used together; the pairs over the floor of random
pairs (99%) make one graph whose communities, at Louvain's second level, are the groups (`combine`). A group 80% the
same as a scene already written is not sent (`jaccard_skip`); the records a task used together that no one search found
together are a group of their own (`couse`).

Ported from the trial's lib_d.py / steps.py; numpy, scikit-learn and igraph are needed (requirements.txt) - without
them the reflection says it cannot group and writes nothing."""

from __future__ import annotations

import bisect
import collections
import json
import logging
import math
import random
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

log = logging.getLogger(__name__)

LAYERS = ("text", "time", "source", "belong", "person", "thing")
#: The six layers weighed alike, the two kinds of pair not at all (trial F's `w`).
WEIGHTS = [1.0] * 6 + [0.0, 0.0]
#: A group as the model is shown it: its most linked records, each cut so; groups a call, characters a call.
MAX_MEMBERS, MAX_CHARS, PER_CALL_CHARS, PER_CALL = 30, 280, 40000, 10
#: More groups than this in a run: only the largest so many are sent (the trial stopped before any call).
MOST_GROUPS = 350
#: Older states offered to a day's grouping: so many days back (the trial's 12-17 run).
OLD_BACK = timedelta(days=12)
#: The weekly grouping: the records of so many days; a group kept only when it spans so many of the user's days.
WEEK_DAYS, WEEK_SPAN_DAYS = 30, 3


def needed() -> str:
    """"" when the grouping can run - else what is missing."""
    missing = []
    for name in ("numpy", "sklearn", "igraph"):
        try:
            __import__(name)
        except Exception:
            missing.append({"sklearn": "scikit-learn"}.get(name, name))
    return ", ".join(missing)


def ts(value: Any) -> Optional[datetime]:
    """A kept time as naive UTC - None when it is none."""
    try:
        found = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if found.tzinfo is None:
        found = found.replace(tzinfo=timezone.utc)
    return found.astimezone(timezone.utc).replace(tzinfo=None)


def local(t: Optional[datetime], fmt: str = "%a %m-%d %H:%M") -> str:
    """A naive UTC time on the user's own clock."""
    if t is None:
        return "?"
    return t.replace(tzinfo=timezone.utc).astimezone().strftime(fmt)


def local_day(t: datetime) -> Any:
    """The user's day a moment is in - a day from 06:00 to 06:00 on their clock."""
    return (t.replace(tzinfo=timezone.utc).astimezone() - timedelta(hours=6)).date()


def flat(s: Any, n: int = MAX_CHARS) -> str:
    s = " ".join(str(s or "").split())
    return s[:n] + ("..." if len(s) > n else "")


def _loads(value: Any) -> Any:
    try:
        return json.loads(value or "null")
    except (TypeError, ValueError):
        return None


class Records:
    """The records of a span, their links and the scenes of before - what one grouping reads (the trial's lib_d)."""

    def __init__(self, db: Any, index_path: Any, since: datetime, until: datetime, records_since: datetime,
                 scenes: Sequence[Dict[str, Any]] = ()) -> None:
        self.node: Dict[str, Dict[str, Any]] = {}
        self.ent_members: Dict[str, List[str]] = {}
        self.ent_info: Dict[str, Dict[str, Any]] = {}
        s_iso, r_iso, u_iso = (x.strftime("%Y-%m-%dT%H:%M:%S") for x in (since, records_since, until))
        try:
            ix = sqlite3.connect(f"file:{index_path}?mode=ro", uri=True, timeout=30)
        except sqlite3.Error:
            ix = None
        if ix is not None:
            try:
                for doc_id, kind, at, source, text in ix.execute(
                        "SELECT m.doc_id, m.kind, m.at, m.source, d.text FROM meta m JOIN docs d ON d.rowid = m.row "
                        "WHERE m.kind IN ('event','wechat','chat','society') AND m.at >= ? AND m.at < ?",
                        (r_iso, u_iso)):
                    text = text or ""
                    self.node[doc_id] = dict(kind="R", sub=kind, at=ts(at), end=None, source=source or "",
                                             text=text[:1500], title=text[:160])
            except sqlite3.Error:
                log.warning("reflection: the search index could not be read", exc_info=True)
            finally:
                ix.close()
        for r in db.query("SELECT id, title, detail, starts_at, ends_at FROM states WHERE starts_at >= ? "
                          "AND starts_at < ? AND title NOT LIKE 'Scheduled:%'", (s_iso, u_iso)):
            a = ts(r["starts_at"])
            self.node[r["id"]] = dict(kind="S", sub="state", at=a, end=ts(r["ends_at"]) or a, source="state",
                                      text=f"{r['title'] or ''} {r['detail'] or ''}"[:1500], title=r["title"] or "")
        # A SCHEDULE ENTRY OR REMINDER STANDS AT ITS OWN TIME (when it happens), not when it was listed; it joins no
        # time or source layer - only text, belonging and the people / things of what it came from.
        self.reminder_sources: Dict[str, List[str]] = {}
        for r in db.query("SELECT id, title, description, created_at, scheduled_at, metadata FROM scheduled_tasks "
                          "WHERE created_at >= ? OR scheduled_at >= ?", (s_iso, s_iso)):
            meta = _loads(r["metadata"])
            meta = meta if isinstance(meta, dict) else {}
            self.node[r["id"]] = dict(kind="R", sub="reminder", at=ts(r["scheduled_at"]) or ts(r["created_at"]),
                                      end=None, listed=ts(r["created_at"]), source="reminder",
                                      text=f"{r['title'] or ''} {r['description'] or ''}"[:1500],
                                      title=r["title"] or "", due=r["scheduled_at"])
            self.reminder_sources[r["id"]] = [s.get("id") if isinstance(s, dict) else s
                                              for s in (meta.get("sources") or []) if s]
        self.node = {k: v for k, v in self.node.items() if v["at"]}
        self.materials: Dict[str, Set[str]] = collections.defaultdict(set)
        for r in db.query("SELECT state_id, event_id FROM state_materials WHERE created_at >= ?", (s_iso,)):
            if r["state_id"] in self.node and r["event_id"] in self.node:
                self.materials[r["state_id"]].add(r["event_id"])
        self.state_people: Dict[str, Set[str]] = collections.defaultdict(set)
        for r in db.query("SELECT person_id, state_id FROM person_matters WHERE at >= ?", (s_iso,)):
            if r["state_id"] in self.node:
                self.state_people[r["state_id"]].add(r["person_id"])
        self.item_state: Dict[str, str] = {}
        self.state_things: Dict[str, Set[str]] = collections.defaultdict(set)
        self.thing_states: Dict[str, Set[str]] = collections.defaultdict(set)
        for r in db.query("SELECT id, state_id, thing_id FROM state_items"):
            self.item_state[r["id"]] = r["state_id"]
            if r["thing_id"] and r["state_id"] in self.node:
                self.state_things[r["state_id"]].add(r["thing_id"])
                self.thing_states[r["thing_id"]].add(r["state_id"])
        self.person_states: Dict[str, Set[str]] = collections.defaultdict(set)
        for s, ps in self.state_people.items():
            for p in ps:
                self.person_states[p].add(s)
        self.names = {r["id"]: r["name"] for r in db.query("SELECT id, name FROM connection_people")}
        self.thing_title = {r["id"]: r["title"] for r in db.query("SELECT id, title FROM things")}
        for one in scenes:
            self.add_scene(one)
        log.info("reflection: records %s", dict(collections.Counter(v["sub"] for v in self.node.values())))

    # -- the scenes written before, as records ------------------------------------------------------------------------
    def add_scene(self, one: Dict[str, Any]) -> None:
        eid, at = one["id"], ts(one.get("made_at"))
        if at is None:
            return
        self.node[eid] = dict(kind="E", sub="entity", at=at, end=None, source="entity",
                              text=f"{one.get('title') or ''} {one.get('insight') or ''}"[:1500],
                              title=one.get("title") or "")
        self.ent_members[eid] = sorted(one.get("members") or [])
        self.ent_info[eid] = dict(one)

    def nodes_of(self, t: Any, i: Any) -> Set[str]:
        if t in ("event", "wechat", "chat", "society", "state", "reminder"):
            return {i} if i in self.node else set()
        if t == "item":
            s = self.item_state.get(i)
            return {s} if s in self.node else set()
        if t == "thing":
            return {s for s in self.thing_states.get(i, ()) if s in self.node}
        if t == "person":
            return {s for s in self.person_states.get(i, ()) if s in self.node}
        return set()

    # -- the six layers --------------------------------------------------------------------------------------------------
    @staticmethod
    def app_key(v: Dict[str, Any]) -> Optional[str]:
        """THE SAME APP AT THE SAME MOMENT: WeChat's messages and its windows one app; a browser's records one page (its
        title). None: no app to tell."""
        s = " ".join(str(v["source"]).split())
        if v["sub"] == "wechat":
            return "weixin"
        if v["sub"] != "event":
            return None
        parts = s.split(" ", 2)
        if len(parts) < 2 or not parts[1].lower().endswith(".exe"):
            return None
        exe = parts[1].lower()
        if exe in ("weixin.exe", "wechat.exe", "wechatappex.exe"):
            return "weixin"
        if exe in ("firefox.exe", "chrome.exe", "msedge.exe"):
            return exe + " " + (parts[2] if len(parts) > 2 else "")
        return exe

    @staticmethod
    def src_key(v: Dict[str, Any]) -> str:
        s = v["source"]
        if v["sub"] in ("chat", "wechat"):
            return " ".join(s.split()[:-1])          # the speaker left out
        return s

    def build(self, ids: Iterable[str], window: Optional[Set[str]] = None) -> Dict[str, Dict[Tuple[str, str], float]]:
        """The six layers over `ids`, each {(a, b): weight}. With `window`, only edges with an end in it."""
        import numpy as np
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer
        node = self.node
        ids = list(ids)
        keep = (lambda a, b: True) if window is None else (lambda a, b: a in window or b in window)
        L: Dict[str, Dict[Tuple[str, str], float]] = {n: {} for n in LAYERS}

        def add(layer: str, a: str, b: str, w: float) -> None:
            if a != b and keep(a, b):
                key = (a, b) if a < b else (b, a)
                L[layer][key] = L[layer].get(key, 0.0) + w
        # text: the same words once - each text one point, its records chained
        same: Dict[str, List[str]] = collections.defaultdict(list)
        for x in sorted(ids, key=lambda x: node[x]["at"]):
            t = " ".join(node[x]["text"].split())
            if t:
                same[t].append(x)
        for xs in same.values():
            for a, b in zip(xs, xs[1:]):
                add("text", a, b, 1.0)
        full_ids = ids
        ids = [xs[0] for xs in same.values()]
        if len(ids) >= 3:
            X = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 3), min_df=2, max_features=100000,
                                sublinear_tf=True).fit_transform([node[x]["text"] for x in ids])
            dims = max(1, min(256, X.shape[1] - 1, len(ids) - 1))
            V = TruncatedSVD(dims, random_state=1).fit_transform(X).astype(np.float32)
            V /= np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
            isS = np.array([node[x]["kind"] in ("S", "E") for x in ids])
            rng = np.random.default_rng(7)
            floor = {}
            for kk, (ma, mb) in {"RR": (~isS, ~isS), "RS": (~isS, isS), "SS": (isS, isS)}.items():
                A, B = np.where(ma)[0], np.where(mb)[0]
                if len(A) == 0 or len(B) == 0:
                    floor[kk] = 1.0
                    continue
                a, b = rng.choice(A, 30000), rng.choice(B, 30000)
                floor[kk] = float(np.quantile((V[a] * V[b]).sum(1), 0.99))
            I_, J_, W_ = [], [], []
            win = None if window is None else np.array([x in window for x in ids])
            for s in range(0, len(ids), 1000):
                S = V[s:s + 1000] @ V.T
                rows = np.arange(s, min(s + 1000, len(ids)))
                th = np.where(isS[rows][:, None] & isS[None, :], floor["SS"],
                              np.where(~isS[rows][:, None] & ~isS[None, :], floor["RR"], floor["RS"]))
                m = (S > th) & (np.arange(len(ids))[None, :] > rows[:, None])
                if win is not None:
                    m &= (win[rows][:, None] | win[None, :])
                r, c = np.nonzero(m)
                I_.append(rows[r]); J_.append(c); W_.append(S[r, c])
            I, J, W = np.concatenate(I_), np.concatenate(J_), np.concatenate(W_)
            # WEIGHT = HOW FAR OVER THE FLOOR (0..1): over the floor the likenesses all sit near 1, and no edge stood
            # out to the disparity filter; measured on the excess it parts them.
            fk = np.where(isS[I] & isS[J], floor["SS"], np.where(~isS[I] & ~isS[J], floor["RR"], floor["RS"]))
            W = (W - fk) / np.maximum(1 - fk, 1e-9)
            n = len(ids)
            st = np.zeros((n, 2)); kt = np.zeros((n, 2))
            np.add.at(st, (I, isS[J].astype(int)), W); np.add.at(kt, (I, isS[J].astype(int)), 1)
            np.add.at(st, (J, isS[I].astype(int)), W); np.add.at(kt, (J, isS[I].astype(int)), 1)

            def alpha(u: Any, other_isS: Any, w: Any) -> Any:
                s_, k_ = st[u, other_isS.astype(int)], kt[u, other_isS.astype(int)]
                p = np.clip(w / np.maximum(s_, 1e-9), 0, 1)
                return np.where(k_ > 1, (1 - p) ** (k_ - 1), 0.0)     # one edge alone is kept
            # alpha 0.2, not 0.05: 0.05 left 58% of the texts with no edge (trial D)
            ok = (alpha(I, isS[J], W) < 0.2) | (alpha(J, isS[I], W) < 0.2)
            for a, b, w in zip(I[ok], J[ok], W[ok]):
                add("text", ids[a], ids[b], float(w))
        ids = full_ids
        # time
        raws = sorted((node[x]["at"], x) for x in ids if node[x]["kind"] == "R" and node[x]["sub"] != "reminder")
        for (ta, a), (tb, b) in zip(raws, raws[1:]):
            if (tb - ta) <= timedelta(minutes=15):
                add("time", a, b, 1.0)
        sts = sorted((node[x]["at"], x) for x in ids if node[x]["kind"] == "S")
        for (ta, a), (tb, b) in zip(sts, sts[1:]):
            if tb - (node[a]["end"] or ta) <= timedelta(minutes=15):
                add("time", a, b, 1.0)
        rt = [t for t, _ in raws]
        for _, s in sts:
            a, b = node[s]["at"], node[s]["end"] or node[s]["at"]
            inside = raws[bisect.bisect_left(rt, a):bisect.bisect_right(rt, b)]
            if not inside:
                continue
            mid, half = a + (b - a) / 2, max((b - a).total_seconds() / 2, 60)
            w = [1 - 0.5 * abs((t - mid).total_seconds()) / half for t, _ in inside]
            tot = sum(w)
            for (t, x), wi in zip(inside, w):
                add("time", s, x, wi / tot)
        # source: the same source one after another, weaker with the gap, within two hours
        last: Dict[str, str] = {}
        for t, x in raws:
            k = self.src_key(node[x])
            if k in last:
                gap = (t - node[last[k]]["at"]).total_seconds() / 60
                if gap <= 120:
                    add("source", last[k], x, math.exp(-gap / 30))
            last[k] = x
        # the same app at the same moment: across kinds of record, within two minutes, one after another
        by_app: Dict[str, List[Tuple[datetime, str]]] = collections.defaultdict(list)
        for t, x in raws:
            k = self.app_key(node[x])
            if k:
                by_app[k].append((t, x))
        for xs in by_app.values():
            for (ta, a), (tb, b) in zip(xs, xs[1:]):
                if (tb - ta).total_seconds() <= 120 and (node[a]["sub"] != node[b]["sub"] or
                                                          self.src_key(node[a]) != self.src_key(node[b])):
                    add("source", a, b, math.exp(-(tb - ta).total_seconds() / 60 / 30))
        # belonging: a state and its materials, a scene and its members, a reminder and its sources (together 1)
        idset = set(ids)
        for s in (x for x in ids if node[x]["kind"] == "S"):
            ms = [m for m in self.materials.get(s, ()) if m in idset]
            for m in ms:
                add("belong", s, m, 1 / len(ms))
        for e_ in (x for x in ids if node[x]["kind"] == "E"):
            ms = [m for m in self.ent_members.get(e_, ()) if m in idset]
            for m in ms:
                add("belong", e_, m, 1 / len(ms))
        for r_ in (x for x in ids if node[x]["sub"] == "reminder"):
            ms = [m for m in self.reminder_sources.get(r_, ()) if m in idset]
            for m in ms:
                add("belong", r_, m, 1 / len(ms))
        # person, thing: states chained in time
        for table, layer in ((self.state_people, "person"), (self.state_things, "thing")):
            by: Dict[str, List[Tuple[datetime, str]]] = collections.defaultdict(list)
            for s in (x for x in ids if node[x]["kind"] == "S"):
                for p in table.get(s, ()):
                    by[p].append((node[s]["at"], s))
            for lst in by.values():
                lst.sort()
                for (_, a), (_, b) in zip(lst, lst[1:]):
                    add(layer, a, b, 1.0)
        log.info("reflection: layers %s", {k: len(v) for k, v in L.items()})
        return L

    # -- the communities, the pairs' scores, the groups --------------------------------------------------------------------
    @staticmethod
    def louvain(edges: Dict[Tuple[str, str], float], level: Optional[int] = None) -> List[Set[str]]:
        """Louvain's communities of a weighted graph (igraph): the best, or those at `level` (0 the finest)."""
        import igraph as ig
        if not edges:
            return []
        names = sorted({x for pair in edges for x in pair})
        at = {n: i for i, n in enumerate(names)}
        g = ig.Graph(n=len(names), edges=[(at[a], at[b]) for a, b in edges])
        g.es["weight"] = [float(w) for w in edges.values()]
        random.seed(1)
        ig.set_random_number_generator(random)
        if level is None:
            parts = [g.community_multilevel(weights="weight")]
        else:
            levels = g.community_multilevel(weights="weight", return_levels=True)
            parts = [levels[min(level, len(levels) - 1)]]
        return [{names[i] for i in cm} for cm in parts[0]]

    def communities(self, L: Dict[str, Dict[Tuple[str, str], float]]) -> Tuple[Dict, Dict, Dict]:
        part: Dict[str, Dict[str, int]] = {}
        size: Dict[str, Dict[int, int]] = {}
        nl: Dict[str, int] = {}
        for k, edges in L.items():
            cs = self.louvain(edges)
            part[k] = {x: i for i, cm in enumerate(cs) for x in cm}
            size[k] = {i: len(cm) for i, cm in enumerate(cs)}
            nl[k] = len(part[k])
        return part, size, nl

    def features(self, part: Dict, size: Dict, nl: Dict, A: Set[str], B: Set[str]) -> List[float]:
        """A, B: sets of records. One value a layer: + for together (rarer, more), -1 when both are in the layer apart,
        0 when either is not in it; then the kind of pair."""
        out = []
        for k in LAYERS:
            p = part[k]
            best, both = 0.0, False
            for a in A:
                if a not in p:
                    continue
                for b in B:
                    if b not in p or a == b:
                        continue
                    both = True
                    if p[a] == p[b]:
                        best = max(best, math.log(nl[k] / size[k][p[a]]))
            out.append(best if best > 0 else (-1.0 if both else 0.0))
        kind = lambda x: "S" if self.node[x]["kind"] == "E" else self.node[x]["kind"]
        kinds = {kind(x) for x in A if x in self.node} | {kind(x) for x in B if x in self.node}
        kk = "SS" if kinds == {"S"} else ("RS" if kinds == {"R", "S"} else "RR")
        out += [1.0 if kk == "RS" else 0.0, 1.0 if kk == "SS" else 0.0]
        return out

    def spread(self, db: Any, part: Dict, size: Dict, nl: Dict) -> Optional[List[float]]:
        """EACH LAYER'S SPREAD over the pairs the agent used together (used_entities, against what its searches showed
        then): what the layers are scaled by (the trial's `fit`, whose weights were then set alike). None: no such pair
        among these records."""
        import numpy as np
        seen_by_task: Dict[str, Set] = collections.defaultdict(set)
        for r in db.query("SELECT task, results FROM search_log"):
            got = {(x.get("type"), x.get("id")) for x in (_loads(r["results"]) or []) if isinstance(x, dict)}
            seen_by_task[r["task"]] |= got
        rows_all = []
        for row in db.query("SELECT id, entities FROM used_entities"):
            used = {(e.get("type"), e.get("id")) for e in (_loads(row["entities"]) or []) if isinstance(e, dict)}
            seen = seen_by_task.get(row["id"], set()) | used
            mapped = {e: self.nodes_of(*e) for e in seen}
            mapped = {e: s for e, s in mapped.items() if s}
            for a in [e for e in used if e in mapped]:
                rows = [self.features(part, size, nl, mapped[a], mapped[c])
                        for c in mapped if c != a and not (mapped[c] & mapped[a])]
                rows_all += rows
        if not rows_all:
            return None
        sd = np.array(rows_all).std(0)
        sd[sd == 0] = 1
        return [float(x) for x in sd]

    @staticmethod
    def edge_pairs(L: Dict[str, Dict[Tuple[str, str], float]]) -> Set[Tuple[str, str]]:
        return {pair for edges in L.values() for pair in edges}

    def combine(self, part: Dict, size: Dict, nl: Dict, window: Set[str], pairs: Set[Tuple[str, str]],
                sd: Sequence[float], floor_from: List[str]) -> List[Tuple[List[str], Dict[str, float]]]:
        """Pairs -> their score -> over the 99% floor of random pairs -> Louvain, its second level."""
        import numpy as np
        w, sd_ = np.array(WEIGHTS), np.array(sd)
        score = lambda a, b: float(np.array(self.features(part, size, nl, {a}, {b})) / sd_ @ w)
        scores = [(a, b, s) for a, b in pairs for s in [score(a, b)] if s > 0]
        rng = random.Random(5)
        rs: List[float] = []
        tries = 0
        while len(rs) < 20000 and tries < 200000 and len(floor_from) > 1:
            tries += 1
            a, b = rng.choice(floor_from), rng.choice(floor_from)
            if a != b and (a in window or b in window):
                rs.append(score(a, b))
        fl = float(np.quantile(rs, 0.99)) if rs else 0.0
        edges = {(a, b): s - fl for a, b, s in scores if s > fl}
        out = []
        for cm in self.louvain(edges, level=1):
            if len(cm) >= 2 and any(x in window for x in cm):
                strength = {x: 0.0 for x in cm}
                for (a, b), s in edges.items():
                    if a in cm and b in cm:
                        strength[a] += s
                        strength[b] += s
                out.append((sorted(cm), strength))
        log.info("reflection: groups %d (pairs %d, over the floor %d)", len(out), len(pairs), len(edges))
        return out

    def expand(self, xs: Iterable[str]) -> Set[str]:
        out: Set[str] = set()
        for x in xs:
            out |= set(self.ent_members.get(x, ())) if self.node.get(x, {}).get("kind") == "E" else {x}
        return out

    def jaccard_skip(self, clusters: List, old_entities: Iterable[str]) -> List:
        """A group whose records (scenes as their members) are 80% the same as a scene's: not sent."""
        olds = [(e, self.expand([e])) for e in old_entities]
        keep = []
        for cm, st in clusters:
            c = self.expand(cm)
            if not any(m and len(c & m) / len(c | m) >= 0.8 for _, m in olds):
                keep.append((cm, st))
        return keep

    @staticmethod
    def couse(db: Any, since: datetime, until: datetime) -> List[Dict[str, Any]]:
        """The records a task used together that no one of its searches found together."""
        calls_by_task: Dict[str, List[Set]] = collections.defaultdict(list)
        for r in db.query("SELECT task, results FROM search_log"):
            calls_by_task[r["task"]].append({(x.get("type"), x.get("id")) for x in (_loads(r["results"]) or [])
                                             if isinstance(x, dict)})
        out = []
        for row in db.query("SELECT id, at, place, entities FROM used_entities ORDER BY at"):
            at = ts(row["at"])
            if at is None or not (since <= at < until):
                continue
            ents = [e for e in (_loads(row["entities"]) or []) if isinstance(e, dict)]
            keyset = {(e.get("type"), e.get("id")) for e in ents}
            if len(keyset) >= 2 and not any(keyset <= got for got in calls_by_task.get(row["id"], [])):
                out.append(dict(task=row["id"], place=row["place"], at=row["at"], entities=ents))
        return out

    # -- the groups as the model sees them ----------------------------------------------------------------------------------
    @staticmethod
    def author(v: Dict[str, Any]) -> str:
        if v["sub"] in ("chat", "wechat", "society"):
            last = (v["source"].split() or [""])[-1]
            return {"user": "the user", "self": "the user", "out": "the user's agent", "assistant": "the agent",
                    "other": "someone else", "in": "someone else"}.get(last, last)
        return ""

    def member_line(self, i: int, x: str) -> str:
        v = self.node[x]
        if v["kind"] == "E":
            e = self.ent_info[x]
            line = (f"m{i} [entity the agent wrote earlier] {local(v['at'])} | {flat(e.get('kind'), 70)}\n"
                    f"    {flat(e.get('title'), 200)} - {flat(e.get('insight') or e.get('description'), 300)}"
                    + (f"\n    evidence: {flat(e.get('evidence'), 300)}" if e.get("evidence") else ""))
            bits = [("people: " + ", ".join(e.get("people") or [])) if e.get("people") else "",
                    ("matters: " + "; ".join(e.get("matters") or [])) if e.get("matters") else ""]
            bits = [b for b in bits if b]
            return line + ("\n    " + " | ".join(bits) if bits else "")
        src = "state" if v["kind"] == "S" else (v["sub"] if v["sub"] != "event" else v["source"][:60])
        who = self.author(v)
        line = f"m{i} [{v['sub']}] {local(v['at'])} | {flat(src, 70)}" + (f" | by {who}" if who else "")
        line += f"\n    {flat(v['text'])}"
        if v["kind"] == "S":
            extra = []
            people = [self.names.get(p, "") for p in self.state_people.get(x, ())]
            things = [self.thing_title.get(t, "") for t in self.state_things.get(x, ())]
            if any(people):
                extra.append("people: " + ", ".join(p for p in people if p))
            if any(things):
                extra.append("matters: " + "; ".join(flat(t, 90) for t in things if t))
            if extra:
                line += "\n    " + " | ".join(extra)
        if v["sub"] == "reminder" and v.get("due"):
            line += f"\n    due {v['due']}"
        return line

    def candidates(self, clusters: List, groups: List[Dict[str, Any]]) -> List[Tuple[str, str, List[Any]]]:
        if len(clusters) > MOST_GROUPS:
            log.info("reflection: %d groups, the largest %d sent", len(clusters), MOST_GROUPS)
            clusters = sorted(clusters, key=lambda c: -len(c[0]))[:MOST_GROUPS]
        cands = []
        for n, (members, strength) in enumerate(clusters, 1):
            top = sorted(members, key=lambda x: -strength.get(x, 0))[:MAX_MEMBERS]
            top.sort(key=lambda x: self.node[x]["at"])
            head = f"### c{n}: a group of {len(members)} records" + (
                f" (the {len(top)} most connected shown)" if len(top) < len(members) else "")
            cands.append((f"c{n}", head + "\n" + "\n".join(self.member_line(i, x) for i, x in enumerate(top, 1)), top))
        for n, g in enumerate(groups, 1):
            lines, ids = [], []
            for i, e in enumerate(g["entities"][:MAX_MEMBERS], 1):
                lines.append(f"m{i} [{e.get('type')}] {flat(e.get('title'), 120)}\n    {flat(e.get('seen'))}")
                ids.append((e.get("type"), e.get("id")))
            cands.append((f"u{n}", f"### u{n}: records the agent USED TOGETHER for one {g['place']} task at "
                                   f"{str(g['at'])[:16]} UTC (no single search found them together)\n" + "\n".join(lines),
                          ids))
        return cands


def batches(cands: List[Tuple[str, str, List[Any]]]) -> List[List[Tuple[str, str, List[Any]]]]:
    """The groups, so many a call."""
    out: List[List[Tuple[str, str, List[Any]]]] = []
    cur: List[Tuple[str, str, List[Any]]] = []
    size = 0
    for c in cands:
        if cur and (size + len(c[1]) > PER_CALL_CHARS or len(cur) >= PER_CALL):
            out.append(cur)
            cur, size = [], 0
        cur.append(c)
        size += len(c[1])
    if cur:
        out.append(cur)
    return out


__all__ = ["Records", "batches", "needed", "ts", "local", "local_day", "flat", "LAYERS", "WEEK_DAYS",
           "WEEK_SPAN_DAYS", "OLD_BACK"]
