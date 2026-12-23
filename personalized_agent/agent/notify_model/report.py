"""THE DAILY REPORT, AS A PAGE (the user, 2026-11-22, the redesign's section 4: "Daily full report as a nice HTML page
(everything since the last one), opened in the browser, past issues switchable like the newspaper").

Made twice a day, right after the morning and the evening summary, at their times from the user's routine
(summaries.py; the user, 2026-11-23: "每日汇报和summary用同一个时间，改成每天2次（时间是根据user的时间dynamically adjust的)。
summary写完之后后面跟汇报") - no longer at the old report's times ("approval_summary_times", kept and hidden) - from
everything since the last issue:

    for_you         what the notification model kept for the report - its words, each with its project
    waits           what waits for the user: approvals and questions held, sign-ins and the like waiting for their
                    click, work that needs them, the offline-done asks not answered yet
    asked           a work the user gave - in the chat, or a routine of theirs - one line each (the user, 2026-12-14)
    done            what the agent did of itself: its own work's reports, and what it did on its own (agent/reports.py
                    did) - its own bookkeeping in no report (service.py INTERNAL_KINDS)
    system          a reader of the browser extension that stopped reading; an account kept, taken off or used
    told            what was told since the last issue, card by card
    unconfirmed     the projects' to-dos left unconfirmed - never told again
    not_told        what was not told, and why: decided not to, found no longer needed right before sending, a
                    duplicate, its switch off

Each issue is kept (store.py reports/), its page made from it when it is opened (`page`), the issues before it listed
beside it, each a link. One notice in the side panel says it is ready, and opens it in the browser.
"""

from __future__ import annotations

import html
import logging
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Sequence
from urllib.parse import quote

from .store import NotifyStore, moment, new_id

log = logging.getLogger(__name__)

#: "Recommended for you": what the web had for what the user was doing, found once they had moved on from it
#: (heartbeat/judgment/look.py `keep_for_report`; the user, 2026-12-03).
#: "What you asked for" and "System and accounts" (the user, 2026-12-14: "单独开一栏"; "合成一栏'系统与账户'" - "可以的"):
#: out of "Done by your agent", which is what it did of itself alone.
SECTIONS = (("for_you", "For you to know"), ("recommended", "Recommended for you"), ("waits", "Waiting for you"),
            ("asked", "What you asked for"), ("done", "Done by your agent"), ("system", "System and accounts"),
            ("told", "Told you since the last report"), ("unconfirmed", "Unconfirmed"),
            ("not_told", "Not told, and why"))
#: Of each section, at most.
MOST_EACH = 80
#: Where the page is served (api/routes.py) - an issue by ?issue=<id>.
PAGE_PATH = "/api/notify/report"


def _local(value: Any) -> str:
    when = moment(value)
    return when.astimezone().strftime("%Y-%m-%d %H:%M") if when else ""


