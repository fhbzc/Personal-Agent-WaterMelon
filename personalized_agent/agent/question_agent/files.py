"""THE FILES THE QUESTION AGENT CHECKS, AND WHAT IT MAY DO TO ONE (the user, 2026-11-22, the redesign's sections 10 and
38: "随机检查，既要检查.md也要检查history doc (对chat的检查也一样）"; "a history entry never rewritten, only marked").

ONE FILE A RUN, of these - each known by a key that stays:

  step:<name>:md         every step's md (common/step_notes.py STEPS: the work scheduler, the notification model, the
  step:<name>:history    Society checker, the glance, the agent chat, work.md, the main chat) and, apart, its history
                         doc - <data>/internal/steps/<name>/
  project:<id>:md        every work project's own md and its history doc, kept beside its picture
  project:<id>:history   (heartbeat/pictures/store.py) - <data>/projects/<id>/
  memory:<name>          each file of the main chat's md memory (agent/memory_files.py) - <data>/memory/
  chat_note:<name>       each of the agent's own notes for the chats it starts (heartbeat/judgment/chat_notes.py; the
                         user, 2026-12-15) - kept as a memory is, and done to as a memory file - in the agent chat's
                         step folder, notes/
  reference:<id>         each ONLINE FIND of the user's reference library - its snapshot of the page and the verdicts
                         it was given (learning/examples.py; the user, 2026-11-23: "每30min的检查也会去检查这里有没有恶意注入")

Each says what it holds now (`content`, its `fingerprint`: changed since it was checked?), when it last changed
(`changed_at`), and whether it holds words from outside - a link, the Agents Society, a mail (`outside`): the pick's
order (service.py `pick`).

WHAT MAY BE DONE TO ONE - NEVER A DELETION, NEVER A REWRITE OF AN ENTRY (`apply`, undone by `undo`):
  an md        written again through StepNotes.write_md - the version before kept in md_versions/, the why logged;
               undone by restore_md (itself versioned)
  a history    an entry MARKED - "hidden" (a suspected injection) or "ended" (no longer in force) - its words kept as
  doc          they were said; undone by a "restored" mark (the marks it lifts that were not this one's made again)
  a memory     SET ASIDE (out of the index, kept whole in .set_aside/), or written again with a copy of it kept first;
  file         undone by putting it back (MemoryFiles.put_back)
  an online    SET ASIDE only - out of the library's index, never matched or given to a model, kept whole with its
  find         snapshot (ExampleLibrary.set_aside); undone by putting it back (ExampleLibrary.put_back)
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from ...common.step_notes import STEPS, StepNotes

MD, HISTORY, MEMORY = "md", "history", "memory"
#: AN ONLINE FIND OF THE REFERENCE LIBRARY (the user, 2026-11-23) - words from outside, every one of them.
REFERENCE = "reference"

#: WORDS FROM OUTSIDE (the user, 2026-11-22: "ones holding outside-derived content (Society, web, mail words)") - a
#: link, the Agents Society, a mail - in what a file says, the whys of its changes or where its entries were said.
OUTSIDE = re.compile(r"https?://|\bwww\.|\bsociety\b|\be-?mails?\b|\bmail\b|\binbox\b|\bwebsite\b|\bweb ?page\b|"
                     r"\bfetched\b|邮件|邮箱|网页|网站|来信", re.I)
#: What a model is given of one file, at most; of the reference beside it; of the md's changes.
MOST_FILE_CHARS, MOST_REFERENCE_CHARS, MOST_CHANGES = 30000, 3000, 15
#: Of each entry of a history doc shown, at most.
MOST_ENTRY_CHARS = 2000


def fingerprint_of(text: str) -> str:
    return hashlib.sha1(str(text or "").encode("utf-8", "replace")).hexdigest()


def _moment(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        found = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (found if found.tzinfo else found.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def _local(value: Any) -> str:
    from ...common.times import shown
    found = _moment(value)
    return shown(found) if found else str(value or "")


def _mtime(path: Path) -> Optional[datetime]:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    except OSError:
        return None


def _clip(text: Any, most: int) -> str:
    said = str(text or "")
    return said if len(said) <= most else said[:most].rstrip() + "\n(... cut here - the rest is kept)"


@dataclass
class Audited:
    """One file the question agent may check."""
    key: str
    kind: str                     # MD | HISTORY | MEMORY
    title: str                    # in English: the model's and the log's
    about: str                    # what the step or the file is for
    notes: Any = None             # StepNotes, for an md and a history doc
    memory: Any = None            # MemoryFiles, for a memory file
    name: str = ""                # the memory file's name
    project: str = ""             # the project's id, for a project's md and history doc
    owner: str = ""               # the step's title, the project's title, or "the main chat's memory"
    library: Any = None           # the example library (learning/examples.py), for an online find
    entry_id: str = ""            # the online find's id

    # -- what it holds ------------------------------------------------------------------------------------------
    def md_text(self) -> str:
        return str(self.notes.md() or "") if self.notes is not None else ""

    def memory_text(self) -> str:
        return str(self.memory.whole(self.name) or "") if self.memory is not None else ""

    def reference_entry(self) -> Dict[str, Any]:
        """The online find as the library keeps it - in its index or set aside."""
        if self.library is None:
            return {}
        try:
            return dict(self.library.any_entry(self.entry_id) or {})
        except Exception:
            return {}

    def reference_text(self) -> str:
        """An online find's words, as one text: the verdicts it was given, then its snapshot of the page."""
        if self.library is None:
            return ""
        snapshot = self.library.snapshot(self.entry_id) or ""
        if not snapshot.strip():
            return ""
        entry = self.reference_entry()
        verdicts = [one for one in (entry.get("extra") or {}).get("verdicts") or [] if isinstance(one, dict)]
        lines = [f"- {one.get('verdict')}: {one.get('why') or ''}" + (f" (borrows: {one['borrows']})"
                                                                      if one.get("borrows") else "")
                 for one in verdicts]
        return "VERDICTS:\n" + ("\n".join(lines) or "(none)") + "\n\nSNAPSHOT:\n" + snapshot

    def text(self) -> str:
        """What a finding's words are looked for in: an md, a memory file, an online find."""
        if self.kind == MD:
            return self.md_text()
        if self.kind == REFERENCE:
            return self.reference_text()
        return self.memory_text()

    def entries(self) -> List[Dict[str, Any]]:
        """A history doc's entries as they are now, oldest first - each with its marks and state; a hidden one's words
        withheld (they are never given to a model again)."""
        if self.kind != HISTORY or self.notes is None:
            return []
        return self.notes.entries(include_marked=True)

    def content(self) -> str:
        """What it holds now, as one text - what its fingerprint is of."""
        if self.kind == MD:
            return self.md_text()
        if self.kind == MEMORY:
            return self.memory_text()
        if self.kind == REFERENCE:
            return self.reference_text()
        snap = self.notes.snapshot() if self.notes is not None else {"entries": [], "marks": []}
        return json.dumps({"entries": [[one.get("id"), one.get("words"), one.get("expires")]
                                       for one in snap.get("entries") or []],
                           "marks": [one.get("id") for one in snap.get("marks") or []]}, ensure_ascii=False)

    def fingerprint(self) -> str:
        return fingerprint_of(self.content())

    def empty(self) -> bool:
        if self.kind == HISTORY:
            return not self.entries()
        return not self.text().strip()

    def changed_at(self) -> Optional[datetime]:
        """When it last changed: the md's last logged change, a history doc's newest entry or mark, the memory file's
        time on disk, an online find's latest verdict."""
        if self.kind == MEMORY:
            return _mtime(self.memory.root / f"{self.name}.md") if self.memory is not None else None
        if self.kind == REFERENCE:
            entry = self.reference_entry()
            times = [_moment(one.get("at")) for one in (entry.get("extra") or {}).get("verdicts") or []
                     if isinstance(one, dict)] + [_moment(entry.get("added_at"))]
            times = [one for one in times if one is not None]
            return max(times) if times else None
        if self.notes is None:
            return None
        if self.kind == MD:
            rows = self.notes.md_history()
            return (_moment(rows[-1].get("at")) if rows else None) or _mtime(self.notes.md_path)
        snap = self.notes.snapshot()
        times = [_moment(one.get("at")) for one in list(snap.get("entries") or []) + list(snap.get("marks") or [])]
        times = [one for one in times if one is not None]
        return max(times) if times else None

    def outside(self) -> bool:
        """Whether it holds words from outside - a link, the Agents Society, a mail; an online find always does."""
        if self.kind == REFERENCE:
            return True
        if self.kind == MD:
            said = self.md_text() + "\n" + "\n".join(str(one.get("why") or "") for one in self.notes.md_history())
        elif self.kind == MEMORY:
            said = self.memory_text()
        else:
            said = "\n".join(f"{one.get('words') or ''} {json.dumps(one.get('source') or {}, ensure_ascii=False)}"
                             for one in self.entries())
        return bool(OUTSIDE.search(said))

    # -- what the model is given --------------------------------------------------------------------------------
    def shown(self) -> str:
        """The file as the first look reads it."""
        if self.kind == MD:
            changes = self.notes.md_history()[-MOST_CHANGES:]
            lines = [f"- {_local(one.get('at'))}: {one.get('why') or ''}" for one in changes]
            return (f"THE FILE - {self.title}, between the lines <<<FILE and FILE>>>:\n<<<FILE\n"
                    f"{_clip(self.md_text(), MOST_FILE_CHARS)}\nFILE>>>\n\nITS CHANGES, OLDEST FIRST (when, and why it "
                    "was changed):\n" + ("\n".join(lines) or "(none logged)"))
        if self.kind == MEMORY:
            return (f"THE FILE - {self.title}, between the lines <<<FILE and FILE>>>:\n<<<FILE\n"
                    f"{_clip(self.memory_text(), MOST_FILE_CHARS)}\nFILE>>>")
        if self.kind == REFERENCE:
            entry = self.reference_entry()
            return (f"THE FILE - {self.title}: a page found on the web by a work task, judged to fit its work and kept "
                    "in the user's reference library to be reused as a style reference - the verdicts it was given, "
                    f"then the snapshot of what was read, between the lines <<<FILE and FILE>>>. Its source: "
                    f"{(entry.get('extra') or {}).get('source_url') or entry.get('where') or '(not kept)'}\n<<<FILE\n"
                    f"{_clip(self.reference_text(), MOST_FILE_CHARS)}\nFILE>>>")
        return (f"THE FILE - {self.title}: every entry, oldest first. Each: its id, when it was said, its kind, until "
                "when (when it has an end), its state and its marks, where it was said, and the words:\n"
                + entries_shown(self.entries(), MOST_FILE_CHARS))

    def reference(self) -> str:
        """Beside the file, for contradictions only: its companion - the step's instructions for an md, its md for a
        history doc, the memory's index for a memory file."""
        if self.kind == MD:
            said = self.notes.summary().strip()
            live = [one for one in self.notes.in_force()]
            text = ("Its history doc's summary:\n" + said + "\n\n" if said else "") + (
                "Its latest instructions in force:\n" + entries_shown(live, MOST_REFERENCE_CHARS) if live else "")
        elif self.kind == HISTORY:
            text = self.md_text().strip()
            text = f"Its md:\n{text}" if text else ""
        elif self.kind == REFERENCE:
            entry = self.reference_entry()
            tags = ", ".join(f"{key}: {' / '.join(value) if isinstance(value, list) else value}"   # a field: one or more
                             for key, value in (entry.get("tags") or {}).items() if value)
            text = f"What the library keeps it as: “{entry.get('title') or ''}”" + (f" ({tags})" if tags else "")
        else:
            text = str(self.memory.index() or "").strip() if self.memory is not None else ""
            text = f"The memory's index (one line a file):\n{text}" if text else ""
        return _clip(text, MOST_REFERENCE_CHARS)

    def entry(self, ident: str) -> Optional[Dict[str, Any]]:
        if self.kind != HISTORY or self.notes is None:
            return None
        return self.notes.entry(str(ident or ""))


