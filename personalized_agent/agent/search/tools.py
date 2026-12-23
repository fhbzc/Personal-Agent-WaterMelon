"""THE LOCAL SEARCH AS TOOLS (v4-light, the user, 2026-11-25: for the models only - "只给模型当工具用"): the chat, the work
step, a work session, the work stage. THE ONE SEARCH OF THE USER'S RECORD (the user, 2026-11-28: "我觉得应该收拢search") -
in place of the chat's search_work, search_activity and list_my_things, and the work's search_records, search_stages
and search_people; only what was said in the chat word for word has a search of its own (search_conversations).

The models can still open a page by its address or a folder of the user's by its path, as they always could; this is
the record of what the user did, found by words, time and its fields - several filters at once, each "any" or "all"
as the model says ("要支持多种filter"; "允许模型设置or 或者and")."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from ...models.base import ToolSpec
from .index import INDEXED_KINDS, KINDS, LIVE_KINDS, SearchIndex
from .live import SHOWN, SHOWN_MOST, Extras
from ...common.times import shown as time_shown


def _schema(props: Dict[str, Any], required=()) -> Dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(required)}


_S = {"type": "string"}
_LIST = {"type": "array", "items": {"type": "string"}}
_MODE = {"type": "string", "enum": ["any", "all"]}
SPECS = {
    "search_context": ToolSpec(
        "search_context", "SEARCH EVERYTHING THE AGENT KEPT OF THE USER - what was on their screen (window text, pages "
        "and their addresses, files opened, coding agents' messages; the last two months), the states written of it "
        "(what they were doing, from when to when), the items (promises, requests, waits, deadlines), THEIR THINGS "
        "(each matter the agent keeps for them: open, waiting, done or closed - with its works and their instructions' "
        "links), their contacts, their chats with the agent, their WeChat messages, the Agents Society's letters. "
        "BY WORDS IN ANY LANGUAGE - each keyword whole (a name, \"推荐信\", \"grant report\" as two): one keyword found is "
        "enough, the more of them the higher; ranked by how well it matches alone, never by how recent (ask for a "
        "time with since/until). ANY FILTERS AT ONCE, each of several values, and how they go together is yours to "
        "say - \"any\" or \"all\":\n"
        "- words + words_mode (any by default; all: every keyword in it)\n"
        f"- kinds: what to give back - {', '.join(KINDS)} (any of them: \"only my things\" is [\"thing\"], \"only "
        "contacts\" [\"person\"]). A LINK (kind link) is a set of the user's things, contacts, messages, files or "
        "examples often wanted together, made by the agent's reflection: its members come with it (\"links\": each "
        "its type, id and title) - read them by their ids with the tool for their type. Links are searched whatever "
        "the kinds asked, found by their own words\n"
        "- since / until: \"YYYY-MM-DD HH:MM\" on the user's clock (or ISO with its offset) - a state counts when "
        "its span from start to end meets them. WIDENED FOR YOU: two days either side (a span under two days, by "
        "itself) - \"last week\" remembered is often a few days off\n"
        "- people (contacts' ids - find one with kinds [\"person\"] and their name) + people_mode (any by default; "
        "all: every one of them in it)\n"
        "- sources: WHERE IT WAS SEEN, a word of it - the application (firefox.exe, Weixin.exe, WindowsTerminal.exe, "
        "chrome.exe), the site (bilibili.com or bilibili, mail.google.com or Gmail, github.com, linkedin.com), a WeChat "
        "chat's name, the agent's chat (\"chat\"), the Agents Society. A coding agent (Claude Code, Codex) shows only "
        "as its terminal: find what it did by WORDS (\"Claude Code\" among them), never by sources + sources_mode (any "
        "by default). Nothing found with sources or kinds: searched again without them, said so\n"
        "- tags: {key: value or [values]} + tags_mode (between keys: all by default) + tag_values_mode (among one "
        "key's values: any by default). The keys: status, type and class (a thing's: status open, waiting, done, "
        "closed), item_kind (user_promised, asked_of_user, waiting_on, deadline, decision, came), type (an item's or a "
        "thing's type label), thing (an item's thing id), state_kind (work, leisure, routine), event "
        "(screen.text, browser.navigation, filesystem.opened, assistant.message, application.focused), app, site, "
        "role (a chat's user or assistant), sender (WeChat: self or other), with (WeChat: the chat), direction "
        "(Society: in or out), thread.\n"
        f"- show: what to give with the first {SHOWN_MOST} found - a thing's \"works\" (each with \"open\", its "
        "instructions' link: put it in your answer as [Open what it handed you](<open>), never any other way), \"log\" "
        "(what happened to it, the latest), \"items\" (the news it was given); a contact's \"card\".\n"
        "With no words, the newest of what the filters ask for. Each answer: its id, kind, when (a state's \"until\" "
        "too - every time on the user's clock with its offset), source, people, tags, the words around the match and "
        "its score - and \"searched_as\" when the agent's reflection gave it words of its own for the search (a "
        "title, a description, a category, keywords: it is matched by those, its own words are what is shown). THE SAME WORDS SEEN AGAIN (a message read off the screen at each look) are one answer, with the "
        "other times it was seen (\"also_at\"). THE FIRST TEN COME WITH WHAT IS AROUND THEM: some 150 characters "
        "before and after the match in its text, and for a message (WeChat, the agent's chat, a Society letter) the messages "
        "of its own conversation just before and after it (about as much) (\"before\", \"after\"; \"more_before\" / \"more_after\" "
        "when there is more) - read_found with before / after (tokens) for more of it, or a document whole; around: "
        "what else was going on then.",
        _schema({"words": _S, "words_mode": _MODE, "kinds": _LIST, "since": _S, "until": _S,
                 "people": _LIST, "people_mode": _MODE, "sources": _LIST, "sources_mode": _MODE,
                 "tags": {"type": "object"}, "tags_mode": _MODE, "tag_values_mode": _MODE,
                 "show": _LIST, "most": {"type": "integer"}})),
    "read_found": ToolSpec(
        "read_found", "Read whole what search_context found, by its id - as the search keeps it, even when what it was "
        "made from was let go; a thing with its works, log and items, a contact with their card. A message: with "
        "`before` / `after`, about so many tokens of its conversation before it and after it (each up to 4000).",
        _schema({"id": _S, "before": {"type": "integer"}, "after": {"type": "integer"}}, ["id"])),
    "around": ToolSpec(
        "around", "What else was going on around something search_context found: everything kept from some minutes "
        "before to some minutes after it (15 by default), in order.",
        _schema({"id": _S, "minutes": {"type": "number"}}, ["id"])),
}
NAMES = tuple(SPECS)


def _list(value: Any) -> List[str]:
    if isinstance(value, (list, tuple)):
        return [str(one) for one in value if str(one).strip()]
    return [str(value)] if str(value or "").strip() else []


class Searcher:
    """THE SEARCH AS ITS TOOLS USE IT: the index (what comes in streams), the things, contacts and items read from
    their own tables (`live()`, search/live.py), and what may be shown of what is found (`extras`)."""

    def __init__(self, index: SearchIndex, live: Optional[Callable[[], List[Dict[str, Any]]]] = None,
                 one: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
                 extras: Optional[Extras] = None) -> None:
        self.index, self.live, self.one, self.extras = index, live, one, extras or Extras()

    def search(self, words: str = "", **kwargs: Any) -> List[Dict[str, Any]]:
        return self.index.search(words, live=self.live, **kwargs)

    def facets(self, members: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        """A LINK'S FACETS (agent/search/overlay.py; the user, 2026-12-16: "人，来源，标签让reflection建立的时候打上，
        时间...根据他建立的字段的时间打上" - "好的"): its members' people, sources and tags put together, and the span of
        their times ("from" the earliest, "to" the latest, in UTC) - each member read as the search keeps it; one not
        found is left out. {} when none is found."""
        from ...common.times import utc_text
        people: List[str] = []
        sources: List[str] = []
        tags: Dict[str, List[str]] = {}
        times: List[str] = []
        for member in members or []:
            ident = str((member or {}).get("id") or "") if isinstance(member, dict) else ""
            if not ident or str(member.get("type") or "") == "link":
                continue
            one = self.index.read(ident)
            if one is not None:
                pairs = [part.partition(":") for part in str(one.get("tags") or "").split("|") if ":" in part]
                mine = {key: value for key, _, value in pairs}
            elif self.one is not None:
                one = self.one(ident)
                mine = {str(key): str(value) for key, value in ((one or {}).get("tags") or {}).items()}
            if not one:
                continue
            people += [str(p) for p in one.get("people") or [] if str(p) and str(p) not in people]
            source = " ".join(str(one.get("source") or "").split())
            if source and source not in sources:
                sources.append(source)
            for key, value in mine.items():
                value = " ".join(str(value).split())
                if key and value and value not in tags.setdefault(key, []):
                    tags[key].append(value)
            times += [str(utc_text(when)) for when in (one.get("at"), one.get("ends")) if when]
        times = sorted(when for when in times if when[:4].isdigit())
        if not (people or sources or tags or times):
            return {}
        return {"people": people, "sources": sources, "tags": tags,
                "from": times[0] if times else "", "to": times[-1] if times else ""}

    def read(self, doc_id: str, before: int = 0, after: int = 0) -> Optional[Dict[str, Any]]:
        said = self.index.read(doc_id, before=before, after=after)
        if said is None and self.one is not None:
            mine = self.one(doc_id)
            if mine is not None:
                said = {"doc_id": mine["id"], "kind": mine["kind"], "at": mine.get("at"), "source": mine.get("source"),
                        "people": list(mine.get("people") or []),
                        "tags": "|".join(f"{k}:{v}" for k, v in (mine.get("tags") or {}).items() if v),
                        "text": mine.get("text")}
                if mine.get("links"):
                    said["links"] = list(mine["links"])
        if said is not None:
            said.update(self.extras.of(str(said.get("kind") or ""), str(said.get("doc_id") or doc_id),
                                       SHOWN.get(str(said.get("kind") or ""), ())))
        return said

    def around(self, doc_id: str, minutes: float = 15) -> Dict[str, Any]:
        said = self.index.around(doc_id, minutes=minutes)
        if "error" in said and self.one is not None:
            mine = self.one(doc_id)
            if mine is not None and mine.get("at"):
                return self.index.around(doc_id, minutes=minutes, at=str(mine["at"]))
        return said


#: The times in what is given back, each on the user's clock with its offset (common/times.py; kept in UTC).
_TIMES = ("at", "until", "ends")
#: WIDENED (the user, 2026-12-01: "前后各放宽2～3天"): a time asked for, so much either side - a span shorter, by itself.
WIDEN = timedelta(days=2)
#: The filters a search that found nothing is tried again without (the user, 2026-12-01: "可以的").
LOOSENED = ("sources", "kinds")


def _on_their_clock(said: Any) -> Any:
    if isinstance(said, list):
        return [_on_their_clock(one) for one in said]
    if isinstance(said, dict):
        return {key: (time_shown(value) if key in _TIMES and isinstance(value, str)
                      else [time_shown(one) for one in value] if key == "also_at" and isinstance(value, list)
                      else _on_their_clock(value) if isinstance(value, (list, dict)) and key in ("around", "before", "after")
                      else value)
                for key, value in said.items()}
    return said


def widened(since: str, until: str) -> Tuple[str, str]:
    """THE TIME ASKED FOR, WIDENED: WIDEN either side - a span shorter than that, by itself (an afternoon stays near
    its day). Each on the user's clock with its offset, as it was asked; one not read as a time left as it was."""
    from ...common.times import parse
    start = parse(since, naive_is_local=True) if since else None
    end = parse(until, naive_is_local=True) if until else None
    room = WIDEN
    if start is not None and end is not None and end > start:
        room = min(WIDEN, end - start)
    return ((start - room).isoformat() if start is not None else since,
            (end + room).isoformat() if end is not None else until)


