"""WHAT IS DONE WITH A KEPT ACCOUNT (common/accounts.py) - by the code, its secrets never shown to a model:

- THE CHROME WEB STORE, through its API v2 (developer.chrome.com/docs/webstore/using-api): an access token from the
  refresh token, the extension's zip uploaded (polled while it is processed), then published - the whole of
  "submit the extension" (the user, 2026-11-21: "比如submit extension, agent能全自动做好就行").
- AN API WITH A TOKEN: one request to its own site, the token in its header.
- A WEBSITE, IN A BROWSER: signed in on its own sign-in page (the user name and password filled by the code), then
  looked at, clicked, filled, a file uploaded - only on that site's pages; its own browser profile (in the agent's
  data folder, never the user's own), the user's installed Chrome driven (Playwright) - else Playwright's Chromium.
  A check it cannot pass (a CAPTCHA, a code sent to a phone) is never got round: the window is left open for the user
  and it says so.
- SIGNING IN AND LOOKING, NO CLICK (the user, 2026-11-29: "登录（只是登进去看）不用点；提交、发布、发送、删除仍每次点"; until
  then each sign-in waited for one - 2026-11-22: "先每次都点"): a sign-in, and an API call that only reads (GET, HEAD).
- EVERY CHANGE WITH A KEPT KEY OR TOKEN, THE USER'S CLICK (the user, 2026-11-22: "可以等，我就点一下就行"): a Chrome Web
  Store upload or publish, a Firefox Add-ons version, an API call that is not a plain read - each only with an approval
  of exactly it, unused, spent the moment it is done (`_held`) - else one is asked and it says it waits; nothing is
  sent before.
- SENDING, INVITING, DELETING, PUBLISHING CHECKED BY THE CODE AT THE MOMENT OF DOING (the user, 2026-11-22: "可以的"): on a
  kept account's site, a click on a button or link whose words say it (HOLD_WORDS) and a form sent by Enter go only with
  an approval of that kind for that account, spent on that one step - else refused, one asked, and it says it waits.
  A request the work asked itself naming the account counts for its next such step (common/action_requests.py
  use_fingerprint).
- PAYING, NEVER (the user, 2026-11-21: "pay之类的用代码拦住"; 2026-11-22: "算了，你把所有信用卡功能都撤销"): every button,
  page and field that pays is refused by the code (`paying`), whatever was approved - no approval lets a payment happen.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from .accounts import AccountError, Accounts, host_of, site_of
from .action_requests import ActionRequestError, use_fingerprint

log = logging.getLogger(__name__)


# -- the user's click, held for at the moment of doing ----------------------------------------------------------------
def _held(requests: Any, account: Dict[str, Any], kind: str, words: str, what: str, why: str, does: str, site: str,
          asked_for: Optional[Dict[str, Any]] = None, shows: str = "", sent: Optional[List[Dict[str, Any]]] = None,
          package: Optional[List[Dict[str, Any]]] = None, page: str = "",
          items: Optional[List[Dict[str, Any]]] = None, to: str = "",
          about: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """THE USER'S CLICK FOR EXACTLY THIS USE OF A KEPT ACCOUNT (the user, 2026-11-22: "可以等，我就点一下就行"; "可以的"):
    {"spent": the request} - an approval still good and unused, of `kind` for this account, spent now: the code's own for
    exactly these `words` - that step's own card alone (common/action_requests.py use_fingerprint); none - {"asked": the request}: the one like it of this run already waiting, or one asked now in
    the side panel (what, why, what approving does; the run, the project and its title from `asked_for`)."""
    if requests is None:
        raise AccountError(f"nothing done with {account['name']}: this waits for the user's click in the side panel, "
                           "and none can be asked here")
    asked_for = asked_for or {}
    # ONLY THIS STEP'S OWN CARD (the user, 2026-12-01: "改吧"): an approval naming the account alone - no longer made since
    # 844020c, and bound to no file - never lets a step go.
    prints = (use_fingerprint(kind, account, words),)
    title = " ".join(str(asked_for.get("title") or "").split())
    try:
        spent = requests.spend(kind, prints)
        if spent is not None:
            return {"spent": spent}
        waiting = requests.waiting(kind, prints, run=str(asked_for.get("run") or ""))
        if waiting is not None:
            return {"asked": waiting}
        # ITS CARD OPENS WITH AN OVERVIEW (the user, 2026-11-30: "你要给我approve的内容，给我一个overview, 并且能让我看到每个
        # item的详情"): the work's agent writes it with the step - none, nothing is asked yet and it is told so.
        if asked_for.get("needs_overview") and not str(asked_for.get("overview") or "").strip():
            raise AccountError(
                "this step waits for the user's click, and its card opens with YOUR OVERVIEW: make the same call again "
                "with overview (1-3 plain sentences in the user's language: what approving does and what is in it) "
                "and appendix (the draft files of your folder it comes from, if any). Nothing was asked or done.")
        return {"asked": requests.request(
            kind, what, " ".join(str(why or "").split()) or (f"For the work {title}" if title else
                                                            f"A piece of work needs it, with {account['name']}"),
            does, site=site, account=account["name"], fingerprint_of=prints[0],
            project=str(asked_for.get("project") or ""), project_title=title, run=str(asked_for.get("run") or ""),
            shows=shows, overview=str(asked_for.get("overview") or ""), files=list(asked_for.get("appendix") or []),
            drafts=list(asked_for.get("drafts") or []), sent=sent, package=package, page=page, items=items or None,
            to=to, about=about)}
    except ActionRequestError as refused:
        raise AccountError(f"not done: {refused}")


def _target(where: str, ident: str, named: str) -> Dict[str, str]:
    """WHERE IT GOES, ON ITS CARD (the user, 2026-12-04: a 0.0.13 upload's card went to the old Chrome item kept with the
    account - the agent named none - while its overview named the new one; "可以的"): the store's item or add-on, and
    whether it is the id kept with the account because the agent named none."""
    return {"target": f"{where} {ident}", **({"target_kept": "1"} if not str(named or "").strip() else {})}


def _waits(asked: Dict[str, Any], doing: str) -> Dict[str, Any]:
    """Said back when a use waits for the user's click: nothing was done."""
    return {"waiting_for_the_user": f"Not done: {doing} waits for the user's click in their side panel (Approvals, on "
                                    "its left edge) - nothing was sent or changed. Wait for it with "
                                    "request_action_approval (id), or go on with what does not need it - then make "
                                    "the same call again.",
            "request": asked["id"], "status": asked["status"], "asked": asked.get("what", "")}


