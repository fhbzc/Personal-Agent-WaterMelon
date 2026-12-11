"""WHAT THE USER READ WHERE NO ADDRESS SHOWS - an article in WeChat's own browser - KEPT AS THEY SCROLL (the user,
2026-11-22: "你以后在微信里打开文章往下滚动时，把正文也记下来"): each minute's words on the screen added to what was kept of it
(its new lines only), by its title; read back by a work (agent/work/tools.py read_seen_page). Never in private mode or
with a privacy folder's file open (agent/front_screen.py gives nothing then)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen_pages (
    title_key   TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    app         TEXT NOT NULL DEFAULT '',
    text        TEXT NOT NULL DEFAULT '',
    first_at    TEXT NOT NULL,
    last_at     TEXT NOT NULL
);
"""
MOST_CHARS = 60000
#: WeChat's own browser: its article windows (not the chat window itself, titled WeChat / 微信 / Weixin).
WECHAT_APPS = re.compile(r"(wechat|weixin|wechatappex)", re.I)
NOT_AN_ARTICLE = re.compile(r"^\s*(wechat|微信|weixin)\s*$", re.I)


def _key(title: str) -> str:
    return re.sub(r"\W+", "", str(title or "").casefold())[:200]


def ready(db: Any) -> None:
    with db.write() as conn:
        conn.executescript(SCHEMA)


def keep(db: Any, front: Dict[str, str]) -> bool:
    """The words now on the screen of an article window, added to it."""
    app, title, text = str(front.get("application") or ""), str(front.get("title") or ""), str(front.get("text") or "")
    if not (WECHAT_APPS.search(app) and title and not NOT_AN_ARTICLE.match(title) and text.strip()):
        return False
    ready(db)
    key, now = _key(title), datetime.now(timezone.utc).isoformat()
    row = db.query_one("SELECT text FROM seen_pages WHERE title_key = ?", (key,))
    kept = str(row["text"]) if row is not None else ""
    have = set(line.strip() for line in kept.splitlines())
    new = [line for line in text.splitlines() if line.strip() and line.strip() not in have]
    if not new and row is not None:
        return False
    merged = (kept + ("\n" if kept else "") + "\n".join(new))[:MOST_CHARS]
    db.execute("INSERT INTO seen_pages (title_key, title, app, text, first_at, last_at) VALUES (?, ?, ?, ?, ?, ?) "
               "ON CONFLICT(title_key) DO UPDATE SET text = excluded.text, last_at = excluded.last_at",
               (key, title[:300], app[:80], merged, now, now))
    return True


def find(db: Any, title: str, most: int = 5) -> List[Dict[str, Any]]:
    """What was kept of pages whose title holds these words - the best match first."""
    ready(db)
    words = [one for one in re.split(r"\s+", str(title or "").strip()) if one]
    rows = [dict(row) for row in db.query("SELECT title, app, text, last_at FROM seen_pages ORDER BY last_at DESC LIMIT 400")]
    key = _key(title)
    scored = []
    for row in rows:
        own = _key(row["title"])
        score = 3 if key and (key in own or own in key) else sum(1 for one in words if one.casefold() in row["title"].casefold())
        if score:
            scored.append((score, row))
    scored.sort(key=lambda one: one[0], reverse=True)
    return [one[1] for one in scored[:most]]
