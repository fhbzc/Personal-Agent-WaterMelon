"""ACCOUNTS THE AGENT MAY SIGN IN WITH (the user, 2026-11-21: "我觉得要做个account系统，允许agent能够保存某些账号密码登录，
登录的是给定的网址"; "每次让agent加某个账号的密码，用作哪个网站都需要用户explicitly给指示（某个网站允许agent登录某个账号)，agent添加
之后要有明确反馈，然后只允许agent登录这个账号").

- ADDED BY THE USER ONLY: an account is kept only from the user's own form (api/routes.py /api/accounts, by="user");
  the agent never adds one - it may only ask the user to (a card with the form, its site filled in).
- BOUND TO ITS SITE: each account is for the site the user named (and, for a store's account, that store's own
  addresses); an address on another host is refused before anything is filled or sent.
- WHAT IT MAY DO, SET BY THE USER: "login" (sign in and look), "submit" (send, upload, publish there). Paying is
  never one of them: blocked by the code, always (common/account_web.py paying) - the user's to do.
- SIGNING IN AND LOOKING, NO CLICK (the user, 2026-11-29: "登录（只是登进去看）不用点；提交、发布、发送、删除仍每次点" - until
  then each sign-in waited for one, 2026-11-22 "先每次都点"); EACH CHANGE, THE USER'S CLICK: asked in the side panel
  (common/action_requests.py), held at the moment of doing by common/account_web.py - each upload or publish with a
  store's key, each API call that is not a plain read ("可以等，我就点一下就行"), each click that sends, posts, deletes,
  invites or shares on a kept account's site, and a form sent by Enter ("可以的").
- NO FINANCE ACCOUNT AT ALL (the user, 2026-11-22: "算了，你把所有信用卡功能都撤销，不允许金融相关的app连接"): no card, and no
  bank's, brokerage's, crypto exchange's, payment service's or bank-data service's site - refused when an account is
  added, said why (`finance_refusal`, FINANCE_SITES).
- ITS SECRETS IN THE SYSTEM'S KEYCHAIN (models/credentials.py: Windows Credential Manager, the macOS Keychain),
  never in the database, a prompt, a log or a reply: the model names an account, the code fills it in.
- EVERY USE KEPT: in the report (agent/reports.py did), with when it was last used.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse

log = logging.getLogger(__name__)

#: The kinds of account, and the secrets each keeps.
KINDS: Dict[str, Dict[str, Any]] = {
    # A site signed in to in a browser: its sign-in page, a user name, a password - and, where it asks for one, the
    # secret its authenticator codes are made from.
    "password": {"secrets": ("password", "totp"), "needs": ("password",), "words": "a website, by its sign-in page"},
    # The Chrome Web Store, through its own API (developer.chrome.com/docs/webstore/using-api): an OAuth client and a
    # refresh token with the chromewebstore scope; the extension's publisher and item ids.
    "chrome_web_store": {"secrets": ("client_id", "client_secret", "refresh_token"),
                         "needs": ("client_id", "client_secret", "refresh_token"),
                         "words": "the Chrome Web Store, through its API",
                         "hosts": ("chromewebstore.googleapis.com", "oauth2.googleapis.com", "chrome.google.com",
                                   "chromewebstore.google.com")},
    # Firefox Add-ons, through its own API v5 (mozilla.github.io/addons-server/topics/api/addons.html): a JWT issuer and
    # secret (addons.mozilla.org > Developer Hub > Manage API Keys); the add-on's id in `extra`.
    "firefox_addons": {"secrets": ("jwt_issuer", "jwt_secret"), "needs": ("jwt_issuer", "jwt_secret"),
                       "words": "Firefox Add-ons, through its API", "hosts": ("addons.mozilla.org",)},
    # An API reached with a token: its base address, the header it is sent in.
    "api_token": {"secrets": ("token",), "needs": ("token",), "words": "an API, with a token"},
}
#: The kinds used by a key or token, without a sign-in - each use held for the user's click by the code
#: (common/account_web.py; the user, 2026-11-22: "可以等，我就点一下就行").
KEY_KINDS = ("chrome_web_store", "firefox_addons", "api_token")
#: An account's ids the user may change after it was kept (`set_extra`) - nothing secret.
EDITABLE_EXTRA = ("publisher_id", "item_id", "addon_id")
#: WHERE A CHROME WEB STORE PUBLISHER'S ID IS FOUND (the user, 2026-11-29: an upload refused 403 - "publishers/me" was
#: sent, the API wants the publisher's own id; "这个要加").
CWS_PUBLISHER_HELP = ("its publisher ID: the Chrome Web Store's Developer Dashboard "
                      "(https://chrome.google.com/webstore/devconsole/) > Account (Publisher > Settings)")
#: What an account may be used for. Paying is not one of them: never standing.
ACTIONS = ("login", "submit")
SECRET_KEY = "account:{}"

#: NO FINANCE ACCOUNT (the user, 2026-11-22: "不允许金融相关的app连接"): the sites that may not be kept, by what they are -
#: each with its own and its subdomains - and, beside them, the words in a site's name that say the same
#: (FINANCE_WORDS, PAY_LABEL). Easy to add to: a name in its group.
FINANCE_SITES: Dict[str, tuple] = {
    "a bank's": (
        # the United States and elsewhere
        "chase.com", "jpmorgan.com", "jpmorganchase.com", "bankofamerica.com", "bofa.com", "wellsfargo.com",
        "citi.com", "citibank.com", "citigroup.com", "usbank.com", "pnc.com", "truist.com", "tdbank.com", "td.com",
        "ally.com", "goldmansachs.com", "marcus.com", "morganstanley.com", "regions.com", "keybank.com", "53.com",
        "fifththird.com", "huntington.com", "citizensbank.com", "mtb.com", "santanderbank.com", "bmo.com",
        "hsbc.com", "barclays.com", "navyfederal.org", "penfed.org", "usaa.com",
        "sofi.com", "chime.com", "varo.com", "revolut.com", "n26.com", "monzo.com",
        # China
        "icbc.com.cn", "ccb.com", "boc.cn", "bankofchina.com", "abchina.com", "bankcomm.com", "cmbchina.com",
        "cmbc.com.cn", "spdb.com.cn", "cib.com.cn", "citicbank.com", "cebbank.com", "hxb.com.cn", "psbc.com",
        "cgbchina.com.cn", "pingan.com", "bankofbeijing.com.cn", "bosc.cn", "webank.com", "mybank.cn",
        "hsbc.com.cn"),
    "a card issuer's": (
        "americanexpress.com", "aexp.com", "discover.com", "capitalone.com", "synchrony.com", "mysynchrony.com",
        "barclaycardus.com", "barclaycard.co.uk", "card.apple.com", "visa.com", "mastercard.com", "unionpay.com",
        "95516.com"),
    "a brokerage's": (
        "schwab.com", "fidelity.com", "vanguard.com", "robinhood.com", "etrade.com", "interactivebrokers.com",
        "ibkr.com", "webull.com", "merrilledge.com", "ml.com", "tdameritrade.com", "firstrade.com", "tastytrade.com",
        "tradestation.com", "public.com", "m1finance.com", "wealthfront.com", "betterment.com", "acorns.com",
        "moomoo.com", "futunn.com", "futuhk.com", "tigerbrokers.com", "itiger.com", "eastmoney.com",
        "10jqka.com.cn", "htsc.com.cn", "gtja.com", "citics.com", "guosen.com.cn", "xueqiu.com"),
    "a crypto exchange's or wallet's": (
        "coinbase.com", "binance.com", "binance.us", "kraken.com", "gemini.com", "crypto.com", "okx.com", "bybit.com",
        "kucoin.com", "bitfinex.com", "bitstamp.net", "htx.com", "huobi.com", "gate.io", "bitget.com", "mexc.com",
        "blockchain.com", "uphold.com", "bitflyer.com", "metamask.io"),
    "a payment service's": (
        "link.com", "shop.app", "pay.shopify.com", "paypal.com", "paypal.me", "pay.google.com", "wallet.google.com",
        "pay.amazon.com", "stripe.com", "squareup.com", "venmo.com", "cash.app", "zellepay.com", "wise.com",
        "payoneer.com", "skrill.com", "adyen.com", "braintreepayments.com", "checkout.com", "worldpay.com",
        "klarna.com", "afterpay.com", "affirm.com", "razorpay.com", "paddle.com", "2checkout.com",
        "alipay.com", "alipayhk.com", "antgroup.com", "tenpay.com", "pay.weixin.qq.com", "wechatpay.com.hk",
        "lianlianpay.com", "jdpay.com"),
    "a bank-data service's": (
        "plaid.com", "yodlee.com", "finicity.com", "mx.com", "truelayer.com", "tink.com", "akoya.com",
        "mint.intuit.com", "creditkarma.com"),
}
#: Words in a site's name that say it is one of those: a bank, a broker, securities, crypto (not "cryptography"),
#: bitcoin, a wallet, a credit union, finance, investing, trading, forex, loans; 银行, 证券, 支付, 基金, 理财 in pinyin.
FINANCE_WORDS = re.compile(r"bank|broker|securities|crypto(?!graph)|bitcoin|wallet|creditunion|financ|invest|"
                           r"trading|forex|loan|yinhang|zhengquan|zhifu|jijin|licai")
#: A part of a site's name that starts or ends with "pay" - paypal, alipay, gpay, payoneer.
PAY_LABEL = re.compile(r"^pay|pay$")


def _on(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def finance_refusal(site: Any) -> str:
    """WHY THIS SITE MAY NOT BE KEPT (the user, 2026-11-22: "不允许金融相关的app连接") - "" when it may: a bank's, a card
    issuer's, a brokerage's, a crypto exchange's, a payment service's or a bank-data service's site may not, by its
    name in FINANCE_SITES or by the words in it."""
    host = host_of(site)
    if not host:
        return ""
    plainly = ("the agent is given no finance account - no bank, card, brokerage, crypto exchange, payment service "
               "or bank-data service - and never pays; paying stays yours")
    for what, domains in FINANCE_SITES.items():
        if any(_on(host, domain) for domain in domains):
            return f"not kept: {host} is {what} site - {plainly}"
    labels = host.split(".")[:-1] or [host]
    if FINANCE_WORDS.search("".join(labels).replace("-", "")) or any(PAY_LABEL.search(one) for one in labels):
        return f"not kept: {host} looks like a finance site - {plainly}"
    return ""

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL,
    site        TEXT NOT NULL,
    username    TEXT NOT NULL DEFAULT '',
    actions     TEXT NOT NULL DEFAULT '[]',
    extra       TEXT NOT NULL DEFAULT '{}',
    added_by    TEXT NOT NULL DEFAULT 'user',
    created_at  TEXT NOT NULL,
    last_used   TEXT NOT NULL DEFAULT '',
    uses        INTEGER NOT NULL DEFAULT 0
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def site_of(url: Any) -> str:
    """The site a page is on: its scheme and host (and port), e.g. https://example.com - "" when there is none."""
    text = str(url or "").strip()
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:(?!//)", text) and not re.match(r"^[^:/]+:\d", text):
        return ""                                        # javascript:, mailto:, data: - not a site
    if text and "://" not in text:
        text = "https://" + text
    try:
        parts = urlparse(text)
        port_number = parts.port
    except ValueError:
        return ""
    if parts.scheme not in ("https", "http") or not parts.hostname:
        return ""
    port = f":{port_number}" if port_number and port_number not in (80, 443) else ""
    return f"{parts.scheme}://{parts.hostname.lower()}{port}"


def host_of(url: Any) -> str:
    site = site_of(url)
    return urlparse(site).hostname or "" if site else ""


#: A STORE'S ACCOUNT BY ITS ADDRESS, and the site it is kept for (as Settings > Accounts keeps it).
STORE_SITES = {"chrome_web_store": "https://chromewebstore.googleapis.com", "firefox_addons": "https://addons.mozilla.org"}


def kind_for(site: Any, said: str = "") -> tuple:
    """WHAT ACCOUNT AN ADDRESS ASKS FOR, AND THE SITE IT IS BOUND TO (an account asked for, 2026-11-29): a store's own
    address - that store's account, kept for its API; else a website's sign-in ("password"), or a token for an API
    when `said` so. ("", "") when the address is not a site."""
    host = host_of(site)
    if not host:
        return "", ""
    for kind in ("chrome_web_store", "firefox_addons"):
        if host in KINDS[kind]["hosts"] or said == kind:
            return kind, STORE_SITES[kind]
    return ("api_token" if said == "api_token" else "password"), site_of(site)


class AccountError(Exception):
    """A use refused: what is not allowed, said plainly."""


class Accounts:
    """The accounts the user kept for the agent."""

    def __init__(self, db: Any, credentials: Any, report: Optional[Any] = None) -> None:
        self.db, self.credentials = db, credentials
        #: `report(kind, title, why, ref)`: a use kept for the user's report (agent/reports.py did).
        self.report = report
        with db.write() as conn:
            conn.executescript(SCHEMA)

    # -- kept ------------------------------------------------------------------------------------------------------
    @staticmethod
    def _row(row: Any) -> Dict[str, Any]:
        one = dict(row)
        one["actions"] = [a for a in json.loads(one.get("actions") or "[]") if a in ACTIONS]
        one["extra"] = json.loads(one.get("extra") or "{}")
        one["hosts"] = sorted(Accounts.hosts_of(one))
        one["kind_words"] = KINDS.get(one["kind"], {}).get("words", one["kind"])
        return one

    @staticmethod
    def hosts_of(account: Dict[str, Any]) -> set:
        """The hosts this account may be used on: its site's - and, for a store's account, the store's own."""
        hosts = {host_of(account.get("site"))} | set(KINDS.get(account.get("kind"), {}).get("hosts", ()))
        return {h for h in hosts if h}

    def list(self) -> List[Dict[str, Any]]:
        """Every account, without its secrets - what the user and the agent may see."""
        return [self._row(r) for r in self.db.query("SELECT * FROM accounts ORDER BY created_at")]

    def get(self, ident: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM accounts WHERE id = ? OR name = ?", (str(ident), str(ident)))
        return self._row(row) if row else None

    def add(self, *, kind: str, name: str, site: str, secrets: Dict[str, Any], actions: Iterable[str],
            username: str = "", extra: Optional[Dict[str, Any]] = None, by: str = "") -> Dict[str, Any]:
        """An account kept - ONLY BY THE USER (`by="user"`, from their own form). Its secrets into the keychain; the
        rest here. What it is for, said back plainly (`said`)."""
        if by != "user":
            raise AccountError("an account is added by the user only, from their own form")
        if kind not in KINDS:
            raise AccountError(f"no such kind of account: {kind}")
        name = " ".join(str(name or "").split())[:80]
        if not name:
            raise AccountError("give the account a name")
        if self.db.query_one("SELECT 1 FROM accounts WHERE name = ?", (name,)):
            raise AccountError(f"there is an account named {name} already")
        bound = site_of(site)
        if not bound:
            raise AccountError("give the address of the site it is for (https://...)")
        # NO FINANCE ACCOUNT (the user, 2026-11-22: "不允许金融相关的app连接"): refused, said why.
        refused = finance_refusal(bound)
        if refused:
            raise AccountError(refused)
        kept = {key: str(secrets.get(key) or "").strip() for key in KINDS[kind]["secrets"]}
        missing = [key for key in KINDS[kind]["needs"] if not kept.get(key)]
        if missing:
            raise AccountError(f"missing: {', '.join(missing)}")
        allowed = [a for a in dict.fromkeys(actions or []) if a in ACTIONS]
        ident = "acct_" + uuid.uuid4().hex[:12]
        self.credentials.set_json(SECRET_KEY.format(ident), {k: v for k, v in kept.items() if v})
        self.db.execute("INSERT INTO accounts (id, name, kind, site, username, actions, extra, added_by, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, 'user', ?)",
                        (ident, name, kind, bound, str(username or "")[:200], json.dumps(allowed),
                         json.dumps(extra or {}, ensure_ascii=False), _now()))
        account = self.get(ident)
        account["said"] = self.said_of(account)
        self._report("account_added", f"Account kept: {name}", account["said"], ident)
        return account

    @staticmethod
    def said_of(account: Dict[str, Any]) -> str:
        """What it is for, in one line - said back once it is kept, and in the list."""
        can = {"login": "sign in and look", "submit": "send, upload and publish there"}
        doing = " and ".join(can[a] for a in account.get("actions") or []) or "nothing yet"
        who = f" as {account['username']}" if account.get("username") else ""
        # SIGNING IN AND LOOKING, NO CLICK (the user, 2026-11-29: "登录（只是登进去看）不用点；提交、发布、发送、删除仍每次点").
        held = ("Looking with its key needs no click; each upload, publish or change with it waits for yours in the "
                "side panel." if account.get("kind") in KEY_KINDS else
                "Signing in needs no click; each send, post, delete, invite or share there waits for yours in the "
                "side panel.")
        return (f"{account['name']}{who}: only for {account['site']} ({account['kind_words']}); the agent may "
                f"{doing}. {held} Paying is never done by the agent.")

    def set_actions(self, ident: str, actions: Iterable[str], by: str = "") -> Dict[str, Any]:
        if by != "user":
            raise AccountError("what an account may do is set by the user only")
        account = self.get(ident)
        if account is None:
            raise AccountError("no such account")
        allowed = [a for a in dict.fromkeys(actions or []) if a in ACTIONS]
        self.db.execute("UPDATE accounts SET actions = ? WHERE id = ?", (json.dumps(allowed), account["id"]))
        account = self.get(account["id"])
        account["said"] = self.said_of(account)
        return account

    def set_extra(self, ident: str, key: str, value: str, by: str = "") -> Dict[str, Any]:
        """ONE OF ITS IDS CHANGED, BY THE USER (the user, 2026-11-29: the Chrome Web Store's publisher ID - "已存的账号允许
        修改发布者 ID，不用删了重加"): an extension's, an add-on's or a publisher's id; nothing secret."""
        if by != "user":
            raise AccountError("an account's settings are changed by the user only")
        if key not in EDITABLE_EXTRA:
            raise AccountError(f"only {', '.join(EDITABLE_EXTRA)} can be changed here")
        account = self.get(ident)
        if account is None:
            raise AccountError("no such account")
        extra = dict(account.get("extra") or {})
        value = " ".join(str(value or "").split())[:200]
        if value:
            extra[key] = value
        else:
            extra.pop(key, None)
        self.db.execute("UPDATE accounts SET extra = ? WHERE id = ?", (json.dumps(extra), account["id"]))
        account = self.get(account["id"])
        account["said"] = self.said_of(account)
        return account

    def delete(self, ident: str, by: str = "") -> bool:
        if by != "user":
            raise AccountError("an account is taken off by the user only")
        account = self.get(ident)
        if account is None:
            return False
        try:
            self.credentials.delete(SECRET_KEY.format(account["id"]))
        except Exception:
            log.warning("an account's secrets could not be taken off the keychain", exc_info=True)
        self.db.execute("DELETE FROM accounts WHERE id = ?", (account["id"],))
        self._report("account_removed", f"Account taken off: {account['name']}", account["site"], account["id"])
        return True

    # -- used ------------------------------------------------------------------------------------------------------
    def check(self, ident: str, action: str, url: Any = "") -> Dict[str, Any]:
        """The account, if it may do this, at this address - else AccountError, said plainly. Never its secrets."""
        account = self.get(ident)
        if account is None:
            raise AccountError(f"no account named {ident}: ask the user for it (use_account ask_user_for_account) - a card "
                               "in their side panel where they add it")
        if action == "pay":
            raise AccountError("paying is never done with a kept account - it is the user's to do")
        # LOOKING IS LESS THAN SUBMITTING (the user, 2026-11-29: a Chrome Web Store account allowed to submit could not
        # read its item's status - "改"): a store's or an API's account that may submit may also read - a plain read
        # needs no click; whatever changes something still waits for one. A website's sign-in stays the user's own say.
        looks = action == "login" and "submit" in account["actions"] and account["kind"] in KEY_KINDS
        if action not in account["actions"] and not looks:
            raise AccountError(f"{account['name']} may not {action}: the user allowed "
                               f"{', '.join(account['actions']) or 'nothing'} - ask them to let it "
                               f"(use_account ask_user_for_more: account \"{account['name']}\", may [\"{action}\"], "
                               "why): a card where one click lets it")
        if url:
            host = host_of(url)
            if not host or host not in self.hosts_of(account):
                raise AccountError(f"{account['name']} is only for {account['site']} - not {site_of(url) or url}")
        return account

    def secrets(self, account: Dict[str, Any]) -> Dict[str, str]:
        """Its secrets - for the code that fills them in (common/account_web.py), never for a model."""
        return dict(self.credentials.get_json(SECRET_KEY.format(account["id"])) or {})

    def used(self, account: Dict[str, Any], action: str, what: str, ok: bool = True) -> None:
        """A use kept: its count, when, and a line in the report."""
        self.db.execute("UPDATE accounts SET last_used = ?, uses = uses + 1 WHERE id = ?", (_now(), account["id"]))
        self._report("account_used", f"{'Used' if ok else 'Tried'} the account {account['name']} to {action}",
                     re.sub(r"\s+", " ", str(what or ""))[:300], account["id"])

    def _report(self, kind: str, title: str, why: str, ref: str) -> None:
        if callable(self.report):
            try:
                self.report(kind, title, why, ref)
            except Exception:
                log.debug("an account's use could not be kept in the report", exc_info=True)


__all__ = ["Accounts", "AccountError", "KINDS", "KEY_KINDS", "ACTIONS", "FINANCE_SITES", "STORE_SITES", "kind_for",
           "site_of", "host_of",
           "finance_refusal"]
