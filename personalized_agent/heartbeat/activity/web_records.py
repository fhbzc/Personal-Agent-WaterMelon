"""WHAT THE USER READ AND WROTE ON THE WEB, KEPT (the user, 2026-11-23: "浏览器extension做更aggresively的content
retrieval，比如你那些gmail的信息，gpt.com/claude.com的信息都得保留"; "这个信息要作为initial activity input给heartbeat的（也就是
网页activity要被用起来)"; "extension会实时把信息传给app").

The browser extension reads every site (capture.js): a mail thread whole in Gmail and Outlook, a conversation with
ChatGPT, Claude or Gemini both sides as each answer ends, a few sites' main text and discussion, and any other page's
main text after ten seconds on it. Each capture is pushed down the extension's one native-messaging line to its host
(platform_layer/native_host.py), which hands it to the running application at once (POST /api/web/capture) - or, the
application off, keeps it in a queue on disk that is drained here at the next start.

KEPT HERE, ON THIS COMPUTER ONLY: one row a thing read (`web_records`) - its site, address, kind, structured fields
(a mail's subject and senders, a conversation's title), its text, when. Each part (a mail, a message, a paragraph) is
known by its fingerprint: the same part twice is kept once, and only what is new goes on as activity.

AFTER THIRTY DAYS (the user: "summary"): the original text is SUMMED UP and the original let go of - in batches, on
the background tier (TASK), only for records worth keeping (`worth_keeping`); the rest keep their title alone.

AS ACTIVITY: each capture's new part goes into the listener's record as a `browser.capture` event - beside the
windows and the screens - so the state heartbeat reads it with the rest, and the real-time signals say the page in
front ("web_site", "web_kind", "web_title"). WHAT WAS IN VIEW (0.0.13; the user, 2026-12-02): a page, a document
or a discussion whose capture says what is on the screen (`view`) goes on as what was new OF THAT - to the sentence,
as the listener keeps the screen (listener/providers/screen.py) - for that is what the user saw; a mail and an AI
conversation as their new parts, as before. The whole page is kept here either way, and its window's reading of the
screen left to the extension (common/web_covered.py).

NEVER READ, NEVER KEPT - held by code, here and in the extension: a private window (the manifest), private mode, the
user's private addresses and privacy folders, a site's agent-private-mode signal, banks, payment and brokerage sites
(FINANCE_SITES and the page's own signs); never a password, a card number, an id number or a code (`scrub`), never a
box's words before they are sent (the extension reads no box)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS web_records (
    id          TEXT PRIMARY KEY,
    key         TEXT NOT NULL UNIQUE,
    site        TEXT NOT NULL DEFAULT '',
    url         TEXT NOT NULL DEFAULT '',
    kind        TEXT NOT NULL DEFAULT 'page',
    title       TEXT NOT NULL DEFAULT '',
    fields      TEXT NOT NULL DEFAULT '{}',
    text        TEXT NOT NULL DEFAULT '',
    prints      TEXT NOT NULL DEFAULT '[]',
    first_at    TEXT NOT NULL,
    last_at     TEXT NOT NULL,
    summarised  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS web_records_last ON web_records(last_at);
CREATE TABLE IF NOT EXISTS web_unread (
    key         TEXT NOT NULL,
    mark        TEXT NOT NULL,
    part        TEXT NOT NULL,
    PRIMARY KEY (key, mark)
);
"""

#: The kinds a record is, as the extension's adapters say them.
KINDS = ("mail", "ai_chat", "doc", "discussion", "page")
#: The most of one record's text, of one part, of the parts one capture brings, and of the fingerprints kept.
MOST_TEXT, MOST_PART, MOST_PARTS, MOST_PRINTS = 200_000, 20_000, 400, 4000
#: A capture larger than this is not one of the extension's.
MOST_CAPTURE_CHARS = 2_000_000
#: What of a capture's new text goes on as an activity event.
#: NO REGULAR CUT of what goes on as activity (the user, 2026-12-02: "上限字数截断...统一删掉"): a safety bound only.
EVENT_TEXT = 200_000
#: What is in view of a page, at most (capture.js MOST_VIEW).
MOST_VIEW = 20_000
#: The kinds whose new parts are what the user read (a mail, an answer): never their view instead.
PARTS_ARE_READ = ("mail", "ai_chat")
#: A MAIL OR A MESSAGE IS READ WHEN IT IS SEEN (the user, 2026-12-02: "第一次打开时只记视野里的那几条，之后新来的邮件或回复
#: 整条记"): of a thread or a conversation that said what is in view, a part goes on as activity - whole, with who and
#: when - once its words are in view; the rest wait in `web_unread` until they are (scrolled to), or the record goes.
#: A part is in view when one of its pieces of at least SEEN_PIECE characters (a line or a sentence; a shorter part,
#: whole) is in the view's words.
SEEN_PIECE = 15
#: A MAIL SITE'S LIST - an inbox, a folder, a search (the user, 2026-12-05, of a neighbourhood list's post taken for a
#: mail to them, its sender lost: "收件箱列表按一行一封邮件传下去" - "可以先做"; "不只是gmail, 常见的qq邮箱，outlook, 163邮箱
#: 之类也是一样的"): each row a mail, read as a mail is - whole, its senders and their addresses with it, once it is in
#: view - never the sentences of the screen new to it, which had left out a sender's name seen on another row before.
#: Known by the extension's key for it (capture.js mailList, mailRows: "list:..."), its kind still "page", so that the
#: records kept before go on. A row is the same mail read or not: its "[unread] " aside (UNREAD).
_MAIL_LIST = re.compile(r"^page:[^:/]+:list:")
UNREAD = "[unread] "


def _mail_list(key: str) -> bool:
    return bool(_MAIL_LIST.match(str(key or "")))


def _unflagged(text: str) -> str:
    said = str(text or "").lstrip()
    return said[len(UNREAD):] if said.startswith(UNREAD) else said