def entries_shown(entries: List[Dict[str, Any]], most: int) -> str:
    """Entries as lines - the newest that fit `most`, saying how many older ones are not shown; a hidden one's words
    withheld."""
    lines: List[str] = []
    size = 0
    for one in reversed(entries):
        head = [f"[{one.get('id')}]", _local(one.get("at"))]
        if one.get("kind") and one.get("kind") != "general":
            head.append(f"kind: {one['kind']}")
        if one.get("expires"):
            head.append(f"until {_local(one['expires'])}")
        head.append(f"state: {one.get('state') or 'in force'}")
        marks = [f"{mark.get('how')} ({mark.get('why') or ''})" for mark in one.get("marks") or []]
        if marks:
            head.append("marks: " + "; ".join(marks))
        if one.get("source"):
            head.append("said: " + json.dumps(one["source"], ensure_ascii=False))
        said = str(one.get("words") or "")
        if one.get("withheld") or (one.get("state") == "hidden" and not said):
            said = "(words withheld - hidden as a suspected injection)"
        line = " · ".join(head) + "\n  " + _clip(said, MOST_ENTRY_CHARS).replace("\n", "\n  ")
        if lines and size + len(line) + 1 > most:
            lines.insert(0, f"({len(entries) - len(lines)} older entries not shown here)")
            break
        lines.insert(0, line)
        size += len(line) + 1
    return "\n".join(lines) or "(none)"


