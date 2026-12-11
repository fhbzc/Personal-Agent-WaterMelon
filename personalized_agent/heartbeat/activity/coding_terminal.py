"""A CODING ASSISTANT'S TERMINAL, READ BY ITS CONVERSATION (the user, 2026-12-02: "差异行，代码行，知道是哪个文件, 改了多少
行就行。工具调用行要不就不要了？然后claude的回复和我的打的话要全读").

What the user said to Claude Code and what it replied come whole from its transcript (assistant.message), and each
file it changed with how many lines (assistant.edited) - only what was said and done in the heartbeat's window. The
terminal's reading of the same session then leaves out what is there already, or says nothing worth reading:

  - an edit's block - `● Update(path)`, its `⎿ Added 9 lines, removed 1 line` and its numbered code lines - when the
    transcript has that file changed in the window (assistant.edited);
  - numbered code lines running on from a block read earlier (two or more, each a few above the last);
  - a tool call's line - `● Bash(...)`, `● Read(...)` - its `⎿` lines and the counts it is folded into ("Read 1 file",
    "Ran 2 shell commands");
  - a line of a reply or of what the user typed, when the same words are in the transcript (SEEN_PIECE).

ONLY WHERE IT IS SURE (the user, 2026-12-02: "你怎么知道哪个截屏是claude相关的东西，会不会搞错呢"): a terminal whose title
carries Claude Code's mark, or whose reading has two of its own signs, and only in a window whose transcript was
written to. A line it is not sure of stays - left in, the worst is a line said twice. The reading itself is kept
whole (open_by_id reads it).
"""

from __future__ import annotations

import difflib
import os
import re
from typing import Any, Dict, List, Sequence, Set

from .operations import TERMINAL_PROGRAMS

#: The marks Claude Code puts before a terminal's title: its star while idle, its spinner while it works.
TITLE_MARKS = "✳✻✶✢·◐◑◒◓⠁⠂⠄⠈⠐⠠⡀⢀⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
#: A piece of a line this long or longer is matched against the transcript (as web_records.SEEN_PIECE).
SEEN_PIECE = 15

_TOOL_CALL = re.compile(r"^[●⏺]\s*([A-Za-z][\w-]*)\((.*)\)\s*$")
_EDIT_TOOLS = ("Update", "Write", "Edit", "MultiEdit", "NotebookEdit", "Create")
_RESULT = re.compile(r"^\s*⎿")
_NUMBERED = re.compile(r"^\s*(\d{1,6})\s+[+-]?\s*\S")
_FOLDED_CALLS = re.compile(
    r"^\s*(Read|Ran|Searched|Wrote|Edited|Updated|Listed|Fetched|Found|Called|Loaded|Running|Waiting)\b.*"
    r"(\bfiles?\b|\bcommands?\b|\blines?\b|\bpatterns?\b|\bdirector(y|ies)\b|\btools?\b|…|\(ctrl\+o)", re.I)
_EXPAND = re.compile(r"\(ctrl\+o to expand\)|^\s*…\s*\+\d+ lines")
#: Its own status, said by the transcript's times: a spinner's "Creating… (12s · ↓ 727 tokens)", "Brewed for 19m 24s ·
#: done 6:35 PM", the mode line, the input box's rules, a lone code line numbered as a diff numbers it.
_STATUS = re.compile(r"^\s*(?:[✢✻✽✶✳*·⏺]\s*)?[A-Z][a-z]+(?:ing)?…\s*\(\d|^\s*[✢✻✽✶✳*·]\s*[A-Z][a-z]+ for \d+[ms]"
                     r"|^\s*⏵⏵|^\s*[─━]{8,}|^\s*\? for shortcuts|^\s*[●⏺]\s.{0,120}· \d+(?:m \d+)?s\s*$|^\s*\d{1,6}(?:\s{2,}|\s[+-]\s)\S")
_OVERLAY = re.compile(r"\s*(?:\d+ new messages? )?(?:Jump to bottom )?\(ctrl\+End\) ↓\s*")
_TAGGED = re.compile(r"<(system-reminder|task-notification|local-command-caveat)>.*?</\1>", re.S)
_NOT_TYPED = ("<task-notification", "<local-command-", "<command-name", "<command-message")


def is_terminal(application: str) -> bool:
    program = str(application or "").lower()
    return any(name in program for name in TERMINAL_PROGRAMS)


def _words(text: str) -> str:
    return " ".join(str(text or "").casefold().split())


def _signs(text: str) -> int:
    return (("⎿" in text) + bool(re.search(r"^[●⏺] ", text, re.M)) + bool(re.search(r"✻ \w+ for \d", text))
            + ("⏵⏵" in text) + ("? for shortcuts" in text))


