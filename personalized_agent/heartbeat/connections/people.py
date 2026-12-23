"""Step 2 of the agent heartbeat: THE PEOPLE in a window of activity.

The user's decision: step 2 - who the user is - was paused, and its place is
this. From the same window step 1 read, and the states it wrote: who appears
(written to, met, read about, talked about), what they are to the user, and
what they are doing - each fact resting on the window's events, matched to
the people already known, and given the user's own changes as they stand on
the contacts (a person they deleted, dated, with their reason; what they set
themselves) so a person the user deleted is not added back on a hunch. NO
LESSONS (the user, 2026-11-22: the heartbeat judges from the user's activity
only): nothing learned of the contacts is searched for it or given.

Only what the user had in front of them: the agent signs in to nothing.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any, Dict, List, Optional

from .store import RELATIONSHIPS, ConnectionsStore, name_key, url_key

log = logging.getLogger(__name__)

#: At most this many people are written from one window.
MOST_WRITTEN = 30
#: ONLY THOSE THIS WINDOW NAMES IN FULL, THE REST AS AN INDEX OF NAMES (the user, 2026-11-24:
#: "1是可以做的" - the step was sent all 393 contacts every time, ~110K characters of a ~130K
#: prompt, to answer "no one" most of the time): the contacts named in the window or its states,
#: and the one each WeChat chat in it is with, are given whole - their details, accounts and
#: latest activity (`RECENT_ACTIVITY` items) - at most `MOST_WHOLE` of them and
#: `MOST_WHOLE_CHARS` of text; every other contact one short line, their name and other names
#: (all of them), so someone the window means by another name is still recognised, and
#: looked up whole with `look_up_contacts` (`look_up`). Anyone left out is still matched by name
#: and account when the answer is written.
#: NOTHING CUT (the user, 2026-12-02: "上限字数截断...统一删掉"): each one given in full has every other name, tag
#: and piece of their latest activity whole - and how many more there are, for `look_up_contacts`; the index every
#: contact, every other name. The characters are a SAFETY BOUND only, far above what it holds (~25k now).
RECENT_ACTIVITY = 5
MOST_WHOLE = 30
MOST_WHOLE_CHARS = 400_000
MOST_INDEX_CHARS = 400_000
#: Looked up at once, and found for one name, at most.
MOST_LOOKED_UP = 20
MOST_FOUND_EACH = 5

#: WHO COUNTS (the user, 2026-12-23: "又不是直接对话才算打交道"; "就正常新加就行，提到什么的都行，一起参加活动也行"): a
#: friend who came to a group meal, seen in the user's own group chats about it, was on few of its states - "only those
#: the user deals with" read a name in the user's own chats as one only read about.
INSTRUCTION = """KEEP THE USER'S CONTACTS FROM THE PEOPLE IN THE STATES - who they are,
what they are to the user, and the two lines that say so.