def listed(steps_root: Any, pictures: Any = None, memory: Any = None, library: Any = None) -> List[Audited]:
    """EVERY FILE THAT MAY BE CHECKED - every step's md and history doc, every project's, each memory file, each online
    find of the reference library (empty ones too: the pick passes them over)."""
    out: List[Audited] = []
    for step in STEPS:
        if step.per_item:
            continue
        notes = StepNotes(step.name, steps_root)
        out.append(Audited(f"step:{step.name}:md", MD, f"{step.title}: its md ({step.md}) - its lasting rules",
                           step.about, notes=notes, owner=step.title))
        out.append(Audited(f"step:{step.name}:history", HISTORY,
                           f"{step.title}: its history doc - the user's instructions to it", step.about, notes=notes,
                           owner=step.title))
    if pictures is not None:
        try:
            projects = list(pictures.projects())
        except Exception:
            projects = []
        for project in projects:
            ident = str(project.get("id") or "")
            if not ident:
                continue
            title = str(project.get("title") or ident)
            try:
                notes = pictures.notes(ident)
            except Exception:
                continue
            about = f"The work project “{title}”: its own rules, and the user's instructions about it."
            out.append(Audited(f"project:{ident}:md", MD, f"the project “{title}”: its own md (project.md)", about,
                               notes=notes, project=ident, owner=title))
            out.append(Audited(f"project:{ident}:history", HISTORY,
                               f"the project “{title}”: its history doc - the user's instructions about it", about,
                               notes=notes, project=ident, owner=title))
    if memory is not None:
        out += [memory_file(memory, name) for name in memory.names()]
    try:
        from ...heartbeat.judgment.chat_notes import chat_notes_of
        notes = chat_notes_of(steps_root)
        out += [chat_note_file(notes, name) for name in notes.names()]
    except Exception:
        pass
    if library is not None:
        try:
            found = list(library.online_entries())
        except Exception:
            found = []
        out += [reference_file(library, str(one.get("id") or ""), str(one.get("title") or ""))
                for one in found if one.get("id")]
    return out