#: AFTER SO MANY DAYS the original is summed up (the user, 2026-11-23: "summary"; the plan's 30).
SUMMARY_AFTER_DAYS = 30
#: How many records one summing-up call takes, how much of each it is shown, and the most calls a round.
SUMMARY_BATCH, SUMMARY_CHARS, SUMMARY_MOST_CALLS = 8, 4000, 6
#: How often the old are looked for.
SUMMARY_EVERY_SECONDS = 6 * 3600
#: Its model call's task (common/modules.py TASK_MODULE: core - the activity input; the background tier).
TASK = "web_records_summary"
#: A record shorter than this, not a mail nor a conversation, is not worth a summary: its title is kept alone.
WORTH_LEAST_CHARS = 600
#: The queue the host keeps while the application is off: its folder under the extension's, and its most files.
QUEUE_FOLDER, QUEUE_MOST = "web_queue", 5000

#: BANKS, PAYMENTS, BROKERAGES - NEVER READ (the user, 2026-11-23: "no finance"): a site of one of these, or under it.
FINANCE_SITES = (
    # banks
    "chase.com", "bankofamerica.com", "wellsfargo.com", "citi.com", "citibank.com", "capitalone.com", "usbank.com",
    "pnc.com", "td.com", "tdbank.com", "hsbc.com", "hsbc.co.uk", "hsbc.com.hk", "hsbc.com.cn", "barclays.co.uk",
    "barclays.com", "santander.com", "santander.co.uk", "lloydsbank.com", "natwest.com", "rbs.co.uk",
    "halifax.co.uk", "rbc.com", "rbcroyalbank.com", "scotiabank.com", "bmo.com", "cibc.com", "ally.com",
    "discover.com", "americanexpress.com", "usaa.com", "navyfederal.org", "sofi.com", "chime.com", "revolut.com",
    "wise.com", "monzo.com", "n26.com", "starlingbank.com", "deutsche-bank.de", "db.com", "commerzbank.de",
    "ing.com", "ing.nl", "ing.de", "abnamro.nl", "rabobank.nl", "bnpparibas.com", "mabanque.bnpparibas",
    "credit-agricole.fr", "societegenerale.fr", "ubs.com", "credit-suisse.com", "postfinance.ch", "dbs.com",
    "dbs.com.sg", "ocbc.com", "uob.com.sg", "anz.com", "commbank.com.au", "westpac.com.au", "nab.com.au",
    "icbc.com.cn", "ccb.com", "boc.cn", "bankofchina.com", "abchina.com", "bankcomm.com", "cmbchina.com",
    "spdb.com.cn", "cib.com.cn", "cebbank.com", "cmbc.com.cn", "pingan.com", "psbc.com", "citicbank.com",
    "hxb.com.cn", "cgbchina.com.cn", "bankofbeijing.com.cn", "webank.com", "mybank.cn", "hangseng.com",
    "bochk.com", "mufg.jp", "bk.mufg.jp", "smbc.co.jp", "mizuhobank.co.jp", "resonabank.co.jp", "japanpost.jp",
    "jp-bank.japanpost.jp", "rakuten-bank.co.jp", "kbstar.com", "shinhan.com", "wooribank.com", "hanabank.com",
    # payments
    "paypal.com", "venmo.com", "stripe.com", "squareup.com", "cash.app", "zellepay.com", "alipay.com",
    "alipay.hk", "tenpay.com", "pay.weixin.qq.com", "pay.google.com", "payments.google.com", "wallet.google.com",
    "pay.amazon.com", "klarna.com", "afterpay.com", "affirm.com", "payoneer.com", "skrill.com", "westernunion.com",
    "remitly.com", "unionpayintl.com", "95516.com", "paysafecard.com", "adyen.com",
    # brokerages and exchanges
    "schwab.com", "fidelity.com", "vanguard.com", "etrade.com", "tdameritrade.com", "robinhood.com",
    "interactivebrokers.com", "ibkr.com", "webull.com", "merrilledge.com", "firstrade.com", "tastytrade.com",
    "public.com", "wealthfront.com", "betterment.com", "m1finance.com", "acorns.com", "stash.com", "questrade.com",
    "wealthsimple.com", "trading212.com", "etoro.com", "degiro.com", "hl.co.uk", "ajbell.co.uk", "futunn.com",
    "futuhk.com", "futuhk.com.hk", "moomoo.com", "tigerbrokers.com", "itiger.com", "htsc.com.cn", "gtja.com",
    "citics.com", "sbisec.co.jp", "rakuten-sec.co.jp", "nomura.co.jp", "coinbase.com", "binance.com",
    "kraken.com", "okx.com", "bybit.com", "crypto.com", "gemini.com", "bitstamp.net", "huobi.com", "htx.com",
)
#: A bank's own address by its name: ebank., netbank., onlinebanking., ibanking. ...
FINANCE_HOST = re.compile(r"(?:^|\.)(?:e|i|net|online|web|my|mobile|personal|secure)?-?bank(?:ing)?\.", re.I)
#: THE PAGE'S OWN SIGNS, in its title (the extension also reads its headings and its card boxes).
FINANCE_WORDS = re.compile(
    r"online banking|internet banking|net ?banking|mobile banking|account balance|available balance|"
    r"brokerage account|buying power|portfolio value|wire transfer|routing number|checkout|payment details|"
    r"网上银行|网银|手机银行|账户余额|可用余额|证券账户|资金账户|转账汇款|收银台|支付密码|"
    r"網上銀行|網路銀行|帳戶餘額|證券帳戶|ネットバンキング|インターネットバンキング|残高照会|인터넷뱅킹|계좌\s?잔액",
    re.I)

#: A CARD NUMBER: 13 to 19 digits, spaced or not, that pass the card check (Luhn).
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
#: AN ID NUMBER: China's resident id (18), a US social security number, a passport's (letters then digits).
_IDS = (re.compile(r"(?<![\dA-Za-z])\d{6}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![\dA-Za-z])"),
        re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"),
        re.compile(r"(?i)(?:passport|护照|護照|身份证|身份證|id (?:card|number)|national id)\D{0,12}[A-Z]{0,2}\d{6,9}"))
HIDDEN = "[hidden]"


