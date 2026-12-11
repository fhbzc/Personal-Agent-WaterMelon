"""EVERY CARD SAYS WHAT IT IS ABOUT (the user, 2026-11-23: "所有的event你得给我context, 我都不知道你是什么project的（描述里有，
然后more details要有associated project之类的信息)"; on a card that named a draft only by its id: "这个也是没头没尾的").

What a card the notification model tells carries of its matter, built by code from its entries (`of_entry`) - or from
the notice itself where there is no entry (an ask, a report: `of_notice`) - kept in its metadata as `context`:

    project, project_title      the associated project, by its title
    project_line, project_status    its picture's one line and where it stands
    todos                       the to-do(s) it is about, each {id, text}; `todo`, `todo_text` the first
    event                       the calendar event (a reminder) it is about: {id, title, at}
    source, source_words        where it came from - the work scheduler's class, the small batch or a work session's
                                run, a reminder, the Agents Society, the heartbeat
    when                        when it came in
    follows                     the card it follows up: {notification, title}
    opens                       what it names, each an Open button on the card (never an id in its words): a draft's
                                text, a file or a folder, a run's logs, a web page - {kind, ref, label}; with them
                                the file or folder its to-do links (its `where` in the picture) and each file its words
                                name, found in the project's own folders (`linked_opens`; the user, 2026-11-24: "这个怎么没有
                                open program list之类的东西可以让我打开")

The side panel draws its head line ("<project> · <to-do or event>") above the card's words and the rest under More
details (api/web/notes.js `sideContextHead`, `sideContextDetails`); a press on an Open asks /api/notify/open, which
opens only what the card itself names. A card made before (no `context`) is drawn as it always was.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

#: A Delegate work's draft (agent/work/delegate.py): its id.
DRAFT_ID = re.compile(r"^draft_[0-9a-f]{6,}$")
#: Opens on one card, at most.
MOST_OPENS = 6

log = logging.getLogger(__name__)


def _clip(value: Any, most: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= most else text[:most - 1] + "…"


def where_kind(where: Any) -> str:
    """WHAT A `where` IS: "draft" (a Delegate work's draft, by its id), "url", "file", "folder" - or "" (words, or a
    path that is not there)."""
    said = str(where or "").strip()
    if not said:
        return ""
    if DRAFT_ID.match(said):
        return "draft"
    if said.lower().startswith(("http://", "https://")):
        return "url"
    if not (("/" in said or "\\" in said) and len(said) < 1000):
        return ""
    try:
        path = Path(said)
        if path.is_dir():
            return "folder"
        if path.is_file():
            return "file"
    except (OSError, ValueError):
        return ""
    return ""


def _plain(text: str, *values: Any) -> str:
    return text.format(*values)


def label_of(kind: str, where: str, title: str = "", words: Optional[Callable[..., str]] = None) -> str:
    """How an Open is named on the card - for what it is, never by an id."""
    words = words or _plain
    if title:
        return _clip(title, 80)
    if kind == "draft":
        return words("The draft")
    if kind == "run":
        return words("The work's logs")
    if kind == "url":
        host = re.sub(r"^https?://", "", where).split("/")[0]
        return host or words("The page")
    return Path(where).name or where


def described(where: Any) -> str:
    """A `where` AS THE NOTIFICATION MODEL IS TOLD IT - a draft never by its id (decide.py `entry_view`)."""
    kind = where_kind(where)
    if kind == "draft":
        return "the agent's draft of it (Delegate work) - the card has its Open button: never write its id"
    if kind in ("file", "folder"):
        return (f"the {kind} {Path(str(where)).name} - the card has its Open button: name it by that, never by its "
                "whole path")
    return str(where or "")


def _resolved(where: str, folder: str) -> str:
    """A path given relative to its work's folder, made whole."""
    if not where or where_kind(where) or not folder:
        return where
    try:
        joined = Path(folder) / where
        return str(joined) if joined.exists() else where
    except (OSError, ValueError):
        return where


