"""THE AGENT'S OWN NOTES FOR THE CHATS IT STARTS (the user, 2026-12-15: "大模型可以存一个更完整的.md系统（就和chat一样，可以维持
多个.md, 这样他可以自己出现更多样的内容，然后这些.md和每个的作用也会给reflection, reflection也可以改)").

A folder of Markdown files, one thing a file, kept as the main chat's memory is (agent/memory_files.py) - in the
"agent_chat" step's own folder (common/step_notes.py), `notes/` - and its INDEX.md, one line a file. A file's kind:
- "topic": something to bring up, when it suits ("when") and until when ("until"); once talked of, when it was opened
  ("talked"), the start of what was said ("said") and what came of it ("replied") - written by code;
- "interest": what interests the user - to talk of, or to find things about;
- "find": what kinds of things on the web are worth bringing them;
- "how": how to open a chat, what to say and how;
- "note": anything else worth keeping for the chats.

Who writes it: the large model, as it writes a chat (its tools, `tools_of`), and the reflection (agent/reflection/).
Every file written again or taken out is kept first in .set_aside/ - never deleted, put back as any memory is. Beside it,
the step's md (agent_chat.md) holds the user's own rules for these chats, from the chat, as the main chat's chat.md does;
the small model's rules of WHEN are another step's ("glance").

Who reads it: the minute's glance (look.py) is given the index's lines - topics talked of or past their day left out -
to know what there is to talk of; the large model the whole index (and a chosen topic's file whole), reading what else
bears on now with its tools; the morning recommendations the files of what interests them and what is worth finding.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from ...agent.memory_files import MOST_FILE, MOST_FILES, MemoryFiles, slug
from ...models.base import ToolSpec

log = logging.getLogger(__name__)

KINDS = ("topic", "interest", "find", "how", "note")
INDEX = "INDEX.md"
#: Where the folder is kept: in this step's folder (common/step_notes.py "agent_chat"), under this name.
STEP, FOLDER = "agent_chat", "notes"
#: A topic's own lines in its frontmatter, besides its name, its description and its kind - in this order.
TOPIC_FIELDS = ("when", "until", "talked", "said", "replied")
#: Of one field; of the files' words given whole (the reflection, the morning recommendations).
FIELD_CHARS, MOST_GIVEN = 300, 20000

_FRONT = re.compile(r"^---\n(?P<head>.*?)\n---\n?(?P<body>.*)$", re.S)


def chat_notes_of(steps_root: Any) -> "ChatNotes":
    """The folder, in the "agent_chat" step's folder under the steps' store (common/step_notes.py steps_root)."""
    return ChatNotes(Path(steps_root) / STEP / FOLDER)


def _one_line(value: Any, most: int = FIELD_CHARS) -> str:
    return " ".join(str(value or "").split())[:most]


def _day(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def parse(text: str) -> Dict[str, str]:
    """A file's frontmatter and its content: name, description, kind, the topic's fields, "content"."""
    found = _FRONT.match(str(text or "").replace("\r\n", "\n"))
    if not found:
        return {"content": str(text or "").strip()}
    head, out = found.group("head"), {"content": found.group("body").strip()}
    for key in ("name", "description", *TOPIC_FIELDS):
        line = re.search(rf"^{key}:[ \t]*(.*)$", head, re.M)
        if line:
            out[key] = line.group(1).strip()
    kind = re.search(r"^[ \t]+type:[ \t]*(.*)$", head, re.M)
    out["kind"] = kind.group(1).strip() if kind else "note"
    return out


class ChatNotes(MemoryFiles):
    KINDS = KINDS
    INDEX = INDEX

    # -- written -------------------------------------------------------------------------------------------------
    @staticmethod
    def _text(ident: str, description: str, kind: str, content: str, fields: Dict[str, str]) -> str:
        lines = ["---", f"name: {ident}", f"description: {description}", "metadata:", f"  type: {kind}"]
        if kind == "topic":
            lines += [f"{key}: {_one_line(fields.get(key))}" for key in TOPIC_FIELDS if _one_line(fields.get(key))]
        return "\n".join(lines) + "\n---\n\n" + content + "\n"

    def write(self, name: str, description: str, kind: str, content: str, when: str = "",
              until: str = "") -> Dict[str, Any]:
        """Kept, or kept again as now said - the file as it was kept first in .set_aside/ (put back as a memory is);
        its index line made again. A topic written again is a live one again: what was said of it before is in the
        copy kept."""
        ident = slug(name)
        kind = kind if kind in KINDS else "note"
        description = _one_line(description, 200)
        content = str(content or "").strip()[:MOST_FILE]
        if not content or not description:
            return {"error": "a note needs a line saying what it is and its content"}
        if self.whole(ident) is not None:
            self.keep_copy(ident, "before it was written again")
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            path = self.root / f"{ident}.md"
            new = not path.exists()
            if new and len(self.names()) >= MOST_FILES:
                return {"error": f"{MOST_FILES} notes are kept already - write one again or set one aside first"}
            path.write_text(self._text(ident, description, kind, content, {"when": when, "until": until}),
                            encoding="utf-8")
            self._index_line(ident, description)
        log.info("chat note %s: %s", "kept" if new else "kept again", ident)
        return {"kept": ident, "new": new}

    def _index_line(self, ident: str, description: Optional[str]) -> None:
        """ONE LINE A FILE: its kind, what it is - a topic's when, until, and whether it was talked of."""
        path = self.root / self.INDEX
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        mark = f"]({ident}.md)"
        lines = [one for one in lines if mark not in one]
        if description is not None:
            lines.append(self.line_of(ident) or f"- [{ident}]({ident}.md) — note: {_one_line(description, 200)}")
        path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")

    def line_of(self, ident: str) -> str:
        one = self.file(ident)
        if one is None:
            return ""
        line = f"- [{ident}]({ident}.md) — {one['kind']}: {one.get('description') or ''}"
        if one["kind"] == "topic":
            line += "".join(f" | {key}: {one[key]}" for key in ("when", "until", "talked") if one.get(key))
        return line

    def _set_fields(self, ident: str, **fields: str) -> bool:
        """A topic's own lines set by code (talked of, what came of it) - no copy kept: what code marks is no change
        of what the note says."""
        with self._lock:
            path = self.root / f"{slug(ident)}.md"
            try:
                one = parse(path.read_text(encoding="utf-8"))
            except OSError:
                return False
            if one.get("kind") != "topic":
                return False
            merged = {key: one.get(key, "") for key in TOPIC_FIELDS}
            merged.update({key: _one_line(value) for key, value in fields.items()})
            path.write_text(self._text(slug(ident), one.get("description", ""), "topic", one.get("content", ""),
                                       merged), encoding="utf-8")
        self._index_line(slug(ident), "")
        return True

    def talked(self, ident: str, opened: str, said: str) -> bool:
        """A live topic talked of in a chat the agent started: when, and the start of what was said."""
        one = self.file(ident)
        if one is None or one["kind"] != "topic" or one.get("talked"):
            return False
        return self._set_fields(ident, talked=opened, said=_one_line(said, 160))

    def outcome(self, ident: str, replied: str) -> bool:
        """What came of a topic's chat, once - False when it is no topic talked of, or has one."""
        one = self.file(ident)
        if one is None or one["kind"] != "topic" or not one.get("talked") or one.get("replied"):
            return False
        return self._set_fields(ident, replied=_one_line(replied, 120))

    # -- read ----------------------------------------------------------------------------------------------------
    def file(self, ident: str) -> Optional[Dict[str, str]]:
        text = self.whole(ident)
        if text is None:
            return None
        return dict(parse(text), name=slug(ident))

    def files(self) -> List[Dict[str, str]]:
        return [one for one in (self.file(name) for name in self.names()) if one is not None]

    @staticmethod
    def _live(one: Dict[str, str], today: date) -> bool:
        if one.get("kind") != "topic":
            return True
        until = _day(one.get("until"))
        return not one.get("talked") and (until is None or until >= today)

    def live_topics(self, today: Optional[date] = None) -> List[Dict[str, str]]:
        """The topics not talked of, not past their day: id (its file's name), title, when, until."""
        today = today or datetime.now().astimezone().date()
        return [{"id": one["name"], "title": one.get("description", ""), "when": one.get("when", ""),
                 "until": one.get("until", "")}
                for one in self.files() if one.get("kind") == "topic" and self._live(one, today)]

    def glance_lines(self, today: Optional[date] = None) -> List[str]:
        """THE INDEX AS THE MINUTE'S GLANCE SEES IT: a line a file - topics talked of or past their day left out."""
        today = today or datetime.now().astimezone().date()
        return [self.line_of(one["name"]) for one in self.files() if self._live(one, today)]

    def of_kinds(self, kinds: Iterable[str], most: int = MOST_GIVEN) -> str:
        """The words of every file of these kinds, each under its name - "" when there are none."""
        wanted = set(kinds)
        parts = [f"### {one['name']} ({one['kind']}: {one.get('description', '')})\n{one.get('content', '')}"
                 for one in self.files() if one.get("kind") in wanted]
        return "\n\n".join(parts)[:most]

    def whole_listing(self, most: int = MOST_GIVEN) -> str:
        """The index, then every file as it is kept - for the reflection writing them."""
        parts = [self.index() or "(no notes yet)"]
        parts += [f"### {name}\n{(self.whole(name) or '').strip()}" for name in self.names()]
        return "\n\n".join(parts)[:most]


