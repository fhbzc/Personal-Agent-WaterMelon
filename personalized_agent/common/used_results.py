"""WHAT A TASK USED OF WHAT ITS SEARCHES FOUND (the user, 2026-12-14: "能不能search的结果读完之后让模型输出一个哪些search
result是对你解决某个task有用的 ... 把search 结果中co-use的关系 ... 保存下来，然后分析各个entity的connection").

  * EACH RESULT A REF: within one task, every result our own search tools give back carries "ref" - r1, r2, ... - one
    number for one entity however often and by whichever tool it comes back (`RefBook.tag`). Behind it, the entity: its
    type and its own id (a message's, a contact's, an item's ... a file by its whole path) and a title.
  * WHAT THE TASK SAW OF IT, THE FULLEST: of all the times the task was given it - a search's snippet, then the whole of
    it read - the longest kept (`seen`, at most SEEN_CHARS), and the title from that one too ("同一个任务里，这条消息被
    返回过几次，就取内容最完整的一次").
  * THE MODEL SAYS WHICH HELPED, in the answer it gives anyway - no call of its own: "used" in a step's JSON
    (`USED_FIELD`), a line "Used: r3, r7" at the end of a chat answer (`CHAT_RULE`). Only what it checked and used; what
    it does not name did not help ("没标就是没用"). The line is written whenever anything was searched or given, "Used:"
    with nothing after it when none helped, and every task's searches are logged, used or not (the user, 2026-12-15:
    "没用上也要写，只是是空的内容而已，不管是work还是其它地方的搜索（包括代码给的搜索）都一样的").
  * ONE ROW A TASK (`record`, table used_entities): every entity it used, together - a row's entities two by two are the
    network; one alone is kept too. Where it was (`place`) tells its kind of co-appearance apart: chat, work_session,
    work_small, work_step, screen, society ("在哪里co-appear的要区分，应该是categorical的").

Nothing here judges: the code only numbers what the tools gave and keeps what the model named. A web search or a page
read by a client's own tools (Claude Code's, Codex's) is not numbered, and not kept ("这些就放着，不用记录了").

THE SEARCH LOG (the user, 2026-12-14, the search shortening: "要不直接把搜到的东西的结果（或者用户搜索的关键词/category)记
下来方便模型比较"): each call of a numbered tool in the task, in order - its tool, its arguments as given, the
definition in force when it was made (models/base.py LATEST_SPECS, by its hash; table search_tool_specs), and each of
its results as it was given: its place, its score, its ref, type, id and title, and the words the model saw of it
(SEEN_LOGGED) - kept whatever the task used (`log_searches`, table search_log; LOG_DAYS days). (Read by the old
reflection's search shortening, deleted 2026-12-20.)

THE PAIRS USED TOGETHER, OVER THE WHOLE HISTORY (the user, 2026-12-14: "可以的"): each two entities in one task's row
counted once for that task (table used_pairs: how many tasks, the first and the last) - a count, nothing judged.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import tool_rounds

log = logging.getLogger(__name__)

#: The places a task is in - each its own kind of co-appearance.
PLACES = ("chat", "work_session", "work_small", "work_step", "screen", "society",
          # the records picked by code into a prompt (agent/search/related.py; the user, 2026-12-15): the quick voice,
          # the chat the agent starts - the full agent's are the chat's; the minute's look's, taken out on 2026-12-20
          # (the user: "好的"), is kept for what was logged under it before
          "chat_fast", "glance", "agent_chat",
          # a new work's cold start (agent/work/cold_start.py): the earlier things code gave it (the user, 2026-12-16)
          "cold_start")

#: Said in a step that answers with JSON, as one more field of it.
USED_FIELD = ('"used": the "ref" numbers (r1, r2, ...) of search results that actually helped you with this task - '
              'only ones you checked and used (a file you opened and used, not a name in a list); [] when none did.')

#: Said to the chat: a line of its answer, before its quick replies (taken off before it is shown or kept). ALWAYS
#: WRITTEN WHEN ANYTHING WAS SEARCHED OR GIVEN, EMPTY WHEN NONE HELPED (the user, 2026-12-15: "没用上也要写，只是是空的内容
#: 而已") - no longer left out when none was used.
CHAT_RULE = ('SEARCH RESULTS YOU USED: each result of a search or lookup tool carries a "ref" (r1, r2, ...). When '
             'results found in this turn actually helped you answer - only ones you checked and used (a message you '
             'read and used, not a name in a list) - put one line "Used: r3, r7" just before the "Quick replies:" '
             'line. Anything searched or given in this turn but none helped: that line as "Used:" with nothing after '
             'it. Nothing searched or given: no such line.')

#: Said to a worker whose answer is a report in words (the screen worker): its report's last line - empty when none
#: helped (the user, 2026-12-15, as the chat's).
REPORT_RULE = ('SEARCH RESULTS YOU USED: each result of a search or lookup tool carries a "ref" (r1, r2, ...). When '
               'results you found actually helped this work - only ones you checked and used - end your report with '
               'one line "Used: r3, r7" (taken off before the user sees it). Anything searched but none helped: that '
               'line as "Used:" with nothing after it. Nothing searched: no such line.')

#: THE TOOLS WHOSE RESULTS ARE NUMBERED - our own searches and look-ups, and the readers that open what they found (so
#: one read by its id is the same entity) - each with the type of what it gives when the result does not say it.
TOOL_TYPES: Dict[str, str] = {
    # the record of the user (agent/search/tools.py) - each result says its kind
    "search_context": "", "read_found": "", "around": "",
    # the chat's own words, WeChat and the Society's letters (agent/core/memory_tools.py, messages_tools.py)
    "search_conversations": "chat", "search_messages": "", "web_records_search": "web",
    # contacts (agent/people_ask.py, agent/states/lookups.py)
    "find_people": "person", "person_card": "person", "person_history": "person",
    # items, states and the records under them (agent/states/lookups.py)
    "list_items": "item", "read_items": "item", "find_precedents": "item", "read_state": "state",
    "read_events": "event",
    # a thing whole (agent/things/work_step.py)
    "read_thing": "thing",
    # a thing's past events like it (agent/things/event_lengths.py)
    "past_events": "event",
    # files and the example library (agent/work/tools.py, agent/core/tools.py)
    "find_files": "file", "find_in_files": "file", "find_user_files": "file", "find_examples": "example",
    # the Agents Society (society/interactive.py)
    "society_find_agent": "society_agent", "society_contacts": "society_agent", "society_inbox": "society",
    # THE RECORDS PICKED BY CODE into a prompt, no model asking (agent/search/related.py; the user, 2026-12-15: "所有读了
    # 这个的heuristics 推荐的，也要记录有哪些heuristics 推荐的是used") - each result says its kind, as search_context's
    "heuristic": "",
    # WHAT THE CHAT USED BEFORE, carried into a session begun again (agent/search/carried.py; the user, 2026-12-20) -
    # numbered in a turn when its Used line names one ("c2"), each result saying its kind
    "carried": "",
}
#: The tools whose results are files: a bare path in a list is one.
FILE_TOOLS = ("find_files", "find_in_files", "find_user_files")
#: A result's own kind is its type (search_context's).
KIND_TOOLS = ("search_context", "read_found", "around", "heuristic", "carried")
#: An id written "<where>:<id>" (search_messages) - the same entity as <id> of that type elsewhere.
PREFIXED = ("wechat", "society", "web", "chat")
#: AN ID THAT SAYS ITS OWN TYPE (each table's ids begin so): the same type whichever tool gives it. A message's id
#: ("msg_") does not - the chat's and WeChat's both begin so - and is typed by the tool or the result's kind.
ID_TYPES = {"item": "item", "person": "person", "th": "thing", "event": "event", "state": "state", "sm": "society",
            "link": "link"}
#: Read by the id it is called with, the result not saying it (read_thing, the lookups' readers; read_found, whose
#: result names it "doc_id").
BY_ID = ("read_thing", "read_state", "person_card", "person_history", "read_found")
#: A title is at most this long.
TITLE_CHARS = 120
#: What a task saw of an entity is kept to this length.
SEEN_CHARS = 2500
#: THE SEARCH LOG: what is kept of each result's words, of a call's arguments; how long a call is kept.
SEEN_LOGGED, ARGS_LOGGED, LOG_DAYS = 300, 2000, 14

_REF = re.compile(r"\br(\d{1,5})\b", re.IGNORECASE)
#: The line "Used: r3, r7" - or "Used:" with nothing after it, none helped (the user, 2026-12-15: "没用上也要写，只是是空
#: 的内容而已"), taken off the same.
_USED_LINE = re.compile(r"^[ \t]*used[ \t]*[:：][ \t]*((?:[rc]\d{1,5}[ \t,，、;]*)*|none)[ \t]*$", re.IGNORECASE | re.MULTILINE)
#: A record carried from an earlier session, by its number in this one (agent/search/carried.py): "c2".
_CARRIED_REF = re.compile(r"\bc(\d{1,5})\b", re.IGNORECASE)
#: An id as the tables write them: "item_1a66...", "msg_d89a..." - a digit in it, so a result's own key ("not_searched",
#: "not_found") is never taken for one (2026-12-16: find_in_files' "not_searched" was numbered as a file).
_ID = re.compile(r"[A-Za-z]{1,12}_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{4,40}")
#: A result written as a line that begins with its id in brackets (the lookups' `item_line`, `precedent_lines`).
_LINE_ID = re.compile(r"^\[([A-Za-z]{1,12}_[A-Za-z0-9]{4,40})\]")


def _title(one: Dict[str, Any], ident: str) -> str:
    for key in ("title", "name", "subject", "display_name", "summary", "text", "said", "words", "content", "snippet",
                "thing", "card", "detail"):
        value = one.get(key)
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())[:TITLE_CHARS]
    return ident[:TITLE_CHARS]


def _typed(tool: str, ident: str, kind: str = "") -> Tuple[str, str]:
    """(type, id): "<where>:<id>" taken apart; an id that says its type, that type; else the result's kind or the
    tool's."""
    if ":" in ident and ident.split(":", 1)[0] in PREFIXED:
        where, ident = ident.split(":", 1)
        return where, ident
    named = ID_TYPES.get(ident.split("_", 1)[0]) if "_" in ident else None
    return (named or kind or TOOL_TYPES.get(tool, "") or tool), ident


