"""WHAT THE USER DID WITH WHAT THE AGENT TOLD THEM (the user, 2026-12-14: "先把你的反应记下来"; 2026-12-17: "好的加记录"):
written by the side panel (api/routes.py, notes.js) - kept for the reflection to read, a row a reaction.

(Kept when the old 12-hour reflection that read it was deleted, 2026-12-20: what the user did is not had again.)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

REACTIONS = "notice_reactions"
#: (The pointer resting on it a second or more, with how long; replied to, typed or a quick reply - the user, 2026-12-16:
#: "用户的鼠标有没有悬停，悬停了多久，是否打开链接, chat about this等等".)
#: And what they pressed open of what the agent gave (the user, 2026-12-17) - a file or a folder, what a work handed
#: over (the run's id), a link in an answer of the chat (the message's id).
REACTION_KINDS = ("opened_link", "pop_seen", "pop_unseen", "chat_about", "history_opened", "hover", "replied",
                  "opened_file", "opened_result", "opened_answer_link")


def ensure(db: Any) -> None:
    db.execute(f"CREATE TABLE IF NOT EXISTS {REACTIONS} (id INTEGER PRIMARY KEY AUTOINCREMENT, notification_id TEXT, "
               "at TEXT, how TEXT, detail TEXT)")
    db.execute(f"CREATE INDEX IF NOT EXISTS {REACTIONS}_at ON {REACTIONS} (at)")


def react(db: Any, notification_id: str, how: str, detail: str = "") -> bool:
    """ONE REACTION KEPT: what the user did with a notification (REACTION_KINDS)."""
    how = str(how or "")
    if how not in REACTION_KINDS:
        return False
    ensure(db)
    db.execute(f"INSERT INTO {REACTIONS} (notification_id, at, how, detail) VALUES (?, ?, ?, ?)",
               (str(notification_id or "")[:80], datetime.now(timezone.utc).isoformat(timespec="seconds"), how,
                " ".join(str(detail or "").split())[:300]))
    return True


#: WHAT THE CHAT'S LEARNING IS GIVEN OF THEM (agent/chat_digest.py; the user, 2026-12-21: "只把明确的反应交给聊天学习" -
#: replied, talked of, opened - "悬停的描述可以合并"): what they took up of what the agent told them or the chats it
#: started, and the pointer resting on it (merged a thing at a time by the learning). How a pop came and went is not.
LEARNED_REACTIONS = ("replied", "chat_about", "opened_link", "opened_file", "opened_result", "opened_answer_link",
                     "hover")
#: Of what it was about, so much is said.
ABOUT_CHARS = 300


def _about(db: Any, ident: str) -> Dict[str, str]:
    """WHAT A REACTION WAS TO: a notification (a chat the agent started is one of kind "proactive"), what a work handed
    over (its run), a link in an answer of the chat (its message) - its kind and its words."""
    ident = str(ident or "")
    try:
        if ident.startswith("run_"):
            row = db.query_one("SELECT unit_name, instruction FROM work_runs WHERE id = ?", (ident,)) or {}
            said = " - ".join(part for part in (str(row.get("unit_name") or ""), str(row.get("instruction") or ""))
                              if part)
            return {"kind": "a work's result", "what": said[:ABOUT_CHARS]}
        if ident.startswith("msg_"):
            row = db.query_one("SELECT content FROM messages WHERE id = ?", (ident,)) or {}
            return {"kind": "the chat's answer", "what": " ".join(str(row.get("content") or "").split())[:ABOUT_CHARS]}
        row = db.query_one("SELECT kind, title, message FROM notifications WHERE id = ?", (ident,)) or {}
    except Exception:
        return {"kind": "", "what": ""}
    said = " - ".join(part for part in (str(row.get("title") or ""), str(row.get("message") or "")) if part)
    return {"kind": "a chat the agent started" if row.get("kind") == "proactive" else "the agent's notification",
            "what": " ".join(said.split())[:ABOUT_CHARS]}


def for_learning(db: Any, since: str, most: int = 400) -> List[Dict[str, Any]]:
    """THE REACTIONS SINCE (LEARNED_REACTIONS), oldest first, as the chat's learning reads the user's actions - "at",
    "kind" (what it was to), "action" (how), "what" (its words, and what was opened), "item" (its id) and, for the
    pointer resting on it, "seconds"."""
    ensure(db)
    marks = ", ".join("?" for _ in LEARNED_REACTIONS)
    rows = db.query(f"SELECT notification_id, at, how, detail FROM {REACTIONS} WHERE at > ? AND how IN ({marks}) "
                    "ORDER BY at LIMIT ?", (str(since or ""), *LEARNED_REACTIONS, int(most)))
    known: Dict[str, Dict[str, str]] = {}
    out = []
    for row in rows:
        ident = str(row.get("notification_id") or "")
        if ident not in known:
            known[ident] = _about(db, ident)
        about, how, detail = known[ident], str(row.get("how") or ""), str(row.get("detail") or "")
        one: Dict[str, Any] = {"at": row.get("at"), "kind": about["kind"], "action": how, "what": about["what"],
                               "item": ident}
        if how == "hover":
            try:
                one["seconds"] = float(detail.rstrip("s") or 0)
            except ValueError:
                one["seconds"] = 0.0
        elif how == "replied" and detail:
            one["what"] += f' - they wrote: "{detail}"'
        elif detail:
            one["what"] += f" - opened: {detail}"
        out.append(one)
    return out


#: WHAT CAME OF WHAT IT SAID, AS THE GLANCE AND THE AGENT'S CHATS ARE GIVEN IT (heartbeat/judgment/look.py `lately`,
#: `chats_lately`; the user, 2026-12-22: "让模型拿到的context里能看到他之前发的内容和用户反应？（包括悬停之类的）然后剩下就让
#: 模型自己判断吧" - and of "chat about this": "是chat about this之后的几句conversation都算?", "好的"): what the user did with
#: it, and the first rounds of the side panel's chat after it - no rule on top; the model judges.
AFTER_MINUTES, AFTER_ROUNDS, AFTER_CHARS = 90, 3, 200
#: Started the talk after it: a reply, or "chat about this".
TALKED_OF = ("replied", "chat_about")


def of_notice(db: Any, notification_id: str, until: str = "", most: int = 12) -> List[Dict[str, str]]:
    """WHAT THE USER DID WITH ONE NOTIFICATION, oldest first: [{"how", "detail", "at"}] (REACTION_KINDS - the pointer
    resting on it with how long, the pop seen or gone, a reply, "chat about this", a link opened); [] with none."""
    if not notification_id:
        return []
    try:
        ensure(db)
        rows = db.query(f"SELECT at, how, detail FROM {REACTIONS} WHERE notification_id = ?"
                        + (" AND at <= ?" if until else "") + " ORDER BY at LIMIT ?",
                        (str(notification_id), *((str(until),) if until else ()), int(most)))
    except Exception:
        return []
    return [{"how": str(r.get("how") or ""), "detail": str(r.get("detail") or ""), "at": str(r.get("at") or "")}
            for r in rows]


def talk_after(db: Any, conversation_id: str, since: str, until: str = "") -> List[Dict[str, str]]:
    """THE FIRST ROUNDS OF THE CHAT AFTER IT: the user's messages in `conversation_id` within AFTER_MINUTES of `since`,
    each with the agent's answer to it - at most AFTER_ROUNDS, each cut to AFTER_CHARS; what the application put there
    itself (a notification told, a work's hand-over) is not the user's and is left out. [] with none."""
    from datetime import timedelta
    if not conversation_id or not since:
        return []
    try:
        start = datetime.fromisoformat(str(since).replace("Z", "+00:00"))
    except ValueError:
        return []
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    end = (start + timedelta(minutes=AFTER_MINUTES)).astimezone(timezone.utc).isoformat()
    if until and until < end:
        end = until
    try:
        rows = db.query("SELECT role, content, metadata FROM messages WHERE conversation_id = ? AND created_at > ? AND "
                        "created_at <= ? ORDER BY created_at LIMIT 60",
                        (str(conversation_id), start.astimezone(timezone.utc).isoformat(), end))
    except Exception:
        return []
    import json
    out: List[Dict[str, str]] = []
    rounds, answered = 0, True
    for row in rows:
        try:
            meta = json.loads(row.get("metadata") or "{}") or {}
        except (TypeError, ValueError):
            meta = {}
        origin = str(meta.get("origin") or "") if isinstance(meta, dict) else ""
        said = " ".join(str(row.get("content") or "").split())[:AFTER_CHARS]
        if not said or origin in ("notification", "work_handover", "screen_approved", "command_approved",
                                  "browser_approved"):
            continue
        if row.get("role") == "user":
            if rounds >= AFTER_ROUNDS:
                break
            rounds += 1
            answered = False
            out.append({"user": said})
        elif not answered:
            answered = True
            out.append({"agent": said})
    return out


__all__ = ["REACTIONS", "REACTION_KINDS", "LEARNED_REACTIONS", "ensure", "react", "for_learning", "of_notice",
           "talk_after", "AFTER_MINUTES", "AFTER_ROUNDS", "AFTER_CHARS", "TALKED_OF"]
