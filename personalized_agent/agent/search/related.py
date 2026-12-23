"""RECORDS PICKED BY CODE, PUT IN THE PROMPT UNASKED (the user, 2026-12-15: "能不能用代码搜索做一个heuristics的match排序，给3个排
的最高的直接放在prompt里（不需要直接搜索)"; "heuristics 取top 3, 但是要取threashold > 一个阈值的"). Why: asked of something the user's
own record held states about from months before, neither voice of the chat thought to look.

HOW THE CODE PICKS - the one search (index.py `SearchIndex.search`, the things, contacts, items and links read live as
search_context reads them), its words WRITTEN BY THE SMALL MODEL from the message and what came before it
(agent/search/query_words.py, `use_writer`; the user, 2026-12-21: "所有的自动search都用小模型根据context生成" - "再找一下呢"
had matched an unrelated record by its own words), then:

  * RELEVANCE, 0 to 1: a record's score (BM25, common/keyword_rank.py) over the most any record could score for these
    words - each keyword's weight (its rarity, idf) added, times K1 + 1 (a keyword found whole, as often as BM25 counts
    at most). A query of many words matches a smaller share of itself: each place is measured on its own queries.
  * At most MOST (3), the best first, and only those whose relevance is at least THE PLACE'S OWN THRESHOLD
    (THRESHOLDS - none for the chat since its words are written: the model judges what it is given).
  * Not at all for a query of fewer than LEAST_PIECES pieces ("ok", "好的").
  * Never the message itself nor a message of its own conversation (a chat), never a record whose words are the query's
    own (an old "hello" matched a new one at 0.8), and - where the query is the screen (the look, the chat it starts) -
    never the screen's own raw records, which are the screen it is on now seen again (`KINDS`).

WHERE (the user, 2026-12-15: the chat, the minute's look and the chat the agent starts; "这些都不用" for the rest; the
quick voice none since 2026-12-21 - it cannot wait for the words to be written): `PLACES`. Each record goes into the prompt with a ref (common/used_results.py RefBook, as the tool
"heuristic"), so what the model says it used is kept as used - and kept for good (common/kept_for_good.py) - and each
recommendation is a call of the search log of its own, its place, query, threshold and records with their relevance
(the user: "所有读了这个的heuristics 推荐的，也要记录有哪些heuristics 推荐的是used"). (The old reflection's search shortening,
which was told how the code picks and set each place's threshold, was deleted 2026-12-20: the thresholds are these.)

A model is called here only for the words (`use_writer`).
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from ...common import keyword_rank as kr

log = logging.getLogger(__name__)

#: The tool name every recommendation is numbered and logged under (common/used_results.py TOOL_TYPES).
TOOL = "heuristic"
#: At most so many records a place.
MOST = 3
#: A query of fewer pieces than this (common/keyword_rank.py `pieces`) is not looked up at all.
LEAST_PIECES = 3
#: The candidates the search is asked for - the rules may take some away before the threshold.
CANDIDATES = 10
#: What of a record the prompt is given, in characters.
SNIPPET_CHARS = 180

#: THE PLACES, each with its OWN THRESHOLD - measured on its own real queries, read only, against a copy of the index,
#: each query against what was kept before it (2026-12-15; counts and ranges only):
#:  * "chat" - the side chat's full agent (agent/core/agent_core.py, task agent_instruction): the user's message. 50 of
#:    their messages since 2026-11-17 (and 80 earlier the same day): the records that bore on the message mostly
#:    0.28-0.68, the noise mostly below 0.30 - but a short, plain message (a "do it", a "try again") matched noise at
#:    0.35-0.48, which no threshold parts from what bears. 0.30.
#:  NONE SINCE ITS WORDS ARE WRITTEN BY THE SMALL MODEL (2026-12-21): a query of 4-15 keywords matches a smaller share
#:  of itself - what bore on 30 real messages scored 0.03-0.28 - so the best MOST are given, said to be picked by code,
#:  and the model judges them. (The quick voice, "chat_fast", picks none: it waits a second, the words take 1-5.)
#:  (The minute's look picks none any more - the user, 2026-12-20: "好的", to taking it out: 144 records given in 53 of
#:  643 looks and none used, then none in 694 looks at the threshold the reflection had set, 0.78 - the search still
#:  run every minute. The
#:  chat the agent starts picks none either: it searches the user's record itself.)
THRESHOLDS: Dict[str, float] = {"chat": 0.0}
PLACES = tuple(THRESHOLDS)
#: The query of each place cut to so many characters - a screen's words run to thousands: the search would be slow, and
#: a long query matches nothing well.
QUERY_CHARS: Dict[str, int] = {"chat": 600}
#: The kinds of record a place picks from - none named: every kind.
KINDS: Dict[str, Tuple[str, ...]] = {}

#: THE SEARCH THEY ARE PICKED FROM (search/tools.py Searcher - the application's, `use`).
_SEARCHER: Any = None


def use(searcher: Any) -> None:
    """The search the records are picked from (app.py: its Searcher) - None: none picked."""
    global _SEARCHER
    _SEARCHER = searcher
    with _LOCK:
        _RECENT.clear()


def searcher() -> Any:
    """The search in use (`use`) - None when none is."""
    return _SEARCHER


#: WHO WRITES THE WORDS (app.py: agent/search/query_words.py `write` with the application's models): `(what is asked,
#: what came before) -> the query`, "" for nothing to look for. None: the words of what is asked, as they are (no model).
_WRITER: Optional[Callable[[str, str], str]] = None


def use_writer(writer: Optional[Callable[[str, str], str]]) -> None:
    """Who writes the words of a look-up (`_WRITER`)."""
    global _WRITER
    _WRITER = writer
    with _LOCK:
        _RECENT.clear()


def written(asked: str, before: str = "") -> str:
    """THE WORDS FOR WHAT IS ASKED, written (`_WRITER`) - "" for nothing to look for, or none written; without a
    writer, what is asked as it is."""
    asked = str(asked or "").strip()
    if _WRITER is None:
        return asked
    try:
        return str(_WRITER(asked, str(before or "")) or "").strip()
    except Exception:
        log.debug("the words of a look-up could not be written", exc_info=True)
        return ""


def _look_up(asked: str, conversation: str, leave_out: Iterable[str], until: str, kinds: Sequence[str],
             searcher: Any = None, before: str = "") -> Dict[str, Any]:
    """The candidates for what is asked, by the words written for it (`written`) - "why" when none were."""
    query = written(asked, before)
    if not query:
        return {"query": "", "asked": asked, "found": [], "why": "no words to look for"}
    said = candidates(query, conversation, leave_out, until, kinds, searcher=searcher)
    said["asked"] = asked
    return said


def _plain(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


def pieces_of(query: Any) -> List[str]:
    """The pieces the query is matched by (once each)."""
    return sorted({one for keyword in kr.keywords(query) for one in kr.pieces(keyword)})


def ideal(index: Any, query: str) -> float:
    """THE MOST ANY RECORD COULD SCORE FOR THESE WORDS: each keyword's weight (idf over the index's documents) added,
    times K1 + 1."""
    wanted = pieces_of(query)
    if not wanted:
        return 0.0
    df, n, mean = index._corpus(wanted)
    ranker = kr.Ranker(query, lambda one: min(df.get(one, 0), n), n, mean)
    return sum(weight for _keyword, _mine, weight in ranker.parts) * (kr.K1 + 1)


def _own_conversation(found: Dict[str, Any], conversation: str) -> bool:
    """A message of the conversation the query is said in (the index keeps a chat's as "chat <its id> <role>")."""
    if not conversation or found.get("kind") != "chat":
        return False
    parts = str(found.get("source") or "").split()
    return len(parts) >= 2 and parts[1] == conversation


def _whole_text(searcher: Any, found: Dict[str, Any]) -> str:
    """Its words whole, as the search keeps them - its snippet when they cannot be read."""
    try:
        said = searcher.index.read(str(found.get("id") or "")) if getattr(searcher, "index", None) is not None else None
    except Exception:
        said = None
    return str((said or {}).get("text") or found.get("snippet") or "").strip("…")


def candidates(query: str, conversation: str = "", leave_out: Iterable[str] = (), until: str = "",
               kinds: Sequence[str] = (), searcher: Any = None) -> Dict[str, Any]:
    """THE RECORDS THE RULES LEAVE, each with its relevance, the best first - before any place's threshold:
    {"query", "pieces", "found": [...], "ms", "why" (none looked up: why)}."""
    searcher = searcher if searcher is not None else _SEARCHER
    query = str(query or "").strip()
    began = time.perf_counter()
    out: Dict[str, Any] = {"query": query, "pieces": len(pieces_of(query)), "found": []}
    if searcher is None:
        out["why"] = "no search"
        return out
    if out["pieces"] < LEAST_PIECES:
        out["why"] = f"fewer than {LEAST_PIECES} pieces"
        return out
    try:
        # As of `until` (a past message's moment, read again): no link made after it (index.py `as_of`).
        found = searcher.search(query, until=until, kinds=list(kinds), most=CANDIDATES, as_of=until)
        top = ideal(searcher.index, query)
    except Exception:
        log.debug("the related records could not be looked up", exc_info=True)
        out["why"] = "the search failed"
        return out
    left = set(str(one) for one in leave_out if one)
    plain = _plain(query)
    for one in found:
        ident = str(one.get("id") or "")
        if not ident or ident in left or _own_conversation(one, conversation):
            continue
        relevance = round(float(one.get("score") or 0.0) / top, 3) if top else 0.0
        if relevance <= 0:
            continue
        if _plain(_whole_text(searcher, one)) == plain:
            continue
        out["found"].append({"id": ident, "kind": str(one.get("kind") or ""), "at": str(one.get("at") or ""),
                             **({"until": one["until"]} if one.get("until") else {}),
                             "source": str(one.get("source") or "")[:120],
                             "snippet": " ".join(str(one.get("snippet") or "").split())[:SNIPPET_CHARS],
                             "relevance": relevance, "score": one.get("score")})
    out["found"].sort(key=lambda one: -one["relevance"])
    out["ms"] = round((time.perf_counter() - began) * 1000)
    return out


# -- ONE LOOK-UP FOR BOTH VOICES OF THE CHAT: begun as the message comes (`begin`), taken by whichever asks (`pick`) --
#: How long one look-up is kept to be taken again, in seconds; how many at most.
KEPT_SECONDS, KEPT_MOST = 120.0, 24
_LOCK = threading.Lock()
_RECENT: "OrderedDict[Tuple[Any, ...], Dict[str, Any]]" = OrderedDict()


def _key(query: str, conversation: str, until: str, leave_out: Iterable[str], kinds: Sequence[str]) -> Tuple[Any, ...]:
    return (str(query or "").strip(), str(conversation or ""), str(until or ""),
            tuple(sorted(str(one) for one in leave_out if one)), tuple(kinds))


def begin(query: str, place: str, conversation: str = "", leave_out: Iterable[str] = (), until: str = "",
          before: str = "") -> None:
    """THE LOOK-UP BEGUN NOW, on a thread of its own - its words written for `query` (what is asked) and `before` (what
    came before it) - for `pick` to take when it is asked (by any place whose query is cut as this one's)."""
    query = str(query or "").strip()[:QUERY_CHARS.get(place, 600)]
    leave_out, kinds = tuple(leave_out), KINDS.get(place, ())
    key = _key(query, conversation, until, leave_out, kinds)
    with _LOCK:
        if key in _RECENT and time.monotonic() - _RECENT[key]["at"] < KEPT_SECONDS:
            return
        held = {"at": time.monotonic(), "done": threading.Event(), "said": None}
        _RECENT[key] = held
        while len(_RECENT) > KEPT_MOST:
            _RECENT.popitem(last=False)

    def run() -> None:
        try:
            held["said"] = _look_up(query, conversation, leave_out, until, kinds, before=before)
        finally:
            held["done"].set()
    threading.Thread(target=run, name="related-records", daemon=True).start()


def pick(query: str, place: str, conversation: str = "", leave_out: Iterable[str] = (), until: str = "",
         wait: Optional[float] = None, searcher: Any = None, threshold: Optional[float] = None,
         before: str = "") -> Dict[str, Any]:
    """THE PLACE'S RECORDS: at most MOST of the candidates whose relevance is at least its threshold (`threshold`: another
    one in its place). A look-up begun for the same words (`begin`) is taken - waited for `wait` seconds at most
    (None: till it is done); not done by then, none ("why"). {"place", "query", "threshold", "found", "ms"}."""
    if place not in THRESHOLDS:
        raise ValueError(f"no place {place!r} picks related records")
    query = str(query or "").strip()[:QUERY_CHARS.get(place, 600)]
    leave_out, kinds = tuple(leave_out), KINDS.get(place, ())
    said: Optional[Dict[str, Any]] = None
    if searcher is None:
        with _LOCK:
            held = _RECENT.get(_key(query, conversation, until, leave_out, kinds))
        if held is not None and time.monotonic() - held["at"] < KEPT_SECONDS:
            if held["done"].wait(wait):
                said = held["said"]
            else:
                said = {"query": query, "found": [], "why": f"not looked up within {wait} s"}
    if said is None:
        said = _look_up(query, conversation, leave_out, until, kinds, searcher=searcher, before=before)
    threshold = THRESHOLDS[place] if threshold is None else float(threshold)
    out = {"place": place, "query": said.get("query", query), "asked": query, "threshold": threshold,
           "found": [dict(one) for one in said.get("found") or [] if one["relevance"] >= threshold][:MOST],
           "ms": said.get("ms")}
    if said.get("why"):
        out["why"] = said["why"]
    return out


# -- given to the model, numbered -------------------------------------------------------------------------------------
def numbered(book: Any, picked: Dict[str, Any]) -> List[Dict[str, Any]]:
    """THE RECORDS NUMBERED (common/used_results.py RefBook, the tool "heuristic"): each its "ref", the call kept for
    the search log with its place, query, threshold and the rules. [] when none was picked. A LOOK-UP THAT PICKED
    NOTHING (none at or above the threshold) IS LOGGED TOO, its results [] (the user, 2026-12-15: "不管是work还是其它地
    方的搜索（包括代码给的搜索）都一样的"); none looked up (`why`: too few pieces, no search, not done in time) - nothing."""
    found = list(picked.get("found") or [])
    if book is None or (not found and picked.get("why")):
        return []
    args = {"place": picked.get("place"), "query": picked.get("query"), "threshold": picked.get("threshold"),
            "most": MOST, "rules": RULES}
    tagged = book.tag(TOOL, {"found": found}, args)
    if not found:
        return []
    return list((tagged or {}).get("found") or []) if isinstance(tagged, dict) else []


#: The rules, as the search log is told them.
RULES = (f"BM25 relevance = score / (the query keywords' idf weights added x (K1+1)), 0 to 1; the top {MOST} at or above "
         f"the place's threshold; no look-up for a query of fewer than {LEAST_PIECES} pieces; never the message itself "
         "or its own conversation, never a record whose words are the query's own. BY PLACE: chat - the query written "
         "by the small model from the user's message (its first "
         f"{QUERY_CHARS['chat']} characters) and the messages before it, over every kind of record, no threshold")


def _when(found: Dict[str, Any]) -> str:
    from ...common.times import shown
    said = shown(found.get("at"), mark=False)[:10]
    if found.get("until"):
        end = shown(found.get("until"), mark=False)[:10]
        if end and end != said:
            said += f" to {end}"
    return said


def _line(one: Dict[str, Any]) -> str:
    return f"- {one.get('ref') or ''} {one.get('kind')} {one.get('id')} ({_when(one)}): {one.get('snippet') or ''}"


#: Said with them in the chat's full agent: read one whole, name it in "Used:" when it helped.
CHAT_HEAD = ("[RELATED RECORDS - picked by code: a search of the user's record by words written from this message "
             "and what came before it (\"{query}\"), the best {most}; they may be unrelated. Read one whole with "
             "read_found by its id when it may bear on the answer; one that helped is named in your \"Used:\" line like "
             "any result.")


def block(numbered_records: Sequence[Dict[str, Any]], picked: Dict[str, Any]) -> str:
    """The records as words, for a message: "" for none."""
    if not numbered_records:
        return ""
    head = CHAT_HEAD.format(query=str(picked.get("query") or "").replace('"', "'"), most=MOST)
    return "\n\n" + head + "\n" + "\n".join(_line(one) for one in numbered_records) + "]"


__all__ = ["TOOL", "MOST", "LEAST_PIECES", "THRESHOLDS", "PLACES", "QUERY_CHARS", "RULES", "use", "searcher",
           "use_writer", "written", "candidates",
           "begin", "pick", "numbered", "block", "ideal", "pieces_of"]