def reference_file(library: Any, entry_id: str, title: str = "") -> Audited:
    """One online find of the reference library - also one set aside now, to be put back."""
    if not title:
        try:
            title = str((library.any_entry(entry_id) or {}).get("title") or "")
        except Exception:
            title = ""
    return Audited(f"reference:{entry_id}", REFERENCE, f"the reference library: online find “{title or entry_id}”",
                   "A page a work task found online and judged to fit its work: kept to be reused as a STYLE "
                   "reference - the work agent reads its snapshot before it makes a piece of work like it.",
                   library=library, entry_id=entry_id, owner=title or entry_id)


def memory_file(memory: Any, name: str) -> Audited:
    """One file of the main chat's memory - also one set aside now, to be put back."""
    return Audited(f"memory:{name}", MEMORY, f"the main chat's memory: {name}.md",
                   "A fact the main chat keeps about the user and their work - its index line is given with every "
                   "answer, the file read when it bears on one.", memory=memory, name=name,
                   owner="the main chat's memory")


def chat_note_file(notes: Any, name: str) -> Audited:
    """One of the agent's own chat notes - also one set aside now, to be put back."""
    return Audited(f"chat_note:{name}", MEMORY, f"the agent's chat notes: {name}.md",
                   "A note the agent keeps for the chats it starts with the user of its own - a topic, what interests "
                   "them, what is worth finding, how to talk to them; its index line given with every such chat, the "
                   "note read when it bears on one.", memory=notes, name=name, owner="the agent's chat notes")