def looks_like_claude_code(data: Dict[str, Any]) -> bool:
    title = str(data.get("window_title") or data.get("title") or "").lstrip()
    return bool(title) and title[0] in TITLE_MARKS or _signs(str(data.get("text") or data.get("content") or "")) >= 2


def said_by_the_user(text: str) -> str:
    """What of a user's turn the user typed or pasted: a notice the assistant was handed is not theirs, and the
    reminders wrapped into a turn are left out."""
    stripped = str(text or "").lstrip()
    if stripped.startswith(_NOT_TYPED):
        return ""
    return _TAGGED.sub("", str(text or "")).strip()


def lines_changed(name: str, given: Dict[str, Any]) -> tuple:
    """(added, removed) lines of one edit, from the tool's own input."""
    def count(old: str, new: str) -> tuple:
        added = removed = 0
        for line in difflib.ndiff(str(old or "").splitlines(), str(new or "").splitlines()):
            if line.startswith("+ "):
                added += 1
            elif line.startswith("- "):
                removed += 1
        return added, removed
    if name == "Write":
        return len(str(given.get("content") or "").splitlines()), 0
    if name == "MultiEdit":
        added = removed = 0
        for one in given.get("edits") or []:
            a, r = count((one or {}).get("old_string"), (one or {}).get("new_string"))
            added, removed = added + a, removed + r
        return added, removed
    if name == "NotebookEdit":
        return len(str(given.get("new_source") or "").splitlines()), 0
    return count(given.get("old_string"), given.get("new_string"))


def _base(path: str) -> str:
    return os.path.basename(str(path or "").replace("\\", "/").rstrip("/")).lower()


def tidy(raw: Sequence[Dict[str, Any]]) -> None:
    """The window's events, in place: the conversation's turns given as what they are, the edits counted, and each
    Claude Code terminal's reading left without what they already say (the module's docstring)."""
    said: List[str] = []
    edited: Set[str] = set()
    totals: Dict[tuple, List[int]] = {}
    for event in raw:
        kind, data = event.get("event_type"), event.get("data") or {}
        if kind == "assistant.message":
            text = str(data.get("text") or "")
            if data.get("role") == "user":
                text = said_by_the_user(text)
            data.pop("text", None)
            if text:
                said.append(text)
                who = ("THE USER" if data.get("role") == "user"
                       # sent into the session by this application itself (agent/coding_sessions.py), not the user
                       else "THIS AGENT (sent into the session)" if data.get("role") == "agent"
                       else str(data.get("tool") or "THE ASSISTANT").upper())
                data["content"] = f"{who}{' (a helper it ran)' if data.get('sidechain') else ''}: {text}"
            project = str(data.get("project") or "")
            if project:
                data["title"] = f"session in {project}"
        elif kind == "assistant.edited":
            edited.add(_base(data.get("path")))
            key = (data.get("session_id"), data.get("path"))
            total = totals.setdefault(key, [0, 0, 0])
            total[0] += int(data.get("added") or 0)
            total[1] += int(data.get("removed") or 0)
            total[2] += 1
    for event in raw:
        data = event.get("data") or {}
        if event.get("event_type") == "assistant.edited":
            added, removed, times = totals.get((data.get("session_id"), data.get("path")), [0, 0, 0])
            data["title"] = (f"changed {times} time{'' if times == 1 else 's'}: +{added} -{removed} lines")
    if not said and not edited:
        return                               # no transcript in this window: nothing to be sure of
    heard = _words("\n".join(said))
    for event in raw:
        if event.get("event_type") != "screen.text" or not is_terminal(event.get("application")):
            continue
        data = event.get("data") or {}
        key = "content" if data.get("content") else "text"
        if not looks_like_claude_code(data):
            continue
        kept = _left(str(data.get(key) or ""), heard, edited)
        if kept != data.get(key):
            data[key] = kept
            data["claude_code_tidied"] = True


def _in_conversation(line: str, heard: str) -> bool:
    """Whether a line is of the conversation: one of its pieces of SEEN_PIECE or more is in it word for word - a
    line cut where the terminal wrapped it, or ending in a broken character, still has one - or, a short line, all."""
    bare = re.sub(r"^\s*(?:[●⏺>]|❯)\s*", "", line).replace("�", " ")
    pieces = [_words(one) for one in re.split(r"(?<=[.!?。！？：:；;，,])\s*", bare)]
    long = [one for one in pieces if len(one) >= SEEN_PIECE]
    if long:
        return any(one in heard for one in long)
    whole = _words(bare)
    return len(whole) >= 6 and whole in heard