# -- the table ---------------------------------------------------------------------------------------------------
def ready(db: Any) -> None:
    with db.write() as conn:
        conn.executescript(SCHEMA)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _luhn(digits: str) -> bool:
    total, odd = 0, False
    for ch in reversed(digits):
        n = int(ch)
        if odd:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
        odd = not odd
    return total % 10 == 0


def scrub(text: Any) -> str:
    """NEVER KEPT: a password or a code (common/credentials_guard.py), a card number, an id number - each cut out
    as "[hidden]", the words around it kept."""
    said = str(text or "")
    if not said:
        return ""
    from ...common.credentials_guard import hide_credentials
    said = hide_credentials(said)

    def card(match: "re.Match[str]") -> str:
        digits = re.sub(r"\D", "", match.group(0))
        return HIDDEN if 13 <= len(digits) <= 19 and _luhn(digits) else match.group(0)
    said = _CARD.sub(card, said)
    for shape in _IDS:
        said = shape.sub(HIDDEN, said)
    return said


def fingerprint(text: str) -> str:
    """A part known by its words, spaces and case aside."""
    return hashlib.sha1(" ".join(str(text or "").split()).casefold().encode("utf-8")).hexdigest()[:20]


def address_key(url: Any) -> str:
    """An address as one thing: no fragment, no tracking words, no "www."."""
    try:
        parts = urlsplit(str(url or "").strip())
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return ""
    host = parts.hostname.lower()
    host = host[4:] if host.startswith("www.") else host
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                       if not k.lower().startswith(("utm_", "fbclid", "gclid", "mc_", "ref_src"))])
    return urlunsplit(("https", host, (parts.path or "/").rstrip("/") or "/", query, ""))