def _zip_version(path: Path) -> str:
    """The version in a zip's manifest.json - "" when it cannot be read."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as packed:
            return str(json.loads(packed.read("manifest.json").decode("utf-8-sig")).get("version") or "")[:40]
    except Exception:
        return ""


def _package_said(accounts: Any, account: Dict[str, Any], path: Path, target: str, page: str) -> tuple:
    """A store upload's card, read by the code: the file (path, size, sha256), the package's lines beside what this app
    sent to the same place last (common/sent_package.py), and the item's page on the store."""
    from .sent_package import describe_zip, last_upload, package_items, sent_file
    try:
        before = last_upload(getattr(accounts, "db", None), account["id"], target)
        return sent_file(path), package_items(describe_zip(path), before), page
    except Exception:
        log.debug("what an upload sends could not be read", exc_info=True)
        return sent_file(path), [], page


def _sent_kept(accounts: Any, account: Dict[str, Any], target: str, path: Path) -> None:
    from datetime import datetime, timezone
    from .sent_package import record_upload
    record_upload(getattr(accounts, "db", None), account["id"], target, path,
                  datetime.now(timezone.utc).isoformat(timespec="seconds"))


CWS_TOKEN = "https://oauth2.googleapis.com/token"
CWS_API = "https://chromewebstore.googleapis.com"
#: How long an upload is waited for while the store processes it, and how often it is asked.
CWS_WAIT_S, CWS_EVERY_S = 120, 4
TIMEOUT_S = 60


def _request(method: str, url: str, headers: Optional[Dict[str, str]] = None, body: Optional[bytes] = None,
             timeout: float = TIMEOUT_S) -> Dict[str, Any]:
    request = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            text = answer.read().decode("utf-8", "replace")
            status = answer.status
    except urllib.error.HTTPError as error:
        text, status = error.read().decode("utf-8", "replace"), error.code
    try:
        data = json.loads(text) if text.strip() else {}
    except ValueError:
        data = {"text": text[:2000]}
    return {"status": status, "data": data}


# -- Firefox Add-ons ------------------------------------------------------------------------------------------------
AMO = "https://addons.mozilla.org/api/v5/addons"
AMO_WAIT_S, AMO_POLL_S = 600, 10


def _amo_jwt(secrets: Dict[str, str], now: Optional[float] = None) -> str:
    """The short-lived token AMO's API asks for: HS256 over issuer, a nonce and a minute's life."""
    import base64
    import hashlib
    import hmac
    import uuid as _uuid
    at = int(now if now is not None else time.time())
    part = lambda value: base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode()).rstrip(b"=")  # noqa: E731
    head = part({"alg": "HS256", "typ": "JWT"}) + b"." + part(
        {"iss": secrets.get("jwt_issuer", ""), "jti": _uuid.uuid4().hex, "iat": at, "exp": at + 60})
    sign = hmac.new(secrets.get("jwt_secret", "").encode(), head, hashlib.sha256).digest()
    return (head + b"." + base64.urlsafe_b64encode(sign).rstrip(b"=")).decode()


def _multipart(fields: Dict[str, str], file_field: str, file_path: Path) -> tuple:
    import uuid as _uuid
    boundary = "----pa" + _uuid.uuid4().hex
    body = b""
    for key, value in fields.items():
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n").encode()
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{file_path.name}\"\r\n"
             "Content-Type: application/zip\r\n\r\n").encode() + file_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def _release_notes(notes: Any) -> Dict[str, str]:
    """A version's release notes as AMO takes them - by language ({"en-US": ...}); plain words are en-US."""
    if isinstance(notes, dict):
        return {str(lang).strip(): str(text).strip() for lang, text in notes.items()
                if str(lang or "").strip() and str(text or "").strip()}
    text = str(notes or "").strip()
    return {"en-US": text} if text else {}