def opens_of(entry: Dict[str, Any], words: Optional[Callable[..., str]] = None) -> List[Dict[str, str]]:
    """EVERYTHING AN ENTRY NAMES, TO OPEN FROM THE CARD: its `where` (a draft, a file, a folder, a page), each thing it
    made, its work instruction, its run's logs."""
    folder = str(entry.get("folder") or "")
    out: List[Dict[str, str]] = []
    seen = set()

    def add(kind: str, ref: str, title: str = "") -> None:
        if kind and ref and (kind, ref) not in seen and len(out) < MOST_OPENS:
            seen.add((kind, ref))
            out.append({"kind": kind, "ref": ref, "label": label_of(kind, ref, title, words)})

    for one in entry.get("made") or []:
        if isinstance(one, dict):
            where = _resolved(str(one.get("where") or ""), folder)
            add(where_kind(where), where, str(one.get("title") or ""))
    for key in ("instruction", "where"):
        where = _resolved(str(entry.get(key) or ""), folder)
        add(where_kind(where), where, (words or _plain)("The work instruction") if key == "instruction" else "")
    if entry.get("run"):
        add("run", str(entry["run"]))
    return out


# == WHAT ITS TO-DO LINKS, AND THE FILES ITS WORDS NAME =================================================================
# The user, 2026-11-24, on a card that said "choose programs for the earliest deadlines in <name>_PhD项目表_Fall2027.xlsx"
# and had no Open for it: "这个怎么没有open program list之类的东西可以让我打开". A card's Opens are also the file or folder
# its to-do links (its `where` in the project's picture) and each file its words name - found ONLY in the project's own
# known folders (its picture's folders and resources, its to-dos' places, its work's folder; the folders its tasks name
# when the picture keeps none - learning/places.py `task_folders`), never a search of the whole disk; never a privacy
# folder's or file, one named like a secret, one only in the cloud, nor a folder a walk leaves alone (the rules of
# agent/playworld.py `names_in`: common/privacy_folders.py, common/walk_rules.py). The exact name first, then in another
# case; of several, the newest.

#: A file named in words: a name - letters, digits, CJK, underscores - a dot, an extension (a letter first), then
#: anything but a letter of the Latin alphabet or a digit ("…Fall2027.xlsx里" names "….xlsx").
_EXTENSION = re.compile(r"(?<=\w)\.([A-Za-z][A-Za-z0-9]{0,7})(?![A-Za-z0-9_])")
_WEB = re.compile(r"(?i)\b(?:https?|file)://\S+")
#: At most so many files looked at for one card, so many of the project's folders looked in.
NAMED_LOOKED_MOST, NAMED_FOLDERS_MOST = 5000, 12


def _joins(char: str, also: str) -> bool:
    """A character that would make a name found in words part of a longer one."""
    return bool(char) and char.isascii() and (char.isalnum() or char in also)


def _named_at(name: str, text: str, lowered: str) -> Optional[int]:
    """0: the name is in the words as it is; 1: in another case; None: not there (only as part of a longer name)."""
    for hay, needle, rank in ((text, name, 0), (lowered, name.lower(), 1)):
        at = hay.find(needle)
        while at >= 0:
            if not _joins(hay[at - 1] if at else "", "_-.") and not _joins(hay[at + len(needle):at + len(needle) + 1],
                                                                          "_"):
                return rank
            at = hay.find(needle, at + 1)
    return None


def _privacy(config: Any) -> Callable[[Any], bool]:
    from ...common.privacy_folders import is_private, roots as private_roots
    return (lambda path: is_private(path, config)) if private_roots(config) else (lambda path: False)