# -- the large model's tools ------------------------------------------------------------------------------------------
def tools_of(notes: ChatNotes) -> List[Tuple[ToolSpec, Callable[[Dict[str, Any]], Any]]]:
    """Its tools - (spec, what runs it) - for the large model writing a chat (agent_chat.py)."""
    def read(args: Dict[str, Any]) -> Any:
        found = notes.read(str(args.get("name") or ""))
        return {"content": found} if found is not None else {"error": "no such note", "kept": notes.names()}

    def write(args: Dict[str, Any]) -> Any:
        return notes.write(str(args.get("name") or ""), str(args.get("description") or ""),
                           str(args.get("kind") or "note"), str(args.get("content") or ""),
                           when=str(args.get("when") or ""), until=str(args.get("until") or ""))

    def set_aside(args: Dict[str, Any]) -> Any:
        why = _one_line(args.get("why"), 300)
        if not why:
            return {"error": "say why it is set aside"}
        return notes.set_aside(str(args.get("name") or ""), why)

    return [
        (ToolSpec("notes_read", "Read one of your notes for these chats, by its name in the index.",
                  {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
                  read_only=True), read),
        (ToolSpec("notes_write",
                  "Keep a note for the chats you start - a file of its own, listed in your notes' index, given you "
                  "every time from now on: a topic to bring up later (with when it suits and until when), what you "
                  "learned interests them, what kinds of finds are worth bringing them, how to open with them. One "
                  "thing a file; a note already kept (see the index) is written again under the same name, never "
                  "twice. Never a password, a code or a number of theirs, and nothing only for now.",
                  {"type": "object", "properties": {
                      "name": {"type": "string", "description": "short, lower case, words joined by - ; the same name "
                                                                "writes it again"},
                      "description": {"type": "string", "description": "one line: what it is - its index line"},
                      "kind": {"type": "string", "enum": list(KINDS)},
                      "content": {"type": "string", "description": "the note; for a topic, what to say and what it "
                                                                   "rests on"},
                      "when": {"type": "string", "description": "a topic only: when it suits"},
                      "until": {"type": "string", "description": "a topic only: until when, YYYY-MM-DD"}},
                   "required": ["name", "description", "kind", "content"]}), write),
        (ToolSpec("notes_set_aside",
                  "Take a note out of your notes - one no longer true, or the user would not want. Kept apart, never "
                  "deleted.",
                  {"type": "object", "properties": {"name": {"type": "string"}, "why": {"type": "string"}},
                   "required": ["name", "why"]}), set_aside),
    ]


__all__ = ["ChatNotes", "chat_notes_of", "tools_of", "parse", "KINDS", "INDEX", "STEP", "FOLDER"]