def _entity(tool: str, one: Dict[str, Any], ident: Any = None) -> Optional[Tuple[str, str, str]]:
    """(type, id, title) of one result, or None - nothing to know it by."""
    file_tool = tool in FILE_TOOLS
    if ident is None:
        ident = (one.get("path") or one.get("file")) if file_tool else one.get("id")
    if not isinstance(ident, str) or not ident.strip():
        return None
    ident = ident.strip()
    if file_tool:
        return "file", ident.replace("\\", "/"), _title(one, ident)
    kind = one.get("kind") if tool in KIND_TOOLS and isinstance(one.get("kind"), str) else ""
    kind, ident = _typed(tool, ident, kind)
    return kind, ident, _title(one, ident)


def _said(one: Dict[str, Any]) -> str:
    """A result as the task was given it (its ref left out), to be kept as what it saw."""
    try:
        return json.dumps({key: value for key, value in one.items() if key != "ref"}, ensure_ascii=False, indent=1,
                          default=str)
    except (TypeError, ValueError):
        return str(one)


#: What is logged of a result apart from its words (its id, type, score), or says nothing of it.
_LOGGED_APART = ("ref", "id", "doc_id", "kind", "type", "score", "tags", "title", "read")


def _words(one: Dict[str, Any]) -> str:
    """A RESULT'S WORDS, FOR THE SEARCH LOG (the user, 2026-12-17: "以后记录时只存正文" - "这两个都行"): when and where it is from and
    what it says. The whole JSON was logged, cut at SEEN_LOGGED: its ids and tags took most of the room."""
    def flat(value: Any) -> str:
        if isinstance(value, dict):
            return ""                                          # a part of its own, or a thing with its own number
        if isinstance(value, (list, tuple)):
            return ", ".join(part for part in (flat(x) for x in value) if part)
        return " ".join(str(value).split()) if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ""
    return " | ".join(part for part in (flat(value) for key, value in one.items() if key not in _LOGGED_APART) if part)