def amo_submit(accounts: Any, ident: str, zip_path: Any, addon: str = "", channel: str = "listed",
               requests: Any = None, why: str = "", asked_for: Optional[Dict[str, Any]] = None,
               release_notes: Any = None) -> Dict[str, Any]:
    """A NEW VERSION OF A FIREFOX ADD-ON, SENT: the zip uploaded, AMO's own check waited for, the version made from it
    (listed: on to review). Only with an account allowed to submit, on addons.mozilla.org - and ONLY WITH THE USER'S
    CLICK FOR EXACTLY IT (the user, 2026-11-22: "可以等，我就点一下就行"; `_held`, kind publish): else it is asked in the
    side panel, nothing is sent, and it says it waits."""
    account = accounts.check(ident, "submit", AMO + "/upload/")
    path = Path(str(zip_path or ""))
    if not path.is_file() or path.suffix.lower() not in (".zip", ".xpi"):
        raise AccountError(f"no zip or xpi at {path}")
    named = str(addon or "").strip()
    addon = str(addon or (account.get("extra") or {}).get("addon_id") or "").strip()
    if not addon:
        raise AccountError("the add-on's id is not known: the user gives it with the account")
    version = _zip_version(path)
    # ITS RELEASE NOTES WITH IT (the user, 2026-11-29: "路 A 加 release notes" - set after, they took a second call that
    # failed): sent as the version is made, shown whole on its card, and part of what the click approves.
    notes = _release_notes(release_notes)
    notes_words = json.dumps(notes, sort_keys=True, ensure_ascii=False) if notes else ""
    # WHAT GOES OUT, READ BY THE CODE (the user, 2026-12-01: "你起码得列出来你传的zip的位置什么的"): the file itself, its
    # size and sha256 - bound into what is approved - and what is in it, beside what was sent here last (sent_package.py)
    out_file, package, page = _package_said(accounts, account, path, f"firefox:{addon}",
                                            f"https://addons.mozilla.org/developers/addon/{urllib.parse.quote(addon)}/versions")
    held = _held(requests, account, "publish", f"firefox add-ons {addon} {path.name} {version} {channel}"
                 + f" sha256 {out_file.get('sha256', '')[:16]}"
                 + (f" notes {hashlib.sha1(notes_words.encode('utf-8')).hexdigest()[:16]}" if notes else ""),
                 f"Send {path.name}" + (f" (version {version})" if version else "") + f" to Firefox Add-ons - add-on "
                 f"{addon}, {channel}" + (", with its release notes" if notes else ""), why,
                 "Your agent uploads this file to Firefox Add-ons with your kept key and makes the version from it ("
                 + ("on to Mozilla's review" if channel == "listed" else "unlisted, signed only") + ")"
                 + (" with the release notes below" if notes else "") + ", once; the next one is "
                 "asked again.", AMO, asked_for,
                 shows=json.dumps({"release_notes": notes}, indent=2, ensure_ascii=False) if notes else "",
                 sent=[out_file] if out_file else None, package=package, page=page,
                 to=f"{account['id']} firefox:{addon} release notes", about=_target("Firefox add-on", addon, named))
    if "spent" not in held:
        return _waits(held["asked"], f"sending {path.name} to Firefox Add-ons")
    secrets = accounts.secrets(account)
    auth = lambda: {"Authorization": "JWT " + _amo_jwt(secrets)}  # noqa: E731
    body, kind = _multipart({"channel": channel}, "upload", path)
    said = _request("POST", AMO + "/upload/", {**auth(), "Content-Type": kind}, body, timeout=300)
    upload = said["data"] if isinstance(said["data"], dict) else {}
    if said["status"] >= 300 or not upload.get("uuid"):
        accounts.used(account, "submit", f"Firefox upload refused: {json.dumps(said['data'])[:200]}", ok=False)
        return {"error": f"the upload was refused ({said['status']}): {json.dumps(said['data'])[:400]}"}
    waited = 0
    while not upload.get("processed") and waited < AMO_WAIT_S:
        time.sleep(AMO_POLL_S)
        waited += AMO_POLL_S
        said = _request("GET", f"{AMO}/upload/{upload['uuid']}/", auth())
        upload = said["data"] if isinstance(said["data"], dict) else upload
    if not upload.get("processed"):
        return {"error": "AMO is still checking the upload - look again later", "upload": upload.get("uuid")}
    if not upload.get("valid"):
        accounts.used(account, "submit", "Firefox upload did not pass AMO's check", ok=False)
        return {"error": "AMO's check did not pass", "validation": upload.get("validation")}
    said = _request("POST", f"{AMO}/addon/{urllib.parse.quote(addon, safe='')}/versions/",
                    {**auth(), "Content-Type": "application/json"},
                    json.dumps({"upload": upload["uuid"], **({"release_notes": notes} if notes else {})}).encode())
    if said["status"] >= 300:
        accounts.used(account, "submit", f"Firefox version refused: {json.dumps(said['data'])[:200]}", ok=False)
        return {"error": f"the version was refused ({said['status']}): {json.dumps(said['data'])[:400]}"}
    version = said["data"] if isinstance(said["data"], dict) else {}
    accounts.used(account, "submit", f"Firefox add-on {addon} version {version.get('version', '')} sent ({channel})")
    _sent_kept(accounts, account, f"firefox:{addon}", path)
    return {"sent": True, "version": version.get("version", ""), "channel": channel,
            **({"release_notes": "sent with it"} if notes else {}),
            "said": "sent to Firefox Add-ons" + (" - on to Mozilla's review" if channel == "listed" else "")}


# -- the Chrome Web Store ----------------------------------------------------------------------------------------------
def _cws_token(secrets: Dict[str, str]) -> str:
    said = _request("POST", CWS_TOKEN, {"Content-Type": "application/x-www-form-urlencoded"}, urllib.parse.urlencode({
        "client_id": secrets.get("client_id", ""), "client_secret": secrets.get("client_secret", ""),
        "refresh_token": secrets.get("refresh_token", ""), "grant_type": "refresh_token"}).encode())
    token = said["data"].get("access_token") if isinstance(said["data"], dict) else None
    if not token and "invalid_grant" in json.dumps(said["data"]):
        # EXPIRED, SAID PLAINLY (a side agent's note, 2026-11-21): a Google Cloud project whose consent screen is still
        # "Testing" gives tokens for seven days only.
        raise AccountError("the Chrome Web Store's token has expired or was taken back - a Google Cloud project whose "
                           "OAuth consent screen is still 'Testing' gives tokens for 7 days: set it to 'In production', "
                           "then press 'Allow on Google and save' again in Settings > Accounts")
    if not token:
        raise AccountError(f"the Chrome Web Store did not give an access token ({said['status']}): "
                           f"{json.dumps(said['data'])[:300]}")
    return str(token)


