"""FINDING WHOM TO ASK, AND WHAT PASSED WITH THEM (the user, 2026-12-01: "agent用现有的信息做不好的情况，可以考虑问别人的
agent ... 对人根据条件进行搜索" - "全加上"; "怎么问也是模型自己判断的，问的数字什么都没有上限"; "等待多久模型定").

Four tools, the same for every work session and the main chat:

- `find_people`: the user's contacts by conditions - their words (name, tags, who they are), what they know
  (`knows`), a tag (`tag`), how they stand to the user, where they are or work, whether their agent is on the Agents
  Society - in code, ranked by the search's own scoring; each with their card (people_cards.py): what they know (and,
  apart, what is only inferred of it), how they stood over time, the last word with them on the Agents Society, what
  passed with them. `knows` or `tag` naming a CATEGORY (heartbeat/connections/round.py, the Connections step's
  grouping; the user, 2026-12-04) finds every wording filed under it; the categories are listed with the first search.
- `read_asking_rules`: how to ask people (asking.md and what was said of it lately - common/step_notes.py "asking"; the
  user, 2026-12-04: "问人的规则另起 asking.md"). GIVEN WITH THE FIRST `find_people` of a run - or of the chat, again
  after RULES_AGAIN_SECONDS - and read at any time by asking: never read when nothing is asked of anyone.
- `note_asking_rule`: what asking taught, for next time, written into asking.md by the work or the chat that asked
  (common/step_notes.py `own_edits`) - the md is the agent's to keep, the user's word in it first.
- `note_with_person`: WHAT PASSED WITH SOMEONE, ADDED - never changed (heartbeat/connections/store.py
  `note_passed`): asked, answered, helped or not; when the letters themselves say it (sent, answered), the card
  says it already - only what they cannot say is noted.

Whom, how many, how often and how long to wait: the model's own judgement - nothing here limits it. Only the review
of what goes outside (agent/work_stage/reviewer.py) stands before a letter is sent.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable, Dict, List, Optional

from ..models.base import ToolSpec

log = logging.getLogger(__name__)

#: The chat given the rules again with a search after so long (a run: once).
RULES_AGAIN_SECONDS = 3600
#: People given at most by one search, by default and at most.
FOUND_DEFAULT, FOUND_MOST = 8, 25

RULES_SAID = ("HOW TO ASK PEOPLE HERE (asking.md - whom to ask what, how, what not to bother whom with; kept from "
              "what the user said and what asking taught before) - follow it before your own judgement:")
CATEGORIES_SAID = ("THE CATEGORIES of what the contacts know and of their tags - each with how many wordings it holds; "
                   "give one as `knows` or `tag` to find everyone under it, whatever their wording:")
#: The most categories of each kind listed with the first search.
MOST_CATEGORIES = 150

FIND_SPEC = ToolSpec(
    "find_people",
    "FIND WHOM TO ASK among the user's contacts, by any of: words (a name, a topic, a project), knows (a field or skill "
    "they know - a category from the list given with your first search finds every wording of it), tag, relationship "
    "(how they stand to the user), org, location, on_society (true: their agent is on the Agents Society, so it can be "
    "asked there). Each comes with their card: what they know and what shows it (what is only inferred, apart), how "
    "they stood over time, the last word with them on the Agents Society (sent, answered or not), what passed with "
    "them. Someone who knows often helps better and faster than the web - an answer, an introduction, a "
    "recommendation, their experience, a referral, a favour; whom, how many and how long to wait are yours to judge; each asked is a part of your wait (set_waiting). How to ask people here (asking.md) "
    "comes with your first search; read it any time with read_asking_rules.",
    {"type": "object", "properties": {
        "words": {"type": "string"}, "knows": {"type": "string"}, "tag": {"type": "string"},
        "relationship": {"type": "string"}, "org": {"type": "string"}, "location": {"type": "string"},
        "on_society": {"type": "boolean"}, "most": {"type": "integer"}}, "required": []})

RULES_SPEC = ToolSpec(
    "read_asking_rules",
    "Read how to ask people here (asking.md) and what was said of it lately - whom to ask what, how, what not to "
    "bother whom with. Read it before you ask anyone anything.",
    {"type": "object", "properties": {}, "required": []})

RULE_SPEC = ToolSpec(
    "note_asking_rule",
    "KEEP WHAT ASKING TAUGHT, for the next time anyone is asked (asking.md): once you asked someone and saw what came "
    "of it - a way of asking that worked or did not, who answers what, what not to bother whom with - add it, or put "
    "right a line it showed wrong. One or two short general lines, in English. What passed with one person goes on "
    "them instead (note_with_person). Most askings teach nothing new: then do not call it.",
    {"type": "object", "properties": {
        "old": {"type": "string", "description": "a passage of asking.md copied exactly, there once - empty to add"},
        "new": {"type": "string"},
        "why": {"type": "string", "description": "what in this asking showed it"}},
     "required": ["new", "why"]})

NOTE_SPEC = ToolSpec(
    "note_with_person",
    "NOTE WHAT PASSED WITH SOMEONE - added to them, never changing anything else: what you asked or talked about, what "
    "came of it (answered or not, right or not, helped or not), and what shows it (a message's id). Only what the "
    "letters themselves do not say - when they were sent and answered, their card says already.",
    {"type": "object", "properties": {
        "person": {"type": "string", "description": "their contact id (person_...)"},
        "what": {"type": "string", "description": "what passed, in a line or two"},
        "evidence": {"type": "array", "items": {"type": "string"}}},
     "required": ["person", "what"]})

SPECS = (FIND_SPEC, RULES_SPEC, RULE_SPEC, NOTE_SPEC)
NAMES = tuple(one.name for one in SPECS)


def _words(value: Any) -> str:
    return " ".join(str(value or "").split())


class PeopleAsk:
    """The four tools for one run, or for the chat. `rules()`: asking.md's notes (common/step_notes.StepNotes "asking")
    - or, in a test, its words; `by`: who notes what passed ("the chat", "a work: <thing>")."""

    def __init__(self, connections: Any, cards: Any, rules: Callable[[], Any], by: str = "",
                 clock: Callable[[], float] = time.time) -> None:
        self.connections, self.cards, self.rules, self.by, self.clock = connections, cards, rules, by, clock
        self._rules_at: Optional[float] = None
        self._categories_given = False

    def specs(self) -> List[ToolSpec]:
        return list(SPECS)

    def handles(self, name: str) -> bool:
        return name in NAMES

    def run(self, name: str, args: Dict[str, Any]) -> Any:
        if name == "find_people":
            return self.find(args or {})
        if name == "read_asking_rules":
            return self.read_rules()
        if name == "note_asking_rule":
            return self.note_rule(args or {})
        if name == "note_with_person":
            return self.note(args or {})
        return {"error": f"no tool {name}"}

    # -- the rules ---------------------------------------------------------------------------------------------------
    def _notes(self) -> Any:
        try:
            return self.rules()
        except Exception:
            log.debug("asking.md could not be opened", exc_info=True)
            return None

    def rules_text(self) -> str:
        said = self._notes()
        try:
            return str((said.context() if hasattr(said, "context") else said) or "").strip()
        except Exception:
            log.debug("the rules for asking people could not be read", exc_info=True)
            return ""

    def read_rules(self) -> Dict[str, Any]:
        self._rules_at = self.clock()
        said = self.rules_text()
        return {"rules": f"{RULES_SAID}\n{said}" if said else "Nothing is written on asking people yet."}

    def note_rule(self, args: Dict[str, Any]) -> Dict[str, Any]:
        from ..common.step_notes import own_edits
        notes = self._notes()
        if not hasattr(notes, "write_md"):
            return {"error": "asking.md cannot be written here"}
        if not _words(args.get("why")) or not str(args.get("new") or "").strip():
            return {"error": "give the line (new) and what in this asking showed it (why)"}
        made = own_edits(notes, [args], self.by or "the agent")
        return {"written": bool(made)} if made else {
            "written": False, "why": "the passage to change is not there once, the line is there already, or "
                                     "asking.md is full - read it with read_asking_rules"}

    # -- finding -----------------------------------------------------------------------------------------------------
    def find(self, args: Dict[str, Any]) -> Dict[str, Any]:
        from ..common.keyword_rank import rank_texts
        people = [one for one in self.connections.people() if not one.get("is_self") and not one.get("deleted")]
        knows, relationship = _words(args.get("knows")).casefold(), _words(args.get("relationship")).casefold()
        tag = _words(args.get("tag")).casefold()
        # A CATEGORY NAMED (the Connections step's grouping): every wording filed under it is a match.
        knows_in = {one.casefold() for one in self._wordings("knows", knows)}
        tags_in = {one.casefold() for one in self._wordings("tag", tag)}
        org, location = _words(args.get("org")).casefold(), _words(args.get("location")).casefold()
        on_society = args.get("on_society")
        society = self._on_society() if on_society is not None else set()

        def known(person: Dict[str, Any]) -> str:
            return " ; ".join(str(one.get("what") or "") for one in person.get("knows") or [] if isinstance(one, dict))

        def kept(person: Dict[str, Any]) -> bool:
            if knows and not (knows_in & {" ".join(str(one.get("what") or "").split()).casefold()
                                          for one in person.get("knows") or [] if isinstance(one, dict)}) \
                    and not all(word in known(person).casefold() for word in knows.split()):
                return False
            if tag and not (tags_in & {" ".join(str(one).split()).casefold() for one in person.get("tags") or []}) \
                    and not any(tag in str(one).casefold() for one in person.get("tags") or []):
                return False
            if relationship and not any(relationship in str(one).casefold()
                                        for one in person.get("relationships") or []):
                return False
            if org and not any(org in " ".join([str(one.get("org") or ""), str(one.get("role") or "")]).casefold()
                               for one in person.get("affiliations") or [] if isinstance(one, dict)):
                return False
            if location and not any(location in str(one).casefold()
                                    for one in [*(person.get("locations") or []), person.get("location") or ""]):
                return False
            if on_society is not None and (person["id"] in society) != bool(on_society):
                return False
            return True
        found = [one for one in people if kept(one)]
        words = _words(args.get("words")) or knows
        if words:
            # THE SEARCH'S OWN WORDS OF A CONTACT (agent/search/overlay.py): a field written replaces its own.
            from .search.overlay import searched
            ranked = rank_texts(words, found, lambda one: searched("person", str(one.get("id") or ""), {
                "title": " ".join([str(one.get("name") or ""), *[str(x) for x in one.get("aliases") or []]]),
                "body": " ".join([known(one), " ".join(one.get("tags") or []), str(one.get("summary") or ""),
                                  str(one.get("recent") or ""), str(one.get("profession") or ""),
                                  " ".join(str(x.get("org") or "") for x in one.get("affiliations") or []
                                           if isinstance(x, dict))])}),
                {"title": 2.0})
            first = [one for _score, one in ranked]
            # Without words, the order only: one found by a category's other wording is kept, after the rest.
            found = first if _words(args.get("words")) else (
                first + [one for one in found if one["id"] not in {two["id"] for two in first}])
        else:
            found.sort(key=lambda one: str(one.get("updated_at") or ""), reverse=True)
        try:
            most = max(1, min(FOUND_MOST, int(args.get("most") or FOUND_DEFAULT)))
        except (TypeError, ValueError):
            most = FOUND_DEFAULT
        cards = []
        for person in found[:most]:
            try:
                card = self.cards.card(person["id"])
            except Exception:
                card = None
            if card is not None:
                cards.append(self.cards.card_text(card))
        out: Dict[str, Any] = {"found": len(found), "people": "\n\n".join(cards) or "none found"}
        if not self._categories_given:
            self._categories_given = True
            listed = self.categories_text()
            if listed:
                out["categories"] = f"{CATEGORIES_SAID}\n{listed}"
        # HOW TO ASK, WITH THE FIRST SEARCH (the user, 2026-12-01: "work要问人的话再给他connections.md" - asking.md since 12-04)
        if self._rules_at is None or self.clock() - self._rules_at >= RULES_AGAIN_SECONDS:
            said = self.rules_text()
            self._rules_at = self.clock()
            if said:
                out["rules"] = f"{RULES_SAID}\n{said}"
        return out

    def _wordings(self, kind: str, named: str) -> List[str]:
        if not named:
            return []
        try:
            return list(self.connections.wordings_of(kind, named))
        except Exception:
            return []

    def categories_text(self) -> str:
        """The categories of what the contacts know and of their tags, a line each kind - "" when none is made yet."""
        lines = []
        for kind, title in (("knows", "knows"), ("tag", "tags")):
            try:
                made = self.connections.categories(kind)
            except Exception:
                made = {}
            if made:
                lines.append(f"{title}: " + "; ".join(f"{name} ({len(wordings)})" for name, wordings
                                                     in list(made.items())[:MOST_CATEGORIES]))
        return "\n".join(lines)

    def _on_society(self) -> set:
        """The contacts whose agent is on the Agents Society - by an account of theirs there."""
        db = getattr(self.connections, "db", None)
        if db is None:
            return set()
        try:
            rows = db.query("SELECT DISTINCT person_id FROM connection_accounts WHERE lower(platform) = "
                            "'agents society'")
        except Exception:
            return set()
        return {str(row["person_id"]) for row in rows}

    # -- what passed -------------------------------------------------------------------------------------------------
    def note(self, args: Dict[str, Any]) -> Dict[str, Any]:
        person = _words(args.get("person"))
        what = _words(args.get("what"))
        if not person or not what:
            return {"error": "give the person (their contact id) and what passed"}
        said = self.connections.note_passed(person, what, by=self.by or "the agent",
                                            evidence=[str(one) for one in args.get("evidence") or []])
        if said is None:
            return {"error": f"no contact {person} - find_people gives their id"}
        return {"noted": said}


def add_tools(registry: Any, people_ask: PeopleAsk) -> None:
    """The four tools, for the main chat."""
    for spec in SPECS:
        registry.add(spec, lambda args, _name=spec.name: people_ask.run(_name, args))


__all__ = ["PeopleAsk", "add_tools", "SPECS", "NAMES", "RULES_AGAIN_SECONDS"]