def project_places(structured: Dict[str, Any], todo_ids: List[str], pictures: Any = None, project: str = "",
                   folder: str = "") -> List[Any]:
    """THE PROJECT'S OWN KNOWN FOLDERS, where a file its card names is looked for: each (folder, walked into - False
    for one that holds everything, the home folder or the desktop: only the files right in it). Its picture's folders,
    the folders of its to-dos' places and of its resources, its work's folder; the folders its tasks name when the
    picture keeps none."""
    from ...heartbeat.experience.workspace import is_container
    from ...learning.places import on_disk
    out: List[Any] = []
    seen = set()

    def add(where: Any) -> None:
        if len(out) >= NAMED_FOLDERS_MOST or not str(where or "").strip():
            return
        try:
            path = on_disk(str(where))
            if path is None:
                return
            if path.is_file():
                path = path.parent
            if not path.is_dir():
                return
            key = os.path.normcase(str(path.resolve()))
        except (OSError, ValueError):
            return
        if key not in seen:
            seen.add(key)
            out.append((path, not is_container(path)))

    todos = {str(one.get("id")): one for one in structured.get("todos") or [] if isinstance(one, dict)}
    for ident in todo_ids:
        add((todos.get(ident) or {}).get("where"))
    for one in structured.get("folders") or []:
        add(one)
    for one in structured.get("resources") or []:
        if isinstance(one, dict) and str(one.get("kind") or "") != "page":
            add(one.get("where"))
    add(folder)
    # (A project's tasks' folders were read here when the card named none - the tasks went with the grouping, the
    # user, 2026-11-28; in v4-light a card's project is a thing, which had none.)
    return out


def named_files(text: Any, places: List[Any], config: Any = None, never: Any = (), most: int = MOST_OPENS
                ) -> List[str]:
    """THE FILES THE WORDS NAME, FOUND IN THESE FOLDERS (`project_places`) - one for each name: the exact name before
    one in another case, then the newest. Names only: no file is opened. [] when the words name no file."""
    from ...common.walk_rules import cloud_only, secret_name, skipped_folder
    text = _WEB.sub(" ", str(text or ""))
    suffixes = {"." + one.lower() for one in _EXTENSION.findall(text)}
    if not suffixes or not places:
        return []
    lowered = text.lower()
    private = _privacy(config)
    kept_out = [Path(str(one)) for one in never or ()]
    found: Dict[str, Any] = {}
    looked = 0
    for root, deep in places:
        try:
            if private(root):
                continue
        except Exception:
            continue
        for current, dirs, names in os.walk(root):
            here = Path(current)
            dirs[:] = [one for one in dirs if not skipped_folder(here / one, kept_out) and not private(here / one)] \
                if deep else []
            for name in names:
                looked += 1
                if os.path.splitext(name)[1].lower() not in suffixes:
                    continue
                rank = _named_at(name, text, lowered)
                if rank is None or secret_name(name):
                    continue
                path = here / name
                try:
                    info = path.stat()
                except OSError:
                    continue
                if cloud_only(info, name) or private(path):
                    continue
                one = (rank, -len(name), -float(info.st_mtime), str(path))
                if name.lower() not in found or one < found[name.lower()]:
                    found[name.lower()] = one
            if looked >= NAMED_LOOKED_MOST:
                break
        if looked >= NAMED_LOOKED_MOST:
            break
    return [one[3] for one in sorted(found.values())][:max(0, int(most))]


def _open_key(kind: str, ref: str) -> Any:
    if kind in ("file", "folder"):
        try:
            return ("path", os.path.normcase(os.path.abspath(ref)))
        except (TypeError, ValueError):
            pass
    return (kind, ref)


def linked_opens(opens: List[Dict[str, str]], structured: Dict[str, Any], todo_ids: List[str], texts: List[Any],
                 pictures: Any = None, project: str = "", folder: str = "",
                 words: Optional[Callable[..., str]] = None) -> List[Dict[str, str]]:
    """THE CARD'S OPENS WITH WHAT ITS TO-DOS LINK AND THE FILES ITS WORDS NAME (2026-11-24, above): after those it has,
    never one twice (a path by its place on disk), MOST_OPENS in all."""
    out = [dict(one) for one in opens or [] if isinstance(one, dict)][:MOST_OPENS]
    seen = {_open_key(str(one.get("kind") or ""), str(one.get("ref") or "")) for one in out}
    config = getattr(pictures, "config", None)
    from ...common.walk_rules import secret_name
    private = _privacy(config)

    def add(kind: str, ref: str) -> None:
        key = _open_key(kind, ref)
        if kind in ("file", "folder") and key not in seen and len(out) < MOST_OPENS:
            if private(ref) or (kind == "file" and secret_name(Path(ref).name)):
                return
            seen.add(key)
            out.append({"kind": kind, "ref": ref, "label": label_of(kind, ref, "", words)})

    todos = {str(one.get("id")): one for one in structured.get("todos") or [] if isinstance(one, dict)}
    for ident in todo_ids:
        where = str((todos.get(ident) or {}).get("where") or "")
        add(where_kind(where), where)
    text = "\n".join(str(one) for one in texts or [] if one)
    if len(out) < MOST_OPENS and _EXTENSION.search(_WEB.sub(" ", text)):
        places = project_places(structured, todo_ids, pictures, project, folder)
        never = getattr(getattr(pictures, "places", None), "never", ()) or ()
        for path in named_files(text, places, config, never, most=MOST_OPENS):
            add("file", path)
    return out


