"""THE ACCOUNTS, IN THE CHAT (the user, 2026-11-29: asked to put the extension in the stores, the chat said "商店后台没有 API"
and offered to take over the screen - it knew of no account: "模型应该直接有一个request (在approval里）告诉我是什么账号，什么网站
让我approve login"; "聊天和work都能自己发").

  context_line     what the chat agent is told with every message: the accounts the user kept (names, sites, what each
                   may do - never a secret), that work handed over uses them, and how a missing one is asked for.
  ask_for_account  a card in the user's side panel asking for one account - its site bound by the code, what it may do,
                   why (common/action_requests.py request_account); the user adds it there, typing its password or key
                   in the card - never in the chat. Added: said back to them in a notice, and listed here from then on.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from ...models.base import ToolSpec

log = logging.getLogger(__name__)

NAME = "ask_for_account"
DESCRIPTION = (
    "ONLY WHEN THE USER WANTS AN ACCOUNT ADDED AND NOTHING DONE WITH IT YET. A task that needs one - an upload, a "
    "sign-in to do something - is work: hand it over (assign_work) as it is; the work asks for the missing account "
    "itself and goes on by itself once it is added (a card asked here starts nothing when added). "
    "ASK THE USER FOR AN ACCOUNT YOU NEED AND DO NOT HAVE - a card in their side panel (Approvals) naming the site, what "
    "it is for and what it may do; THEY ADD IT THERE, its password or key typed in the card - never ask for one in words. "
    "url: the site (its sign-in page), or a store's address (chromewebstore.google.com, addons.mozilla.org: that store's "
    "account, used through its API - an upload there needs no screen); why: what it is for, one line; may: login (sign "
    "in and look - needs no click) and/or submit (send, upload, publish - each one still waits for the user's click); "
    "account_kind only when the address does not say it; item: the store item's or add-on's id when you know it. Once "
    "added it is listed in what you are told with each message, and work handed over (assign_work) uses it. Never a "
    "bank, card, payment or brokerage site.")
SCHEMA = {"type": "object", "properties": {
    "url": {"type": "string"}, "why": {"type": "string"},
    "may": {"type": "array", "items": {"type": "string", "enum": ["login", "submit"]}},
    "account_kind": {"type": "string", "enum": ["password", "chrome_web_store", "firefox_addons", "api_token"]},
    "item": {"type": "string"}}, "required": ["url", "why"]}


def context_line(accounts: Any) -> str:
    """The accounts kept, for the chat - names, sites and what each may do; never a secret."""
    if accounts is None:
        return ""
    try:
        kept = accounts.list()
    except Exception:
        log.debug("the accounts could not be listed for the chat", exc_info=True)
        return ""
    can = {"login": "sign in and look", "submit": "upload/publish/send, each with the user's click"}
    listed = "; ".join(f"{one['name']} ({one['site']}: {', '.join(can.get(a, a) for a in one['actions']) or 'nothing'})"
                       for one in kept) or "none yet"
    return ("\n\n[ACCOUNTS THE USER KEPT FOR YOU: " + listed + ". What needs one - an upload to a store (the Chrome Web "
            "Store, Firefox Add-ons: through their APIs), signing in to a site - is work: hand it over (assign_work) at "
            "once, even with no account kept yet; the work uses these, asks for a missing one itself (a card) and goes "
            "on by itself once it is added. ask_for_account only when the user wants an account added and nothing done "
            "with it yet. Never ask for a password or key in words, and do not offer to take over the screen for what "
            "an account can do.]")


def ask(store: Any, args: Dict[str, Any]) -> Dict[str, Any]:
    from ...common.action_requests import ActionRequestError
    if store is None:
        return {"error": "no account can be asked for here"}
    item = str((args or {}).get("item") or "").strip()
    url, kind = str((args or {}).get("url") or ""), str((args or {}).get("account_kind") or "")
    hints = ({"addon_id": item} if "mozilla" in url or kind == "firefox_addons" else {"item_id": item}) if item else {}
    try:
        row = store.request_account(url, str((args or {}).get("why") or ""), account_kind=kind,
                                    actions=(args or {}).get("may") or [], hints=hints)
    except ActionRequestError as refused:
        return {"error": str(refused)}
    return {"asked": row["id"], "card": row["what"], "site": row["site"], "status": row["status"],
            "said": "A card is in the user's side panel (Approvals): they add the account there themselves. Say so in "
                    "one line, in their language - which site, what for. Once added they are told, and it is listed "
                    "with each message; then hand the work over (assign_work) or go on."}


def add_tools(registry: Any, store: Any) -> None:
    if registry.has(NAME):
        return
    registry.add(ToolSpec(NAME, DESCRIPTION, SCHEMA), lambda args: ask(store, args))


__all__ = ["NAME", "context_line", "ask", "add_tools"]
