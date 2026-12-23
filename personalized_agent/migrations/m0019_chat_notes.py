"""THE GLANCE'S ONE md, AND THE AGENT'S CHAT NOTES (the user, 2026-12-15: "小模型那个.md是告诉他什么时候要trigger ... 然后调用
大模型之后用.md告诉他要trigger什么"; "大模型可以存一个更完整的.md系统（就和chat一样，可以维持多个.md)").

What the user had, moved - their own words, never the application's defaults (resources/step_rules/):
- the heads-up's, the scam check's and the agent chat's mds into the glance's md (common/step_notes.py "glance"), each
  under a heading of its own; the agent chat's md stays where it is too - the user's rules for those chats;
- what interests them (interests.md), what was worth recommending (recommendation.md - what m0010 wrote into it before
  2026-12-03 left out) and each topic (agent_chat_topics.md) into the agent's chat notes, one a file
  (heartbeat/judgment/chat_notes.py) - a topic talked of with when, what was said and what came of it;
- the instructions in force of each old step's history doc into the new one's (the glance's, the agent chat's).
The old steps' folders are left as they were - their versions to be read. Run again, it finds the glance's md and the
notes' index there and changes nothing.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

PHASE = "data"
SUMMARY = "The glance's rules made one md, and the agent's chat notes made a folder of files."
BACKS_UP = ("steps",)

#: The old steps' folders and mds; which new step's md and history each goes to.
TO_GLANCE = (("heads_up", "heads_up.md", "Heads-up"), ("scam", "scam.md", "Scam warnings"),
             ("agent_chat", "agent_chat.md", "Starting a chat"))
HISTORY_TO = (("heads_up", "glance"), ("scam", "glance"), ("interests", "agent_chat"), ("recommendation", "agent_chat"),
              ("agent_chat_topics", "agent_chat"))
WHY = "moved here (2026-12-15): the glance's rules made one md, the agent's chat notes a folder of files"

_TOPIC = re.compile(r"^- \[(?P<id>[A-Za-z0-9_-]{1,20})\]\s*(?P<rest>.*)$")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def old_topics(text: str) -> List[Dict[str, str]]:
    """The topics of the old agent_chat_topics.md ("## Topics" / "## Talked about", a head line each, its details two
    spaces in)."""
    out: List[Dict[str, str]] = []
    section, current = "", None
    for raw in str(text or "").splitlines():
        stripped = raw.strip()
        if stripped.startswith("## "):
            low = stripped.lower()
            section = "talked" if low.startswith("## talked") else ("topics" if low.startswith("## topics") else "")
            current = None
            continue
        found = _TOPIC.match(stripped)
        if found and section:
            bits = [one.strip() for one in found.group("rest").split("|")]
            current = {"id": found.group("id"), "title": bits[0] if bits else "", "details": "",
                       "talked_section": "1" if section == "talked" else ""}
            for one in bits[1:]:
                key, sep, value = one.partition(":")
                if sep:
                    current[key.strip().lower()] = value.strip()
            out.append(current)
            continue
        if current is not None and raw.startswith("  ") and stripped:
            current["details"] = (current["details"] + "\n" + stripped).strip()
    return out


def _glance(root: Path) -> Optional[str]:
    from ..common.step_notes import StepNotes
    glance = StepNotes("glance", root)
    if glance.md_path.exists():
        return None
    from ..common.step_notes import REFLECTION_HEAD
    parts, learned = [], []
    for folder, md, head in TO_GLANCE:
        own, theirs = _apart(_read(root / folder / md), REFLECTION_HEAD)
        learned += theirs
        if own:
            parts.append(f"## {head}\n{own}")
    # WHAT THE REFLECTION LEARNED, ONE PART (the user, 2026-12-15: two such parts, one an md's - "合成一个"): at the end.
    if learned:
        parts.append("\n".join([REFLECTION_HEAD] + learned))
    if not parts:
        return None
    glance.write_md("\n\n".join(parts) + "\n", WHY)
    return "glance"


def _apart(text: str, head: str) -> "tuple":
    """An old md's own lines, and the lines of its part the reflection wrote (headed `head`, to the next heading)."""
    own, learned, inside = [], [], False
    for line in str(text or "").splitlines():
        if line.startswith("## "):
            inside = line.strip().lower() == head.lower()
            if inside:
                continue
        if inside:
            if line.strip():
                learned.append(line)
        else:
            own.append(line)
    return "\n".join(own).strip(), learned


def _histories(root: Path) -> int:
    from ..common.step_notes import StepNotes
    moved = 0
    for old, new in HISTORY_TO:
        if not (root / old / "history.jsonl").exists():
            continue
        # The old folder read as a known step's (its md file aside): the history doc's form is the same for every step.
        before = StepNotes(new, root, folder=root / old)
        target = StepNotes(new, root)
        there = {(one.get("words"), one.get("at")) for one in target.entries(include_marked=True)}
        for one in before.in_force():
            if (one.get("words"), one.get("at")) in there:
                continue
            target.append(one.get("words") or "", kind=one.get("kind") or "general", expires=one.get("expires"),
                          source=one.get("source"), at=one.get("at"))
            moved += 1
    return moved


def _notes(root: Path) -> List[str]:
    from ..heartbeat.judgment.chat_notes import INDEX, chat_notes_of
    from . import m0010_recommendation_rules as m10
    notes = chat_notes_of(root)
    if (notes.root / INDEX).exists():
        return []
    made: List[str] = []
    interests = _read(root / "interests" / "interests.md").strip()
    if interests:
        notes.write("interests", "What interests the user (their interests.md, moved here)", "interest", interests)
        made.append("interests")
    finds = _read(root / "recommendation" / "recommendation.md")
    if finds.startswith(m10.RULES):
        finds = finds[len(m10.RULES):]
    if finds.strip():
        notes.write("what-to-find", "What kinds of finds are worth bringing them (their recommendation.md, moved here)",
                    "find", finds.strip())
        made.append("what-to-find")
    for one in old_topics(_read(root / "agent_chat_topics" / "agent_chat_topics.md")):
        name = f"topic-{one['id'].lower()}"
        title = one.get("title") or one["id"]
        if notes.write(name, title, "topic", one.get("details") or title, when=one.get("when", ""),
                       until=one.get("until", "")).get("error"):
            continue
        if one.get("talked_section") or one.get("opened"):
            notes.talked(name, one.get("opened") or "before 2026-12-15", one.get("said") or "")
            if one.get("replied"):
                notes.outcome(name, one["replied"])
        made.append(name)
    return made


def run(ctx: Any) -> Dict[str, Any]:
    if getattr(ctx, "data_dir", None) is None:
        return {"note": "no data folder here"}
    from ..common.step_notes import steps_root
    root = Path(steps_root(ctx.data_dir))
    if not root.is_dir():
        return {"note": "no steps kept yet"}
    return {"glance": _glance(root) or "", "instructions_moved": _histories(root), "notes": _notes(root)}