You work from THE PEOPLE IN THE STATES: for each state, who is in it - dealt
with, named or taking part (a listed contact's id, or a name not listed yet), what they did,
and what was seen of who they are, with the events it rests on. Nothing else
of the screen is given or needed. `open_by_id` reads an event or a state
whole; `look_up_contacts` reads a contact whole by a name, another name, an
account or an id. Nothing beyond them can be searched.

FOR EACH PERSON YOU WRITE, written again only when what
you were given changes them:
  - "relationship_line": one sentence - who they are and how they stand to the
    user ("A sociology professor at the university, the user's advisor").
  - "recent": one sentence - what has been going on with them lately, from the
    states and what they already had.
  - "knows": a field or skill each, in a few English words ("DNS setup", "US
    visa forms"), with the ids of the events that SHOW it (a paper of theirs,
    an answer they gave that was right, work of theirs the user used); one
    already listed, seen again, is said again with its new evidence. What
    they very likely know from WHO THEY ARE - their job, where they work and
    as what, their papers' or projects' topics as the window shows them ("a
    PhD student in NLP" -> "natural language processing") - is written too,
    with "inferred": true and "basis" saying from what; never from a name or
    a guess beyond what such a person surely knows.

SOMEONE IN THE USER'S OWN LIFE IS A CONTACT - talking with the user directly is
not needed. They count when the user wrote to them or had a message, mail,
comment or invitation from them; met, called, has a meeting with them; works
with them on a document, repository, paper, project or task; went to their page
as someone they know or are about to deal with (a recruiter, a reviewer, a new
collaborator); AND when the user's own chats, mails and channels name them or
talk of them (a friend a group chat jokes about, a colleague who posted in the
lab's channel), or they take part in the same thing as the user (a dinner, a
trip, a meeting, an event). Not someone only READ or WATCHED about - in the
news, an article, a video; the author of what they read; a public figure; a
name in search results, a feed, code, data or an example; a fictional
character - unless they are also in the user's life as above. Never the user
themselves.

ONLY WHAT THE WINDOW SHOWS, for each:
  - their name as written, other names (an English name, a nickname, a
    handle), and any account or profile seen (LinkedIn, GitHub, an email).
    A WeChat chat's name is THE USER'S OWN REMARK for the person: THEIR MAIN
    NAME COMES FROM IT ("林小雨 Rain lab" -> 林小雨; its other words among their
    other names or tags); a WeChat or group nickname or a name from the web is
    one of their OTHER names. A remark with no name in it ("爱笑的小林"): the
    name that suits best. A word that is not a name but how they stand to the
    user (学姐, 师兄, 老师, "my advisor") is NEVER one of their names - the user
    may have several 学姐 - it goes in "called", once you can tell whom it means.
  - what they are to the user, ONE OR MORE, THE MAIN ONE FIRST: family,
    partner, friend, colleague, manager, report, mentor, student, classmate,
    collaborator, client, recruiter, acquaintance, other - or one the user
    already uses (below);
  - their job; each organisation with their role there, the main one first;
    where they are. What they did is not written here: it is with the states.

THE USER'S CONTACTS ARE BELOW: those the states name and the one each WeChat
chat is with IN FULL; every other in the INDEX by name. Someone in the states
who is in the index under any name IS listed: `look_up_contacts` them before
writing. KEEP THE LIST RIGHT AND WITHOUT DUPLICATES - each person an "action":
  - "update": someone listed ("person_id"): what is new, and their two lines.
    The same person under another name, in another script (谭梅 / Mei Tan) or on
    another platform IS listed: check every name and account first. When their
    listed main name is not the one the user's remark gives them, "rename_to"
    with "why" (the old one stays among their other names); a name the user
    set stays.
  - "add": someone not listed at all. A DIFFERENT PERSON IS NOT AN UPDATE: names
    that cannot be one person's, or a different organisation, field or place
    with nothing tying them, are someone else; two people seen together (one
    email, one organisation, one paper) are two entries; never one person's id
    for another. In doubt, "add" - a duplicate is merged later, two people made
    one mixes their lives up.
  - "merge": two listed entries are one person - "person_id" kept, "same_as"
    the other, "why".
  - "split": a listed entry is more than one person (look at every contact,
    not only those here) - "person_id", "why", and "parts": each OTHER person
    in it with their "name", "aliases", "accounts" and "activity" (the ids in
    brackets); the entry keeps the rest.
  - "delete": a listed person who is not a contact by the rules above, with
    "why" - ONLY one marked "added by the agent, untouched".

THE USER'S OWN CHANGES are on the contacts below, and are their decisions: one
they DELETED is not added back or written about unless this window holds
strong evidence NEWER than the deletion that they matter now (working
together again, a meeting set) - then "add_back_because"; what they corrected
stays as they set it; what they removed as noise (a mailing list, a bot) is
not added again.

AN EMPTY LIST IS A GOOD ANSWER when no one is in the states and nothing needs
tidying. Nothing invented: a relationship, a job, a fact you did not see is
left out."""

RETURNS = """{
  "people": [
    {"action": "update | add | merge | split | delete",
     "person_id": "the listed person's id - for update, merge (the one kept) and delete; null for add",
     "same_as": "merge only: the id of the other entry, which becomes this one",
     "why": "merge, split and delete: why",
     "parts": [{"name": "split only: one other person in the entry", "aliases": [],
                "accounts": ["their handles or addresses, as listed"],
                "activity": ["their activity's ids, as listed"]}],
     "name": "their name as written",
     "rename_to": "update only, and only when needed: the main name they should have instead of the one listed - from the user's remark for them",
     "aliases": ["other names, handles"],
     "accounts": [{"platform": "linkedin|github|email|wechat|x|...", "handle": "...", "url": "..."}],
     "relationships": ["what they are to the user, the main one first - empty when the window does not show it"],
     "profession": "their job or profession, or empty",
     "affiliations": [{"org": "an organisation they are at", "role": "their role there"}],
     "location": "",
     "tags": ["a few words to find them by - a project, a topic, a group"],
     "knows": [{"what": "a field or skill, in a few English words", "evidence": ["the ids of the events that show it"], "inferred": "true only when guessed from who they are", "basis": "inferred only: from what - their job, org, papers"}],
     "relationship_line": "one sentence: who they are and how they stand to the user",
     "recent": "one sentence: what has been going on with them lately",
     "evidence": ["the ids of the events this person rests on"],
     "called": ["a word the user calls them by that is not a name - 学姐, 师兄, \"my advisor\" - never among their aliases"],
     "user_wrote": ["what THE USER wrote to them, word for word as the window shows it - a WeChat message the window marks as the user's (本人), an email or a reply they wrote - never what the person wrote; none when the window shows none"],
     "add_back_because": "ONLY for a person the user deleted: the strong, newer evidence that they matter now"}
  ],
  "md_edits": []
}"""


#: WORDS FOR HOW SOMEONE STANDS TO THE USER, NOT NAMES (the user, 2026-10-31:
#: the user may have several 学姐) - never matched as a name, kept as how the
#: user calls them.
STANDING_WORDS = frozenset("""
学姐 学长 师姐 师兄 师妹 师弟 学妹 学弟 老师 导师 老板 同学 室友 舍友 同事 领导 教授 师傅 师父
姐姐 哥哥 妹妹 弟弟 姐 哥 妹 弟 阿姨 叔叔 宝贝 亲爱的 老公 老婆 爸爸 妈妈 爸 妈
advisor adviser supervisor boss professor prof teacher mentor senior junior roommate
classmate colleague manager dear honey babe mom dad
""".split())


def standing_word(text: Any) -> bool:
    """Whether a "name" is a word for how they stand to the user (学姐, "my
    advisor", "the junior students") rather than a name of theirs."""
    word = " ".join(str(text or "").lower().split()).strip(" .")
    for lead in ("my ", "our ", "the ", "我的", "我们的", "我"):
        if word.startswith(lead):
            word = word[len(lead):].strip()
    word = word.rstrip("s") if word.endswith(("ors", "ers", "ents", "ates")) else word
    for tail in (" students", " student"):
        if word.endswith(tail):
            word = word[: -len(tail)].strip() or word
    return word in STANDING_WORDS or word in RELATIONSHIPS


def _named_in(person: Dict[str, Any], hay: str) -> bool:
    """Whether a person's name, or one of their other names, is in the
    window - a name of two Chinese, Japanese or Korean characters too, which
    is a whole name there (谭梅), as three letters are elsewhere. A word for
    how they stand to the user (学姐) is not a name of theirs."""
    for name in [person["name"], *[one for one in person["aliases"] if not standing_word(one)]]:
        key = name_key(name)
        if key and (len(key) >= 3 or (len(key) >= 2 and _wide(key))) and key in hay:
            return True
    return False


def _words(text: Any) -> str:
    """Text as words alone, a space between each and around them all: " ana ruiz wrote ". A
    line break escaped in JSON ("\\nAna") is a break, not an "n" of the name after it."""
    folded = unicodedata.normalize("NFKC", re.sub(r"\\[nrt]", " ", str(text or ""))).casefold()
    return " " + " ".join(re.findall(r"[^\W_]+", folded)) + " "


def _named_whole(person: Dict[str, Any], words: str, hay: str) -> bool:
    """Whether the window NAMES THEM, AS A WHOLE NAME (the user, 2026-11-24: who is given in
    full rests on it): a name in the Latin script, or any other written with spaces, as whole
    words - "Dan" is not in "and any", nor "Oran" in "for an hour", which the run-together
    match of `_named_in` found - or run together as a handle is ("anaruiz", "ana.ruiz@");
    a name of Chinese, Japanese or Korean characters within the text, as `_named_in` does.
    `words` is the text through `_words`, `hay` through `name_key`."""
    for name in [person["name"], *[one for one in person["aliases"] if not standing_word(one)]]:
        if _wide(name):
            key = name_key(name)
            if len(key) >= 2 and key in hay:
                return True
            continue
        parts = _words(name).split()
        if len("".join(parts)) < 3:
            continue
        if f" {' '.join(parts)} " in words or f" {''.join(parts)} " in words:
            return True
    return False


def _wide(text: str) -> bool:
    return any("\u3040" <= ch <= "\u9fff" or "\uac00" <= ch <= "\ud7af" for ch in text)


def _who_added(person: Dict[str, Any]) -> str:
    # WHAT THE USER SET, AS DATA ON THE CONTACT (the user, 2026-11-22: no lessons given to the
    # heartbeat): which of its fields they changed themselves - kept as they set them.
    mine = [str(one) for one in person.get("user_set") or [] if str(one)]
    if person.get("added_by") == "user":
        return "added by the user"
    return (f"added by the agent, changed by the user ({', '.join(mine)})" if mine
            else "added by the agent, untouched")


def _person_text(store: ConnectionsStore, person: Dict[str, Any], whole: bool,
                 most_activity: int = RECENT_ACTIVITY, activity_chars: int = 0) -> str:
    """One contact as the step reads them: everything known of them - or,
    `whole` False, a line. `activity_chars`: each piece of their activity cut
    to that many characters (0: whole)."""
    said = [f"[{person['id']}] {person['name']}"]
    if person["aliases"]:
        # Every other name: a name that is not theirs is how two people made
        # one are seen.
        said.append("also " + ", ".join(person["aliases"]))
    if person["deleted"]:
        said.append(f"DELETED by the {person['deleted_by'] or 'user'} on "
                    f"{person['deleted_at'][:10]}"
                    + (f" - {person['deleted_reason']}" if person["deleted_reason"] else ""))
        return " · ".join(said)
    if not whole:
        if person["org"]:
            said.append(person["org"])
        return " · ".join(said)
    if person["relationships"]:
        said.append("relationships: " + " / ".join(person["relationships"]))
    jobs = person.get("professions") or ([person["profession"]] if person["profession"] else [])
    if jobs:
        said.append(("jobs: " if len(jobs) > 1 else "job: ") + " / ".join(jobs))
    if person["affiliations"]:
        said.append("organisations: " + "; ".join(
            " at ".join(filter(None, [one.get("role"), one.get("org")]))
            for one in person["affiliations"][:5]))
    places = person.get("locations") or ([person["location"]] if person.get("location") else [])
    if places:
        said.append("in " + " / ".join(places))
    if person["tags"]:
        said.append("tags: " + ", ".join(person["tags"]))
    # WHAT THEY KNOW, as kept - said again with new evidence, never lost (2026-12-01)
    if person.get("knows"):
        said.append("knows: " + "; ".join(str(one.get("what") or "") + (" (inferred)" if one.get("inferred") else "")
                                          for one in person["knows"][-10:] if isinstance(one, dict)))
    accounts = [" ".join(filter(None, [one.get("platform"), one.get("handle"), one.get("url")]))
                for one in store.accounts(person["id"])[:6]]
    if accounts:
        said.append("accounts: " + "; ".join(accounts))
    said.append(_who_added(person))
    lines = [" · ".join(said)]
    shown = store.activity(person["id"], most_activity + 1)
    for one in shown[:most_activity]:
        what = " ".join(str(one["what"] or "").split())
        if activity_chars and len(what) > activity_chars:
            what = what[:activity_chars].rstrip() + "…"
        lines.append(f"    [{one['id']}] {str(one.get('at') or '')[:10] or 'undated'}: {what}")
    if len(shown) > most_activity:
        lines.append(f"    (earlier activity: `look_up_contacts` with their id shows more)")
    return "\n".join(lines)


def chats_in(events: Any) -> List[str]:
    """The WeChat chats a window's events are of - their names, as the user
    named them (wechat_store: `wechat_chat`)."""
    out: List[str] = []
    for event in events or []:
        data = (event or {}).get("data") if isinstance(event, dict) else None
        name = str((data or {}).get("wechat_chat") or "").strip()
        if name and name not in out:
            out.append(name)
    return out


def contact_of_chat(store: ConnectionsStore, chat: str) -> Optional[Dict[str, Any]]:
    """The one contact a WeChat chat is with: by a WeChat account of that
    name, else by their name or another name - one contact's alone, never a
    guess between two."""
    key = name_key(chat)
    if not key:
        return None
    by_account = {row["person_id"] for row in store.db.query(
        "SELECT person_id, handle FROM connection_accounts WHERE LOWER(platform) = 'wechat'")
        if name_key(row["handle"]) == key}
    if len(by_account) == 1:
        person = store.get(next(iter(by_account)))
        if person and not person["deleted"]:
            return person
    same = [one for one in store.people() if key in {
        name_key(one["name"]), *[name_key(alias) for alias in one["aliases"]
                                 if not standing_word(alias)]}]
    return same[0] if len(same) == 1 else None


def named(store: ConnectionsStore, events: Any, activity_text: str) -> str:
    """WHO IS IN THIS WINDOW (the user, 2026-10-31: a notification said 学姐
    where the chat's own name said who): the contact each WeChat chat in it
    is with, and every contact named in it - a line each, with their other
    names and what they are to the user - for the steps that write states
    and notifications to name people as the user's contacts name them."""
    hay = name_key(activity_text)
    lines, seen = [], set()
    for chat in chats_in(events):
        person = contact_of_chat(store, chat)
        if person is not None:
            seen.add(person["id"])
            lines.append(f"  the WeChat chat \"{chat}\" is with: {_line(person)}")
    for person in store.people():
        if person["id"] not in seen and _named_in(person, hay):
            seen.add(person["id"])
            lines.append(f"  named in it: {_line(person)}")
    return "\n".join(lines[:MOST_NAMED])


def _line(person: Dict[str, Any]) -> str:
    said = [f"[{person['id']}] {person['name']}"]
    if person["aliases"]:
        said.append("also " + ", ".join(person["aliases"]))
    if person["relationships"]:
        said.append("to the user: " + " / ".join(person["relationships"]))
    if person.get("called"):
        said.append("the user calls them " + ", ".join(person["called"][:6]))
    if person.get("org"):
        said.append(person["org"])
    return " · ".join(said)


#: At most this many people said to be in one window.
MOST_NAMED = 20


def link_wechat(store: ConnectionsStore) -> Dict[str, int]:
    """EACH WECHAT CHAT WITH ITS CONTACT, AND THE USER'S OWN WORDS IN IT KEPT
    (the user, 2026-10-31): a one-to-one chat not linked yet is linked to the
    one contact it is with (`contact_of_chat`); and of every linked chat, the
    messages WeChat's window marks as the user's own are kept with the
    contact - read before the raw screen's eight days let them go."""
    linked = kept = 0
    try:
        chats = store.db.query("SELECT id, peer_name, person_id FROM "
                               "listener_wechat_conversations WHERE kind != 'group'")
    except Exception:                  # pragma: no cover - no WeChat read here
        return {"linked": 0, "kept": 0}
    for chat in chats:
        person_id = str(chat["person_id"] or "")
        if not person_id:
            person = contact_of_chat(store, str(chat["peer_name"] or ""))
            if person is None:
                continue
            person_id = person["id"]
            store.db.execute("UPDATE listener_wechat_conversations SET person_id = ? WHERE id = ?",
                             (person_id, chat["id"]))
            linked += 1
        for message in store.db.query(
                "SELECT m.id, m.text, m.first_seen_at FROM listener_wechat_messages m "
                "WHERE m.conversation_id = ? AND m.sender_role = 'self' AND NOT EXISTS ("
                "SELECT 1 FROM listener_wechat_message_aliases a WHERE a.id = m.id) "
                "ORDER BY m.first_seen_at DESC LIMIT ?", (chat["id"], store.MOST_WRITING)):
            if store.add_writing(person_id, str(message["text"] or ""), channel="WeChat",
                                 at=str(message["first_seen_at"] or ""),
                                 source=f"wechat:{message['id']}"):
                kept += 1
    return {"linked": linked, "kept": kept}


def _recent(person: Dict[str, Any]) -> str:
    return person.get("last_activity_at") or person.get("updated_at") or ""


def _index_line(person: Dict[str, Any]) -> str:
    """A contact in the index: their name and their other names - how they
    are recognised - and nothing else; a word for how they stand to the user
    (学姐) is not a name of theirs. One deleted says so, dated, with why, so
    they are not added back on a hunch."""
    aliases = [" ".join(str(one).split()) for one in person["aliases"]
               if str(one).strip() and not standing_word(one)]
    line = person["name"] + (f" ({', '.join(aliases)})" if aliases else "")
    if person["deleted"]:
        why = " ".join(str(person["deleted_reason"] or "").split())
        line += (f" - DELETED by the {person['deleted_by'] or 'user'} on "
                 f"{person['deleted_at'][:10]}"
                 + (f": {why[:120]}{'…' if len(why) > 120 else ''}" if why else ""))
    return line


def in_full(store: ConnectionsStore, activity_text: str, events: Any = None,
            states_text: str = "") -> List[Dict[str, Any]]:
    """THE CONTACTS THIS WINDOW IS ABOUT, to be given whole (the user, 2026-11-24): the one each
    WeChat chat in it is with (`contact_of_chat`), then every contact named in its activity or
    in the states written from it, as a whole name (`_named_whole`) - the most recently active
    first - at most `MOST_WHOLE`."""
    text = f"{activity_text}\n{states_text}"
    hay, words = name_key(text), _words(text)
    people = store.people(include_deleted=True)
    chosen: List[Dict[str, Any]] = []
    for chat in chats_in(events):
        person = contact_of_chat(store, chat)
        if person is not None and person["id"] not in {one["id"] for one in chosen}:
            chosen.append(person)
    seen = {one["id"] for one in chosen}
    named = sorted((one for one in people
                    if one["id"] not in seen and _named_whole(one, words, hay)),
                   key=_recent, reverse=True)
    return (chosen + named)[:MOST_WHOLE]


def look_up(store: ConnectionsStore, queries: Any) -> Dict[str, Any]:
    """`look_up_contacts` (the user, 2026-11-24): each name, other name, account (a handle, an
    address) or id the step asks for, the contacts it is - whole, as those named in the window
    are given, with their id - those it names exactly first (the deleted among them, marked so),
    else those whose name, other names or details hold its words (`store.search`)."""
    asked = queries if isinstance(queries, list) else [queries]
    asked = [" ".join(str(one or "").split()) for one in asked]
    out: Dict[str, Any] = {}
    people = store.people(include_deleted=True)
    accounts = store.db.query("SELECT person_id, handle, url FROM connection_accounts")
    for query in [one for one in asked if one][:MOST_LOOKED_UP]:
        key = name_key(query)
        found: List[Dict[str, Any]] = []
        if query.startswith("person_"):
            person = store.get(query)
            found = [person] if person is not None and not person.get("is_self") else []
        elif key:
            address = url_key(query)
            owners = {row["person_id"] for row in accounts
                      if key == name_key(row["handle"])
                      or (address and address == url_key(row["url"]))}
            found = [one for one in people if one["id"] in owners or key in {
                name_key(one["name"]), *[name_key(alias) for alias in one["aliases"]]}]
            if not found:
                found = store.search(query, most=MOST_FOUND_EACH)
        out[query] = ([_person_text(store, one, whole=True, most_activity=2 * RECENT_ACTIVITY)
                       for one in found[:MOST_FOUND_EACH]]
                      or "no contact by this name, other name, account or id")
    return out


def context(store: ConnectionsStore, activity_text: str, events: Any = None,
            states_text: str = "") -> str:
    """What the step is given beside the window: THE CONTACTS IT IS ABOUT IN FULL - the one each
    WeChat chat in it is with, and those named in it or its states (`in_full`) - each with their
    details, accounts and latest activity, so a person is updated rather than added again, and
    what they did is not written twice; EVERY OTHER CONTACT IN AN INDEX, their names only (the
    user, 2026-11-24), to be recognised by and looked up whole (`look_up`); the user's own
    changes as they stand on them (deleted, dated, with why; what they set). No lessons (the
    user, 2026-11-22)."""
    people = store.people(include_deleted=True)
    lines, used = [], 0
    whole_ids = set()
    for one in in_full(store, activity_text, events, states_text):
        text = _person_text(store, one, whole=True)
        if lines and used + len(text) > MOST_WHOLE_CHARS:
            break
        used += len(text) + 1
        lines.append(text)
        whole_ids.add(one["id"])
    rest = sorted((one for one in people if one["id"] not in whole_ids and not one["deleted"]),
                  key=_recent, reverse=True)
    index, used, left = [], 0, 0
    for one in [*rest, *[one for one in people if one["id"] not in whole_ids and one["deleted"]]]:
        text = _index_line(one)
        if used + len(text) > MOST_INDEX_CHARS:
            left += 1
            continue
        used += len(text) + 1
        index.append(text)
    known = "\n".join(lines) or "None named in this window."
    if index:
        known += (f"\n\nTHE INDEX - every other contact ({len(index)}), a line each: their name, "
                  "and their other names in brackets. Someone the window means by one of these "
                  "is this contact: `look_up_contacts` with the name shows them whole, with "
                  "their id.\n" + "\n".join(index))
    if left:
        known += (f"\n({left} not listed: they are still matched by their names and accounts "
                  "when you add someone, and found by `look_up_contacts`.)")
    # THE RELATIONSHIPS ONLY (the user, 2026-12-04: "people 步去掉单位名、平台名清单，只留关系的固定选项" - "可以的"):
    # an organisation's or a platform's spelling is made one by code as it is written (store.canonical, with what
    # the Connections step merged), and a new one is merged by that step the next day.
    relationships = ", ".join(store.relationships_in_use())
    return (f"THE USER'S CONTACTS ({len(people)} - those this window is about in full, "
            f"{len(lines)}; the rest by name):\n"
            f"{known}\n\nRELATIONSHIPS IN USE - one that means one of these is written as it is here: "
            f"{relationships}")


def apply(store: ConnectionsStore, people: Any, evidence_known: Optional[set] = None,
          by: str = "agent", found_at: str = "") -> List[Dict[str, Any]]:
    """The step's answer, written: each person matched (by the id it gave,
    else by an account or the exact name) or added; a deleted one added back
    only with its reason; fields the user set left as they are (the store);
    each piece of activity added once. What was done with each, said."""
    out: List[Dict[str, Any]] = []
    if not isinstance(people, list):
        return out
    for entry in people[:MOST_WRITTEN]:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        accounts = [one for one in entry.get("accounts") or [] if isinstance(one, dict)]
        action = str(entry.get("action") or "").strip().lower() or (
            "update" if entry.get("person_id") else "add")
        row: Dict[str, Any] = {"name": name, "ok": False, "action": action}
        try:
            if action == "split":
                row.update(_split(store, entry, by))
                out.append(row)
                continue
            if action in ("delete", "merge"):
                row.update(_remove(store, action, entry, by))
                out.append(row)
                if action == "delete" or not row.get("ok"):
                    continue
                # Merged: what this window says of them goes to the one kept.
                row = {"name": name, "ok": False, "action": "update"}
            person = None
            if entry.get("person_id"):
                person = store.get(str(entry["person_id"]))
            if person is None:
                person = store.find(name, accounts)
            if person is not None and person.get("is_self"):
                # The user's own profile is kept from their public pages
                # only, never from what was on their screen.
                row.update(error="the user themselves")
                out.append(row)
                continue
            fields = {key: entry.get(key) for key in ("org", "role", "location", "profession")
                      if str(entry.get(key) or "").strip()}
            # THEIR TWO LINES (the user, 2026-11-25): who they are to the user (the contact's summary - one
            # the user wrote themselves stays theirs), and what has been going on with them lately.
            line = " ".join(str(entry.get("relationship_line") or "").split())
            if line and not (person is not None and "summary" in (person.get("user_set") or [])):
                fields["summary"] = line
            recent = " ".join(str(entry.get("recent") or "").split())
            if recent:
                fields["recent"] = recent
            # What they are to the user - the main one first: the usual ones,
            # or one the user already uses; never a new word of the model's.
            known = set(store.relationships_in_use())
            said = entry.get("relationships")
            said = said if isinstance(said, list) else [entry.get("relationship")]
            relationships = [one for one in (str(r or "").strip().lower() for r in said)
                             if one in known]
            if relationships:
                fields["relationships"] = relationships
            affiliations = [one for one in entry.get("affiliations") or []
                            if isinstance(one, dict) and str(one.get("org") or "").strip()]
            if affiliations:
                fields["affiliations"] = affiliations
                fields.pop("org", None)
                fields.pop("role", None)
            tags = [str(one) for one in entry.get("tags") or [] if str(one).strip()]
            aliases = [str(one) for one in entry.get("aliases") or [] if str(one).strip()]
            # A word for how they stand to the user is not a name of theirs.
            called = [one for one in aliases if standing_word(one)] + [
                str(one) for one in entry.get("called") or [] if str(one).strip()]
            aliases = [one for one in aliases if not standing_word(one)]
            if person is not None and person["deleted"]:
                because = str(entry.get("add_back_because") or "").strip()
                if not because:
                    row.update(person_id=person["id"], error="deleted by the user, and no "
                               "strong new evidence was given to add them back")
                    out.append(row)
                    continue
                person = store.restore(person["id"], by=by, reason=because)
                row["added_back"] = because
            if person is None:
                if not name:
                    row["error"] = "a person needs a name"
                    out.append(row)
                    continue
                person = store.add(name, by=by, reason="seen in the user's activity",
                                   found_at=found_at, aliases=aliases, tags=tags, **fields)
                row["added"] = True
            else:
                # THEIR MAIN NAME CHANGED (the user, 2026-11-03: the user's
                # WeChat remark for them, not a nickname seen first) - the
                # model's decision; never a name the user set themselves.
                rename = " ".join(str(entry.get("rename_to") or "").split())[:120]
                if rename and name_key(rename) != name_key(person["name"]):
                    if "name" in (person.get("user_set") or []):
                        row["rename_refused"] = "the user set this name themselves"
                    else:
                        old = person["name"]
                        person = store.edit(person["id"], by=by, found_at=found_at,
                                            reason=str(entry.get("why") or
                                                       "the name the user gives them")[:300],
                                            name=rename, aliases=[old])
                        row["renamed"] = {"from": old, "to": rename}
                more = dict(fields)
                if tags:
                    more["tags"] = tags
                if aliases or (name and name_key(name) != name_key(person["name"])):
                    more["aliases"] = [*aliases, *([name] if name and name_key(name)
                                                   != name_key(person["name"]) else [])]
                if more:
                    person = store.edit(person["id"], by=by, found_at=found_at,
                                        reason="seen in the user's activity", **more)
            for account in accounts:
                store.add_account(person["id"], str(account.get("platform") or ""),
                                  str(account.get("handle") or ""), str(account.get("url") or ""),
                                  source="the user's activity", found_at=found_at)
            if called:
                store.add_called(person["id"], called)
            # WHAT THEY KNOW, SEEN (the user, 2026-12-01: "全加上"): each with what shows it, first and last seen
            knows = [one for one in entry.get("knows") or [] if isinstance(one, dict) and str(one.get("what") or "").strip()]
            if knows:
                store.know(person["id"], knows, by=by, source="seen in the user's activity", at=found_at)
                row["knows"] = len(knows)
            # HOW THE USER WRITES TO THEM (2026-10-31): their own words, verbatim.
            wrote = 0
            for words in entry.get("user_wrote") or []:
                if isinstance(words, str) and store.add_writing(
                        person["id"], words, channel="screen", at=found_at,
                        source="the user's activity"):
                    wrote += 1
            if wrote:
                row["user_wrote"] = wrote
            # NO ACTIVITY WRITTEN ANY MORE (the user, 2026-11-25): what a person did is kept with the states
            # that name them (who is in which project - agent/states/items.py); the activity kept before stays.
            row.update(ok=True, person_id=person["id"], name=person["name"], activity=0)
        except Exception as exc:          # one person's failure is not the step's
            log.warning("could not write a person from the activity", exc_info=True)
            row["error"] = f"{type(exc).__name__}: {exc}"[:300]
        out.append(row)
    return out


def _split(store: ConnectionsStore, entry: Dict[str, Any], by: str) -> Dict[str, Any]:
    """A SPLIT the step asked for: an entry that is more than one person,
    each other person in it made an entry of their own (store.split)."""
    why = str(entry.get("why") or "").strip()
    person = store.get(str(entry.get("person_id") or ""))
    if person is None:
        return {"error": "no such person"}
    if not why:
        return {"person_id": person["id"], "error": "a split needs its why"}
    parts = [one for one in entry.get("parts") or [] if isinstance(one, dict)
             and str(one.get("name") or "").strip()]
    if not parts:
        return {"person_id": person["id"], "error": "a split needs the other people in it"}
    try:
        made = store.split(person["id"], parts, by=by, reason=why)
    except (KeyError, ValueError) as exc:
        return {"person_id": person["id"], "error": str(exc)}
    return {"ok": bool(made), "person_id": person["id"], "name": person["name"],
            "split_into": [one["name"] for one in made]}


def _remove(store: ConnectionsStore, action: str, entry: Dict[str, Any],
            by: str) -> Dict[str, Any]:
    """A DELETE or a MERGE the step asked for. Deleted only one the agent
    added and the user never changed - the user's own are theirs to remove
    - and kept, marked deleted, to be added back. Merged two entries that are
    one person. Never the user themselves."""
    why = str(entry.get("why") or "").strip()
    person = store.get(str(entry.get("person_id") or ""))
    if person is None:
        return {"error": "no such person"}
    if person.get("is_self"):
        return {"person_id": person["id"], "error": "the user themselves"}
    if not why:
        return {"person_id": person["id"], "error": f"a {action} needs its why"}
    if action == "delete":
        if person.get("added_by") == "user" or person.get("user_set"):
            return {"person_id": person["id"],
                    "error": "added or changed by the user: theirs to delete"}
        store.delete(person["id"], by=by, reason=why)
        return {"ok": True, "person_id": person["id"], "name": person["name"],
                "deleted": why}
    other = store.get(str(entry.get("same_as") or ""))
    if other is None or other["id"] == person["id"]:
        return {"person_id": person["id"], "error": "no other entry to merge"}
    if other.get("is_self"):
        return {"person_id": person["id"], "error": "the user themselves"}
    kept = store.merge(person["id"], other["id"], by=by, reason=why)
    return {"ok": True, "person_id": kept["id"], "name": kept["name"],
            "merged": other["name"]}