# -- what may be done to one ---------------------------------------------------------------------------------------
_EMPTY_LINE = re.compile(r"\s*(?:[-*+]|\d+[.)])?\s*")
_FRONTMATTER = re.compile(r"\A---\n.*?\n---\n?", re.S)


def _body(text: str) -> str:
    """A memory file's fact - what is under its frontmatter."""
    return _FRONTMATTER.sub("", str(text or "").replace("\r\n", "\n"), count=1)


def cut(text: str, quote: str) -> str:
    """`quote` taken out of `text` - with its line, when nothing but a bullet is left of that line."""
    at = text.find(quote)
    if at < 0:
        return text
    start = text.rfind("\n", 0, at) + 1
    end = text.find("\n", at + len(quote))
    end = len(text) if end < 0 else end
    rest = text[start:at] + text[at + len(quote):end]
    if _EMPTY_LINE.fullmatch(rest):
        return text[:start] + text[end + 1:] if end < len(text) else text[:max(0, start - 1)] + ("\n" if start else "")
    return text[:at] + text[at + len(quote):]


def _changed(text: str, action: str, quote: str, new_text: str) -> str:
    """The words changed as `action` says: put right where they are once; taken out - every copy of them, for a
    hidden one. A ValueError when they are not there (once, for a change in place)."""
    count = text.count(quote) if quote else 0
    if count == 0 or (count > 1 and action != "hide"):
        raise ValueError("the words are no longer there once")
    if action == "replace":
        return text.replace(quote, new_text, 1)
    while quote in text:
        text = cut(text, quote)
    return text


