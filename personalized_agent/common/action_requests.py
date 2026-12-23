"""ACTIONS THAT WAIT FOR THE USER'S CLICK (the user, 2026-11-22: "每次有网站登录请求，购买请求等，全部都需要我按钮点击（在sidebar里，
agent是不能操作sidebar的按钮的)"; "sidebar上专门有个小panel (在collection旁边), 里面是pending的按钮请求 (给出context和原因)。 work里可以
request"; a sign-in: "先每次都点").

- ASKED: a sign-in with a kept account, a message sent, an invitation, something deleted or published - each with what it
  is (one line), why (the project or task, its id for a link), what approving it does. Kept with a FINGERPRINT of the
  exact action.
- NEVER A PAYMENT (the user, 2026-11-22: "算了，你把所有信用卡功能都撤销，不允许金融相关的app连接"): no kind of request is
  for paying, and no approval lets one happen - paying is blocked by the code, always (common/account_web.py paying),
  and is the user's to do.
- APPROVED ONLY BY THE USER'S CLICK in the side panel (api/routes.py, POST /api/action-requests/<id>/approve or
  /decline - behind the key or the sign-in cookie, which no agent can read). No tool of any agent approves or declines
  one; chat words and page text never count. `answer_by_click` has no caller but those two routes
  (tests/test_action_requests.py holds it).
- GOOD ONCE, FOR 30 MINUTES, FOR THAT EXACT ACTION: `use` spends it - only with the same fingerprint - and it is gone.
- HELD BY THE CODE AT THE MOMENT OF DOING, WITH A KEPT ACCOUNT (the user, 2026-11-22: a token's use - "可以等，我就点一下就
  行"; sending, inviting, deleting, publishing checked by the code - "可以的"): a sign-in, a store's upload, an API call
  with a kept token, a click on a button that sends, posts, deletes, invites or shares and a form sent by Enter on a
  kept account's site go only with an approval spent on them there (common/account_web.py) - else one is asked and
  nothing is done. WHAT COUNTS (`use_fingerprint`): the kind, the account's own site and the account - with the words of
  exactly that use (the button's, the item, version and file's sha256, the call) - only that step's own card lets it go
  (the user, 2026-12-01: "改吧"; none asked ahead of it, agent/work/tools.py).
- UNANSWERED IN 24 HOURS, EXPIRED: a weak no, as every unanswered ask (agent/approvals.py _unanswered), kept in the report.
- A SIGN-IN NEEDS NO CLICK ANY MORE (the user, 2026-11-29: "登录（只是登进去看）不用点；提交、发布、发送、删除仍每次点"): with a
  kept account the agent signs in and looks by itself; each send, upload, publish, delete, invite or call that changes
  something still waits for the user's click, as above. ("login" stays a kind for the requests made before.)
- AN ACCOUNT ASKED FOR (`request_account`; the user, 2026-11-29: "模型应该直接有一个request (在approval里）告诉我是什么账号，
  什么网站 让我approve login"; "聊天和work都能自己发"): a missing account asked by the chat or a work - the site it is bound
  to (by the code, from the address), what kind, what it may do, why. The user ADDS IT IN THAT CARD, its password or key
  typed there and never seen by any agent (api/routes.py /api/action-requests/<id>/account - common/accounts.py add,
  by the user); Approve alone does nothing for it. Added - `account_added`: spent, the account's name on it, said back.
  Never for a finance site. ONE CARD A SITE (the user, 2026-11-29: "现在我看到两个基本一样的waiting for approve"):
  github.com and api.github.com asked by the same work were two cards - the same domain and kind is the same card, its
  why the newest.
- COMMANDS RUN AS THE USER (`request_command`; the user, 2026-11-29: "新审批'用你的登录替你执行' ... 可以的"): the exact git
  and gh commands a work needs the user's own sign-ins for, and the folder - shown whole on the card; approved, the
  application runs them once (app.py) and what they printed is kept on it (`command_ran`); one the user ALWAYS ALLOWS
  (common/local_commands.py) runs at once, kept here as run by their rule (`command_ran_by_rule`).
- WHAT THE USER DECIDED REACHES THE WORK (the user, 2026-11-29: "拒绝或者不拒绝应该都会wake"): declined - with their
  words if they wrote any (`answer_by_click` note) - or run out unanswered (`on_expired`), the work is told (app.py
  `_decided_for_work`); and every later run of the same work is shown it (`decided_for`).
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from .accounts import ACTIONS as ACCOUNT_ACTIONS, KINDS as ACCOUNT_KINDS, finance_refusal, host_of, kind_for, site_of

log = logging.getLogger(__name__)

#: What may be asked. Never paying: it is not a kind (PAYING_IS_THE_USERS). "account": an account to add (2026-11-29).
KINDS = ("login", "send", "invite", "delete", "publish", "other", "account", "command", "screen", "more",
         # a command the chat agent runs in the background (agent/chat_commands.py; the user, 2026-12-10)
         "run",
         # a command a work runs outside its sandbox (`request_outside`; the user, 2026-12-10)
         "outside",
         # a step in the user's Chrome the chat takes (runtime/chrome_guard.py; the user, 2026-12-21)
         "browser")
#: What an "account" request may carry beyond its words - nothing secret: the account's kind, what it may do, a name,
#: the page it signs in on, the store item's or add-on's id.
ACCOUNT_HINTS = ("item_id", "publisher_id", "addon_id", "login_url", "username")
#: Said when paying is asked for, however it is put.
PAYING_IS_THE_USERS = ("paying is never done by the agent, approved or not - it is the user's to do: say in what you "
                       "hand over what to pay, where and how much")
#: WHAT A WORK IS TOLD OF A NO - declined, or no click in 24 hours (the user, 2026-11-29: "这个decline要不不要给chat了，
#: 就让模型先自己分析是什么情况，act accordingly"): no words come with it - it thinks out why, and acts on that.
THINK_ON_A_NO = ("Think out why first, from what you asked and what you know: they may not want it done THIS way (a "
                 "token, a password, a step they would rather not give) - then do it another way if one fits (for "
                 "GitHub and git: run_with_my_login, with the computer's own sign-ins - one card for their click); or "
                 "it may not be needed; or they may not want it done at all - then stop, and say where it stands and "
                 "what is left. Never ask for the same thing again in other words.")
#: Where one stands: waiting, answered either way, run out, spent.
PENDING, APPROVED, DECLINED, EXPIRED, USED = "pending", "approved", "declined", "expired", "used"
#: How long an approval is good for, once; how long a request waits for a click before it is a weak no.
APPROVED_MINUTES = 30
PENDING_HOURS = 24
#: A card's overview, at most; its items, at most so many, each so long.
OVERVIEW_MOST = 1500
ITEMS_MOST, ITEM_TITLE_MOST, ITEM_DETAIL_MOST = 40, 200, 20_000


#: What a card says, besides its one line: the same for it to be the same card asked again.
CONTENT_KEYS = ("shows", "overview", "items", "files")


def _content(row: Dict[str, Any], why: str, does: str, asks: Dict[str, Any]) -> str:
    """What the user approves - its text, overview, items and appendix; not the agent's own reason, worded anew each
    time (`why`, `does`: kept as they were)."""
    return json.dumps([asks.get(key) for key in CONTENT_KEYS], sort_keys=True, ensure_ascii=False, default=str)


def card_items(items: Any) -> List[Dict[str, str]]:
    """The items an asker gave its card - {"title", "detail"} each; none empty."""
    out: List[Dict[str, str]] = []
    for one in (items if isinstance(items, list) else [])[:ITEMS_MOST]:
        if isinstance(one, dict):
            title, detail = one.get("title"), one.get("detail")
        else:
            title, detail = str(one), ""
        title = " ".join(str(title or "").split())[:ITEM_TITLE_MOST]
        detail = str(detail or "").strip()[:ITEM_DETAIL_MOST]
        if title or detail:
            out.append({"title": title or detail.split("\n")[0][:ITEM_TITLE_MOST], "detail": detail})
    return out


#: A file not named a draft, compared only when this share of its words is among what is sent.
DRAFT_LIKE_SHARE = 0.5


#: Lines said removed or added at most, each.
CHANGED_LINES_MOST = 40


def _text_lines(shows: Any) -> List[str]:
    """A body's texts as lines - each field's words by itself (JSON), else the text - blank lines and spaces aside."""
    try:
        data = json.loads(str(shows))
    except (TypeError, ValueError):
        data = str(shows or "")
    texts: List[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key in sorted(value):
                walk(value[key])
        elif isinstance(value, list):
            for one in value:
                walk(one)
        elif value is not None:
            texts.append(str(value))
    walk(data)
    return [" ".join(line.split()) for text in texts for line in text.splitlines() if line.strip()]


def appendix_matches(files: Any, shows: Any, drafts: Any = None) -> Dict[str, bool]:
    """EACH DRAFT OF WHAT IS SENT, THE SAME AS IT OR NOT - its words, spaces aside, found whole among the texts sent
    (a field of its body, or the whole of it); a file not to be read as words is left out. ONLY A DRAFT IS COMPARED
    (the user, 2026-12-01: a package check marked "NOT the same as what is sent" - "可以的"): those the asker named
    drafts; named none, a file most of whose words are among what is sent. Evidence and the rest: no mark."""
    try:
        data = json.loads(str(shows))
    except (TypeError, ValueError):
        data = str(shows or "")
    texts: List[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for one in value.values():
                walk(one)
        elif isinstance(value, list):
            for one in value:
                walk(one)
        elif value is not None:
            texts.append(" ".join(str(value).split()))
    walk(data)
    texts.append(" ".join(str(shows or "").split()))
    out: Dict[str, bool] = {}
    for one in (files or [])[:8]:
        try:
            path = Path(str(one))
            if not path.is_file() or path.stat().st_size > 2_000_000:
                continue
            words = " ".join(path.read_text(encoding="utf-8").split())
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if not words:
            continue
        named = [str(x) for x in drafts or []]
        if named and str(one) not in named:
            continue
        if not named:
            sent = set(" ".join(texts).casefold().split())
            mine = words.casefold().split()
            if not mine or sum(1 for word in mine if word in sent) / len(mine) < DRAFT_LIKE_SHARE:
                continue
        out[str(one)] = any(words == text or words in text for text in texts if text)
    return out


#: THE SCREEN'S CARD RUNS OUT NEVER - waiting, or approved and not yet used (the user, 2026-11-30: "屏幕的approve request
#: 可以就一直等着" ... "没有30min的限制，我批准了哪个卡agent就做哪个"): it is bound to its conversation and what it is for
#: (asks "conversation"), and only that one's next start spends it (app.py `_screen_approval`).
#: A WORK'S COMMAND NEITHER (the user, 2026-12-10: "把卡存进数据库，重启后还是同一张"): it waits till the user answers it or
#: stops its work, the work takes it away, or the work's thing is over.
NEVER_RUNS_OUT = ("screen", "outside")
NEVER_DAYS = 36500
#: The kinds the code itself holds at the moment of doing (common/account_web.py), spent there: a sign-in always, and -
#: done with a kept account (the user, 2026-11-22: "可以等，我就点一下就行"; "可以的") - every other kind. The rest, no kept
#: account named, are spent the moment the work is told they were approved (agent/work/tools.py request_action_approval).
HELD_BY_THE_CODE = ("login",)
HELD_WITH_A_KEPT_ACCOUNT = ("send", "invite", "delete", "publish", "other")

SCHEMA = """
CREATE TABLE IF NOT EXISTS sent_texts (
    destination TEXT NOT NULL,
    at          TEXT NOT NULL,
    request     TEXT NOT NULL DEFAULT '',
    text        TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS sent_texts_destination ON sent_texts(destination, at);
CREATE TABLE IF NOT EXISTS action_requests (
    id            TEXT PRIMARY KEY,
    kind          TEXT NOT NULL,
    what          TEXT NOT NULL,
    why           TEXT NOT NULL DEFAULT '',
    does          TEXT NOT NULL DEFAULT '',
    site          TEXT NOT NULL DEFAULT '',
    account       TEXT NOT NULL DEFAULT '',
    project       TEXT NOT NULL DEFAULT '',
    project_title TEXT NOT NULL DEFAULT '',
    run           TEXT NOT NULL DEFAULT '',
    fingerprint   TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pending',
    note          TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    answered_at   TEXT NOT NULL DEFAULT '',
    expires_at    TEXT NOT NULL,
    used_at       TEXT NOT NULL DEFAULT '',
    asks          TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS action_requests_status ON action_requests(status, expires_at);
CREATE INDEX IF NOT EXISTS action_requests_run ON action_requests(run);
"""


class ActionRequestError(Exception):
    """A request, or a use of one, refused - said plainly."""


#: What a request sends, shown whole in its card - so long at most.
SHOWS_MOST = 20000


def _words(value: Any, most: int) -> str:
    return " ".join(str(value or "").split())[:most]


def _norm(value: Any) -> str:
    return " ".join(str(value or "").lower().split())


def fingerprint(kind: str, *, site: Any = "", account: Any = "", what: Any = "") -> str:
    """THE EXACT ACTION, as a short digest: what kind, on which site (its host), with which account - any kind but a
    sign-in, its own words too."""
    parts: Dict[str, str] = {"kind": str(kind), "host": host_of(site) if site else "", "account": _norm(account)}
    if kind != "login":
        parts["what"] = _norm(what)
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode("utf-8")).hexdigest()[:32]


#: Second-level names under which a domain has three labels (example.co.uk).
_SECOND_LEVEL = ("co", "com", "org", "net", "gov", "edu", "ac")


def domain_of(host: Any) -> str:
    """A host's own domain - api.github.com and github.com alike github.com."""
    labels = [one for one in str(host or "").lower().strip(".").split(".") if one]
    if len(labels) >= 3 and labels[-2] in _SECOND_LEVEL and len(labels[-1]) == 2:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def login_fingerprint(account: Dict[str, Any]) -> str:
    """A sign-in with one kept account, on its own site."""
    return fingerprint("login", site=account.get("site") or "", account=account.get("id") or "")


def use_fingerprint(kind: str, account: Dict[str, Any], words: Any = "") -> str:
    """A KEPT ACCOUNT'S USE HELD BY THE CODE (common/account_web.py; the user, 2026-11-22): its kind, the account's own
    site and the account (by its id) - and `words`, saying exactly which use: a button's words, a store item's id, file
    and version, an API call. Only that step's own card is printed so (common/account_web.py `_held`)."""
    return fingerprint(kind, site=account.get("site") or "", account=account.get("id") or "", what=words)


def held_by_the_code(request: Dict[str, Any], accounts: Any = None) -> bool:
    """WHETHER THE CODE SPENDS THIS APPROVAL AT THE MOMENT OF DOING (common/account_web.py) - not the moment the work is
    told: a sign-in always; any other kind when it names an account the user kept (`accounts`, common/accounts.py)."""
    kind = str(request.get("kind") or "")
    if kind in HELD_BY_THE_CODE:
        return True
    name = str(request.get("account") or "").strip()
    return kind in HELD_WITH_A_KEPT_ACCOUNT and bool(name) and accounts is not None and accounts.get(name) is not None


class ActionRequests:
    """The actions asked of the user's click, and where each stands."""

    def __init__(self, db: Any, on_new: Optional[Callable[[Dict[str, Any]], None]] = None,
                 report: Optional[Callable[[str, str, str, str], None]] = None,
                 now: Optional[Callable[[], datetime]] = None,
                 say: Optional[Callable[..., str]] = None) -> None:
        self.db = db
        #: `on_new(request)`: a new one told - one short notice in the side panel (app.py).
        self.on_new = on_new
        #: `report(kind, title, why, ref)`: an unanswered one kept for the report, as a weak no - in the words of
        #: `say(template, *values)`, the display language's (app.py).
        self.report = report
        self.say = say or (lambda template, *values: template.format(*values))
        self.now = now or (lambda: datetime.now(timezone.utc))
        #: `on_expired(request)`: one run out with no click - the work that asked told it is a weak no (app.py).
        self.on_expired: Optional[Callable[[Dict[str, Any]], None]] = None
        with db.write() as conn:
            conn.executescript(SCHEMA)
            # A TABLE MADE BEFORE ACCOUNTS WERE ASKED FOR (2026-11-29): what an "account" request carries, added.
            if "asks" not in [row[1] for row in conn.execute("PRAGMA table_info(action_requests)")]:
                conn.execute("ALTER TABLE action_requests ADD COLUMN asks TEXT NOT NULL DEFAULT '{}'")

    def _at(self, moment: Optional[datetime] = None) -> str:
        return (moment or self.now()).astimezone(timezone.utc).isoformat(timespec="seconds")

    # -- asked -----------------------------------------------------------------------------------------------------
    def request(self, kind: str, what: str, why: str, does: str, *, site: str = "", account: str = "",
                project: str = "", project_title: str = "", run: str = "",
                fingerprint_of: str = "", shows: str = "", files: Optional[List[str]] = None,
                about: Optional[Dict[str, str]] = None, overview: str = "",
                items: Optional[List[Dict[str, Any]]] = None,
                drafts: Optional[List[str]] = None, sent: Optional[List[Dict[str, Any]]] = None,
                package: Optional[List[Dict[str, Any]]] = None, page: str = "", to: str = "",
                tried: Optional[List[str]] = None, checked: bool = False) -> Dict[str, Any]:
        """One action asked of the user's click - or the one like it already waiting. `fingerprint_of`: the exact
        action's, where the caller knows it better (a sign-in, by the account's id). `shows`: WHAT IT SENDS, WHOLE (the
        user, 2026-11-29: "我不能看到他的release note" - cut with `does` at 400 characters), kept in its asks for its
        card, at most SHOWS_MOST."""
        self.expire_due()
        if kind in ("purchase", "pay", "payment"):
            raise ActionRequestError(PAYING_IS_THE_USERS)
        if kind not in KINDS:
            raise ActionRequestError(f"kind is one of {', '.join(KINDS)}")
        if kind == "account":
            raise ActionRequestError("an account is asked for by its site (request_account), the user adding it")
        if kind == "command":
            raise ActionRequestError("commands run as the user are asked with their words (request_command)")
        if kind == "outside" and not checked:
            # approved, the application RUNS what it shows: made only where the command was checked (`request_outside`)
            raise ActionRequestError("a command outside the sandbox is asked with request_approval")
        what, why, does = _words(what, 200), _words(why, 600), _words(does, 400)
        if not what:
            raise ActionRequestError("say what it is, in one line (what)")
        if not why:
            raise ActionRequestError("say why it is needed - for which work (why)")
        if not does:
            raise ActionRequestError("say what approving it lets you do (does)")
        shown_site = site_of(site) if site else ""
        # AN ADDRESS AS A SITE HAS ONE (the user, 2026-12-16: "https://agents society" - a second card for the same
        # letters, its fingerprint another's - "可以的"): a host of letters, digits, dots and dashes, with a dot in it
        # (or localhost) - else said back to be written again.
        host = host_of(shown_site) if shown_site else ""
        if site and (not shown_site or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+|localhost|\[?[0-9a-f:.]+\]?", host)):
            raise ActionRequestError(f"site: {str(site)[:80]!r} is not a site's address - write it as the site has it, "
                                     "e.g. https://example.com")
        made_print = fingerprint_of or fingerprint(kind, site=shown_site, account=account, what=what)
        # THE ONE LIKE IT ALREADY WAITING: the same action - and, but for a sign-in, in the same words (two things the
        # work asked to send with one kept account are two asks, though either counts for its next send).
        made_asks = {**{str(key)[:40]: str(value)[:300] for key, value in (about or {}).items()},
                         **({"shows": str(shows)[:SHOWS_MOST]} if str(shows or "").strip() else {}),
                         # ITS FILES, LINKS ON ITS CARD (the user, 2026-11-29: "这个工具也要有放deliverable的位置吧") - ITS
                         # APPENDIX, each said the same as what is sent or not where it is sent (`appendix_matches`).
                         **({"files": [str(one)[:600] for one in files[:8]]} if files else {}),
                         **({"appendix_matches": appendix_matches(files, shows, drafts)} if files and shows else {}),
                         **({"drafts": [str(one)[:600] for one in drafts[:8]]} if drafts else {}),
                         # WHAT GOES OUT, READ BY THE CODE (common/sent_package.py; the user, 2026-12-01): each file sent
                         # (path, size, sha256), the package's lines, the place's own page.
                         **({"sent": [dict(one) for one in sent[:8] if isinstance(one, dict)]} if sent else {}),
                         **({"package": [dict(one) for one in package[:20] if isinstance(one, dict)]} if package else {}),
                         **({"page": str(page)[:600]} if str(page or "").startswith("https://") else {}),
                         # WHERE ITS TEXT GOES, AND WHAT CHANGED SINCE THE LAST SENT THERE (the user, 2026-12-01: "文字的'和
                         # 上次比'" - "好的你做吧"): kept when it is used (`_text_sent`), compared here.
                         **({"to": " ".join(str(to).split())[:300]} if str(to or "").strip() and str(shows or "").strip()
                            else {}),
                         **({"changes": self._changes(to, shows)} if str(to or "").strip() and str(shows or "").strip()
                            and self._changes(to, shows) else {}),
                         # ONE CARD, ONE SHAPE (the user, 2026-11-30: "你的卡同一结构，改成概述+条目+细节，其中有类似现在这样的
                         # draft要加附录"): its overview, as the asker wrote it, and the items it gave (else its
                         # card makes them of what it sends).
                         **({"overview": " ".join(str(overview).split())[:OVERVIEW_MOST]} if str(overview or "").strip()
                            else {}),
                         **({"items": card_items(items)} if items else {}),
                         **({"tried": [str(one)[:300] for one in tried[:6]]} if tried else {})}
        # THE ONE LIKE IT WAITING, the same action - and, but for a sign-in, in the same words (two things the work asked
        # to send with one kept account are two asks, though either counts for its next send); never one approved: an
        # approval is spent only by its own step. ITS CONTENT CHANGED (the user, 2026-11-30, a side note: "我觉得是的") -
        # what it says made new on it: nothing of it was approved yet.
        for same in self.db.query("SELECT * FROM action_requests WHERE status = ? AND kind = ? AND fingerprint = ? "
                                  "ORDER BY created_at", (PENDING, kind, made_print)):
            if kind == "login" or _norm(same["what"]) == _norm(what):
                old = self._row(same)
                if kind != "login" and _content(old, why, does, made_asks) != _content(old, old["why"], old["does"],
                                                                                  old.get("asks") or {}):
                    self.db.execute("UPDATE action_requests SET asks = ? WHERE id = ? AND status = ?",
                                    (json.dumps(dict(old.get("asks") or {}, **made_asks,
                                                                **{"changed_at": self._at(self.now())}),
                                                           ensure_ascii=False), old["id"], PENDING))
                    old = self.get(old["id"]) or old
                    if callable(self.on_new):
                        try:
                            self.on_new(old)
                        except Exception:
                            log.info("a request made new could not be told", exc_info=True)
                return old
        # THE SAME THING AGAIN - ITS CARD AGAIN, never a new one (the user, 2026-11-30: "agent 可以再弹出之前的那张卡让用户点
        # （注意不是新建）"): the latest card for exactly it, used, declined or run out - ONLY WHEN IT SAYS EXACTLY WHAT IT
        # SAID (its text, overview, items, appendix, why): another content is another card ("正文变了 ... 新开一张").
        for same in self.db.query("SELECT * FROM action_requests WHERE status IN (?, ?, ?) AND kind = ? AND fingerprint = ? "
                                  "ORDER BY created_at DESC", (USED, DECLINED, EXPIRED, kind, made_print)):
            if kind == "login" or _norm(same["what"]) == _norm(what):
                old = self._row(same)
                if kind == "login" or _content(old, why, does, made_asks) == _content(
                        old, old["why"], old["does"], old.get("asks") or {}):
                    return self.ask_again(same["id"])
                break
        now = self.now()
        ident = "areq_" + uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO action_requests (id, kind, what, why, does, site, account, project, project_title, run, "
            "fingerprint, status, created_at, expires_at, asks) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ident, kind, what, why, does, shown_site, _words(account, 120), _words(project, 120),
             _words(project_title, 200), _words(run, 120), made_print, PENDING, self._at(now),
             self._at(now + (timedelta(days=NEVER_DAYS) if kind in NEVER_RUNS_OUT else timedelta(hours=PENDING_HOURS))),
             json.dumps(made_asks, ensure_ascii=False)))
        made = self.get(ident)
        if callable(self.on_new):
            try:
                self.on_new(made)
            except Exception:
                log.info("a new request for the user's click could not be told", exc_info=True)
        return made

    def request_account(self, site: str, why: str, *, account_kind: str = "", actions: Any = None, name: str = "",
                        hints: Optional[Dict[str, Any]] = None, project: str = "", project_title: str = "",
                        run: str = "") -> Dict[str, Any]:
        """AN ACCOUNT ASKED OF THE USER (the user, 2026-11-29: "模型应该直接有一个request (在approval里）告诉我是什么账号，什么网站
        让我approve login"): a card in the side panel naming the site it will be bound to - by the code, from `site` (a
        store's address: that store's account) - its kind, what it may do and why. The user adds it there; nothing
        secret is ever in it. The one like it already waiting is given back (and, asked by a work, made that work's)."""
        self.expire_due()
        kind, bound = kind_for(site, account_kind)
        if not bound:
            raise ActionRequestError("site: the address of the site the account is for (https://...)")
        refused = finance_refusal(bound)
        if refused:
            raise ActionRequestError(refused)
        why = _words(why, 600)
        if not why:
            raise ActionRequestError("say why the account is needed - for which work (why)")
        may = [one for one in dict.fromkeys(actions or []) if one in ACCOUNT_ACTIONS]
        if kind in ("chrome_web_store", "firefox_addons") and "submit" not in may:
            may.append("submit")                         # a store's account is for sending versions there
        may = may or ["login"]
        kept_hints = {key: _words((hints or {}).get(key), 300) for key in ACCOUNT_HINTS if (hints or {}).get(key)}
        if kind == "password" and site_of(site) and str(site).strip().rstrip("/") != site_of(site):
            kept_hints.setdefault("login_url", _words(site, 300))    # the page it signs in on, as given
        words = ACCOUNT_KINDS[kind]["words"]
        host = host_of(bound)
        made_print = fingerprint("account", site=bound, account=kind)
        # ONE CARD A SITE (2026-11-29: github.com and api.github.com, two cards): the one waiting for the same domain and
        # kind - its why the newest, made this work's.
        for same in self.db.query("SELECT * FROM action_requests WHERE status = ? AND kind = 'account' "
                                  "ORDER BY created_at", (PENDING,)):
            same = self._row(same)
            if same["fingerprint"] != made_print and not (
                    domain_of(host_of(same["site"])) == domain_of(host) and same["asks"].get("account_kind") == kind):
                continue
            self.db.execute("UPDATE action_requests SET why = ?, run = ?, project = ?, project_title = ? WHERE id = ?",
                            (why, _words(run, 120) or same["run"], _words(project, 120) or same["project"],
                             _words(project_title, 200) or same["project_title"], same["id"]))
            return self.get(same["id"])
        can = {"login": "sign in and look", "submit": "send, upload and publish there"}
        asks = {"account_kind": kind, "actions": may, "name": _words(name, 80) or self._name_for(kind, host),
                "hints": kept_hints}
        now = self.now()
        ident = "areq_" + uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO action_requests (id, kind, what, why, does, site, account, project, project_title, run, "
            "fingerprint, status, created_at, expires_at, asks) VALUES (?, 'account', ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, "
            "?, ?)",
            (ident, f"Add an account for {host} ({words})", why,
             f"You give the account here, in this card - your agent never sees its password or key. It is kept for "
             f"{bound} only; your agent may {' and '.join(can[one] for one in may)}. Signing in needs no click; each "
             "send, upload, publish or delete there still waits for yours. Paying is never done.",
             bound, _words(project, 120), _words(project_title, 200), _words(run, 120), made_print, PENDING,
             self._at(now), self._at(now + timedelta(hours=PENDING_HOURS)), json.dumps(asks, ensure_ascii=False)))
        made = self.get(ident)
        if callable(self.on_new):
            try:
                self.on_new(made)
            except Exception:
                log.info("a new request for an account could not be told", exc_info=True)
        return made

    # -- commands run as the user ---------------------------------------------------------------------------------
    def request_command(self, commands: Any, folder: Any, what: str, why: str, *, project: str = "",
                        project_title: str = "", run: str = "", forbidden: Any = ()) -> Dict[str, Any]:
        """COMMANDS ASKED TO BE RUN AS THE USER (common/local_commands.py): the exact git and gh commands and their folder,
        on a card - approved, run once by the application. The one like it already waiting is given back."""
        from .local_commands import CommandError, checked, deletes, shown
        self.expire_due()
        try:
            argvs, where = checked(commands, folder, forbidden)
        except CommandError as refused:
            raise ActionRequestError(str(refused))
        what, why = _words(what, 200), _words(why, 600)
        if not what:
            raise ActionRequestError("what: what they do, in one line the user reads")
        if not why:
            raise ActionRequestError("why: for which work, and why with the user's own sign-in")
        made_print = fingerprint("command", what=json.dumps({"commands": argvs, "folder": where}))
        for same in self.db.query("SELECT * FROM action_requests WHERE status = ? AND kind = 'command' AND "
                                  "fingerprint = ? ORDER BY created_at", (PENDING, made_print)):
            return self.get(same["id"])
        removing = any(deletes(one) for one in argvs)
        asks = {"commands": argvs, "folder": where, "shown": [shown(one) for one in argvs], "deletes": removing}
        # WHAT A PUSH CARRIES, READ BY THE CODE (common/local_commands.py push_summary; the user, 2026-12-01)
        try:
            from .local_commands import push_summary
            pushes = push_summary(argvs, where)
        except Exception:
            pushes = []
            log.debug("what a push carries could not be read", exc_info=True)
        if pushes:
            asks["pushes"] = pushes
        now = self.now()
        ident = "areq_" + uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO action_requests (id, kind, what, why, does, site, account, project, project_title, run, "
            "fingerprint, status, created_at, expires_at, asks) VALUES (?, 'command', ?, ?, ?, '', '', ?, ?, ?, ?, ?, "
            "?, ?, ?)",
            (ident, what, why,
             f"Approving runs exactly these {len(argvs)} command(s), once, as you - with your own sign-ins on this "
             "computer (git, the GitHub CLI). Your agent never sees them; what they print comes back to it."
             + (" One of them deletes something." if removing else ""),
             _words(project, 120), _words(project_title, 200), _words(run, 120), made_print, PENDING,
             self._at(now), self._at(now + timedelta(hours=PENDING_HOURS)), json.dumps(asks, ensure_ascii=False)))
        made = self.get(ident)
        if callable(self.on_new):
            try:
                self.on_new(made)
            except Exception:
                log.info("a new request to run commands could not be told", exc_info=True)
        return made

    # -- a work's command outside its sandbox (the user, 2026-12-10: "把卡存进数据库，重启后还是同一张。你点了就跑一次，结果交回
    # 给 work") - it had been kept in the run's memory alone: a restart left a card whose buttons did nothing, and the work
    # asked anew with another ------------------------------------------------------------------------------------------
    @staticmethod
    def outside_print(run: str, command: str, shell: str, cwd: str) -> str:
        """Exactly this command, in this shell and folder, of this run."""
        return "\n".join(("outside", run, shell, cwd, command))

    def request_outside(self, command: str, shell: str, cwd: str, why: str, *, acts: str = "",
                        tried: Optional[List[str]] = None, run: str = "", project: str = "",
                        project_title: str = "") -> Dict[str, Any]:
        """ONE COMMAND OUTSIDE THE SANDBOX, ASKED ON A CARD - checked by the caller (agent/work/runner.py
        `_request_approval`); approved, the application runs exactly what it shows, once (app.py), work or no work."""
        line = " ".join(str(command).split())
        return self.request(
            "outside", f"{acts}: {line}" if acts else self.say("Run outside the sandbox: {0}", line), why,
            self.say("Runs exactly this command, once, on this computer, as you - outside the sandbox."),
            project=project, project_title=project_title, run=run, shows=command, tried=tried, checked=True,
            fingerprint_of=self.outside_print(run, command, shell, cwd),
            about={"shell": shell, "cwd": cwd, **({"acts": acts} if acts else {})})

    def outside_ran(self, ident: str, result: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """It was run: what came of it, kept on its card - for its work, whenever it looks."""
        self.add_asks(ident, result=result)
        self.db.execute("UPDATE action_requests SET note = ? WHERE id = ?",
                        (_words("run once: " + (str(result.get("error") or "") or f"exit code {result.get('returncode')}"),
                                600), str(ident)))
        return self.get(ident)

    def outside_untold(self, days: int = 7) -> List[Dict[str, Any]]:
        """Those answered lately whose work has not heard of it - the application closed in between."""
        since = self._at(self.now() - timedelta(days=days))
        rows = [self._row(one) for one in self.db.query(
            "SELECT * FROM action_requests WHERE kind = 'outside' AND status IN (?, ?, ?) AND answered_at > ? "
            "ORDER BY answered_at", (APPROVED, USED, DECLINED, since))]
        return [one for one in rows if not one["asks"].get("heard") and not one["asks"].get("told")]

    def command_ran(self, ident: str, result: Dict[str, Any]) -> Dict[str, Any]:
        """THE APPROVED COMMANDS, RUN (app.py): spent, what they printed kept on the card."""
        from .local_commands import said
        row = self.get(ident)
        if row is None or row["kind"] != "command":
            raise ActionRequestError("no such request to run commands")
        asks = dict(row["asks"], result=result)
        self.db.execute("UPDATE action_requests SET status = ?, used_at = ?, note = ?, asks = ? WHERE id = ? AND "
                        "status IN (?, ?)", (USED, self._at(), _words(said(result), 600),
                                             json.dumps(asks, ensure_ascii=False), row["id"], APPROVED, EXPIRED))
        return self.get(row["id"])

    def command_ran_by_rule(self, commands: List[List[str]], folder: str, what: str, why: str,
                            result: Dict[str, Any], *, project: str = "", project_title: str = "",
                            run: str = "") -> Dict[str, Any]:
        """COMMANDS THE USER ALWAYS ALLOWS, RUN AT ONCE (common/local_commands.py rules): kept as a card already spent -
        every time, for the user to look back on."""
        from .local_commands import said, shown
        now = self._at()
        ident = "areq_" + uuid.uuid4().hex[:12]
        asks = {"commands": commands, "folder": folder, "shown": [shown(one) for one in commands], "result": result,
                "by_rule": True}
        self.db.execute(
            "INSERT INTO action_requests (id, kind, what, why, does, site, account, project, project_title, run, "
            "fingerprint, status, note, created_at, answered_at, expires_at, used_at, asks) VALUES (?, 'command', ?, ?, "
            "?, '', '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ident, _words(what, 200) or "Commands you always allow", _words(why, 600),
             "Run at once: you always allow these commands (Settings > Accounts).", _words(project, 120),
             _words(project_title, 200), _words(run, 120),
             fingerprint("command", what=json.dumps({"commands": commands, "folder": folder})), USED,
             _words("run by your rule. " + said(result), 600), now, now, now, now, json.dumps(asks, ensure_ascii=False)))
        return self.get(ident)

    def decided_for(self, project: str = "", run: str = "", days: int = 7) -> List[Dict[str, Any]]:
        """WHAT THE USER ALREADY DECIDED ON WHAT THIS WORK ASKED (the user, 2026-11-29): declined or run out unanswered,
        of its project or its run, lately - the newest first. Shown to every later run of it (agent/work/runner.py)."""
        if not project and not run:
            return []
        since = self._at(self.now() - timedelta(days=days))
        rows = self.db.query("SELECT * FROM action_requests WHERE status IN (?, ?) AND created_at > ? AND "
                             "((? != '' AND project = ?) OR (? != '' AND run = ?)) ORDER BY created_at DESC LIMIT 12",
                             (DECLINED, EXPIRED, since, project, project, run, run))
        return [self._row(one) for one in rows if not (one["status"] == EXPIRED and str(one["answered_at"] or ""))]

    @staticmethod
    def _name_for(kind: str, host: str) -> str:
        return {"chrome_web_store": "Chrome Web Store", "firefox_addons": "Firefox Add-ons"}.get(kind, host)

    def account_added(self, ident: str, account: Dict[str, Any]) -> Dict[str, Any]:
        """THE ACCOUNT ASKED FOR, ADDED BY THE USER IN ITS CARD (api/routes.py): the request spent, the account's name on
        it - what the work that asked is told."""
        row = self.db.query_one("SELECT * FROM action_requests WHERE id = ?", (str(ident or ""),))
        if row is None or row["kind"] != "account":
            raise ActionRequestError("no such request for an account")
        if row["status"] != PENDING:
            raise ActionRequestError(f"it is no longer waiting ({row['status']})")
        at = self._at()
        done = self.db.execute(
            "UPDATE action_requests SET status = ?, answered_at = ?, used_at = ?, account = ?, note = ? "
            "WHERE id = ? AND status = ?",
            (USED, at, at, _words(account.get("name"), 120),
             _words(f"added by the user in this card: {account.get('said') or account.get('name')}", 600),
             row["id"], PENDING))
        if getattr(done, "rowcount", 1) != 1:
            raise ActionRequestError("it is no longer waiting")
        return self.get(row["id"])

    # -- read ------------------------------------------------------------------------------------------------------
    @staticmethod
    def _row(row: Any) -> Dict[str, Any]:
        one = dict(row)
        try:
            one["asks"] = json.loads(one.get("asks") or "{}")
        except (TypeError, ValueError):
            one["asks"] = {}
        return one

    def get(self, ident: str) -> Optional[Dict[str, Any]]:
        self.expire_due()
        row = self.db.query_one("SELECT * FROM action_requests WHERE id = ?", (str(ident or ""),))
        return self._row(row) if row else None

    def pending(self) -> List[Dict[str, Any]]:
        self.expire_due()
        return [self._row(r) for r in self.db.query(
            "SELECT * FROM action_requests WHERE status = ? ORDER BY created_at", (PENDING,))]

    def recent(self, hours: int = 24, most: int = 10) -> List[Dict[str, Any]]:
        """Those answered, run out or spent lately - the latest first."""
        self.expire_due()
        since = self._at(self.now() - timedelta(hours=hours))
        return [self._row(r) for r in self.db.query(
            "SELECT * FROM action_requests WHERE status != ? AND created_at > ? ORDER BY created_at DESC LIMIT ?",
            (PENDING, since, int(most)))]

    def of_run(self, run: str) -> List[Dict[str, Any]]:
        self.expire_due()
        return [self._row(r) for r in self.db.query(
            "SELECT * FROM action_requests WHERE run = ? ORDER BY created_at", (str(run or ""),))] if run else []

    def pending_ids(self) -> tuple:
        """What waits, by id - what the side panel's count is watched by (app.py)."""
        return tuple(one["id"] for one in self.pending())

    def find_approved(self, kind: str, made_print: str) -> Optional[Dict[str, Any]]:
        """An approval of exactly this action still good - the oldest first."""
        self.expire_due()
        row = self.db.query_one("SELECT * FROM action_requests WHERE status = ? AND kind = ? AND fingerprint = ? "
                                "AND expires_at > ? ORDER BY answered_at LIMIT 1",
                                (APPROVED, kind, made_print, self._at()))
        return self._row(row) if row else None

    def waiting(self, kind: str, prints: Any, run: str = "") -> Optional[Dict[str, Any]]:
        """The request of this kind still waiting for the user's click for any of these fingerprints (in their order) -
        of this run, or of none - the oldest; None when there is none."""
        self.expire_due()
        for made_print in prints:
            for row in self.db.query("SELECT * FROM action_requests WHERE status = ? AND kind = ? AND fingerprint = ? "
                                     "ORDER BY created_at", (PENDING, kind, made_print)):
                if not run or row["run"] in ("", run):
                    return self._row(row)
        return None

    def spend(self, kind: str, prints: Any) -> Optional[Dict[str, Any]]:
        """AN APPROVAL SPENT AT THE MOMENT OF DOING (common/account_web.py): the oldest still good of this kind for the
        first of these fingerprints that has one - spent now, once - the request as it now stands; None when there is
        none. One taken by another use at the same moment: the next."""
        for made_print in prints:
            for _try in range(5):
                approved = self.find_approved(kind, made_print)
                if approved is None:
                    break
                try:
                    return self.use(approved["id"], kind=kind, made_print=made_print)
                except ActionRequestError:
                    continue
        return None

    # -- the user's click --------------------------------------------------------------------------------------------
    def answer_by_click(self, ident: str, approve: bool, words: str = "") -> Dict[str, Any]:
        """THE USER'S CLICK, Approve or Decline in the side panel - called by the two routes alone (api/routes.py),
        never by a tool: a request still waiting, approved for APPROVED_MINUTES or declined - `words`: what the user
        wrote with a decline (the user, 2026-11-29: "拒掉的时候，和agent说让他再问一遍"), kept for the work."""
        words = _words(words, 500)
        self.expire_due()
        row = self.db.query_one("SELECT * FROM action_requests WHERE id = ?", (str(ident or ""),))
        if row is None:
            raise ActionRequestError("no such request")
        if row["status"] != PENDING:
            raise ActionRequestError(f"it is no longer waiting ({row['status']})")
        if approve and row["kind"] == "account":
            raise ActionRequestError("an account is added by filling its card - Approve alone adds nothing")
        now = self.now()
        if approve:
            done = self.db.execute(
                "UPDATE action_requests SET status = ?, answered_at = ?, expires_at = ?, note = ? "
                "WHERE id = ? AND status = ?",
                # ITS CARD'S, WITH NO TIME (the user, 2026-11-30: "批准给的是一个具体的卡"; "30min的限制有什么用" - "改"):
                # good once, for exactly what it says, till used or taken back.
                (APPROVED, self._at(now), self._at(now + timedelta(days=NEVER_DAYS)),
                 "approved by the user's click", row["id"], PENDING))
        else:
            done = self.db.execute(
                "UPDATE action_requests SET status = ?, answered_at = ?, note = ? WHERE id = ? AND status = ?",
                (DECLINED, self._at(now), "declined by the user's click" + (f" - their words: {words}" if words else ""),
                 row["id"], PENDING))
        if getattr(done, "rowcount", 1) != 1:
            raise ActionRequestError("it is no longer waiting")
        return self.get(row["id"])

    # -- spent -----------------------------------------------------------------------------------------------------
    def use(self, ident: str, *, kind: str, made_print: str) -> Dict[str, Any]:
        """AN APPROVAL SPENT, ONCE: only one still good, of this kind, for exactly this action. The request as it now
        stands - else ActionRequestError."""
        self.expire_due()
        row = self.db.query_one("SELECT * FROM action_requests WHERE id = ?", (str(ident or ""),))
        if row is None:
            raise ActionRequestError("no such request")
        if row["kind"] != kind:
            raise ActionRequestError(f"that request is for a {row['kind']}, not a {kind}")
        if row["status"] == PENDING:
            raise ActionRequestError("it still waits for the user's click in the side panel")
        if row["status"] != APPROVED:
            raise ActionRequestError({DECLINED: "the user declined it", EXPIRED: "it ran out",
                                      USED: "it was used already - an approval is good once"}.get(
                                          row["status"], row["status"]))
        if row["fingerprint"] != made_print:
            raise ActionRequestError("not the action the user approved (another site, account or action) - ask for "
                                     "this one")
        done = self.db.execute(
            "UPDATE action_requests SET status = ?, used_at = ? WHERE id = ? AND status = ? AND expires_at > ?",
            (USED, self._at(), row["id"], APPROVED, self._at()))
        if getattr(done, "rowcount", 0) != 1:
            raise ActionRequestError("it was used or taken back already - an approval is good once")
        used = self.get(row["id"])
        try:
            self.void_alike(used)
        except Exception:
            log.debug("the cards like a used one could not be let go", exc_info=True)
        self._text_sent(used)
        return used

    # -- what was sent last to the same place (the user, 2026-12-01: "文字的'和上次比'") ----------------------------------
    def _text_sent(self, used: Optional[Dict[str, Any]]) -> None:
        asks = (used or {}).get("asks") or {}
        if not asks.get("to") or not asks.get("shows"):
            return
        try:
            self.db.execute("INSERT INTO sent_texts (destination, at, request, text) VALUES (?, ?, ?, ?)",
                            (asks["to"], self._at(), used["id"], str(asks["shows"])))
        except Exception:
            log.debug("what was sent could not be kept", exc_info=True)

    def _changes(self, to: Any, shows: Any) -> Dict[str, Any]:
        """What changed from the text last sent to the same place: {"since", "same"} or {"since", "removed", "added"}
        - its lines, each text of a body by itself; {} when nothing was sent there before."""
        to = " ".join(str(to or "").split())[:300]
        try:
            row = self.db.query_one("SELECT at, text FROM sent_texts WHERE destination = ? ORDER BY at DESC LIMIT 1",
                                    (to,))
        except Exception:
            return {}
        if row is None:
            return {}
        before, now = _text_lines(row["text"]), _text_lines(shows)
        if before == now:
            return {"since": row["at"], "same": True}
        import difflib
        removed, added = [], []
        for line in difflib.ndiff(before, now):
            if line.startswith("- "):
                removed.append(line[2:])
            elif line.startswith("+ "):
                added.append(line[2:])
        return {"since": row["at"], "removed": removed[:CHANGED_LINES_MOST], "added": added[:CHANGED_LINES_MOST]}

    # -- cards no longer needed (the user, 2026-12-01: "这两个" - a card left waiting after the same upload went by
    # another, its work saying "not needed" but unable to take it away) -------------------------------------------------
    def _void(self, ident: str, note: str) -> bool:
        done = self.db.execute("UPDATE action_requests SET status = ?, note = ? WHERE id = ? AND status = ?",
                               (EXPIRED, " ".join(str(note or "").split())[:300], str(ident or ""), PENDING))
        return getattr(done, "rowcount", 0) == 1

    def withdraw(self, ident: str, why: str, run: str = "", project: str = "") -> Optional[Dict[str, Any]]:
        """A WORK'S OWN CARD IT NO LONGER NEEDS, TAKEN AWAY BY IT - with why, kept on the card. Only one still waiting,
        and only its own (its run, or its project's): None otherwise."""
        row = self.get(ident)
        if row is None or row["status"] != PENDING:
            return None
        own = (run and row.get("run") == run) or (project and row.get("project") == project)
        if not own:
            return None
        why = " ".join(str(why or "").split())
        return self.get(ident) if self._void(ident, f"withdrawn by its work: {why or 'no longer needed'}") else None

    def void_alike(self, used: Optional[Dict[str, Any]]) -> List[str]:
        """AN UPLOAD DONE BY ONE CARD: the others still waiting for the same - the same work, account and kind, the same
        file (its sha256) - let go, said done by that card."""
        sent = [one for one in ((used or {}).get("asks") or {}).get("sent") or [] if isinstance(one, dict)]
        digests = {str(one.get("sha256") or "") for one in sent} - {""}
        if not digests:
            return []
        gone: List[str] = []
        for row in self.db.query("SELECT * FROM action_requests WHERE status = ? AND kind = ? AND account = ? AND run = ? "
                                 "AND id != ?", (PENDING, used["kind"], used.get("account") or "", used.get("run") or "",
                                                 used["id"])):
            other = self._row(row)
            mine = {str(one.get("sha256") or "") for one in (other.get("asks") or {}).get("sent") or []
                    if isinstance(one, dict)}
            if mine & digests and self._void(other["id"], f"done by another card ({used['id']})"):
                gone.append(other["id"])
        return gone

    def void_of_runs(self, runs: Any, why: str, kind: str = "") -> List[str]:
        """A WORK TRULY OVER - its thing done or closed, or let go as not needed: its cards still waiting let go, with
        why. (A run that only paused, waiting for the user, keeps them: an approval wakes it - the user, 2026-11-30.)
        `kind`: those of one kind alone."""
        gone: List[str] = []
        for run in {str(one) for one in runs or [] if str(one or "").strip()}:
            for row in self.db.query("SELECT id, kind FROM action_requests WHERE status = ? AND run = ?", (PENDING, run)):
                if (not kind or row["kind"] == kind) and self._void(row["id"], why):
                    gone.append(row["id"])
        return gone

    def request_more(self, account: Dict[str, Any], add: Any, why: str, *, project: str = "", project_title: str = "",
                     run: str = "") -> Dict[str, Any]:
        """MORE FOR A KEPT ACCOUNT, ASKED (the user, 2026-11-29: "那agent怎么不提供request呢" - "改"): what it may do
        besides, on a card; approved by the user's click, the code lets it (app.py `action_request_answered`, the
        account's actions set as the user's own). The one like it waiting: that one."""
        from .accounts import ACTIONS
        wanted = [one for one in dict.fromkeys(add if isinstance(add, list) else [add]) if one in ACTIONS]
        wanted = [one for one in wanted if one not in (account.get("actions") or [])]
        if not wanted:
            raise ActionRequestError(f"{account.get('name')} may {', '.join(account.get('actions') or []) or 'nothing'} "
                                     f"already - ask for one of {', '.join(ACTIONS)} it may not")
        words = {"login": "sign in and look (no click needed)", "submit": "send, upload and publish (each still waits "
                 "for your click)"}
        row = self.request(
            "more", f"Let your account {account.get('name')} also " + " and ".join(words[one] for one in wanted),
            why, "Your agent may then use it so on " + str(account.get("site") or "its own site") + " only. Changed "
            "back in Settings > Accounts any time.", site=str(account.get("site") or ""),
            account=str(account.get("name") or ""), project=project, project_title=project_title, run=run,
            fingerprint_of=fingerprint("more", site=str(account.get("site") or ""), account=str(account.get("id") or ""),
                                       what=",".join(wanted)))
        self.db.execute("UPDATE action_requests SET asks = ? WHERE id = ?",
                        (json.dumps({"add": wanted, "account_id": str(account.get("id") or "")}), row["id"]))
        return self.get(row["id"])

    def used_now(self, ident: str) -> Optional[Dict[str, Any]]:
        """AN APPROVAL SPENT THE MOMENT IT IS TAKEN (the screen's, app.py `_screen_approval`): used, once; None when it
        was not approved and still good."""
        done = self.db.execute("UPDATE action_requests SET status = ?, used_at = ? WHERE id = ? AND status = ?",
                               (USED, self._at(), str(ident or ""), APPROVED))
        return self.get(ident) if getattr(done, "rowcount", 1) == 1 else None

    def ask_again(self, ident: str) -> Dict[str, Any]:
        """THE SAME CARD ASKED OF THE USER'S CLICK AGAIN - its id and its words as they were (the user, 2026-11-30: "agent
        可以再弹出之前的那张卡让用户点（注意不是新建）"): waiting again, as a new one waits; one waiting or approved, as it is."""
        row = self.get(ident)
        if row is None:
            raise ActionRequestError("no such request")
        if row["status"] in (PENDING, APPROVED):
            return row
        now = self.now()
        asks = dict(row.get("asks") or {})
        for done in ("result", "heard", "told"):                 # what came of it the last time (`outside_ran`)
            asks.pop(done, None)
        asks["asked_again"] = [*list(asks.get("asked_again") or [])[-9:], self._at(now)]
        self.db.execute(
            "UPDATE action_requests SET status = ?, answered_at = '', used_at = '', note = ?, expires_at = ?, asks = ? "
            "WHERE id = ?",
            (PENDING, f"asked again (it was {row['status']})",
             self._at(now + (timedelta(days=NEVER_DAYS) if row["kind"] in NEVER_RUNS_OUT else timedelta(hours=PENDING_HOURS))),
             json.dumps(asks, ensure_ascii=False), row["id"]))
        made = self.get(row["id"])
        if callable(self.on_new):
            try:
                self.on_new(made)
            except Exception:
                log.info("a request asked again could not be told", exc_info=True)
        return made

    def take_back(self, ident: str, by: str = "the user") -> Optional[Dict[str, Any]]:
        """AN APPROVAL NOT YET USED, TAKEN BACK (the user's press in Approvals, or the agent's own): no longer good - asked
        again, it waits for a click again. None when it was not approved and unused."""
        done = self.db.execute("UPDATE action_requests SET status = ?, note = ? WHERE id = ? AND status = ?",
                               (DECLINED, f"approval taken back by {by}"[:300], str(ident or ""), APPROVED))
        return self.get(ident) if getattr(done, "rowcount", 1) == 1 else None

    def approved_unused(self) -> List[Dict[str, Any]]:
        """THE APPROVALS NOT YET USED - each good for its own card's action, with no time (the user, 2026-11-30)."""
        return [self._row(one) for one in self.db.query(
            "SELECT * FROM action_requests WHERE status = ? ORDER BY answered_at DESC", (APPROVED,))]

    def add_asks(self, ident: str, **more: Any) -> None:
        """Said of a card besides (its asks): the screen's, that its turn ended waiting and its chat is to be told."""
        row = self.db.query_one("SELECT asks FROM action_requests WHERE id = ?", (str(ident or ""),))
        if row is None:
            return
        try:
            asks = json.loads(row["asks"] or "{}")
        except ValueError:
            asks = {}
        asks.update(more)
        self.db.execute("UPDATE action_requests SET asks = ? WHERE id = ?",
                        (json.dumps(asks, ensure_ascii=False), str(ident)))

    def let_go(self, ident: str, note: str) -> None:
        """ONE NO LONGER WAITED FOR (the screen's, its two minutes up): run out now, with why - no Approve left on it."""
        self.db.execute("UPDATE action_requests SET status = ?, note = ? WHERE id = ? AND status = ?",
                        (EXPIRED, " ".join(str(note or "").split())[:300], str(ident or ""), PENDING))

    # -- run out ---------------------------------------------------------------------------------------------------
    def expire_due(self) -> List[str]:
        """Those whose time is up, run out: waiting 24 hours without a click - a weak no, kept in the report - or
        approved and not used within 30 minutes."""
        now = self._at()
        due = self.db.query("SELECT id, status, what FROM action_requests WHERE status IN (?, ?) AND expires_at <= ?",
                            (PENDING, APPROVED, now))
        gone: List[str] = []
        for row in due:
            unanswered = row["status"] == PENDING
            note = (f"no click in {PENDING_HOURS} hours - taken as a weak no" if unanswered
                    else f"approved, not used within {APPROVED_MINUTES} minutes")
            done = self.db.execute("UPDATE action_requests SET status = ?, note = ? WHERE id = ? AND status = ?",
                                   (EXPIRED, note, row["id"], row["status"]))
            if getattr(done, "rowcount", 1) != 1:
                continue
            gone.append(row["id"])
            if unanswered and callable(self.on_expired):
                try:
                    self.on_expired(self._row(self.db.query_one("SELECT * FROM action_requests WHERE id = ?",
                                                                (row["id"],))))
                except Exception:
                    log.info("the work could not be told its request ran out", exc_info=True)
            if unanswered and callable(self.report):
                try:
                    self.report("unconfirmed", self.say("Not approved, no click: {0}", row["what"]),
                                self.say("No click in 24 hours - taken as a weak no."), row["id"])
                except Exception:
                    log.debug("an unanswered request could not be kept in the report", exc_info=True)
        return gone


__all__ = ["ActionRequests", "ActionRequestError", "KINDS", "PENDING", "APPROVED", "DECLINED", "EXPIRED", "USED",
           "APPROVED_MINUTES", "PENDING_HOURS", "HELD_BY_THE_CODE", "HELD_WITH_A_KEPT_ACCOUNT", "PAYING_IS_THE_USERS",
           "fingerprint", "login_fingerprint", "use_fingerprint", "held_by_the_code", "domain_of"]