def with_named(context: Dict[str, Any], texts: List[Any], pictures: Any = None, folder: str = "",
               words: Optional[Callable[..., str]] = None) -> Dict[str, Any]:
    """A CARD'S CONTEXT WITH THE FILES ITS OWN WORDS NAME (the model's title and words, written after its context was
    built - service.py `_notice`): an Open for each found in its project's folders (`linked_opens`)."""
    if not isinstance(context, dict) or not any(texts or []):
        return context
    project = str(context.get("project") or "")
    structured = _picture(pictures, project)
    todo_ids = [str(one.get("id") or "") for one in context.get("todos") or [] if isinstance(one, dict)]
    opens = linked_opens(list(context.get("opens") or []), structured, [one for one in todo_ids if one], texts,
                         pictures, project, folder, words)
    return dict(context, opens=opens) if opens else context


def source_of(entry: Dict[str, Any], words: Optional[Callable[..., str]] = None) -> Dict[str, str]:
    """WHERE IT CAME FROM: {"source": a short key, "source_words": in the display language}."""
    words = words or _plain
    kind = str(entry.get("kind") or "")
    raw = str(entry.get("from") or "")
    said = str(entry.get("source") or "")
    if kind == "item":
        klass = str(entry.get("class_words") or entry.get("class") or "")
        if not klass:
            return {"source": "work_scheduler", "source_words": words("The work scheduler")}
        return {"source": "work_scheduler",
                "source_words": words("The work scheduler - its class: {0} (urgent)" if entry.get("urgent")
                                      else "The work scheduler - its class: {0}", klass)}
    if kind in ("deliverable", "not_done"):
        if raw == "small":
            return {"source": "small_batch", "source_words": words("The small batch (small to-dos worked in one go)")}
        return {"source": "work_session", "source_words": words("A work session's run - stopped by its reviewer"
                                                                if kind == "not_done" else "A work session's run")}
    if kind == "other":
        lowered = said.lower()
        if "society" in lowered:
            return {"source": "society", "source_words": words("The Agents Society")}
        if entry.get("schedule") or entry.get("time") or "reminder" in lowered:
            return {"source": "reminder", "source_words": words("A reminder ({0})", said) if said
                    else words("A reminder")}
        return {"source": "heartbeat", "source_words": said or words("The heartbeat")}
    return {"source": kind or "work", "source_words": said or kind or words("Your agent's work")}


def _picture(pictures: Any, project: str) -> Dict[str, Any]:
    if pictures is None or not project:
        return {}
    try:
        structured = (pictures.picture(project) or {}).get("structured")
    except Exception:
        return {}
    return structured if isinstance(structured, dict) else {}


def _todos(structured: Dict[str, Any], ids: List[str], given: Dict[str, str]) -> List[Dict[str, str]]:
    """The to-dos by id, their words from the picture - else as the entry gave them."""
    known = {str(one.get("id")): one for one in structured.get("todos") or [] if isinstance(one, dict)}
    out = []
    for ident in ids:
        text = str((known.get(ident) or {}).get("text") or given.get(ident) or "")
        if ident or text:
            out.append({"id": ident, "text": _clip(text, 200)})
    return out