def _searcher(target: Any) -> Searcher:
    return target if isinstance(target, Searcher) else Searcher(target)


def run(target: Any, name: str, args: Dict[str, Any], works: Optional[Callable[[str], List[Dict[str, Any]]]] = None) -> Any:
    """One of the tools, on the search (a Searcher - or the index alone). (`works`: kept for the callers that gave it
    before the Searcher had its extras.)"""
    searcher = _searcher(target)
    if works is not None and searcher.extras.works is None:
        searcher.extras.works = works
    args = dict(args or {})
    if name == "search_context":
        tags = args.get("tags") if isinstance(args.get("tags"), dict) else {}
        try:
            most = int(args.get("most") or 20)
        except (TypeError, ValueError):
            most = 20
        since, until = widened(str(args.get("since") or ""), str(args.get("until") or ""))
        asked = {"kinds": _list(args.get("kinds")), "sources": _list(args.get("sources") or args.get("source"))}

        def look(kinds: List[str], sources: List[str]) -> List[Dict[str, Any]]:
            return searcher.search(
                str(args.get("words") or ""), since=since, until=until,
                kinds=kinds, people=_list(args.get("people") or args.get("person")),
                source=sources, tags=tags, most=most,
                words_mode=str(args.get("words_mode") or "any"), people_mode=str(args.get("people_mode") or "any"),
                sources_mode=str(args.get("sources_mode") or "any"), tags_mode=str(args.get("tags_mode") or "all"),
                tag_values_mode=str(args.get("tag_values_mode") or "any"))
        found = look(asked["kinds"], asked["sources"])
        note = ""
        # NOTHING WITH THE FILTERS: AGAIN WITHOUT THEM, SAID SO (the user, 2026-12-01: "可以的") - with the sources kept
        # nearest to those asked for.
        dropped = [name for name in LOOSENED if asked[name]]
        if not found and dropped and str(args.get("words") or "").strip():
            found = look([], [])
            note = (f"Nothing with {' and '.join(dropped)} as asked ({'; '.join(f'{n}: {asked[n]}' for n in dropped)})"
                    f" - these are found without {'them' if len(dropped) > 1 else 'it'}.")
            if asked["sources"]:
                near = getattr(searcher.index, "sources_like", None)
                kept = near(asked["sources"]) if callable(near) else []
                if kept:
                    note += " Sources kept nearest to those asked: " + "; ".join(kept) + "."
        if not found:
            return {"found": [], "note": (note + " " if note else "") +
                    "nothing - other words, fewer filters, or a longer span of time"}
        wanted = _list(args.get("show"))
        if wanted:
            for one in found[:SHOWN_MOST]:
                one.update(searcher.extras.of(str(one.get("kind") or ""), str(one.get("id") or ""), wanted))
        out: Dict[str, Any] = {"found": _on_their_clock(found)}
        if note:
            out["note"] = note
        return out
    if name == "read_found":
        def tokens(value: Any) -> int:
            try:
                return max(0, min(4000, int(value or 0)))
            except (TypeError, ValueError):
                return 0
        said = searcher.read(str(args.get("id") or ""), before=tokens(args.get("before")),
                             after=tokens(args.get("after")))
        if said is None:
            return {"error": "nothing kept under that id"}
        return _on_their_clock(said)
    if name == "around":
        try:
            minutes = float(args.get("minutes") or 15)
        except (TypeError, ValueError):
            minutes = 15.0
        return _on_their_clock(searcher.around(str(args.get("id") or ""), minutes=max(1.0, min(240.0, minutes))))
    return {"error": f"no tool {name}"}


def add_tools(registry: Any, target: Any, works: Optional[Callable[[str], List[Dict[str, Any]]]] = None) -> None:
    """For the chat (agent/core/tools.py's registry)."""
    searcher = _searcher(target)
    if works is not None and searcher.extras.works is None:
        searcher.extras.works = works
    for name, spec in SPECS.items():
        if not registry.has(name):
            registry.add(ToolSpec(spec.name, spec.description, spec.input_schema, read_only=True),
                         lambda args, _name=name: run(searcher, _name, args))


def specs() -> List[ToolSpec]:
    return list(SPECS.values())


__all__ = ["SPECS", "NAMES", "Searcher", "run", "add_tools", "specs", "INDEXED_KINDS", "LIVE_KINDS"]