def _left(text: str, heard: str, edited: Set[str]) -> str:
    lines = [_OVERLAY.sub(" ", one).rstrip() for one in text.splitlines()]
    out: List[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        call = _TOOL_CALL.match(line.strip())
        if call:
            name, inside = call.group(1), call.group(2)
            if name in _EDIT_TOOLS and _base(inside) not in edited:
                out.append(line)                 # an edit the transcript does not have: kept as it is
                i += 1
                continue
            i += 1
            while i < len(lines) and (_RESULT.match(lines[i]) or _EXPAND.search(lines[i])
                                      or (name in _EDIT_TOOLS and _NUMBERED.match(lines[i]))):
                i += 1
            continue
        if ((len(line) < 80 and _FOLDED_CALLS.match(line)) or _RESULT.match(line) or _EXPAND.search(line)
                or _STATUS.search(line)):
            i += 1
            continue
        run = _numbered_run(lines, i)
        if run:
            i += run
            continue
        if line.strip() and _in_conversation(line, heard):
            i += 1
            continue
        out.append(line)
        i += 1
    return "\n".join(out)


def _numbered_run(lines: List[str], start: int) -> int:
    """How many lines from `start` are code lines numbered as a diff numbers them: two or more, each number a few
    above the one before (a deleted line between). 0 - not such a run."""
    numbers = []
    for line in lines[start:]:
        found = _NUMBERED.match(line)
        if not found:
            break
        n = int(found.group(1))
        if numbers and not (numbers[-1] <= n <= numbers[-1] + 3):
            break
        numbers.append(n)
    return len(numbers) if len(numbers) >= 2 else 0



# -- the screen's reading of such a terminal ----------------------------------------------------------------------
# A CODING ASSISTANT'S TERMINAL WHOSE RECORD IS WRITTEN IS NOT READ (the user, 2026-12-04: "认出是 Claude Code 的终端...
# 就不读屏，只记窗口标题，内容全从记录来" - "这两个都行"; "继续做"): its title alone (listener/providers/screen.py). One read
# all the same - its record not written lately, or not known for its own - is read without what it says of itself
# that a record never needs: a command's line and its preview ("这个claude 或者codex命令的预览能不能不读了"), and what
# is typed but not sent ("兜底的还有我输入的部分这种也不读").
#: Codex's own signs in its terminal: its prompt, a turn's bullet, a command's output, its footer.
_CODEX_SIGNS = (re.compile(r"^\s*› ", re.M), re.compile(r"^\s*• (Ran|Explored|Edited|Updated|Read|Called|Worked)\b", re.M),
                re.compile(r"^\s*└ ", re.M), re.compile(r"esc to interrupt|⏎ send|\d+% context left"))
#: A line starting a block of its own: a turn, a status, the prompt.
_STARTS = re.compile(r"^\s*([●⏺•✻✽✶✢✳*·>❯›]|[─━]{8,})")
#: A command's own lines under it: its result's "⎿" (Claude Code), "└" (Codex).
_UNDER = re.compile(r"^\s*[⎿└]")
#: The prompt the user types at: Claude Code's ">" (a no-break space after it) or "❯", Codex's "›".
_PROMPT = re.compile(r"^\s*(> |❯ |› )")
_RULE = re.compile(r"^\s*[─━]{8,}\s*$")


def assistant_in_terminal(application: str, title: str, text: str) -> str:
    """Which coding assistant this terminal is running - "claude_code", "codex" - or ""."""
    if not is_terminal(application):
        return ""
    bare = str(title or "").lstrip()
    if bare and bare[0] in TITLE_MARKS or _signs(str(text or "")) >= 2:
        return "claude_code"
    if re.search(r"\bcodex\b", bare, re.I) or sum(bool(one.search(str(text or ""))) for one in _CODEX_SIGNS) >= 2:
        return "codex"
    return ""


def without_commands_and_typing(text: str) -> str:
    """Such a terminal's reading without its commands' lines and previews, and without what is typed but not sent."""
    lines = str(text or "").split("\n")
    kept: List[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        # A command: its line ("● Seeing why ...", "• Ran ..."), then its "⎿"/"└" lines and what runs on from them.
        after = next((one for one in lines[i + 1:] if one.strip()), "")
        if re.match(r"^\s*[●⏺•] ", line) and _UNDER.match(after):
            i += 1
            while i < len(lines) and lines[i].strip() and not (_STARTS.match(lines[i]) and not _UNDER.match(lines[i])):
                i += 1                                   # to a blank line or the next block's start
            continue
        # One still running, said alone: "● Calling claude-in-chrome…".
        if re.match(r"^\s*[●⏺•] ", line) and stripped.endswith("…") and len(stripped) < 100:
            i += 1
            continue
        # What is typed: from the prompt to the rule under it - the prompt the last one, nothing of a turn after it.
        if _PROMPT.match(line) and not any(re.match(r"^\s*[●⏺•] ", one) for one in lines[i + 1:]):
            i += 1
            while i < len(lines) and not _RULE.match(lines[i]):
                i += 1
            continue
        kept.append(line)
        i += 1
    return "\n".join(kept)