def of_entry(entry: Dict[str, Any], pictures: Any = None, words: Optional[Callable[..., str]] = None) -> Dict[str, Any]:
    """THE CONTEXT OF A CARD MADE FROM ONE ENTRY (service.py `_from_handoff` / `_from_other`) - its words in the display
    language by `words` (the notification model's)."""
    project = str(entry.get("project") or "")
    structured = _picture(pictures, project)
    given = {str(key): str(value) for key, value in (entry.get("todo_texts") or {}).items()} \
        if isinstance(entry.get("todo_texts"), dict) else {}
    todo_ids = [str(one) for one in entry.get("todos") or [] if one]
    todos = _todos(structured, todo_ids, given)
    status = structured.get("status") if isinstance(structured.get("status"), dict) else {}
    # ITS TO-DOS' OWN PLACES AND THE FILES ITS WORDS NAME, AS OPENS TOO (2026-11-24: "这个怎么没有open program list之类的
    # 东西可以让我打开" - `linked_opens`): its title, words, summary, what is left, the words given with it, its to-dos'.
    texts = [entry.get("title"), entry.get("text"), entry.get("summary"), entry.get("status"),
             *[one for one in entry.get("left") or [] if isinstance(one, str)],
             *[one.get("text") for one in entry.get("items") or [] if isinstance(one, dict)],
             *[one for one in entry.get("words") or [] if isinstance(one, str)],
             *[one["text"] for one in todos]]
    opens = linked_opens(opens_of(entry, words), structured, todo_ids, texts, pictures, project,
                         str(entry.get("folder") or ""), words)
    out: Dict[str, Any] = {
        "project": project, "project_title": _clip(entry.get("project_title") or structured.get("title"), 160),
        "project_line": _clip(structured.get("one_line"), 240),
        "project_status": _clip(" - ".join(filter(None, [str(status.get("state") or ""), str(status.get("text") or "")])),
                                240),
        "todos": todos, "todo": todos[0]["id"] if todos else "", "todo_text": todos[0]["text"] if todos else "",
        "when": str(entry.get("at") or ""), **source_of(entry, words), "opens": opens}
    if entry.get("kind") == "other":
        # A REMINDER'S OWN: what it is, at its time.
        out["event"] = {"title": _clip(entry.get("title"), 160), "at": str(entry.get("time") or "")}
    return {key: value for key, value in out.items() if value not in ("", None, [], {})}


def of_notice(notice: Dict[str, Any], pictures: Any = None,
              words: Optional[Callable[..., str]] = None) -> Dict[str, Any]:
    """A CARD WITH NO ENTRY OF ITS OWN (an ask, a follow-up made by code): what its notice says it is about."""
    entry = {"kind": str(notice.get("kind") or ""), "project": notice.get("project"),
             "project_title": notice.get("project_title"), "todos": notice.get("todos") or [],
             "made": notice.get("made") or [], "run": notice.get("run") or "", "at": notice.get("at") or "",
             "source": notice.get("source") or "",
             # its own words, for the files they name (2026-11-24, `linked_opens`)
             "words": [str(notice.get(key) or "") for key in ("title", "say", "text")]}
    out = of_entry(entry, pictures, words)
    if notice.get("decision") == "ask":
        out.update(source="ask", source_words=(words or _plain)("Your agent's question: done away from the computer?"))
    elif not notice.get("kind"):
        out.pop("source", None)
        out.pop("source_words", None)
    return out


def head_line(context: Optional[Dict[str, Any]]) -> str:
    """"<project> · <to-do or event>" - the line above a card's words."""
    context = context if isinstance(context, dict) else {}
    event = context.get("event") if isinstance(context.get("event"), dict) else {}
    about = context.get("todo_text") or (" ".join(filter(None, [str(event.get("title") or ""),
                                                                 str(event.get("at") or "")])) if event else "")
    return " · ".join(one for one in (str(context.get("project_title") or ""), str(about or "")) if one)


def with_event(context: Dict[str, Any], task: Any) -> Dict[str, Any]:
    """The calendar event (a timed reminder) a card follows up, in its context."""
    if task is None:
        return context
    at = getattr(task, "scheduled_at", None)
    return dict(context, event={"id": str(getattr(task, "id", "") or ""), "title": _clip(getattr(task, "title", ""), 160),
                                "at": at.astimezone().strftime("%Y-%m-%d %H:%M") if at else ""})


__all__ = ["of_entry", "of_notice", "opens_of", "where_kind", "described", "head_line", "with_event", "source_of",
           "label_of", "DRAFT_ID", "linked_opens", "with_named", "named_files", "project_places"]