def cws_submit(accounts: Accounts, ident: str, zip_path: Any, publish: bool = True,
               item: str = "", requests: Any = None, why: str = "",
               asked_for: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The extension's zip uploaded to its item on the Chrome Web Store, and published (sent for review) - with the
    account's "submit". Its version must be higher than the one there. Where it stands said back. ONLY WITH THE USER'S
    CLICK FOR EXACTLY IT (the user, 2026-11-22: "可以等，我就点一下就行"; `_held`, kind publish): else it is asked in the
    side panel, nothing is sent, and it says it waits."""
    account = accounts.check(ident, "submit", CWS_API)
    extra = account.get("extra") or {}
    publisher, item_id = str(extra.get("publisher_id") or "").strip(), str(item or extra.get("item_id") or "").strip()
    # ITS PUBLISHER'S OWN ID, NEVER "me" (the user, 2026-11-29: refused 403 with "publishers/me" - "不再默认填 me"): none,
    # said before anything is asked or sent.
    if not publisher or publisher.lower() == "me":
        from .accounts import CWS_PUBLISHER_HELP
        raise AccountError(f"{account['name']} has no publisher ID, and the store refuses an upload without it: the "
                           f"user sets {CWS_PUBLISHER_HELP} in Settings > Accounts > {account['name']}")
    if not item_id:
        raise AccountError(f"{account['name']} has no extension item id: the user sets it in Settings > Accounts")
    path = Path(str(zip_path or ""))
    if not path.is_file() or path.suffix.lower() != ".zip":
        raise AccountError(f"no zip at {path}")
    version = _zip_version(path)
    # WHAT GOES OUT, READ BY THE CODE (the user, 2026-12-01: "chrome 没有release notes可以，但是你起码得列出来你传的zip的
    # 位置什么的，这样我可以自己查看吧"): the zip itself, its sha256 bound into what is approved, what is in it beside what
    # was sent here last, and the item's own page on the store
    out_file, package, page = _package_said(
        accounts, account, path, f"chrome:{item_id}",
        f"https://chrome.google.com/webstore/devconsole/{urllib.parse.quote(publisher)}/{urllib.parse.quote(item_id)}/edit")
    held = _held(requests, account, "publish",
                 f"chrome web store {item_id} {path.name} {version} {'publish' if publish else 'upload'}"
                 f" sha256 {out_file.get('sha256', '')[:16]}",
                 ("Publish " if publish else "Upload ") + path.name + (f" (version {version})" if version else "")
                 + f" to the Chrome Web Store - item {item_id}", why,
                 "Your agent uploads this zip to the store with your kept key"
                 + (" and sends it for review" if publish else ", not published") + ", once; the "
                 "next one is asked again.", CWS_API, asked_for,
                 sent=[out_file] if out_file else None, package=package, page=page,
                 about=_target("Chrome Web Store item", item_id, item))
    if "spent" not in held:
        return _waits(held["asked"], f"{'publishing' if publish else 'uploading'} {path.name} on the Chrome Web Store")
    secrets = accounts.secrets(account)
    token = _cws_token(secrets)
    auth = {"Authorization": f"Bearer {token}"}
    name = f"publishers/{urllib.parse.quote(publisher)}/items/{urllib.parse.quote(item_id)}"
    uploaded = _request("POST", f"{CWS_API}/upload/v2/{name}:upload",
                        dict(auth, **{"Content-Type": "application/zip"}), path.read_bytes(), timeout=300)
    state = str((uploaded["data"] or {}).get("uploadState") or "")
    waited = 0.0
    while state == "UPLOAD_IN_PROGRESS" and waited < CWS_WAIT_S:
        time.sleep(CWS_EVERY_S)
        waited += CWS_EVERY_S
        status = _request("GET", f"{CWS_API}/v2/{name}:fetchStatus", auth)
        state = str(((status["data"] or {}).get("lastAsyncUploadState")) or state)
    out: Dict[str, Any] = {"account": account["name"], "item": item_id, "uploaded": state or uploaded["status"],
                           "upload_said": uploaded["data"]}
    if uploaded["status"] >= 400 or state in ("FAILED", "UPLOAD_STATE_UNSPECIFIED") or (state and "SUCCE" not in state):
        accounts.used(account, "submit", f"upload of {path.name} failed: {state or uploaded['status']}", ok=False)
        out["error"] = "the upload failed - see upload_said (a version not higher than the store's is the usual one)"
        return out
    if publish:
        published = _request("POST", f"{CWS_API}/v2/{name}:publish", dict(auth, **{"Content-Type": "application/json"}),
                             json.dumps({"publishType": "DEFAULT_PUBLISH"}).encode())
        out["published"] = published["data"]
        if published["status"] >= 400:
            accounts.used(account, "submit", f"{path.name} uploaded, publishing refused ({published['status']})", ok=False)
            out["error"] = "uploaded, but publishing was refused - see published"
            return out
    accounts.used(account, "submit", f"{path.name} uploaded" + (" and sent for review" if publish else ""))
    _sent_kept(accounts, account, f"chrome:{item_id}", path)
    return out


CWS_SCOPE = "https://www.googleapis.com/auth/chromewebstore"
CWS_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
#: How long the user has to say yes on Google's page.
CWS_AUTHORIZE_WAIT_S = 300


def cws_client(client_id: str = "", client_secret: str = "") -> tuple:
    """THE OAUTH CLIENT GOOGLE'S PAGE IS OPENED FOR: the one given, else the app's own (common/google_client.py; the
    user, 2026-11-29: "不是就登陆我的google 账号就好了吗") - ("", "") when neither is there."""
    if str(client_id or "").strip() and str(client_secret or "").strip():
        return str(client_id).strip(), str(client_secret).strip()
    from .google_client import CLIENT_ID, CLIENT_SECRET
    return (CLIENT_ID, CLIENT_SECRET) if CLIENT_ID and CLIENT_SECRET else ("", "")


def cws_authorize(client_id: str, client_secret: str, open_page: Any = None,
                  wait_s: float = CWS_AUTHORIZE_WAIT_S) -> str:
    """THE ONE SETTING-UP THE USER DOES, MADE ONE CLICK (2026-11-21, a side agent's note: signing in to Google by a
    password in a driven browser is mostly refused): Google's consent page opened in the user's own browser for their
    OAuth client (Chrome Web Store API on), their "allow" brought back to a port on this computer that takes one
    answer, the code turned into a refresh token - returned to be kept in the keychain, never shown. AccountError when
    it is refused or not answered in time."""
    import http.server
    import secrets as _secrets
    import socket
    import webbrowser
    state = _secrets.token_urlsafe(16)
    # PKCE (RFC 7636): the answer is good only to this program, which holds the verifier - Google's advice for an app
    # on the user's own computer, whose client secret cannot be kept secret.
    verifier = _secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    got: Dict[str, str] = {}

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - the server's name
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if query.get("state", [""])[0] == state:
                got.update({k: v[0] for k, v in query.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<p>Done - you can close this page and go back to the agent.</p>".encode())

        def log_message(self, *_args):
            pass
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = http.server.HTTPServer(("127.0.0.1", port), Answer)
    server.timeout = 1.0
    redirect = f"http://127.0.0.1:{port}"
    url = CWS_AUTH + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": CWS_SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    (open_page or webbrowser.open)(url)
    ends = time.monotonic() + wait_s
    try:
        while not got and time.monotonic() < ends:
            server.handle_request()
    finally:
        server.server_close()
    if not got.get("code"):
        raise AccountError(f"Google said no ({got['error']})" if got.get("error") else "no answer from Google in time")
    said = _request("POST", CWS_TOKEN, {"Content-Type": "application/x-www-form-urlencoded"}, urllib.parse.urlencode({
        "code": got["code"], "client_id": client_id, "client_secret": client_secret, "redirect_uri": redirect,
        "grant_type": "authorization_code", "code_verifier": verifier}).encode())
    token = said["data"].get("refresh_token") if isinstance(said["data"], dict) else None
    if not token:
        raise AccountError(f"no refresh token from Google ({said['status']})")
    return str(token)


# -- an API with a token -----------------------------------------------------------------------------------------------
def api_request(accounts: Accounts, ident: str, method: str, url: str, body: Any = None,
                header: str = "", requests: Any = None, why: str = "",
                asked_for: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """One request to the account's own site, its token in its header (Authorization: Bearer, or the one set). A
    PLAIN READ (GET, HEAD, no body) GOES BY ITSELF (the user, 2026-11-29: "登录（只是登进去看）不用点"); ANY OTHER, THE
    USER'S CLICK FOR EXACTLY IT - its method, address and body (2026-11-22: "可以等，我就点一下就行"; `_held`, kind
    other): else it is asked in the side panel, nothing is sent, and it says it waits."""
    method = str(method or "GET").upper()
    reads = method in ("GET", "HEAD") and body is None
    account = accounts.check(ident, "login" if reads else "submit", url)
    body_words = json.dumps(body, sort_keys=True, ensure_ascii=False, default=str) if body is not None else ""
    # AN EMPTY BODY SENDS NOTHING, AND IS SAID SO (the user, 2026-12-01: a call sent "{}" was said "with a body" and "what
    # it sends is below, whole" - and below was nothing)
    empty = body is None or body in ({}, [], "")
    if not reads:
        held = _held(requests, account, "other", f"api {method} {url} {body_words}",
                     f"{method} {url}" + ("" if empty else " with a body") + f" - with {account['name']}", why,
                     "Your agent makes this one call with your kept token, once; the next call is "
                     "asked again." + (" It sends no content." if empty else " What it sends is below, whole."), url,
                     asked_for,
                     # WHAT IT SENDS, WHOLE, in its card (the user, 2026-11-29: "我不能看到他的release note").
                     shows="" if empty else json.dumps(body, indent=2, ensure_ascii=False, default=str),
                     to=f"{account['id']} {method} {url}")
        if "spent" not in held:
            return _waits(held["asked"], f"the call {method} {url}")
    secrets = accounts.secrets(account)
    # EACH STORE'S OWN PASS (the user, 2026-11-29: "路 B 补通行证" - a Firefox account's call went with an empty
    # "Bearer", AMO said 401 "Authentication credentials were not provided"): Firefox Add-ons a JWT made from its issuer
    # and secret, as an upload's; the Chrome Web Store its Google token; any other its own kept token.
    if account.get("kind") == "firefox_addons":
        headers = {"Authorization": "JWT " + _amo_jwt(secrets)}
    elif account.get("kind") == "chrome_web_store":
        headers = {"Authorization": "Bearer " + _cws_token(secrets)}
    else:
        name = str(header or (account.get("extra") or {}).get("header") or "Authorization")
        value = secrets.get("token", "")
        headers = {name: f"Bearer {value}" if name.lower() == "authorization" and not value.lower().startswith(("bearer ", "token ", "basic ")) else value}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    said = _request(method, url, headers, data)
    accounts.used(account, "login" if reads else "submit", f"{method} {url} -> {said['status']}",
                  ok=said["status"] < 400)
    return {"status": said["status"], "data": said["data"]}


# -- a website, in a browser -------------------------------------------------------------------------------------------
def totp(secret: str, at: Optional[float] = None, digits: int = 6, step: int = 30) -> str:
    """An authenticator's code from its secret (RFC 6238) - for a site that asks for one, from the kept secret."""
    key = base64.b32decode(secret.replace(" ", "").upper() + "=" * (-len(secret.replace(" ", "")) % 8))
    counter = int((time.time() if at is None else at) // step)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


#: PAYING IS STOPPED BY THE CODE, NOT ONLY TOLD (the user, 2026-11-21: "pay之类的用代码拦住"): a button or link whose words
#: say paying, a page whose address is a checkout's or a payment's, a field for a card's number - never clicked or filled
#: with a kept account; said back as the user's to do - whatever the user approved in the side panel (2026-11-22: no
#: approval is ever for paying).
PAY_WORDS = re.compile(r"\b(pay|payments?|buy|purchases?|checkout|check out|place (your )?order|order now|subscribe|"
                       r"upgrade|top ?up|add funds|donate|billing|confirm (and )?pay)\b|付款|支付|购买|下单|结账|结算|订阅|"
                       r"充值|确认支付|立即购买|升级", re.I)
PAY_PAGES = re.compile(r"(checkout|payment|billing|/pay(/|\b)|/purchase|/cart|/order|subscribe|upgrade)", re.I)
PAY_FIELDS = re.compile(r"(cc-|card|cvc|cvv|csc|expir|iban|routing|account.?number|bank)", re.I)


def paying(words: str = "", url: str = "", field: str = "") -> str:
    """Why this would be paying - "" when it is not (a button's words, the page's address, a field's name)."""
    if words and PAY_WORDS.search(words):
        return f"its words say paying ({PAY_WORDS.search(words).group(0)})"
    if url and PAY_PAGES.search(urllib.parse.urlparse(url).path + "?" + urllib.parse.urlparse(url).query):
        return "the page is a checkout's or a payment's"
    if field and PAY_FIELDS.search(field):
        return "the field is for a card or a bank account"
    return ""


#: Words that say a page wants a person: a check that is not got round.
HUMAN_CHECKS = ("captcha", "recaptcha", "hcaptcha", "verify you are human", "i'm not a robot", "人机验证", "验证码")


#: SENDING, INVITING, DELETING AND PUBLISHING, CHECKED BY THE CODE AT THE MOMENT OF DOING (the user, 2026-11-22: "可以的"):
#: the words of a button or link that say one, by the kind of request it waits for - the first that matches, in this
#: order ("Send invitation" an invitation, "Delete post" a deletion). A form sent by Enter is a send
#: (SiteBrowser.act press_enter). Paying is judged before these, and never let through (PAY_WORDS).
HOLD_WORDS = (
    ("delete", re.compile(r"\b(delete|remove|trash)\b|删除|删掉|移除", re.I)),
    ("invite", re.compile(r"\b(invite|invitation)s?\b|邀请", re.I)),
    ("publish", re.compile(r"\b(post|repost|publish|republish|unpublish|share)\b|发布|发表|发帖|分享|上架", re.I)),
    ("send", re.compile(r"\b(send|resend|submit|resubmit)\b|发送|提交|转发|群发", re.I)),
)


def held_kind(words: str = "") -> str:
    """The kind of request a button's or link's words wait for (HOLD_WORDS) - "" for any other ("Next", "Search")."""
    return next((kind for kind, said in HOLD_WORDS if words and said.search(words)), "")


class SiteBrowser:
    """A browser signed in to one account's site - its own profile, its pages only (Playwright's sync API, on one
    thread of its own)."""

    def __init__(self, accounts: Accounts, data_dir: Any, requests: Any = None) -> None:
        self.accounts = accounts
        self.root = Path(data_dir) / "accounts" / "browser"
        self._lock = threading.Lock()
        self._open: Dict[str, Any] = {}           # account id -> (playwright, context, page)
        #: THE ACTIONS ASKED OF THE USER'S CLICK (common/action_requests.py): none here, nothing signed in.
        self.requests = requests
        #: The accounts signed in in this browser by an approved sign-in - by account id, the approval it spent.
        self._signed_in: Dict[str, str] = {}

    @staticmethod
    def available() -> str:
        """"" when a browser can be driven here, else why not."""
        try:
            import playwright.sync_api  # noqa: F401
        except Exception:
            return "Playwright is not installed here: signing in to websites is not possible yet"
        return ""

    def _page(self, account: Dict[str, Any]) -> Any:
        why = self.available()
        if why:
            raise AccountError(why)
        kept = self._open.get(account["id"])
        if kept is not None:
            return kept[2]
        from playwright.sync_api import sync_playwright
        play = sync_playwright().start()
        folder = self.root / account["id"]
        folder.mkdir(parents=True, exist_ok=True)
        try:
            context = play.chromium.launch_persistent_context(str(folder), channel="chrome", headless=False)
        except Exception:
            context = play.chromium.launch_persistent_context(str(folder), headless=False)
        page = context.pages[0] if context.pages else context.new_page()
        self._open[account["id"]] = (play, context, page)
        return page

    def _on_site(self, account: Dict[str, Any], page: Any) -> None:
        host = host_of(page.url)
        if host and host not in self.accounts.hosts_of(account):
            page.go_back()
            raise AccountError(f"the page left {account['site']} for {host}: brought back, nothing done there")

    def _needs_a_person(self, page: Any) -> str:
        try:
            text = (page.content() or "").lower()
        except Exception:
            return ""
        return next((word for word in HUMAN_CHECKS if word in text), "")

    def login(self, ident: str, why: str = "", asked_for: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Signed in on the account's own sign-in page: its user name and password filled by the code, sent; an
        authenticator's code if it asks and one is kept. A person's check: left open for the user. No click asked for
        it (the user, 2026-11-29); `why` and `asked_for` are kept for the callers made before."""
        account = self.accounts.check(ident, "login", (account_site := (self.accounts.get(ident) or {}).get("site", "")))
        cannot = self.available()
        if cannot:
            raise AccountError(cannot)
        # NO CLICK FOR SIGNING IN (the user, 2026-11-29: "登录（只是登进去看）不用点"): what it then sends, posts, deletes,
        # invites or shares there is still held for the user's click (`act`).
        self._signed_in[account["id"]] = "signed in by itself"
        with self._lock:
            page = self._page(account)
            page.goto(str((account.get("extra") or {}).get("login_url") or account_site), wait_until="domcontentloaded")
            self._on_site(account, page)
            secrets = self.accounts.secrets(account)
            password = page.locator("input[type=password]").first
            if password.count() == 0:
                self.accounts.used(account, "login", "no password field on its sign-in page (signed in already?)")
                return {"signed_in": "maybe", "page": page.url, "title": page.title()}
            user = page.locator("input[type=email], input[autocomplete=username], input[name*=user i], "
                                "input[name*=email i], input[type=text]").first
            if account.get("username") and user.count():
                user.fill(account["username"])
            password.fill(secrets.get("password", ""))
            password.press("Enter")
            page.wait_for_load_state("domcontentloaded")
            time.sleep(2)
            code_box = page.locator("input[autocomplete=one-time-code], input[name*=otp i], input[name*=code i]").first
            if secrets.get("totp") and code_box.count():
                code_box.fill(totp(secrets["totp"]))
                code_box.press("Enter")
                page.wait_for_load_state("domcontentloaded")
            person = self._needs_a_person(page)
            if person:
                self.accounts.used(account, "login", f"stopped at a check for a person ({person})", ok=False)
                return {"needs_the_user": f"the site asks for a person ({person}): the window is open for the user"}
            still = page.locator("input[type=password]").count() > 0
            self.accounts.used(account, "login", "signed in" if not still else "the sign-in page is still there", ok=not still)
            return {"signed_in": not still, "page": page.url, "title": page.title()}

    #: The fields of a form said on its card at most, and each value's length.
    FORM_FIELDS_MOST, FORM_VALUE_MOST = 40, 2000
    _FORM_HIDDEN = re.compile(r"(^cc-|card|cvv|cvc|iban|routing|ssn|passport|password|pin\b|secret|token)", re.I)

    def _form_said(self, page: Any, near: Any = None) -> List[Dict[str, Any]]:
        """WHAT A FORM WILL SEND, READ BY THE CODE BEFORE THE CLICK IS ASKED (the user, 2026-12-01: "网页表单内容" - "好的你做
        吧"): each field of the form the button or box is in - else the page's fields shown - its label and the value it
        holds; a password, a card or an id number, a secret: said hidden, never its value. Read through the browser's
        own controls, no script of the page run."""
        try:
            form = near.locator("xpath=ancestor::form[1]") if near is not None else None
            scope = form if form is not None and form.count() > 0 else page
            fields = scope.locator("input, textarea, select")
            out: List[Dict[str, Any]] = []
            for n in range(min(fields.count(), self.FORM_FIELDS_MOST * 2)):
                one = fields.nth(n)
                kind = str(one.get_attribute("type") or "").lower()
                if kind in ("hidden", "submit", "button", "image", "reset") or not one.is_visible():
                    continue
                ident = str(one.get_attribute("id") or "")
                label = ""
                if ident:
                    tied = page.locator(f'label[for="{ident}"]')
                    label = tied.first.inner_text() if tied.count() else ""
                label = " ".join((label or one.get_attribute("aria-label") or one.get_attribute("placeholder")
                                  or one.get_attribute("name") or ident or kind or "field").split())[:80]
                marks = " ".join(str(one.get_attribute(a) or "") for a in ("autocomplete", "name", "id"))
                if kind == "password" or self._FORM_HIDDEN.search(marks):
                    value = "(hidden)"
                elif kind in ("checkbox", "radio"):
                    if kind == "radio" and not one.is_checked():
                        continue
                    value = "ticked" if one.is_checked() else "not ticked"
                else:
                    value = str(one.input_value() or "")
                    if kind == "file":
                        value = value.split("\\")[-1].split("/")[-1]
                out.append({"title": f"{label}: {' '.join(value.split())[:80]}" if value else f"{label}: (empty)",
                            "detail": value[:self.FORM_VALUE_MOST] if len(value) > 80 or "\n" in value else ""})
                if len(out) >= self.FORM_FIELDS_MOST:
                    break
            return out
        except Exception:
            log.debug("what a form will send could not be read", exc_info=True)
            return []

    def _held_step(self, account: Dict[str, Any], page: Any, kind: str, words: str, doing: str, reason: str,
                   asked_for: Optional[Dict[str, Any]], near: Any = None) -> Dict[str, Any]:
        """A STEP THAT SENDS, INVITES, DELETES OR PUBLISHES, HELD FOR THE USER'S CLICK (the user, 2026-11-22: "可以的";
        `_held`): what is asked says the step and the page's title; why, the run's. What its form sends, each field on
        the card - and part of what is approved: a form changed after the click is asked again."""
        try:
            title = " ".join(str(page.title() or "").split())[:120]
        except Exception:
            title = ""
        fields = self._form_said(page, near)
        if fields:
            words = f"{words} form {hashlib.sha1(json.dumps(fields, sort_keys=True).encode('utf-8')).hexdigest()[:12]}"
        return _held(self.requests, account, kind, words,
                     f'{doing} on "{title}"' if title else f"{doing} on {site_of(page.url) or account['site']}", reason,
                     f"Your agent does exactly this once on {account['site']} with {account['name']}; the next one "
                     "is asked again. Paying is never done.", account["site"], asked_for, items=fields)

    def act(self, ident: str, step: str, url: str = "", target: str = "", value: str = "",
            file: str = "", reason: str = "", asked_for: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """One step on the account's site, signed in: open a page of it, read it, click, fill a field (never a
        password), press Enter in a field, upload a file - "submit" for what sends or uploads. PAYING IS JUDGED FIRST,
        refused whatever was approved. Then CHECKED BY THE CODE AT THE MOMENT OF DOING (the user, 2026-11-22: "可以的"): a
        click whose words send, post, delete, invite or share (HOLD_WORDS), and a form sent by Enter (a send), go only
        with the user's click for them (`_held_step`) - else nothing is done, one is asked and it says it waits
        (`reason`, `asked_for`: said with it). No step runs a script on the page: any other step is refused."""
        step = str(step or "")
        sends = step in ("click", "upload", "press_enter")
        account = self.accounts.check(ident, "submit" if sends else "login", url or (self.accounts.get(ident) or {}).get("site", ""))
        if account["id"] not in self._signed_in:
            raise AccountError(f"sign in first (use_account login) with {account['name']} - it needs no click")
        with self._lock:
            page = self._page(account)
            if step == "open":
                page.goto(url, wait_until="domcontentloaded")
            elif step == "read":
                pass
            elif step == "fill":
                box = page.get_by_label(target).first if target else None
                if box is None or box.count() == 0:
                    box = page.locator(target).first
                if box.get_attribute("type") == "password":
                    raise AccountError("a password is filled only by signing in, never as a step")
                field = " ".join(str(box.get_attribute(a) or "") for a in ("autocomplete", "name", "id", "placeholder"))
                why = paying(field=f"{field} {target}")
                if why:
                    self.accounts.used(account, "submit", f"refused: {why}", ok=False)
                    raise AccountError(f"not filled: {why} - paying is never done with a kept account; it is the user's to do")
                box.fill(value)
            elif step == "click":
                link = page.get_by_role("button", name=target).first
                if link.count() == 0:
                    link = page.get_by_text(target, exact=False).first
                found = link.count() > 0
                own = [" ".join(str(x or "").split()) for x in (
                    link.inner_text() if found else "", link.get_attribute("aria-label") if found else "",
                    link.get_attribute("value") if found else "", link.get_attribute("title") if found else "")]
                said = " ".join([str(target or ""), *own])
                why = paying(words=said, url=page.url)
                if why:
                    self.accounts.used(account, "submit", f"refused: {why}", ok=False)
                    raise AccountError(f"not clicked: {why} - paying is never done with a kept account; it is the user's to do")
                kind = held_kind(said)
                if kind:
                    if not found:
                        raise AccountError(f"no button or link {target!r} on this page - nothing clicked, nothing asked")
                    label = next((one for one in own if one), " ".join(str(target or "").split()))[:80]
                    held = self._held_step(account, page, kind, label, f'Click "{label}"', reason, asked_for,
                                           near=link)
                    if "spent" not in held:
                        return _waits(held["asked"], f'the click on "{label}"')
                link.click()
                page.wait_for_load_state("domcontentloaded")
            elif step == "press_enter":
                # A FORM SENT BY ENTER IS A SEND (the user, 2026-11-22): held as one, whatever the field.
                box = None
                if target:
                    box = page.get_by_label(target).first
                    if box.count() == 0:
                        box = page.locator(target).first
                    if box.count() == 0:
                        raise AccountError(f"no field {target!r} on this page - nothing pressed, nothing asked")
                field = " ".join(str(box.get_attribute(a) or "") for a in ("autocomplete", "name", "id", "placeholder")) \
                    if box is not None else ""
                why = paying(words=target, url=page.url, field=f"{field} {target}")
                if why:
                    self.accounts.used(account, "submit", f"refused: {why}", ok=False)
                    raise AccountError(f"not sent: {why} - paying is never done with a kept account; it is the user's to do")
                spot = " ".join(str(target or "").split())[:80]
                held = self._held_step(account, page, "send", f"enter {spot}",
                                       "Send a form by Enter" + (f' in "{spot}"' if spot else ""), reason, asked_for,
                                       near=box)
                if "spent" not in held:
                    return _waits(held["asked"], "sending the form by Enter")
                (box.press if box is not None else page.keyboard.press)("Enter")
                page.wait_for_load_state("domcontentloaded")
            elif step == "upload":
                page.locator(target or "input[type=file]").first.set_input_files(file)
            else:
                raise AccountError(f"no such step: {step}")
            self._on_site(account, page)
            person = self._needs_a_person(page)
            text = page.inner_text("body")[:6000] if step in ("open", "read", "click", "press_enter") else ""
            self.accounts.used(account, "submit" if sends else "login", f"{step} {target or url}"[:200])
            out = {"page": page.url, "title": page.title(), **({"text": text} if text else {})}
            if person:
                out["needs_the_user"] = f"the site asks for a person ({person}): the window is open for the user"
            return out

    def close(self, ident: str = "") -> None:
        if not ident:
            self._signed_in.clear()
        for key in [ident] if ident else list(self._open):
            self._signed_in.pop(key, None)                # opened again, it is signed in again - with a click
            kept = self._open.pop(key, None)
            if kept:
                try:
                    kept[1].close()
                    kept[0].stop()
                except Exception:
                    log.debug("a site's browser could not be closed", exc_info=True)


__all__ = ["cws_submit", "cws_authorize", "api_request", "SiteBrowser", "totp"]