def site_of(url: Any) -> str:
    try:
        host = (urlsplit(str(url or "")).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def is_finance(url: Any, title: Any = "") -> bool:
    """A bank's, a payment's or a brokerage's site - or a page whose title says it is one."""
    host = site_of(url)
    if host and (any(host == one or host.endswith("." + one) for one in FINANCE_SITES) or FINANCE_HOST.search(host + ".")):
        return True
    return bool(FINANCE_WORDS.search(str(title or "")))


# -- what is never read ------------------------------------------------------------------------------------------
def refused_here(capture: Dict[str, Any], data_dir: Any = None, settings: Optional[Dict[str, Any]] = None) -> str:
    """WHY A CAPTURE IS NOT KEPT, from what can be known without the application (the extension's host, the queue):
    "" when it may be. `settings`: the settings file's values (private mode)."""
    url, title = str(capture.get("url") or ""), str(capture.get("title") or "")
    from ...common import privacy_folders as private
    if capture.get("incognito"):
        return "a private window"
    # (PRIVATE MODE is no refusal: its captures are kept as their title and address alone - `title_only`.)
    if settings and settings.get("listener_enabled") is False and not settings.get(private.MODE_SETTING):
        return "recording is off"
    if capture.get("private_signal") or private.site_signal(title):
        return "the site asks for private mode"
    if not address_key(url):
        return "not a web page"
    from ...common.own_interface import is_our_own_interface
    if is_our_own_interface(url, (settings or {}).get("api_port")):
        return "the agent's own page"
    if is_finance(url, title):
        return "a bank, payment or brokerage site"
    if data_dir is not None:
        try:
            from ...platform_layer.browser_extension import folder
            among = json.loads((folder(Path(data_dir)) / private.ADDRESSES_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            among = []
        if private.address_in(url, list(among or [])):
            _tell_private_page(Path(data_dir), title)
            return "one of the user's private addresses"
    return ""


def _tell_private_page(data_dir: Path, title: str) -> None:
    """A private address's page: its title told (privacy_folders.PAGES_FILE), so that its window is known by it and
    the screen is not read while it is open."""
    from ...common import privacy_folders as private
    if not title or private.site_signal(title):
        return
    try:
        from ...platform_layer.browser_extension import folder
        pages = folder(data_dir) / private.PAGES_FILE
        try:
            told = json.loads(pages.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            told = {}
        told = {key: at for key, at in (told if isinstance(told, dict) else {}).items()
                if time.time() - float(at) < private.PAGES_FOR_SECONDS}
        told[str(title)[:300]] = time.time()
        pages.parent.mkdir(parents=True, exist_ok=True)
        pages.write_text(json.dumps(dict(list(told.items())[-500:]), ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError, TypeError):
        log.debug("a private page's title could not be told", exc_info=True)


#: What of a capture is kept in PRIVATE MODE (the user, 2026-11-23: "private mode (只记录title/网址，不记录具体内容，
#: extension获得的信息也discard)"): where it was and what it was called - nothing it said.
TITLE_ONLY_KEYS = ("url", "title", "kind", "key", "site", "browser")


def title_only(capture: Dict[str, Any]) -> Dict[str, Any]:
    """A capture in private mode: its title and address alone - its text, its parts, its fields discarded."""
    return {**{key: capture.get(key) for key in TITLE_ONLY_KEYS if capture.get(key) is not None},
            "parts": [], "fields": {}, "private": True}


def private_now(settings: Optional[Dict[str, Any]] = None, config: Any = None) -> bool:
    """Whether the agent's private mode is on - from its settings file (the host, the queue) or its settings."""
    from ...common import privacy_folders as private
    if config is not None:
        return private.private_mode(config)
    return bool((settings or {}).get(private.MODE_SETTING))


def refused(capture: Dict[str, Any], config: Any = None, data_dir: Any = None) -> str:
    """WHY A CAPTURE IS NOT KEPT, with the application's own settings - "" when it may be."""
    from ...common import privacy_folders as private
    settings = None
    if config is not None:
        settings = {private.MODE_SETTING: private.private_mode(config),
                    "listener_enabled": bool(config.get("listener_enabled", True)),
                    "api_port": config.get("api_port", None)}
    why = refused_here(capture, data_dir, settings)
    if why:
        return why
    url, title = str(capture.get("url") or ""), str(capture.get("title") or "")
    if config is not None:
        if private.address_is_private(url, config):
            private.remember_private_page(title)
            return "one of the user's private addresses"
        try:
            if title and private.names_private(title, config) is not None:
                return "a file in a privacy folder"
        except Exception:
            log.debug("the privacy folders could not be asked", exc_info=True)
    return ""


# -- taking a capture --------------------------------------------------------------------------------------------
def _parts_of(capture: Dict[str, Any]) -> List[Dict[str, str]]:
    out = []
    for one in (capture.get("parts") or [])[:MOST_PARTS]:
        if isinstance(one, str):
            one = {"text": one}
        if not isinstance(one, dict):
            continue
        text = scrub(str(one.get("text") or "").strip())[:MOST_PART]
        if not text.strip():
            continue
        out.append({"text": text, "who": scrub(str(one.get("who") or ""))[:200],
                    "role": str(one.get("role") or "")[:20], "at": str(one.get("at") or "")[:60]})
    return out


def _fields_of(capture: Dict[str, Any]) -> Dict[str, Any]:
    fields = capture.get("fields") if isinstance(capture.get("fields"), dict) else {}
    out: Dict[str, Any] = {}
    for name, value in list(fields.items())[:20]:
        if isinstance(value, (list, tuple)):
            out[str(name)[:40]] = [scrub(str(one))[:300] for one in value[:50]]
        else:
            out[str(name)[:40]] = scrub(str(value))[:1000]
    return out


def _part_line(part: Dict[str, str]) -> str:
    head = " ".join(one for one in (part.get("who") or part.get("role") or "", part.get("at") or "") if one)
    return (f"[{head}] " if head else "") + part["text"]


def record_key(capture: Dict[str, Any]) -> tuple:
    """A capture's kind, and the one record it belongs to: its thread's or its conversation's own key on its site
    where the extension gave one, else its address."""
    kind = str(capture.get("kind") or "page")
    kind = kind if kind in KINDS else "page"
    url, item = str(capture.get("url") or ""), str(capture.get("key") or "")[:300]
    return kind, (f"{kind}:{site_of(url)}:{item}" if item else f"{kind}:{address_key(url)}")


def take(db: Any, capture: Dict[str, Any], config: Any = None, data_dir: Any = None) -> Dict[str, Any]:
    """ONE CAPTURE, KEPT: what is new of it added to its record. {"kept": bool, "why": ..., "id", "new": the new
    parts' text, "record": the row's site, url, kind, title}. Refused (`refused`): nothing kept, and nothing kept
    of that address before either."""
    if not isinstance(capture, dict):
        return {"kept": False, "why": "not a capture"}
    if len(json.dumps(capture, ensure_ascii=False)) > MOST_CAPTURE_CHARS:
        return {"kept": False, "why": "too large"}
    why = refused(capture, config, data_dir)
    url = str(capture.get("url") or "")
    if why:
        if address_key(url):
            forget(db, url=url)
        return {"kept": False, "why": why}
    # PRIVATE MODE (the user, 2026-11-23: "只记录title/网址，不记录具体内容"): its title and address alone, whatever
    # the extension sent - nothing of it to sum up later either.
    private = bool(capture.get("private")) or (config is not None and private_now(config=config))
    if private:
        capture = title_only(capture)
    kind, key = record_key(capture)
    title = scrub(str(capture.get("title") or ""))[:500]
    parts = _parts_of(capture)
    fields = _fields_of(capture)
    view = scrub(str(capture.get("view") or ""))[:MOST_VIEW]
    ready(db)
    now = _now()
    with db.write() as conn:
        row = conn.execute("SELECT id, text, prints, fields, title FROM web_records WHERE key = ?", (key,)).fetchone()
        prints = json.loads(row[2] or "[]") if row else []
        have = set(prints)
        new = []
        listed = _mail_list(key)
        reads = kind in PARTS_ARE_READ or listed
        for part in parts:
            mark = fingerprint(part["text"])
            if listed:                            # a row read or not, the same mail (and as kept before)
                mark = fingerprint(_unflagged(part["text"]))
                if fingerprint(UNREAD + _unflagged(part["text"])) in have:
                    continue
            if mark in have:
                continue
            have.add(mark)
            prints.append(mark)
            new.append(part)
        # WHAT IS IN VIEW, only what is new of it, to the sentence: its pieces' fingerprints kept with the parts'.
        seen = ""
        if view:
            from ...listener.providers.screen import pieces_of, put_together
            fresh = []
            for one in pieces_of(view, 3):
                mark = "v" + fingerprint(one[3])
                if mark in have:
                    continue
                have.add(mark)
                prints.append(mark)
                fresh.append(one)
            seen = put_together(fresh)
        # THE MAILS AND MESSAGES IN VIEW (SEEN_PIECE): those new now, and those kept unread from before.
        read = []
        if view and not private and reads:
            waiting = [(mark, json.loads(part)) for mark, part in conn.execute(
                "SELECT mark, part FROM web_unread WHERE key = ?", (key,)).fetchall()]
            looked = _words(view)
            for mark, part in waiting + [(fingerprint(one["text"]), one) for one in new]:
                if (_row_in_view if listed else _in_view)(part["text"], looked):
                    read.append(part)
                    conn.execute("DELETE FROM web_unread WHERE key = ? AND mark = ?", (key, mark))
                else:
                    conn.execute("INSERT OR IGNORE INTO web_unread (key, mark, part) VALUES (?, ?, ?)",
                                 (key, mark, json.dumps(part, ensure_ascii=False)))
        old_fields = json.loads(row[3] or "{}") if row else {}
        merged_fields = {**old_fields, **fields}
        changed = bool(new) or bool(seen) or merged_fields != old_fields or (title and row is not None
                                                                              and title != row[4])
        if row is None:
            if not new and not title and not seen:
                return {"kept": False, "why": "nothing in it"}
            ident = "web_" + uuid.uuid4().hex[:16]
            text = "\n\n".join(_part_line(one) for one in new)[:MOST_TEXT]
            conn.execute("INSERT INTO web_records (id, key, site, url, kind, title, fields, text, prints, first_at, "
                         "last_at, summarised) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (ident, key, site_of(url), url[:2000], kind, title, json.dumps(merged_fields, ensure_ascii=False),
                          text, json.dumps(prints[-MOST_PRINTS:]), now, now, 1 if private else 0))
        else:
            ident = row[0]
            if private:                               # seen again while private: when, and nothing more
                changed = True
            if not changed:
                return {"kept": False, "why": "nothing new", "id": ident, "key": key}
            text = str(row[1] or "")
            if new:
                text = (text + ("\n\n" if text else "") + "\n\n".join(_part_line(one) for one in new))[-MOST_TEXT:]
            conn.execute("UPDATE web_records SET url = ?, title = ?, fields = ?, text = ?, prints = ?, last_at = ? "
                         "WHERE id = ?",
                         (url[:2000], title or row[4], json.dumps(merged_fields, ensure_ascii=False), text,
                          json.dumps(prints[-MOST_PRINTS:]), now, ident))
    return {"kept": True, "id": ident, "key": key, "private": private, "new":"\n\n".join(_part_line(one) for one in new),
            "seen": seen, "in_view": bool(view) and not private, "parts_read": reads,
            "read": "\n\n".join(_part_line(one) for one in read),
            "record": {"site": site_of(url), "url": url, "kind": kind, "title": title, "fields": merged_fields}}


def _words(text: str) -> str:
    return " ".join(str(text or "").casefold().split())


def _in_view(text: str, looked: str) -> bool:
    """Whether a part's words are among those in view (`looked`, as `_words` makes them): one of its lines or
    sentences of SEEN_PIECE characters or more - or, a short part, all of it."""
    import re
    pieces = [_words(one) for one in re.split(r"(?<=[.!?。！？])\s+|\n+", str(text or ""))]
    long = [one for one in pieces if len(one) >= SEEN_PIECE]
    if not long:
        whole = _words(text)
        return bool(whole) and whole in looked
    return any(one in looked for one in long)


def _row_in_view(text: str, looked: str) -> bool:
    """Whether a mail list's row is among the words in view (`looked`): its subject or opening words - a line or a
    sentence of SEEN_PIECE characters or more after its senders, else the whole of what follows them. A screen draws a
    row's cells apart, its "[unread] " not at all, and a sender's name stands on many rows."""
    import re
    after = re.split(r"\s+[-–—]\s+", _unflagged(text), maxsplit=1)
    rest = after[-1]
    pieces = [_words(one) for one in re.split(r"(?<=[.!?。！？])\s+|\n+|\s+[-–—]\s+", rest)]
    long = [one for one in pieces if len(one) >= SEEN_PIECE]
    if not long:
        whole = _words(rest)
        return bool(whole) and whole in looked
    return any(one in looked for one in long)


def activity_text(taken: Dict[str, Any]) -> str:
    """What of a capture goes on as activity: for a page, a document or a discussion that said what is in view,
    what was new of that; a mail, a mail list's rows or an AI conversation that said it, its mails, rows and
    messages now in view, each whole; else - an older extension - its new parts."""
    kind = str((taken.get("record") or {}).get("kind") or "")
    reads = bool(taken.get("parts_read")) or kind in PARTS_ARE_READ
    if taken.get("in_view") and not reads:
        return str(taken.get("seen") or "")
    if taken.get("in_view") and reads:
        return str(taken.get("read") or "")
    return str(taken.get("new") or "")


def as_event(taken: Dict[str, Any], browser: str = "") -> Any:
    """What was new of a capture, as a listener event beside the windows and the screens (browser.capture)."""
    from ...common.events.models import ListenerEvent
    record = taken.get("record") or {}
    return ListenerEvent(event_type="browser.capture", source="browser", application=str(browser or "browser")[:80],
                         data={"url": record.get("url", ""), "title": record.get("title", ""),
                               "window_title": record.get("title", ""), "site": record.get("site", ""),
                               "kind": record.get("kind", ""), "record_id": taken.get("id", ""),
                               **({"in_view": True} if taken.get("in_view") else {}),
                               "content": activity_text(taken)[:EVENT_TEXT]})


#: A SITE'S READER THAT STOPPED READING (the user, 2026-12-04: "某个站的读法以前读得到，连续多次读不到，就在日志里记下，并在
#: 报告里提一句" - "可以的"): each reader of the extension (capture.js ADAPTERS) - when it last read something, and how
#: many of its pages since it read nothing. A reader that read before, then nothing this many pages in a row: the site
#: was likely rebuilt - said once in the log and in the report, and said again only after it has read once more.
READERS_KEY = "web.site_readers"
MISSES_TO_WARN = 5
READER_NAMES = {"gmail": "Gmail", "outlook": "Outlook", "google_search": "Google Search", "bilibili": "Bilibili",
                "chatgpt": "ChatGPT", "claude": "Claude", "gemini": "Gemini", "github": "GitHub", "notion": "Notion",
                "slack": "Slack", "gdocs": "Google Docs", "overleaf": "Overleaf", "youtube": "YouTube",
                "douyin": "Douyin", "xiaohongshu": "Xiaohongshu", "kuaishou": "Kuaishou", "qqmail": "QQ Mail",
                "mail163": "NetEase Mail", "yahoo_mail": "Yahoo Mail"}
_readers_lock = threading.Lock()


def reader_heard(db: Any, capture: Dict[str, Any]) -> Optional[str]:
    """One capture's word on its site's reader, counted (READERS_KEY). The reader's name when it is now warned of."""
    if capture.get("feed"):                  # a platform's feed: kept by its title alone, by no reader of its own
        return None
    missed = str(capture.get("fell_back") or "")
    used = str(capture.get("adapter") or "")
    name = missed or (used if used and used != "generic" else "")
    if not name or db is None:
        return None
    try:
        with _readers_lock:
            row = db.query_one("SELECT value FROM kv WHERE key = ?", (READERS_KEY,))
            readers = json.loads(row["value"]) if row and row["value"] else {}
            one = readers.get(name) if isinstance(readers.get(name), dict) else {}
            warn = None
            if missed:
                one["misses"] = int(one.get("misses") or 0) + 1
                if one.get("read_at") and one["misses"] >= MISSES_TO_WARN and not one.get("warned_at"):
                    one["warned_at"] = _now()
                    warn = name
            else:
                one.update({"read_at": _now(), "misses": 0, "warned_at": ""})
            readers[name] = one
            db.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                       (READERS_KEY, json.dumps(readers)))
    except Exception:
        log.debug("a site's reader could not be counted", exc_info=True)
        return None
    if warn:
        site = READER_NAMES.get(warn, warn)
        log.warning("the browser extension's %s reader read nothing on %d pages in a row, though it read before - "
                    "the site was likely changed", site, MISSES_TO_WARN)
        try:
            from ...agent.reports import did
            did(db, "site_reader", f"The browser extension's {site} reader may no longer work",
                why=f"It read nothing on the last {MISSES_TO_WARN} {site} pages, though it read them before - the "
                    f"site was likely changed. Meanwhile those pages are kept by their main text, the screen or their "
                    f"title alone.", source="extension")
        except Exception:
            log.debug("the report could not be told of a site's reader", exc_info=True)
    return warn


def take_from_app(app: Any, capture: Dict[str, Any]) -> Dict[str, Any]:
    """A CAPTURE REACHING THE RUNNING APPLICATION (POST /api/web/capture, or the queue drained): the listener's own
    privacy filter asked first (a site or a category the user left out), then kept, then its new part recorded as
    activity through the listener - the state heartbeat and the signals read it there."""
    listener = getattr(app, "listener", None)
    event = as_event({"record": {"url": capture.get("url"), "title": capture.get("title"),
                                 "site": site_of(capture.get("url"))}}, str(capture.get("browser") or ""))
    config = getattr(app, "config", None)
    # PRIVATE MODE (the user, 2026-11-23: "只记录title/网址，不记录具体内容，extension获得的信息也discard"): its title and
    # address kept, all else discarded here - the listener's "private mode" no refusal of that.
    private = bool(capture.get("private")) or (config is not None and private_now(config=config))
    if private:
        capture = title_only(capture)
    privacy = getattr(listener, "privacy", None)
    if privacy is not None:
        try:
            why = privacy.refusal(event, "browser")
            if why is not None and not (private and why == "private_mode"):
                forget(app.db, url=str(capture.get("url") or ""))
                return {"kept": False, "why": "left out by the privacy settings"}
        except Exception:
            log.debug("the listener's privacy filter could not be asked", exc_info=True)
    if capture.get("fell_back"):
        log.info("the extension's %s reader found nothing on a page: %s", capture["fell_back"],
                 "its title kept alone" if capture.get("covered") else "its main text read instead")
    reader_heard(app.db, capture)
    taken = take(app.db, capture, config, getattr(app, "data_dir", None))
    if (capture.get("view") or capture.get("covered")) and not private:
        # Its window's reading of the screen left to the extension (common/web_covered.py) - a mail and an AI
        # conversation too, now read by what is in view (SEEN_PIECE).
        from ...common import web_covered
        # `covered` (capture.js VIDEO_SITES, 0.0.14): a video's page or a platform's feed, said by its title and what
        # little is kept of it - its window not read off the screen either; a feed not photographed (`no_picture`).
        web_covered.heard(str(capture.get("title") or ""), characters=len(str(capture.get("view") or "")),
                          picture=not capture.get("no_picture"))
    if taken.get("kept") and (activity_text(taken) or private):
        # In private mode only its title and address, as the listener keeps them then (its filter has the last word).
        event = as_event(taken, str(capture.get("browser") or ""))
        try:
            if listener is not None and hasattr(listener, "_on_event"):
                listener._on_event(event)
            elif getattr(app, "raw_store", None) is not None:
                app.raw_store.add_event(event)
        except Exception:
            log.warning("a web capture could not be recorded as activity", exc_info=True)
    said = {key: value for key, value in taken.items() if key in ("kept", "why", "id", "key")}
    # The extension told, so that it reads no page while private (background.js, capture.js).
    return {**said, "private": True} if private else said


# -- reading them back -------------------------------------------------------------------------------------------
def _row(row: Any) -> Dict[str, Any]:
    out = dict(row)
    out.pop("prints", None)
    try:
        out["fields"] = json.loads(out.get("fields") or "{}")
    except ValueError:
        out["fields"] = {}
    out["summarised"] = bool(out.get("summarised"))
    return out


def _by_keys(db: Any, keys: Sequence[str]) -> List[Any]:
    keys = [str(one) for one in keys if one][:50]
    if not keys:
        return []
    return db.query(f"SELECT * FROM web_records WHERE key IN ({', '.join('?' for _ in keys)}) ORDER BY last_at DESC",
                    tuple(keys))


def kept_for(db: Any, url: str, keys: Sequence[str] = (), most: int = 20) -> List[Dict[str, Any]]:
    """WHAT WAS KEPT OF THIS PAGE - the extension's popup: the records this tab's captures went to (`keys`), else
    those read at this address."""
    ready(db)
    rows = _by_keys(db, keys)
    if not rows:
        key = address_key(url)
        rows = [one for one in db.query("SELECT * FROM web_records WHERE site = ? ORDER BY last_at DESC LIMIT 200",
                                        (site_of(url),)) if address_key(one["url"]) == key]
    return [_row(one) for one in rows[:most]]


def forget(db: Any, url: str = "", ident: str = "", keys: Sequence[str] = (), site: str = "") -> int:
    """Let go of - the user's word in the popup, or a page found private: the records of these `keys`, or one by
    its id, or every record at that address (`url`), or every record from a `site` (Settings > Privacy's "Delete
    all from this site", the user, 2026-11-24). How many."""
    ready(db)
    if site:
        gone = [one["id"] for one in db.query("SELECT id FROM web_records WHERE site = ?", (str(site).lower(),))]
    elif ident or keys:
        gone = [one["id"] for one in (db.query("SELECT id FROM web_records WHERE id = ?", (str(ident),))
                                      if ident else _by_keys(db, keys))]
    else:
        key = address_key(url)
        if not key:
            return 0
        gone = [one["id"] for one in db.query("SELECT id, url FROM web_records WHERE site = ?", (site_of(url),))
                if address_key(one["url"]) == key]
    gone_keys = [one["key"] for one in db.query(
        f"SELECT key FROM web_records WHERE id IN ({', '.join('?' for _ in gone)})", tuple(gone))] if gone else []
    for one in gone:
        db.execute("DELETE FROM web_records WHERE id = ?", (one,))
    for one in gone_keys:
        db.execute("DELETE FROM web_unread WHERE key = ?", (one,))
    if gone:
        # Its activity too: what was read there no longer said to the heartbeat.
        try:
            db.execute("DELETE FROM raw_events WHERE event_type = 'browser.capture' AND "
                       f"json_extract(data, '$.record_id') IN ({', '.join('?' for _ in gone)})", tuple(gone))
        except Exception:
            log.debug("the web records' activity could not be let go of", exc_info=True)
    return len(gone)


def recent(db: Any, since: Optional[datetime] = None, most: int = 50) -> List[Dict[str, Any]]:
    """The newest records, from `since`."""
    try:
        ready(db)
        if since is None:
            rows = db.query("SELECT * FROM web_records ORDER BY last_at DESC LIMIT ?", (int(most),))
        else:
            rows = db.query("SELECT * FROM web_records WHERE last_at >= ? ORDER BY last_at DESC LIMIT ?",
                            (since.astimezone(timezone.utc).isoformat(), int(most)))
    except Exception:
        log.debug("the web records could not be read", exc_info=True)
        return []
    return [_row(one) for one in rows]


def listed(db: Any, words: str = "", offset: int = 0, most: int = 50) -> Dict[str, Any]:
    """WHAT THE EXTENSION HAS KEPT, A PAGE AT A TIME - Settings > Privacy (the user, 2026-11-24: "a list ... a search
    box, a delete per row ... pages by 50"): the newest first; with `words`, only the records holding every one of
    them in their title, address, site, fields or text. {"records", "total", "offset"}."""
    terms = [one.casefold() for one in re.split(r"\s+", str(words or "").strip()) if one][:12]
    where = " AND ".join("instr(lower(title || ' ' || url || ' ' || site || ' ' || fields || ' ' || text), ?) > 0"
                         for _ in terms)
    clause, values = (f" WHERE {where}" if terms else ""), tuple(terms)
    offset, most = max(0, int(offset or 0)), max(1, min(200, int(most or 50)))
    try:
        ready(db)
        total = int(db.query(f"SELECT COUNT(*) AS n FROM web_records{clause}", values)[0]["n"])
        rows = db.query(f"SELECT * FROM web_records{clause} ORDER BY last_at DESC LIMIT ? OFFSET ?",
                        values + (most, offset))
    except Exception:
        log.debug("the web records could not be listed", exc_info=True)
        return {"records": [], "total": 0, "offset": offset}
    return {"records": [_row(one) for one in rows], "total": total, "offset": offset}


def find(db: Any, words: str, most: int = 5) -> List[Dict[str, Any]]:
    """SEARCH: the records whose title, address or text hold these words - the most of them first, the newest
    among equals."""
    terms = [one.casefold() for one in re.split(r"\s+", str(words or "").strip()) if len(one) > 1][:12]
    if not terms:
        return []
    ready(db)
    rows = db.query("SELECT * FROM web_records ORDER BY last_at DESC LIMIT 2000")
    scored = []
    for row in rows:
        head = f"{row['title']} {row['url']} {row['fields']}".casefold()
        body = str(row["text"] or "").casefold()
        score = sum(3 for one in terms if one in head) + sum(1 for one in terms if one in body)
        if score:
            scored.append((score, row["last_at"], row))
    scored.sort(key=lambda one: (one[0], one[1]), reverse=True)
    return [_row(one[2]) for one in scored[:most]]


def at_addresses(db: Any, urls: Iterable[str], since: Optional[datetime] = None, most: int = 10) -> List[Dict[str, Any]]:
    """The records read at these addresses (a project's own pages - heartbeat/pictures/gather.py)."""
    keys = {address_key(one) for one in urls if address_key(one)}
    if not keys:
        return []
    sites = sorted({site_of(one) for one in keys})
    try:
        ready(db)
        rows = db.query(f"SELECT * FROM web_records WHERE site IN ({', '.join('?' for _ in sites)}) "
                        "ORDER BY last_at DESC LIMIT 500", tuple(sites))
    except Exception:
        return []
    floor = since.astimezone(timezone.utc).isoformat() if since else ""
    return [_row(one) for one in rows if address_key(one["url"]) in keys and one["last_at"] >= floor][:most]


# -- after thirty days, a summary ---------------------------------------------------------------------------------
def worth_keeping(row: Dict[str, Any]) -> bool:
    """A mail, a conversation with an AI, a document or a discussion; any other page only with enough in it."""
    return str(row.get("kind")) in ("mail", "ai_chat", "doc", "discussion") or \
        len(str(row.get("text") or "")) >= WORTH_LEAST_CHARS


SUMMARY_SYSTEM = (
    "You sum up what the user read or wrote on the web a month ago, for their own agent's memory on their computer. "
    "For each item write a short summary in its own language: what it was about, who took part, what was decided, "
    "asked or promised, dates and figures that matter. Never copy a password, a code, a card or an id number. "
    "Answer JSON only: {\"items\": [{\"n\": 1, \"summary\": \"...\"}]}")


def summarise_due(db: Any, models: Any, now: Optional[datetime] = None, days: int = SUMMARY_AFTER_DAYS,
                  most_calls: int = SUMMARY_MOST_CALLS) -> Dict[str, int]:
    """ORIGINALS OLDER THAN `days` REPLACED BY A SUMMARY (the user, 2026-11-23: "summary"): those worth keeping in
    batches of SUMMARY_BATCH, one background call each; the rest keep their title alone. A batch that could not be
    asked or read is left for the next round. {"summarised", "titles_only", "calls"}."""
    ready(db)
    floor = ((now or datetime.now(timezone.utc)) - timedelta(days=days)).astimezone(timezone.utc).isoformat()
    rows = [dict(one) for one in db.query(
        "SELECT id, kind, site, title, fields, text FROM web_records WHERE summarised = 0 AND last_at < ? "
        "ORDER BY last_at LIMIT ?", (floor, SUMMARY_BATCH * most_calls * 4))]
    done = {"summarised": 0, "titles_only": 0, "calls": 0}
    worth = []
    for row in rows:
        if worth_keeping(row):
            worth.append(row)
            continue
        db.execute("UPDATE web_records SET text = '', summarised = 1 WHERE id = ?", (row["id"],))
        done["titles_only"] += 1
    for row in [one for one in worth if not str(one.get("text") or "").strip()]:     # nothing kept: nothing to sum
        db.execute("UPDATE web_records SET summarised = 1 WHERE id = ?", (row["id"],))
        done["titles_only"] += 1
    worth = [row for row in worth if str(row.get("text") or "").strip()]
    if models is None:
        return done
    from ...models.base import ModelRequest
    from ...models import answers as _answers
    from ...common.languages import in_english
    for start in range(0, len(worth), SUMMARY_BATCH):
        if done["calls"] >= most_calls:
            break
        batch = worth[start:start + SUMMARY_BATCH]
        given = [{"n": n, "kind": one["kind"], "site": one["site"], "title": one["title"],
                  "fields": one["fields"], "text": str(one["text"] or "")[:SUMMARY_CHARS]}
                 for n, one in enumerate(batch, 1)]
        done["calls"] += 1
        try:
            response = models.invoke(ModelRequest(
                messages=[{"role": "user", "content": json.dumps({"items": given}, ensure_ascii=False)}],
                system=SUMMARY_SYSTEM, max_tokens=220 * len(batch) + 200, task=TASK, builtin_web=False,
                metadata={"kind": "web records summary"},
                language=in_english("the JSON keys - each summary in its item's own language")))
        except Exception as exc:
            log.info("the web records could not be summed up: %s", exc)
            break
        answer = _answers.read(response, parse=_answers.json_of, wants=("items",))
        if not answer.ok:
            log.info("the web records' summary could not be read: %s", answer.why_not)
            continue
        for one in (answer.data or {}).get("items") or []:
            try:
                n = int(one.get("n"))
            except (TypeError, ValueError, AttributeError):
                continue
            summary = scrub(str(one.get("summary") or "").strip())[:4000]
            if 1 <= n <= len(batch) and summary:
                db.execute("UPDATE web_records SET text = ?, summarised = 1 WHERE id = ?",
                           (summary, batch[n - 1]["id"]))
                done["summarised"] += 1
    return done


# -- the queue, while the application is off ---------------------------------------------------------------------
def queue_dir(data_dir: Any) -> Path:
    from ...platform_layer.browser_extension import folder
    return folder(Path(data_dir)) / QUEUE_FOLDER


def enqueue(data_dir: Any, capture: Dict[str, Any]) -> bool:
    """A capture kept on disk for the application's next start - one file each, written whole before it is seen."""
    where = queue_dir(data_dir)
    try:
        where.mkdir(parents=True, exist_ok=True)
        held = sorted(where.glob("*.json"))
        for old in held[:max(0, len(held) - QUEUE_MOST + 1)]:
            old.unlink(missing_ok=True)           # the oldest let go of first
        name = f"{time.time_ns()}-{uuid.uuid4().hex[:8]}"
        partial = where / f"{name}.part"
        partial.write_text(json.dumps(capture, ensure_ascii=False), encoding="utf-8")
        os.replace(partial, where / f"{name}.json")
        return True
    except OSError:
        log.debug("a web capture could not be queued", exc_info=True)
        return False


def queued(data_dir: Any) -> List[Path]:
    where = queue_dir(data_dir)
    return sorted(where.glob("*.json")) if where.is_dir() else []


def drain(data_dir: Any, handle: Callable[[Dict[str, Any]], Any]) -> int:
    """THE QUEUE TAKEN IN, oldest first, at the application's start: each capture handed on and its file let go of.
    How many."""
    count = 0
    for path in queued(data_dir):
        try:
            capture = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            capture = None
        if isinstance(capture, dict):
            try:
                handle(capture)
                count += 1
            except Exception:
                log.warning("a queued web capture could not be taken in", exc_info=True)
        path.unlink(missing_ok=True)
    return count


def forget_queued(data_dir: Any, url: str) -> int:
    """The queue's captures at this address let go of (the popup's delete while the application is off)."""
    key, gone = address_key(url), 0
    for path in queued(data_dir):
        try:
            capture = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if address_key((capture or {}).get("url")) == key:
            path.unlink(missing_ok=True)
            gone += 1
    return gone


class WebRecordsClock:
    """At the start, the queue drained; then every SUMMARY_EVERY_SECONDS the old summed up."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="web-records", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _loop(self) -> None:
        try:
            taken = drain(self.app.data_dir, lambda capture: take_from_app(self.app, capture))
            if taken:
                log.info("took in %d web capture(s) queued while the agent was off", taken)
        except Exception:
            log.warning("the queued web captures could not be taken in", exc_info=True)
        wait = 60.0                               # the first look a minute after the start, then every six hours
        while not self._stop.wait(wait):
            wait = SUMMARY_EVERY_SECONDS
            try:
                done = summarise_due(self.app.db, getattr(self.app, "models", None))
                if any(done.values()):
                    log.info("web records summed up: %s", done)
            except Exception:
                log.warning("the old web records could not be summed up", exc_info=True)


__all__ = ["take", "take_from_app", "refused", "refused_here", "scrub", "fingerprint", "address_key", "is_finance",
           "kept_for", "forget", "recent", "listed", "find", "at_addresses", "summarise_due", "enqueue", "drain",
           "queued", "forget_queued", "WebRecordsClock", "FINANCE_SITES", "TASK", "SUMMARY_AFTER_DAYS"]