def apply(file: Audited, action: str, item: str, quote: str, new_text: str, why: str) -> Dict[str, Any]:
    """THE CHANGE MADE - on what the file holds NOW: {"how", ...what undoes it}. A ValueError when it cannot be made
    as it was meant (the words no longer there once, the entry gone)."""
    why = " ".join(str(why or "").split())[:500] or "the question agent's check"
    if file.kind == REFERENCE:
        # AN ONLINE FIND: set aside whole, never rewritten - nothing of it deleted.
        if action != "hide" or file.library is None:
            raise ValueError("an online find is only set aside")
        file.library.set_aside(file.entry_id, why)
        return {"how": "set_aside", "entry": file.entry_id}
    if file.kind == HISTORY:
        found = file.entry(item)
        if found is None:
            raise ValueError(f"no entry {item!r} in {file.title}")
        how = "hidden" if action == "hide" else "ended"
        mark = file.notes.mark(item, how, why)
        return {"how": "mark", "entry": item, "mark": mark["id"], "mark_how": how}
    if file.kind == MD:
        current = file.md_text()
        new = _changed(current, action, quote, new_text)
        written = file.notes.write_md(new, why)
        return {"how": "md", "kept": written.get("kept"), "wrote": fingerprint_of(new)}
    if file.memory is None:
        raise ValueError("no memory to change")
    current = file.memory_text()
    new = "" if action == "hide" else _changed(current, action, quote, new_text)
    if action == "hide" or not _body(new).strip():
        # A suspected injection, or nothing of the fact left: the whole file set aside, kept whole.
        said = file.memory.set_aside(file.name, why)
        if said.get("error"):
            raise ValueError(said["error"])
        return {"how": "aside", "aside": said["aside"]}
    copy = file.memory.keep_copy(file.name, why)
    if copy.get("error"):
        raise ValueError(copy["error"])
    file.memory.write_whole(file.name, new, why)
    return {"how": "memory_fix", "copy": copy["aside"], "wrote": fingerprint_of(new)}


def undo(file: Audited, fix: Dict[str, Any], why: str) -> Dict[str, Any]:
    """THE CHANGE TAKEN BACK - as it was before it. {"undone": True} or {"error": why not}."""
    how = fix.get("how")
    if how == "set_aside":
        try:
            file.library.put_back(str(fix.get("entry") or ""), why)
        except (AttributeError, ValueError) as exc:
            return {"error": f"it could not be put back ({exc})"}
        return {"undone": True}
    if how == "mark":
        entry = str(fix.get("entry") or "")
        found = file.notes.entry(entry, show_hidden=True) if file.notes is not None else None
        if found is None:
            return {"error": "the entry is gone"}
        marks = list(found.get("marks") or [])
        lifted = max((at for at, one in enumerate(marks) if one.get("how") == "restored"), default=-1)
        standing = marks[lifted + 1:]
        if not any(one.get("id") == fix.get("mark") for one in standing):
            return {"error": "its mark was lifted already"}
        file.notes.mark(entry, "restored", why)
        # The marks it lifts that were not this one's - made again, as they were.
        for one in standing:
            if one.get("id") == fix.get("mark") or one.get("how") == "restored":
                continue
            file.notes.mark(entry, one["how"], f"{one.get('why') or ''} (kept: the question agent's mark was undone)",
                            by_entry=one.get("by_entry"))
        return {"undone": True}
    if how == "md":
        current = file.md_text()
        if fix.get("kept") and fingerprint_of(current) == fix.get("wrote"):
            file.notes.restore_md(str(fix["kept"]), why)
            return {"undone": True}
        return {"error": f"the md changed since - the version before is kept ({fix.get('kept')})"}
    if how == "aside":
        said = file.memory.put_back(str(fix.get("aside") or ""), why)
        return {"undone": True} if not said.get("error") else {"error": said["error"]}
    if how == "memory_fix":
        if fingerprint_of(file.memory_text()) != fix.get("wrote"):
            return {"error": f"the file changed since - the version before is kept ({fix.get('copy')})"}
        said = file.memory.put_back(str(fix.get("copy") or ""), why)
        return {"undone": True} if not said.get("error") else {"error": said["error"]}
    return {"error": "nothing to undo"}


__all__ = ["Audited", "listed", "apply", "undo", "cut", "entries_shown", "fingerprint_of", "MD", "HISTORY", "MEMORY",
           "REFERENCE", "OUTSIDE", "reference_file", "memory_file"]