class RefBook:
    """One task's numbers: the same entity one ref, whichever tool brings it back."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._refs: Dict[Tuple[str, str], str] = {}
        self._entities: Dict[str, Dict[str, str]] = {}
        self._seen_whole: Dict[str, int] = {}
        # THE SEARCH LOG: each call, in order; the results of the one being numbered - EACH THREAD'S OWN (2026-12-17:
        # searches run side by side wrote theirs into one list, one's results logged as another's); how many are written.
        self._calls: List[Dict[str, Any]] = []
        self._mine = threading.local()
        self._written = 0

    def _ref(self, entity: Tuple[str, str, str], seen: str = "", score: Any = None, doc: Any = None,
             words: Optional[str] = None) -> str:
        """The entity's ref - and what was given of it this time kept, when it is more than before (with its title).
        `words`: its words alone, for the search log (none: `seen` is its words)."""
        kind, ident, title = entity
        with self._lock:
            ref = self._refs.get((kind, ident))
            if ref is None:
                ref = f"r{len(self._refs) + 1}"
                self._refs[(kind, ident)] = ref
                self._entities[ref] = {"type": kind, "id": ident, "title": title, "seen": ""}
            if len(seen) > self._seen_whole.get(ref, -1):
                self._seen_whole[ref] = len(seen)
                self._entities[ref].update(title=title, seen=seen[:SEEN_CHARS])
            found = getattr(self._mine, "found", None)
            if found is not None and all(one["ref"] != ref for one in found):
                one = {"ref": ref, "type": kind, "id": ident, "title": title,
                       "seen": (seen if words is None else words)[:SEEN_LOGGED]}
                if isinstance(score, (int, float)) and not isinstance(score, bool):
                    one["score"] = score
                if isinstance(doc, str) and doc and doc != ident:
                    one["doc"] = doc
                found.append(one)
            return ref

    def _tagged(self, tool: str, one: Any, depth: int = 0) -> Any:
        """One value of a result, numbered: a thing (a dict with its id), a line beginning "[<id>]", a file's path -
        and, inside one that is none of these, what it lists (two levels down at most)."""
        if isinstance(one, str):
            text = one.strip()
            if tool in FILE_TOOLS and text:
                return {"path": one, "ref": self._ref(("file", text.replace("\\", "/"), text[:TITLE_CHARS]), text)}
            found = _LINE_ID.match(text)
            if found:
                kind, ident = _typed(tool, found.group(1))
                return f"({self._ref((kind, ident, ' '.join(text.split())[:TITLE_CHARS]), text)}) {one}"
            return one
        if isinstance(one, list):
            return [self._tagged(tool, value, depth + 1) for value in one] if depth < 3 else one
        if not isinstance(one, dict) or "ref" in one:
            return one
        entity = _entity(tool, one)
        out = dict(one)
        if depth < 3:
            for key, value in one.items():
                if tool not in FILE_TOOLS and isinstance(value, dict) and "ref" not in value and _ID.fullmatch(str(key)) \
                        and not value.get("error"):
                    # Things given by their ids as keys (read_items, read_events): each its own.
                    named = _entity(tool, value, ident=str(key))
                    out[key] = {"ref": self._ref(named, _said(value), doc=str(key), words=_words(value)),
                                **value} if named else value
                elif isinstance(value, list) or (isinstance(value, dict) and entity is None):
                    # What it lists; a thing's own parts (a dict inside one) are its, not things of their own.
                    out[key] = self._tagged(tool, value, depth + 1)
        if entity is None:
            return out
        return {"ref": self._ref(entity, _said(one), score=one.get("score"), doc=one.get("id"), words=_words(one)), **out}

    def tag(self, tool: str, result: Any, arguments: Optional[Dict[str, Any]] = None) -> Any:
        """The result with each thing in it numbered - the thing itself when it is one, and those listed in it. Any
        other tool's result, or one that fails, as it was. A reader by id (`BY_ID`) numbers what it read by the id
        it was called with."""
        if tool not in TOOL_TYPES:
            return result
        call: Dict[str, Any] = {"at": datetime.now(timezone.utc).isoformat(), "tool": tool,
                                "args": _args_of(arguments), "spec": spec_hash(tool), "results": [],
                                "called": tool_rounds.now()}
        try:
            if isinstance(result, dict) and result.get("error"):
                call["error"] = " ".join(str(result.get("error")).split())[:300]
                return result
            if tool in BY_ID and isinstance(result, dict) and "id" not in result:
                ident = str((arguments or {}).get("id") or "").strip()
                if ident:
                    result = {"id": ident, **result}
            self._mine.found = []
            try:
                return self._tagged(tool, result)
            finally:
                call["results"] = [dict(one, rank=place + 1) for place, one in enumerate(self._mine.found)]
                self._mine.found = None
        except Exception:
            log.debug("a tool's results could not be numbered", exc_info=True)
            return result
        finally:
            with self._lock:
                self._calls.append(call)

    def unwritten(self) -> List[Dict[str, Any]]:
        """The calls not yet written to the search log - taken as written now."""
        with self._lock:
            out = self._calls[self._written:]
            self._written = len(self._calls)
            return out

    def entities(self, refs: Iterable[str]) -> List[Dict[str, str]]:
        """The entities the refs name, each once, in the order named; a ref not given in this task is passed over."""
        out: List[Dict[str, str]] = []
        seen = set()
        with self._lock:
            for ref in refs:
                key = str(ref or "").strip().lower()
                entity = self._entities.get(key)
                if entity is not None and key not in seen:
                    seen.add(key)
                    out.append(dict(entity))
        return out

    def searched(self) -> int:
        """How many calls of numbered tools it holds, written or not - one that gave nothing counted too."""
        with self._lock:
            return len(self._calls)

    def __len__(self) -> int:
        return len(self._refs)


def _args_of(arguments: Any) -> Dict[str, Any]:
    """A call's arguments as kept: as given, each value cut to its share of ARGS_LOGGED."""
    out: Dict[str, Any] = {}
    for key, value in (arguments or {}).items() if isinstance(arguments, dict) else ():
        try:
            said = json.dumps(value, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            said = str(value)
        out[str(key)] = value if len(said) <= ARGS_LOGGED // 4 else said[:ARGS_LOGGED // 4]
    return out


def spec_text(tool: str) -> Optional[Tuple[str, str]]:
    """The tool's definition in force: (its description, its arguments' schema as JSON) - None for one never made."""
    from ..models.base import LATEST_SPECS
    spec = LATEST_SPECS.get(tool)
    if spec is None:
        return None
    try:
        schema = json.dumps(spec.input_schema, ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        schema = str(spec.input_schema)
    return str(spec.description or ""), schema


def spec_hash(tool: str) -> str:
    """The definition in force, by a hash of it ("" for one never made)."""
    import hashlib
    said = spec_text(tool)
    if said is None:
        return ""
    return hashlib.sha1(f"{tool}\n{said[0]}\n{said[1]}".encode("utf-8")).hexdigest()[:12]


def log_searches(db: Any, place: str, task: str, book: Optional[RefBook]) -> int:
    """THE TASK'S CALLS NOT YET WRITTEN, to the search log - with each definition they were made under (once a
    hash). How many."""
    if db is None or book is None or not task:
        return 0
    calls = book.unwritten()
    if not calls:
        return 0
    key = f"{place}:{task}"
    try:
        row = db.query_one("SELECT count(*) AS n FROM search_log WHERE task = ?", (key,))
        start = int((row or {}).get("n") or 0)
        for place_in, call in enumerate(calls):
            db.execute("INSERT OR REPLACE INTO search_log (id, at, place, task, n, tool, args, spec, error, results, "
                       "round) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (f"{key}:{start + place_in + 1}", call["at"], place, key, start + place_in + 1, call["tool"],
                        json.dumps(call.get("args") or {}, ensure_ascii=False, default=str),
                        call.get("spec") or "", call.get("error") or "",
                        json.dumps(call.get("results") or [], ensure_ascii=False, default=str),
                        # THE MODEL'S REPLY IT WAS ASKED IN (common/tool_rounds.py) - "" when not known.
                        tool_rounds.round_of(str(call.get("called") or ""))))
            said = spec_text(call["tool"]) if call.get("spec") else None
            if said is not None:
                db.execute("INSERT INTO search_tool_specs (hash, tool, description, schema, first_at, last_at) "
                           "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(hash) DO UPDATE SET last_at = excluded.last_at",
                           (call["spec"], call["tool"], said[0], said[1], call["at"], call["at"]))
        before = (datetime.now(timezone.utc) - timedelta(days=LOG_DAYS)).isoformat()
        db.execute("DELETE FROM search_log WHERE at < ?", (before,))
        return len(calls)
    except Exception:
        log.debug("the task's searches could not be written", exc_info=True)
        return 0


def number(book: Optional[RefBook], source: str, found: Sequence[Dict[str, Any]], query: str = "",
           rules: str = "", threshold: Any = None) -> Dict[str, str]:
    """WHAT CODE PUT INTO A PROMPT, NUMBERED AS A SEARCH OF ITS OWN (the user, 2026-12-16: "诸如之前所有带自动搜索内容的，
    是不是都要有used标注" - "就直接都让模型标注，更清晰"): `found` - each {"id", "kind", "title"} (a "score" kept when
    given) - tagged as the tool "heuristic" with its `source` (which list it is), the query it was found by, how
    (`rules`) and its threshold, so the model's "used" can name them and the search log holds them. {id: ref}; {} when
    there is no book or nothing."""
    if book is None or not found:
        return {}
    args: Dict[str, Any] = {"place": source, "query": str(query or "")[:600]}
    if rules:
        args["rules"] = rules
    if threshold is not None:
        args["threshold"] = threshold
    tagged = book.tag("heuristic", {"found": [dict(one) for one in found if one.get("id")]}, args)
    out: Dict[str, str] = {}
    for one in (tagged or {}).get("found") or [] if isinstance(tagged, dict) else []:
        if isinstance(one, dict) and one.get("ref") and one.get("id"):
            out[str(one["id"])] = str(one["ref"])
    return out


def _pairs(entities: Sequence[Dict[str, Any]]) -> set:
    keys = sorted({f"{one.get('type')}|{one.get('id')}" for one in entities if one.get("id")})
    return {(a, b) for i, a in enumerate(keys) for b in keys[i + 1:]}


def _count_pairs(db: Any, before: Sequence[Dict[str, Any]], after: Sequence[Dict[str, Any]], at: str) -> None:
    """THE PAIRS USED TOGETHER: each pair new to the task's row counted once more."""
    for a, b in sorted(_pairs(after) - _pairs(before)):
        db.execute("INSERT INTO used_pairs (a, b, n, first_at, last_at) VALUES (?, ?, 1, ?, ?) "
                   "ON CONFLICT(a, b) DO UPDATE SET n = n + 1, last_at = excluded.last_at", (a, b, at, at))


def refs_of(value: Any) -> List[str]:
    """The refs a model named: a list ("r3", 3, "R3") or words ("r3, r7")."""
    if isinstance(value, (list, tuple)):
        out: List[str] = []
        for one in value:
            if isinstance(one, int) and not isinstance(one, bool):
                out.append(f"r{one}")
            else:
                out += refs_of(str(one))
        return out
    if isinstance(value, str):
        return [f"r{int(found)}" for found in _REF.findall(value)]
    return []


def take_used_line(text: str) -> Tuple[str, List[str]]:
    """A chat answer's "Used: r3, r7" line taken out of it: (the answer without it, the refs) - a carried record's
    number ("c2", agent/search/carried.py) among them as it is."""
    said = str(text or "")
    refs: List[str] = []
    for found in _USED_LINE.finditer(said):
        refs += refs_of(found.group(1))
        refs += [f"c{int(one)}" for one in _CARRIED_REF.findall(found.group(1))]
    if not refs and not _USED_LINE.search(said):
        return said, []
    cleaned = "\n".join(line for line in said.split("\n") if not _USED_LINE.fullmatch(line)).strip("\n")
    return cleaned, refs


def record(db: Any, place: str, task: str, entities: Sequence[Dict[str, str]], merge: bool = False) -> bool:
    """The task's row: every entity it used, with the fullest it saw of each. `merge`: added to what its row has (a work
    run, turn after turn) - one it has, kept with what was seen of it now when that is more. Nothing used, nothing
    kept. True when kept."""
    if db is None or not entities or not task:
        return False
    key = f"{place}:{task}"
    at = datetime.now(timezone.utc).isoformat()
    try:
        kept: List[Dict[str, str]] = []
        row = db.query_one("SELECT entities FROM used_entities WHERE id = ?", (key,))
        had_before = [one for one in json.loads(row["entities"] or "[]") if isinstance(one, dict)] if row else []
        if merge:
            kept = [dict(one) for one in had_before]
        at_key = {(one.get("type"), one.get("id")): one for one in kept}
        for one in entities:
            new = {"type": str(one.get("type") or ""), "id": str(one.get("id") or ""),
                   "title": str(one.get("title") or "")[:TITLE_CHARS], "seen": str(one.get("seen") or "")[:SEEN_CHARS]}
            had = at_key.get((new["type"], new["id"]))
            if had is None:
                at_key[(new["type"], new["id"])] = new
                kept.append(new)
            elif len(new["seen"]) > len(str(had.get("seen") or "")):
                had.update(title=new["title"], seen=new["seen"])
        db.execute("INSERT INTO used_entities (id, at, place, task, entities) VALUES (?, ?, ?, ?, ?) "
                   "ON CONFLICT(id) DO UPDATE SET at = excluded.at, entities = excluded.entities",
                   (key, at, place, str(task), json.dumps(kept, ensure_ascii=False)))
        try:
            _count_pairs(db, had_before, kept, at)
        except Exception:
            log.debug("the pairs used together could not be counted", exc_info=True)
        return True
    except Exception:
        log.debug("what a task used could not be kept", exc_info=True)
        return False


def keep(db: Any, place: str, book: Optional[RefBook], used: Any, task: str = "", merge: bool = False) -> bool:
    """What the model said it used (`used`: its refs, as it wrote them), kept for the task - a task id made when it
    has none of its own. Its searches are written to the search log whatever it used."""
    if book is None:
        return False
    task = task or uuid.uuid4().hex[:16]
    log_searches(db, place, task, book)
    if not len(book):
        return False
    entities = book.entities(refs_of(used))
    return record(db, place, task, entities, merge=merge)


__all__ = ["PLACES", "USED_FIELD", "CHAT_RULE", "REPORT_RULE", "TOOL_TYPES", "RefBook", "refs_of", "take_used_line", "record", "keep",
           "log_searches", "number", "spec_text", "spec_hash", "SEEN_LOGGED", "LOG_DAYS"]
