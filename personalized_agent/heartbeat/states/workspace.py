"""What a state was worked on, as opposed to what it was worked on with.

Section 34.3, as amended. The grouping reads what a state SAYS - a
sentence and a paragraph, written by a model, embedded and compared. That
is an inference about an inference: two states about one afternoon are two
summaries of different fifteen-minute slices, and their similarity is how
alike the model happened to word them. It has a high noise floor for
exactly the reason the design doc gives, that one model writes every state
in a stable vocabulary about a handful of projects.

A path is not a paraphrase. ``survey-weights/scripts/fetch.py`` is the
same string every time or it is absent, and two states naming it are on
one piece of work whatever either of them says about it.

THE OBJECT, NOT THE INSTRUMENT. The thing that identifies work is what was
open - the file, the page, the document - and not what it was open in. One
script edited in Sublime, run in a terminal and diffed in a git client is
one workspace and three applications; a page is the same page in Firefox
and in Chrome. Keying on the application does not merely add noise, it
inverts the structure: it merges Gmail with YouTube for both being
Firefox, and splits one paper across three tools.

So applications are extracted and recorded - they are worth showing - and
they never identify anything. There is no list of which applications to
ignore, because that is a list that goes stale; the question asked of each
piece of evidence is only whether it names a thing or a way of handling
things.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Sequence, Tuple
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

#: What ends a path inside a sentence besides white space: the marks a Chinese sentence carries,
#: since one runs straight on after a path. Brackets are not here: a folder may have them
#: (`_within_its_brackets`).
_PATH_STOP = "\\s'\"<>|?*，。、；：！？\u3000“”‘’"

#: A Windows or POSIX path, as it appears inside a sentence.
_PATH = re.compile(
    # The drive letter must stand ALONE. Without the lookbehind the
    # "s" of "https://" is a drive and every web address reads as a
    # file path, which is how `s://chatgpt.com` became a workspace.
    rf"(?:(?<![A-Za-z])[A-Za-z]:[\\/][^{_PATH_STOP}]+"
    rf"|(?:/(?:home|Users|mnt|opt|srv|var|etc)/[^{_PATH_STOP}]+)"
    # A home-relative path, as a remote session writes it: `me@server:~/tide_tables`.
    rf"|(?:(?<![\w/~])~/[^{_PATH_STOP}]+))")

#: Brackets a folder or a file may have in its name.
_BRACKETS = {"(": ")", "（": "）", "【": "】", "《": "》", "「": "」", "『": "』"}

#: A URL, with or without its scheme.
_URL = re.compile(
    r"(?:https?://[^\s'\"<>]+"
    r"|\bwww\.[a-z0-9-]+\.[a-z]{2,}[^\s'\"<>]*"
    r"|\b[a-z0-9-]+\.(?:com|org|net|edu|io|ai|co|cn|gov|dev|app|me|tv)"
    # The suffix must END there. Without this, `assistant.message` is a
    # `.me` domain, and it was - in a hundred and one states, which made
    # it the commonest workspace on the calendar.
    r"(?![a-z])"
    r"(?:/[^\s'\"<>]*)?)", re.I)

#: An executable, which names a tool and never a piece of work.
_EXE = re.compile(r"\b([A-Za-z0-9_+.-]+\.exe)\b", re.I)

#: How a window title separates what is open from what it is open in.
#:
#: Almost always "<the document> - <the application>", in one of a few
#: dashes. Not universal - `cmd.exe - python run.py` is the other way
#: round - so what comes out of this is treated as the weakest kind of
#: identity there is, and never as a path or a page.
_TITLE_SPLIT = re.compile(r"\s+[\u2013\u2014\u2015|-]\s+")

#: Query parameters that carry the identity of a page rather than a
#: session, a campaign or a scroll position.
#:
#: Named rather than guessed: `?id=` on OpenReview IS the paper, and
#: `?utm_source=` is never anything. Anything not named here is dropped,
#: because a query string that varies per visit turns one page into a
#: hundred workspaces.
IDENTIFYING = ("id", "v", "p", "paperid", "arxivid", "doi", "q", "search")

#: The query parameters above are kept only on hosts where they mean it.
#: Elsewhere `?q=` is a search box, and a search is a way of getting
#: somewhere rather than a place.
KEEPS_ITS_QUERY = ("openreview.net", "arxiv.org", "youtube.com",
                   "bilibili.com", "doi.org")

#: Hosts that are a way through rather than a place to be.
#:
#: This is the one list here, and it is short on purpose: a search engine
#: is structurally a hub - everybody's path to everywhere - so keying work
#: on it would put a morning's unrelated lookups in one task. It is not a
#: list of applications; those are excluded by kind.
A_WAY_THROUGH = ("google.com", "www.google.com", "bing.com",
                 "duckduckgo.com", "baidu.com", "t.co", "localhost")


def _within_its_brackets(said: str) -> str:
    """A path up to its first bracket with no partner. `C:/论文（终稿）/a.docx` and `file(1).pdf`
    have them in their names (the user, 2026-11-04: "难道directory里不能有中文括号什么的吗");
    in `/home/me/x/（含 agent` and `(见 /home/me/x）` the sentence does."""
    closers = set(_BRACKETS.values())
    waiting: List[Tuple[str, int]] = []
    for at, one in enumerate(said):
        if one in _BRACKETS:
            waiting.append((_BRACKETS[one], at))
        elif one in closers:
            if not waiting or waiting[-1][0] != one:
                return said[:waiting[0][1] if waiting else at]
            waiting.pop()
    return said[:waiting[0][1]] if waiting else said


def _tidy_path(said: str) -> str:
    """A path as a comparable key: one separator, no case, no trailing mark. `~/x` is read as
    under `/home/~`, a home folder like any other."""
    path = _within_its_brackets(said.replace("\\", "/")).rstrip("/.,;:)\"'")
    if path.startswith("~/"):
        path = "/home/~" + path[1:]
    return path.lower()


def _tidy_url(said: str) -> str:
    """A URL as a comparable key: the host and the part that identifies it.

    The scheme, `www.`, the fragment and the session-shaped query are all
    ways of arriving at the same page, and two states that arrived
    differently are still on the same page.
    """
    raw = said if "//" in said else "http://" + said
    try:
        bits = urlsplit(raw)
    except ValueError:                   # pragma: no cover - defensive
        return ""
    host = (bits.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return ""
    path = (bits.path or "").rstrip("/").lower()
    kept = ""
    if host in KEEPS_ITS_QUERY and bits.query:
        for part in bits.query.split("&"):
            name, _, value = part.partition("=")
            if name.strip().lower() in IDENTIFYING and value:
                kept = f"?{name.strip().lower()}={value}"
                break
    return f"{host}{path}{kept}"


#: "App.exe: title", "App.exe window 'title'", "App.exe window: title".
_NAMED_WINDOW = re.compile(
    r"^\s*(?P<app>[\w .+-]+?\.exe)\s*(?:window\s*:?|:)\s*(?P<title>.+?)"
    r"\s*(?:\((?:[^()]*)\))?\s*$", re.I)
#: "title (App.exe)".
_APP_BEHIND = re.compile(
    r"^\s*(?P<title>.+?)\s*\((?P<app>[\w .+-]+?\.exe)\)\s*$", re.I)


def _from_a_title(said: str) -> Tuple[str, str]:
    """A window title split into what was open and what it was open in.

    Returns (document, application), either of which may be empty. The
    application half is kept because it is worth showing and thrown away
    for every purpose that decides what a state is about.
    """
    text = said.strip()
    if not text:
        return "", ""
    # THE SHAPES THE REVIEW WRITES A WINDOW IN, which are not window
    # titles: "WindowsTerminal.exe: ✳ notes", "Firefox.exe window
    # 'Inbox'", "Weixin.exe window: \"Calls\"", "notes (WindowsTerminal.exe)".
    # Read as titles, the whole string became an application's name - and
    # the session it named was dropped as a tool.
    named = _NAMED_WINDOW.match(text)
    if named:
        inner = named.group("title").strip().strip("'\"‘’“”").strip()
        document, _tool = _from_a_title(inner) if inner else ("", "")
        return (document or inner), named.group("app").strip()
    behind = _APP_BEHIND.match(text)
    if behind:
        inner = behind.group("title").strip().strip("'\"‘’“”").strip()
        document, _tool = _from_a_title(inner) if inner else ("", "")
        return (document or inner), behind.group("app").strip()
    # "Weixin.exe window: Photos and Videos" - the listener's own shape.
    if " window: " in text:
        tool, _, rest = text.partition(" window: ")
        return rest.strip(), tool.strip()
    parts = [one.strip() for one in _TITLE_SPLIT.split(text) if one.strip()]
    if len(parts) < 2:
        return ("", text) if _EXE.search(text) else (text, "")
    # The application is normally last. Where the FIRST part is plainly an
    # executable the title is the other way round, which is what a console
    # window looks like.
    if _EXE.search(parts[0]) and not _EXE.search(parts[-1]):
        return " - ".join(parts[1:]), parts[0]
    return " - ".join(parts[:-1]), parts[-1]


def read(sources: Sequence[str], evidence: Sequence[str] = ()) -> Dict[str, Any]:
    """What was open, from whatever a state recorded.

    Paths and URLs wherever they appear, including inside the sentences
    the review wrote - the listener knows them exactly and the state
    dissolves them into prose, so until that is fixed upstream this reads
    them back out. Everything is deduplicated and ordered, so the same
    activity gives the same keys.
    """
    files: List[str] = []
    urls: List[str] = []
    documents: List[str] = []
    apps: List[str] = []

    def keep(into: List[str], value: str) -> None:
        if value and value not in into:
            into.append(value)

    for said in list(sources or []) + list(evidence or []):
        text = str(said or "")
        if not text.strip():
            continue
        for hit in _PATH.findall(text):
            tidy = _tidy_path(hit)
            # `c` is not a path. The pattern can end on a drive letter
            # where a sentence breaks after "C:", and two states anchored
            # on it.
            if len(tidy) < 4 or tidy.count("/") < 1:
                continue
            # `C:/Windows/System32/cmd.exe` is a path to an APPLICATION,
            # and the rule here is the object and not the instrument. It
            # was the second commonest key before this line.
            if _EXE.search(tidy.rsplit("/", 1)[-1]):
                keep(apps, tidy.rsplit("/", 1)[-1])
                continue
            keep(files, tidy)
        for hit in _URL.findall(text):
            # A path like C:/x/y.com/z should not also read as a URL.
            if "://" not in hit and any(hit.lower() in one for one in files):
                continue
            tidy = _tidy_url(hit)
            if tidy and tidy.split("/")[0] not in A_WAY_THROUGH:
                keep(urls, tidy)
        for hit in _EXE.findall(text):
            keep(apps, hit.lower())

    # Window titles, which are what most of this user's states carry
    # instead of a path: the document half is the weakest identity there
    # is and is still an identity.
    for said in list(sources or []):
        document, tool = _from_a_title(str(said or ""))
        if tool:
            keep(apps, tool.lower())
        if not document:
            continue
        if _PATH.search(document) or _URL.search(document):
            continue           # already read, and read better, above
        if "://" in document or document.startswith(("http", "s://")):
            # A title that carries a web address, split across the dash
            # into something that is neither a name nor a URL.
            continue
        if len(document) < 3 or len(document) > 120:
            continue
        # The review sometimes writes a sentence about the listener's own
        # events into `sources`. "claude code assistant.session /
        # assistant.message events" describes where a state came from,
        # not a thing the user had open.
        if any(word in document for word in
               (".session", ".message", "focus_", "application.",
                " events", "window:")):
            continue
        keep(documents, document.lower())

    return {"files": files, "urls": urls, "documents": documents,
            "apps": apps}