def _e(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def project_groups(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A SECTION'S THINGS GROUPED BY THEIR PROJECT (the user, 2026-11-24: "waiting for you 这里好几个同一项目的，能不能在
    report的时候把它们group, 我可以expand"): each project two or more of them share - {"project": its id, "title",
    "count", "items": their places in the section, in its own order} - the groups in the order of their first (the most
    urgent: the section is in that order already). A thing with no project, or alone in its, is in none."""
    places: Dict[str, List[int]] = {}
    titles: Dict[str, str] = {}
    for n, one in enumerate(items):
        ident = str(one.get("project_id") or "").strip() if isinstance(one, dict) else ""
        if not ident:
            continue
        places.setdefault(ident, []).append(n)
        titles.setdefault(ident, str(one.get("project") or "").strip())
    return [{"project": ident, "title": titles.get(ident) or ident, "count": len(where), "items": where}
            for ident, where in sorted(places.items(), key=lambda pair: pair[1][0]) if len(where) >= 2]


def make_issue(store: NotifyStore, gathered: Dict[str, List[Dict[str, Any]]], since: str, now: datetime,
               why: str) -> Dict[str, Any]:
    """An issue from what was gathered, kept."""
    sections = {key: [dict(one) for one in (gathered.get(key) or [])][:MOST_EACH] for key, _title in SECTIONS}
    issue = {"id": new_id("rep_" + now.strftime("%Y%m%d%H%M")), "at": now.isoformat(), "since": since, "why": why,
             "sections": sections, "counts": {key: len(value) for key, value in sections.items()}}
    store.keep_issue(issue)
    return issue


CSS = """
:root { --bg: #f6f5f2; --card: #ffffff; --ink: #1d1d1b; --muted: #6b6a66; --line: #e4e1da; --accent: #2f6f4f;
  --chip: #eef3ef; --warn: #9a5b13; --warn-bg: #fbf1e4; --quiet: #f0efeb; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --bg: #161615; --card: #1f1f1d; --ink: #ecebe6;
  --muted: #a3a19a; --line: #34332f; --accent: #7cc39b; --chip: #24302a; --warn: #e3b071; --warn-bg: #33291d;
  --quiet: #262523; } }
:root[data-theme="dark"] { --bg: #161615; --card: #1f1f1d; --ink: #ecebe6; --muted: #a3a19a; --line: #34332f;
  --accent: #7cc39b; --chip: #24302a; --warn: #e3b071; --warn-bg: #33291d; --quiet: #262523; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.55 -apple-system, "Segoe UI", "PingFang SC",
  "Microsoft YaHei", system-ui, sans-serif; }
.wrap { max-width: 1080px; margin: 0 auto; padding: 28px 16px 64px; display: grid; gap: 24px;
  grid-template-columns: minmax(0, 1fr) 240px; }
@media (max-width: 820px) { .wrap { grid-template-columns: minmax(0, 1fr); } }
header.top { grid-column: 1 / -1; display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px 16px; }
header.top h1 { margin: 0; font-size: 26px; letter-spacing: -0.01em; }
header.top .when { color: var(--muted); }
.counts { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 8px; }
.counts a { text-decoration: none; color: var(--ink); background: var(--card); border: 1px solid var(--line);
  border-radius: 999px; padding: 4px 12px; font-size: 13px; }
.counts b { color: var(--accent); margin-left: 4px; }
main { display: grid; gap: 18px; min-width: 0; }
section.part { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 16px 18px; }
section.part h2 { margin: 0 0 10px; font-size: 17px; display: flex; gap: 8px; align-items: baseline; }
section.part h2 .n { color: var(--muted); font-weight: 400; font-size: 14px; }
section.waits { border-color: var(--warn); background: var(--warn-bg); }
section.not_told, section.unconfirmed { background: var(--quiet); }
ul.items { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
ul.items li { border-top: 1px solid var(--line); padding-top: 10px; }
ul.items li:first-child { border-top: 0; padding-top: 0; }
.item-head { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: baseline; }
.item-title { font-weight: 600; }
.chip { background: var(--chip); color: var(--accent); border-radius: 6px; padding: 0 7px; font-size: 12px; }
.at { color: var(--muted); font-size: 12px; margin-left: auto; }
.text { white-space: pre-wrap; overflow-wrap: anywhere; margin-top: 4px; }
.text ul.said { margin: 4px 0 0; padding-left: 18px; white-space: normal; display: grid; gap: 2px; }
.text code { font-family: ui-monospace, Consolas, monospace; font-size: 12px; }
.where { font: 12px/1.4 ui-monospace, "Cascadia Mono", Consolas, monospace; color: var(--muted); margin-top: 4px;
  overflow-wrap: anywhere; }
.why { color: var(--muted); font-size: 13px; margin-top: 4px; }
.empty { color: var(--muted); margin: 0; }
details.group { border: 1px solid var(--line); border-radius: 10px; padding: 6px 10px; margin-bottom: 10px;
  background: var(--card); }
details.group > summary { cursor: pointer; font-weight: 600; display: flex; gap: 8px; align-items: baseline; }
details.group > summary .n { color: var(--muted); font-weight: 400; font-size: 13px; }
details.group[open] > summary { margin-bottom: 8px; }
aside.issues { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 14px 16px;
  align-self: start; position: sticky; top: 16px; }
aside.issues h2 { margin: 0 0 8px; font-size: 15px; }
aside.issues ol { list-style: none; margin: 0; padding: 0; display: grid; gap: 4px; max-height: 70vh; overflow: auto; }
aside.issues a { display: block; padding: 5px 8px; border-radius: 8px; color: var(--ink); text-decoration: none;
  font-size: 13px; }
aside.issues a:hover { background: var(--quiet); }
aside.issues a.now { background: var(--chip); color: var(--accent); font-weight: 600; }
aside.issues .sub { color: var(--muted); font-size: 12px; }
"""


def _said_html(text: Any) -> str:
    """WHAT AN ITEM SAYS, ITS MARKDOWN DRAWN (the user, 2026-12-22, of "**Agents Society**" and " - " shown as
    written: "这个是不是没有markdown 显示"): bold and code, and its list - on lines of their own, or run into one line
    (two or more " - " followed by a word, as the items come)."""
    import re
    lines = str(text or "").replace("\r\n", "\n").split("\n")
    if len(lines) == 1 and len(re.findall(r" - (?=[^\W\d_])", lines[0])) >= 2:
        head, *rest = re.split(r" - (?=[^\W\d_])", lines[0])
        lines = [head] + ["- " + one for one in rest]

    def inline(words: str) -> str:
        words = _e(words)
        words = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", words)
        return re.sub(r"`([^`]+)`", r"<code>\1</code>", words)

    out: List[str] = []
    listed: List[str] = []
    for line in lines + [""]:
        bullet = re.match(r"^\s*[-*•]\s+(.*)$", line)
        if bullet:
            listed.append(f"<li>{inline(bullet.group(1))}</li>")
            continue
        if listed:
            # No line break after a list: the text keeps its own (pre-wrap).
            out.append(f'<ul class="said">{"".join(listed)}</ul>')
            listed = []
        out.append(inline(line) + "\n")
    return "".join(out).strip()


def _item_html(one: Dict[str, Any]) -> str:
    parts = ['<li><div class="item-head">']
    parts.append(f'<span class="item-title">{_e(one.get("title") or one.get("text") or "")}</span>')
    if one.get("project"):
        parts.append(f'<span class="chip">{_e(one["project"])}</span>')
    if one.get("at"):
        parts.append(f'<span class="at">{_e(_local(one["at"]))}</span>')
    parts.append("</div>")
    if one.get("text") and one.get("text") != one.get("title"):
        parts.append(f'<div class="text">{_said_html(one["text"])}</div>')
    if one.get("where"):
        parts.append(f'<div class="where">{_e(one["where"])}</div>')
    url = str(one.get("url") or "")
    if url.lower().startswith(("http://", "https://")):
        parts.append(f'<div class="where"><a href="{_e(url)}" target="_blank" rel="noopener noreferrer">'
                     f'{_e(url[:160])}</a></div>')
    if one.get("why"):
        parts.append(f'<div class="why">{_e(one["why"])}</div>')
    parts.append("</li>")
    return "".join(parts)


def _items_html(items: Sequence[Dict[str, Any]]) -> str:
    """A section's things: those of one project folded together under its title and how many (`project_groups`;
    the user, 2026-11-24: "能不能在report的时候把它们group, 我可以expand") - folded at first - then the rest, as they
    were."""
    groups = project_groups(items)
    grouped = {n for group in groups for n in group["items"]}
    out = [f'<details class="group" data-project="{_e(group["project"])}"><summary><span class="group-title">'
           f'{_e(group["title"])}</span><span class="n">{group["count"]}</span></summary><ul class="items">'
           f'{"".join(_item_html(items[n]) for n in group["items"])}</ul></details>' for group in groups]
    rest = [one for n, one in enumerate(items) if n not in grouped]
    if rest:
        out.append(f'<ul class="items">{"".join(_item_html(one) for one in rest)}</ul>')
    return "".join(out)


def page(issue: Dict[str, Any], issues: Sequence[Dict[str, Any]], words: Callable[..., str],
         language: str = "en") -> str:
    """THE ISSUE AS A PAGE - self-contained; the issues before it listed beside it, each a link."""
    sections = issue.get("sections") or {}
    title = words("Your report")
    since = _local(issue.get("since"))
    when = (words("From {0} to {1}", since, _local(issue.get("at"))) if since
            else words("Made at {0}", _local(issue.get("at"))))
    counts = "".join(f'<a href="#{key}">{_e(words(name))}<b>{len(sections.get(key) or [])}</b></a>'
                     for key, name in SECTIONS)
    body = []
    for key, name in SECTIONS:
        items = sections.get(key) or []
        inner = (_items_html(items) if items else f'<p class="empty">{_e(words("Nothing here."))}</p>')
        body.append(f'<section class="part {key}" id="{key}"><h2>{_e(words(name))}'
                    f'<span class="n">{len(items)}</span></h2>{inner}</section>')
    listed = []
    for one in issues:
        here = " now" if one.get("id") == issue.get("id") else ""
        total = sum(int(v or 0) for v in (one.get("counts") or {}).values())
        listed.append(f'<li><a class="issue{here}" href="{PAGE_PATH}?issue={quote(str(one.get("id") or ""))}">'
                      f'{_e(_local(one.get("at")))}<div class="sub">{_e(words("{0} entries", total))}</div></a></li>')
    aside = (f'<aside class="issues"><h2>{_e(words("Past issues"))}</h2><ol>{"".join(listed)}</ol></aside>'
             if listed else "")
    return (f'<!doctype html><html lang="{_e(language)}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<meta name="color-scheme" content="light dark"><title>{_e(title)} - {_e(_local(issue.get("at")))}'
            f' - Personal Agent WaterMelon</title><style>{CSS}</style></head><body><div class="wrap">'
            f'<header class="top"><h1>{_e(title)}</h1><span class="when">{_e(when)}</span></header>'
            f'<nav class="counts">{counts}</nav><main>{"".join(body)}</main>{aside}</div></body></html>')


def empty_page(words: Callable[..., str], language: str = "en") -> str:
    title = words("Your report")
    return (f'<!doctype html><html lang="{_e(language)}"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light dark">'
            f'<title>{_e(title)} - Personal Agent WaterMelon</title><style>{CSS}</style></head><body><div class="wrap">'
            f'<header class="top"><h1>{_e(title)}</h1></header><main><section class="part"><p class="empty">'
            f'{_e(words("No report has been made yet - the first comes at the next report time."))}</p></section>'
            f'</main></div></body></html>')


def latest_at(store: NotifyStore) -> Optional[datetime]:
    issues = store.issues()
    return moment(issues[0]["at"]) if issues else None


__all__ = ["make_issue", "project_groups", "page", "empty_page", "SECTIONS", "PAGE_PATH", "latest_at"]
