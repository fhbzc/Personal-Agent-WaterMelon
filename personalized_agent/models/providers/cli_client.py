"""A COMMAND-LINE CODING CLIENT AS A MODEL - THE PARTS EVERY ONE SHARES (the user, 2026-11-23: "另外国内的agent是不是也有
cli/desktop (比如deepseek, kimi之类的)" - "可以的，你这些都加上。要注意要有对应的小模型，token plan extraction, 基于token plan的
限制等等").

Built as Google Antigravity's agy is (antigravity_provider.py), for the clients after it - Kimi Code CLI
(kimi_code_provider.py) and Qwen Code (qwen_code_provider.py): each only adds its own calls, its own plan reader and
its own small-model choice. What is shared here:

- FOUND on PATH, else where its installer puts it (`cli_places`); not there - Settings shows its official install
  command to copy, and its docs (`INSTALL`, `DOCS_URL`): never downloaded or run from here.
- RUN in an empty folder of its own (`_folder`), never the user's, the workspace or the source; with no tool of its own
  that writes (each client says how - its plan or read-only mode).
- SIGNED IN by its own login, driven in a terminal this application owns (`CliLogin`: the link it prints shown and
  opened where it asks for a code back, else the browser it opens itself let be) - or by an API key, kept in the
  Credential Manager as every key is and handed to it in its environment for each call (`_env`). Whether it is signed
  in: a cheap probe (`_signed_in`) - its own credential file's presence, never its contents, or a command that asks no
  model anything. Logged out with its own logout, or its credential file let go where it has no command for it.
- ITS FAILURES mapped as Claude Code's and Codex's are (`translate`), so the list passes the call on
  (models/manager.py switches) and the side panel's model line says it.
- ITS PLAN read where it can be (`read_plan`, each client's own) into the room kept per provider
  (models/usage_budget.py seen_windows), so the levels - save, pause, blocked - apply when it is first on the list; a
  limit it meets closes its room till it resets (seen_limit_hit).
"""

from __future__ import annotations

import glob
import json
import logging
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ...common import children
from ..base import (
    AuthMethod,
    AuthMethodInfo,
    AuthStatus,
    AvailabilityState,
    CredentialState,
    FailureClass,
    ModelAvailability,
    ModelDescriptor,
    ModelInvocationError,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ModelUsage,
    UsageSnapshot,
)
from .account_login import LoginState, URL_PATTERN, _plain, _tail, terminal_transport
from .local_tools import TOOL_PROTOCOL, as_written, describe_tools, leading_tool_call, tool_results

log = logging.getLogger(__name__)

UNREACHABLE = "_probe_failed"
STATUS_TIMEOUT_SECONDS = 20.0
#: How long a probe's answer stands: signed in, five minutes; anything else, one.
SIGNED_IN_FOR, SIGNED_OUT_FOR = 300.0, 60.0
#: Its plan read again at most this often, after a call (`_read_plan_later`).
PLAN_READ_SECONDS = 600.0
#: The longest prompt given as an argument - Windows holds 32,767 characters in all.
ARG_MOST = 24_000

#: THE WORDS OF A CLIENT'S ERRORS, by what they mean - looked for in that order (`translate`). Each client adds its own.
AUTH_WORDS = ("authentication required", "not authenticated", "unauthenticated", "not signed in", "not logged in",
              "login required", "please log in", "please login", "please sign in", "run /login", "run `kimi login`",
              "unauthorized", "invalid api key", "invalid_api_key", "incorrect api key", "api key not valid",
              "no api key", "missing api key", "api key is missing", "invalid credentials", "no credentials",
              "credentials expired", "token expired", "token has expired", "refresh token", "reauthenticate",
              "401")
CREDIT_WORDS = ("out of credits", "no credits", "insufficient credits", "insufficient balance", "insufficient_balance",
                "account balance", "balance is insufficient", "arrearage", "overdue payment", "suspended due to")
PLAN_WORDS = ("subscription required", "no subscription", "not included in your plan", "plan does not include",
              "not available on your plan", "requires a paid", "payment required", "upgrade your plan",
              "membership required", "does not have access to", "unable to verify your membership", "402")
LIMIT_WORDS = ("quota", "limit reached", "usage limit", "weekly limit", "5-hour", "five-hour", "5 hour", "exhausted",
               "resource_exhausted", "429", "rate limit", "rate-limit", "rate_limit", "too many requests",
               "limit exceeded", "exceeded your", "reached your limit", "hit your limit", "throttl")
MODEL_WORDS = ("unknown model", "model not found", "invalid model", "not a valid model", "no such model",
               "unsupported model", "model is not available", "model_not_found", "does not exist")


def _number(raw: Dict[str, Any], *keys: str) -> int:
    for key in keys:
        try:
            value = raw.get(key)
            if value is not None:
                return max(0, int(value))
        except (TypeError, ValueError):
            continue
    return 0


def translate(detail: str, name: str, extra_auth: Tuple[str, ...] = (), extra_limit: Tuple[str, ...] = ()
              ) -> ModelAvailability:
    """A client's failure, as the app's states - the shapes Claude Code's and Codex's take: not signed in; no credit or
    no plan (SUBSCRIPTION_REQUIRED - the user's to mend); a limit reached (RATE_LIMITED, with "usage limit reached" in
    its reason - it waits, and comes back by itself; models/manager.py switches passes the call on); a model it does not
    have; else unknown."""
    detail = " ".join(str(detail or "").split())[:400]
    lowered = detail.lower()
    if any(words in lowered for words in AUTH_WORDS + extra_auth):
        return ModelAvailability(False, AvailabilityState.AUTHENTICATION_REQUIRED,
                                 reason=f"{name} is not signed in: {detail}" if detail else f"{name} is not signed in",
                                 failure_class=FailureClass.USER_ACTION_REQUIRED)
    if any(words in lowered for words in CREDIT_WORDS + PLAN_WORDS):
        return ModelAvailability(False, AvailabilityState.SUBSCRIPTION_REQUIRED, reason=f"{name}: {detail}",
                                 failure_class=FailureClass.USER_ACTION_REQUIRED)
    if any(words in lowered for words in LIMIT_WORDS + extra_limit) or re.search(r"\blimit\b", lowered):
        again = re.search(r"(?:try again|resets?|retry)\s+(?:at|in|after)?\s*([^.;]+)", detail, re.I)
        return ModelAvailability(False, AvailabilityState.RATE_LIMITED,
                                 reason=f"{name}: usage limit reached - {detail}",
                                 failure_class=FailureClass.TEMPORARY,
                                 rate_limit_status=again.group(1).strip() if again else None)
    if any(words in lowered for words in MODEL_WORDS):
        return ModelAvailability(False, AvailabilityState.MODEL_UNAVAILABLE, reason=f"{name}: {detail}",
                                 failure_class=FailureClass.USER_ACTION_REQUIRED)
    return ModelAvailability(False, AvailabilityState.UNKNOWN_ERROR,
                             reason=f"{name} failed: {detail}" if detail else f"{name} failed",
                             failure_class=FailureClass.UNKNOWN)


def openai_usage(raw: Any) -> ModelUsage:
    """Usage as the OpenAI chat API says it - prompt_tokens (its cached part inside), completion_tokens - or as
    Anthropic's does (input_tokens apart from cache_read_input_tokens), whichever it is."""
    raw = raw if isinstance(raw, dict) else {}
    details = raw.get("prompt_tokens_details") if isinstance(raw.get("prompt_tokens_details"), dict) else {}
    if "prompt_tokens" in raw or "completion_tokens" in raw:
        prompt = _number(raw, "prompt_tokens")
        cached = min(prompt, _number(details, "cached_tokens") or _number(raw, "cached_tokens",
                                                                          "prompt_cache_hit_tokens"))
        return ModelUsage(input_tokens=prompt - cached, output_tokens=_number(raw, "completion_tokens"),
                          cached_input_tokens=cached)
    given = _number(raw, "input_tokens", "input", "input_other")
    cache = _number(raw, "cache_read_input_tokens", "cached_input_tokens", "input_cache_read", "cached")
    written = _number(raw, "cache_creation_input_tokens", "input_cache_creation")
    return ModelUsage(input_tokens=given, output_tokens=_number(raw, "output_tokens", "output"),
                      cached_input_tokens=cache, cache_written_tokens=written)


def rank_small(listed: List[str], model_id: str, fast_words: Tuple[str, ...]) -> Optional[str]:
    """A SMALL MODEL PICKED FROM WHAT A CLIENT LISTS (the user, 2026-11-23: "要注意要有对应的小模型"): one whose name says it
    is fast (`fast_words`, in their order of preference), of the same family and version as the model where there is
    one, else the newest. None: nothing listed reads as fast. Never a name written in the code, which may be gone."""
    fast = [one for one in listed if one and one != "default"
            and any(re.search(word, one.lower()) for word in fast_words)]
    if not fast:
        return None
    version = re.search(r"\d+(?:\.\d+)*", str(model_id or ""))
    family = re.match(r"[a-z]+", str(model_id or "").lower())

    def rank(slug: str) -> Tuple[int, int, Tuple[float, ...], int]:
        lowered = slug.lower()
        found = re.search(r"\d+(?:\.\d+)*", slug)
        number = tuple(float(part) for part in found.group(0).split(".")) if found else (0.0,)
        same = 0 if version and found and found.group(0) == version.group(0) else 1
        kin = 0 if family and lowered.startswith(family.group(0)) else 1
        word = next((n for n, one in enumerate(fast_words) if re.search(one, lowered)), len(fast_words))
        return (same, kin, tuple(-part for part in number), word)
    return sorted(fast, key=rank)[0]


class CliClientProvider(ModelProvider):
    """One coding client's CLI as a model. A subclass names it and gives its own calls (`_command`, `_parse`), its own
    probe where a file does not say (`_signed_in`), its own sign-in (`LOGIN_ARGS`), its own plan reader (`read_plan`)
    and its own small model (`small_model_for`)."""

    kind = "client"
    #: Its program, its docs, its official install commands (to copy - never run from here).
    CLI_NAME = ""
    DOCS_URL = ""
    INSTALL: Dict[str, str] = {}
    #: The picker's last resort before it has listed its own.
    MODELS: List[ModelDescriptor] = []
    #: Its sign-in started in a terminal this application owns: the arguments after the program.
    LOGIN_ARGS: Tuple[str, ...] = ()
    #: Its sign-out: the arguments after the program; () - its credential files let go instead (`logout`).
    LOGOUT_ARGS: Tuple[str, ...] = ()
    #: A sign-in only its interactive screen offers (Qwen Code's /auth): typed once it has drawn itself - and the
    #: first entry of the menu it then shows taken, once a menu word is seen (`CliLogin._read`).
    LOGIN_TYPED = ""
    LOGIN_MENU_WORDS: Tuple[str, ...] = ()
    #: Environment variables an API key may already be in, and the one it is handed to the client in.
    KEY_ENV: Tuple[str, ...] = ()
    #: Where its API keys are made.
    KEY_PAGE = ""
    #: Its own words for a sign-in that is needed, and for a limit, beyond the shared ones.
    AUTH_EXTRA: Tuple[str, ...] = ()
    LIMIT_EXTRA: Tuple[str, ...] = ()
    #: What its sign-in is said to be, in the Settings' sign-in panel.
    ACCOUNT_NOTE = ""
    DEFAULT_TIMEOUT_SECONDS = 300.0

    def __init__(self, credentials: Any = None, workspace: Any = None,
                 timeout_seconds: Optional[float] = None, data_dir: Any = None) -> None:
        self.credentials = credentials
        #: Never used to run it: it runs in a folder of its own (`_folder`).
        self.workspace = workspace
        self.data_dir = data_dir
        self.timeout_seconds = timeout_seconds or self.DEFAULT_TIMEOUT_SECONDS
        self._usage = UsageSnapshot()
        self._status: Optional[Dict[str, Any]] = None
        self._status_at = 0.0
        self._models: Optional[List[ModelDescriptor]] = None
        self._said: Dict[str, Any] = {}
        self._fresh = False
        self._lock = threading.RLock()
        self._login: Optional["CliLogin"] = None
        self._plan_read_at = 0.0
        self._plan_reading = False

    # -- where it is -------------------------------------------------------------------------------------------------
    def cli_places(self) -> List[str]:
        """Where its installer puts it, which may not be on PATH."""
        return []

    def install_command(self) -> str:
        return self.INSTALL.get("windows" if sys.platform.startswith("win") else "posix", "")

    def desktop_app(self) -> Dict[str, Any]:
        """ITS DESKTOP APP, where it has one: {"found", "name", "path", "shares_sign_in", "note"} - each client says."""
        return {"found": False, "name": "", "path": "", "shares_sign_in": False, "note": ""}

    @staticmethod
    def _found_in(places: List[str]) -> str:
        for place in places:
            for path in (sorted(glob.glob(place)) if "*" in place else ([place] if os.path.exists(place) else [])):
                return path
        return ""

    def _changed(self, what: str, value: Any) -> bool:
        if self._said.get(what, object()) == value:
            return False
        self._said[what] = value
        return True

    def executable(self) -> Optional[str]:
        from ...platform_layer.programs import find_program_where
        found, how = find_program_where(self.CLI_NAME, extra=self.cli_places(), fresh=self._fresh)
        self._fresh = False
        if self._changed("found", (found, how)):
            if found:
                log.info("%s's %s found: %s (on %s)", self.display_name, self.CLI_NAME, found, how)
            else:
                log.info("%s's %s not found: not on PATH, nor in %s", self.display_name, self.CLI_NAME,
                         ", ".join(self.cli_places()) or "its install folders")
        return found

    def _base(self, cli: str) -> List[str]:
        """How it is started: itself."""
        return [cli]

    def forget(self) -> None:
        """Everything kept of it let go, as a restart would: looked for again, asked again."""
        with self._lock:
            self._status, self._status_at = None, 0.0
            self._said, self._fresh = {}, True

    def _folder(self) -> str:
        """ITS OWN EMPTY FOLDER to run in - never the user's, the workspace or the application's source."""
        base = Path(self.data_dir) / "clients" / self.provider_id if self.data_dir else \
            Path(tempfile.gettempdir()) / f"pa-{self.provider_id}"
        folder = base / "run"
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            folder = Path(tempfile.mkdtemp(prefix=f"pa-{self.provider_id}-"))
        return str(folder)

    # -- its API key, where one is given instead of its own sign-in --------------------------------------------------
    @property
    def _key_name(self) -> str:
        return f"{self.provider_id}.api_key"

    def api_key(self) -> Optional[str]:
        """The key the user gave here (the Credential Manager), else one already in the environment."""
        stored = self.credentials.get(self._key_name) if self.credentials is not None else None
        if stored:
            return stored
        for name in self.KEY_ENV:
            if os.environ.get(name):
                return os.environ[name]
        return None

    def _key_env(self, key: str) -> Dict[str, str]:
        """How a key is handed to the client for one call - each client says."""
        return {self.KEY_ENV[0]: key} if self.KEY_ENV else {}

    def _env(self) -> Dict[str, str]:
        env = dict(os.environ)
        stored = self.credentials.get(self._key_name) if self.credentials is not None else None
        if stored:
            env.update(self._key_env(stored))
        return env

    def _run(self, cli: str, args: List[str], timeout: float = STATUS_TIMEOUT_SECONDS,
             input: Optional[str] = None) -> subprocess.CompletedProcess:
        return children.run(self._base(cli) + list(args), capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=timeout, input=input,
                            stdin=None if input is not None else subprocess.DEVNULL, cwd=self._folder(),
                            env=self._env(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                            if sys.platform.startswith("win") else 0)

    # -- signed in? --------------------------------------------------------------------------------------------------
    def credential_files(self) -> List[Path]:
        """Where its own sign-in is kept - looked at for being there, never read."""
        return []

    def _signed_in(self, cli: str) -> Dict[str, Any]:
        """WHETHER IT IS SIGNED IN, CHEAPLY: an API key given here, or its own credential file there - its contents never
        read - {"logged_in", "detail", "how": "key" / "account"}. A client with a cheaper word of its own says so."""
        if self.api_key():
            return {"logged_in": True, "detail": "an API key is given", "how": "key"}
        for path in self.credential_files():
            if path.is_file():
                return {"logged_in": True, "detail": f"signed in to {self.CLI_NAME}", "how": "account"}
        return {"logged_in": False, "detail": f"{self.CLI_NAME} is not signed in"}

    def _probe(self, force: bool = False) -> Dict[str, Any]:
        """Whether it is signed in, kept a while: {"logged_in", "detail"} or {UNREACHABLE: why}; {} not installed."""
        now = time.time()
        with self._lock:
            known = self._status
            if not force and known is not None and now - self._status_at < (
                    SIGNED_IN_FOR if known.get("logged_in") else SIGNED_OUT_FOR):
                return known
        cli = self.executable()
        if not cli:
            said: Dict[str, Any] = {}
        else:
            try:
                said = self._signed_in(cli)
            except subprocess.TimeoutExpired:
                said = {UNREACHABLE: f"{self.CLI_NAME} did not answer within {STATUS_TIMEOUT_SECONDS:.0f}s"}
            except (OSError, subprocess.SubprocessError) as exc:
                said = {UNREACHABLE: f"{self.CLI_NAME} could not be run ({exc})"}
        self._set_status(said)
        return said

    def _set_status(self, said: Dict[str, Any]) -> None:
        with self._lock:
            self._status, self._status_at = said, time.time()
        state = "signed in" if said.get("logged_in") else "unreachable" if said.get(UNREACHABLE) else \
            "not installed" if not said else "signed out"
        if self._changed("sign-in", state):
            (log.info if state in ("signed in", "not installed") else log.warning)(
                "%s: %s%s", self.display_name, state, f" ({str(said.get(UNREACHABLE) or said.get('detail') or '')[:200]})"
                if state != "not installed" else "")

    # -- its models --------------------------------------------------------------------------------------------------
    def _cache_path(self) -> Optional[Path]:
        return Path(self.data_dir) / "clients" / self.provider_id / "models.json" if self.data_dir else None

    def _keep_models(self, models: List[ModelDescriptor]) -> None:
        listed = [self.MODELS[0]] + [one for one in models if one.id != "default"]
        with self._lock:
            self._models = listed
        path = self._cache_path()
        if path is not None:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"at": time.time(), "models": [
                    {"id": one.id, "display_name": one.display_name} for one in listed]}), encoding="utf-8")
            except OSError:
                log.debug("%s's model list could not be kept", self.provider_id, exc_info=True)

    def own_models(self) -> List[ModelDescriptor]:
        """WHAT IT LISTS OF ITS OWN, read now - each client says how (its config, a command); [] when it lists none."""
        return []

    def list_models(self) -> List[ModelDescriptor]:
        """As it last listed them - kept, and over a restart in a file of the app's own - never by starting it (Settings
        refreshes on a timer): "Refresh models" asks it now (`refresh_models`)."""
        with self._lock:
            if self._models:
                return list(self._models)
        path = self._cache_path()
        if path is not None:
            try:
                rows = json.loads(path.read_text(encoding="utf-8")).get("models") or []
                listed = [ModelDescriptor(str(row["id"]), str(row.get("display_name") or row["id"]))
                          for row in rows if isinstance(row, dict) and row.get("id")]
                if len(listed) > 1:
                    with self._lock:
                        self._models = listed
                    return list(listed)
            except (OSError, ValueError, AttributeError):
                pass
        return list(self.MODELS)

    def listed_by_it(self) -> List[str]:
        """The ids it listed itself - [] while only the picker's hints are known."""
        listed = self.list_models()
        return [] if listed == list(self.MODELS) else [one.id for one in listed if one.id != "default"]

    def refresh_models(self) -> List[ModelDescriptor]:
        """Its models, asked now - and only when asked (the "Refresh models" button)."""
        self.forget()
        if not self.executable():
            raise RuntimeError(f"{self.display_name}'s {self.CLI_NAME} is not installed on this computer.")
        said = self._probe(force=True)
        if said.get(UNREACHABLE):
            raise RuntimeError(f"{self.CLI_NAME} could not be asked: {said[UNREACHABLE]}")
        models = self.own_models()
        if models:
            self._keep_models(models)
        return self.list_models()

    def accepts_model_id(self, model: str) -> bool:
        """Any slug-shaped id: its list is a cache of the client's, which knows a new model first; it answers for it."""
        return model == "default" or bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/:-]*", str(model or "")))

    def small_model_for(self, model_id: str) -> str:
        return model_id

    # -- sign-in -----------------------------------------------------------------------------------------------------
    def get_auth_methods(self) -> List[AuthMethod]:
        return [AuthMethod.ACCOUNT_LOGIN, AuthMethod.API_KEY]

    def describe_auth_methods(self) -> List[AuthMethodInfo]:
        if self.executable():
            return [AuthMethodInfo(AuthMethod.ACCOUNT_LOGIN), AuthMethodInfo(AuthMethod.API_KEY)]
        why = f"{self.display_name}'s {self.CLI_NAME} is not installed on this computer"
        remedy = f"Install it with its official command: {self.install_command()}"
        return [AuthMethodInfo(AuthMethod.ACCOUNT_LOGIN, available=False, reason=why, remedy=remedy,
                               remedy_url=self.DOCS_URL),
                AuthMethodInfo(AuthMethod.API_KEY, available=False, reason=why, remedy=remedy,
                               remedy_url=self.DOCS_URL)]

    def get_auth_status(self) -> AuthStatus:
        app = self.desktop_app()
        if not self.executable():
            return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.ACCOUNT_LOGIN,
                              detail=(f"The {app['name']} app is installed, but the {self.CLI_NAME} CLI is not - install "
                                      f"{self.CLI_NAME} to use it here" if app["found"] else
                                      f"{self.display_name}'s {self.CLI_NAME} is not installed on this computer"))
        said = self._probe()
        if said.get("logged_in"):
            if said.get("how") == "key":
                return AuthStatus(CredentialState.AUTHENTICATED, AuthMethod.API_KEY,
                                  detail=f"an API key is given to {self.CLI_NAME} for each call")
            return AuthStatus(CredentialState.AUTHENTICATED, AuthMethod.ACCOUNT_LOGIN,
                              detail=(f"Signed in through the {app['name']} app - the {self.CLI_NAME} CLI uses it"
                                      if app["found"] and app.get("shares_sign_in") else
                                      f"signed in to {self.CLI_NAME}; this application stores no credential"))
        if said.get(UNREACHABLE):
            return AuthStatus(CredentialState.ERROR, AuthMethod.ACCOUNT_LOGIN,
                              detail=f"could not ask {self.CLI_NAME} whether it is signed in: {said[UNREACHABLE]}. "
                                     "It will still be tried.")
        return AuthStatus(CredentialState.AUTHENTICATION_REQUIRED, AuthMethod.ACCOUNT_LOGIN,
                          detail=f"{self.CLI_NAME} is not signed in: press Sign in, or give an API key")

    def authenticate(self, config: Dict[str, Any]) -> AuthStatus:
        """Its own sign-in (account_login), or an API key - kept in the Credential Manager, handed to it per call."""
        if str(config.get("method") or "") == AuthMethod.API_KEY.value:
            key = str(config.get("api_key") or "").strip()
            if not key:
                return AuthStatus(CredentialState.INVALID, AuthMethod.API_KEY, detail="empty API key")
            if self.credentials is None:
                return AuthStatus(CredentialState.ERROR, AuthMethod.API_KEY, detail="no credential store here")
            self.credentials.set(self._key_name, key)
            self.forget()
            return self.get_auth_status()
        status = self.get_auth_status()
        if status.state in (CredentialState.AUTHENTICATED, CredentialState.NOT_CONFIGURED):
            return status
        said = self.start_account_login(open_browser=True)
        if said.get("state") == LoginState.COMPLETED:
            return self.get_auth_status()
        if said.get("finished"):
            return AuthStatus(CredentialState.ERROR, AuthMethod.ACCOUNT_LOGIN, detail=said.get("detail"))
        return AuthStatus(CredentialState.AUTHENTICATING, AuthMethod.ACCOUNT_LOGIN, detail=said.get("detail"))

    def start_account_login(self, open_browser: bool = True) -> Dict[str, Any]:
        with self._lock:
            session = self._login
            if session is not None and not session.describe()["finished"]:
                return session.describe()
            session = self._login = CliLogin(self)
        return session.start(open_browser=open_browser)

    def submit_account_login_code(self, code: str) -> Dict[str, Any]:
        session = self._login
        if session is None:
            return dict(self._idle(), detail="no sign-in is in progress")
        return session.submit_code(code)

    def _idle(self) -> Dict[str, Any]:
        return {"state": LoginState.IDLE, "detail": "", "authorization_url": None, "awaiting_code": False,
                "finished": True, "tool": self.CLI_NAME, "account_note": None}

    def account_login_status(self) -> Dict[str, Any]:
        return self._login.describe() if self._login is not None else self._idle()

    def cancel_account_login(self) -> Dict[str, Any]:
        return self._login.cancel() if self._login is not None else self._idle()

    def account_login_tools(self) -> List[Dict[str, Any]]:
        installed = bool(self.executable())
        return [{"key": self.provider_id, "tool": self.CLI_NAME, "executable": self.CLI_NAME, "installed": installed,
                 "usable": installed, "needs_terminal": True, "returns_token": False,
                 "yields_api_credential": True, "install_url": self.DOCS_URL, "account_note": self.ACCOUNT_NOTE}]

    def _login_done_words(self) -> Tuple[str, ...]:
        return ("signed in", "logged in", "login successful", "successfully logged", "authenticated",
                "authentication successful", "authorized", "welcome")

    def logout(self) -> AuthStatus:
        """SIGNED OUT: a key given here let go; then its own logout (LOGOUT_ARGS), or - where it has none - its credential
        files let go, as its own logout would."""
        had_key = bool(self.credentials is not None and self.credentials.get(self._key_name))
        if had_key:
            self.credentials.delete(self._key_name)
        cli = self.executable()
        if not cli:
            return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.ACCOUNT_LOGIN,
                              detail=f"{self.display_name}'s {self.CLI_NAME} is not installed on this computer")
        if not self._probe(force=True).get("logged_in"):
            return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.ACCOUNT_LOGIN,
                              detail="its API key is let go" if had_key else f"{self.CLI_NAME} is not signed in")
        said = ""
        if self.LOGOUT_ARGS:
            try:
                done = self._run(cli, list(self.LOGOUT_ARGS))
                said = _tail((done.stdout or "") + " " + (done.stderr or ""))
            except (OSError, subprocess.SubprocessError) as exc:
                said = str(exc)[:200]
        else:
            for path in self.credential_files():
                try:
                    if path.is_file():
                        path.unlink()
                except OSError as exc:
                    said = f"{path.name} could not be removed: {exc}"
        after = self._probe(force=True)
        if after.get("logged_in"):
            return AuthStatus(CredentialState.AUTHENTICATED, AuthMethod.ACCOUNT_LOGIN,
                              detail=f"{self.CLI_NAME} is still signed in. {said}".strip())
        return AuthStatus(CredentialState.NOT_CONFIGURED, AuthMethod.ACCOUNT_LOGIN,
                          detail=f"signed out of {self.display_name}")

    # -- a call ------------------------------------------------------------------------------------------------------
    def translate(self, detail: str) -> ModelAvailability:
        return translate(detail, self.display_name, self.AUTH_EXTRA, self.LIMIT_EXTRA)

    def check_availability(self, model: str) -> ModelAvailability:
        now = datetime.now(timezone.utc)
        if not self.executable():
            return ModelAvailability(False, AvailabilityState.PROVIDER_UNAVAILABLE, checked_at=now,
                                     reason=f"{self.display_name}'s {self.CLI_NAME} is not installed on this computer",
                                     failure_class=FailureClass.USER_ACTION_REQUIRED)
        said = self._probe()
        if said.get(UNREACHABLE):
            return ModelAvailability(True, AvailabilityState.AVAILABLE, checked_at=now,
                                     reason=f"whether {self.CLI_NAME} is signed in could not be checked: "
                                            f"{said[UNREACHABLE]}", failure_class=FailureClass.TEMPORARY)
        if not said.get("logged_in"):
            return ModelAvailability(False, AvailabilityState.AUTHENTICATION_REQUIRED, checked_at=now,
                                     reason=f"{self.display_name} is not signed in: sign in in Settings > General > "
                                            "Models, or give it an API key",
                                     failure_class=FailureClass.USER_ACTION_REQUIRED)
        return ModelAvailability(True, AvailabilityState.AVAILABLE, authentication_valid=True, checked_at=now,
                                 failure_class=FailureClass.TEMPORARY)

    def _system(self, request: ModelRequest) -> str:
        pieces = [request.system] if request.system else []
        if request.tools:
            # The agent's tools, as text (local_tools): the caller runs what it calls.
            pieces.append(TOOL_PROTOCOL.format(tools=describe_tools(request.tools)))
        return "\n\n".join(piece for piece in pieces if piece)

    def _prompt(self, request: ModelRequest, with_system: bool = True) -> str:
        """The system text at the head of the prompt - where the client has no flag for it - then the conversation."""
        from ..vision import text_of
        parts: List[str] = []
        system = self._system(request) if with_system else ""
        if system:
            parts.append(f"System instructions:\n{system}")
        for message in request.messages:
            content = message.get("content")
            if isinstance(content, list):
                results = tool_results(content)
                if results is not None:
                    parts.append(results)
                    continue
                content = text_of(content)
            role = str(message.get("role", "user"))
            speaker = {"user": "User", "assistant": "Assistant"}.get(role, role.title())
            parts.append(f"{speaker}: {content}")
        parts.append("Assistant:")
        return "\n\n".join(parts)

    def _command(self, cli: str, request: ModelRequest, model: str) -> Tuple[List[str], Optional[str], str]:
        """The command, what goes on its standard input (None: nothing), and the prompt as sent (for the debugger)."""
        raise NotImplementedError

    def _parse(self, done: subprocess.CompletedProcess) -> Tuple[str, ModelUsage, str]:
        """Its answer, its usage, and - where it failed - what it said of why ("" when it answered)."""
        raise NotImplementedError

    def _seen_in_output(self, done: subprocess.CompletedProcess) -> None:
        """What its output says of its plan beside the answer - each client says."""

    def invoke(self, request: ModelRequest, model: str) -> ModelResponse:
        cli = self.executable()
        if not cli:
            verdict = self.check_availability(model)
            raise ModelInvocationError(verdict.reason or f"{self.display_name} is unavailable", verdict)
        try:
            command, given, prompt = self._command(cli, request, model)
        except ValueError as exc:
            raise ModelInvocationError(str(exc), ModelAvailability(
                False, AvailabilityState.MODEL_UNAVAILABLE, reason=str(exc),
                failure_class=FailureClass.USER_ACTION_REQUIRED)) from exc
        cwd = self._folder()
        request.emit_debug("provider_request", {"provider": self.provider_id, "model": model,
                                                "command": command, "input": prompt, "cwd": cwd})
        started = time.monotonic()

        def watch() -> Optional[str]:
            if callable(request.cancelled) and request.cancelled():
                return "cancelled"
            if time.monotonic() - started > self.timeout_seconds:
                return f"did not answer within {int(self.timeout_seconds)}s"
            return None
        try:
            done = children.run(command, input=given, text=True, encoding="utf-8", errors="replace", cwd=cwd,
                                env=self._env(), watch=watch,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                                if sys.platform.startswith("win") else 0)
        except children.Ended as exc:
            cancelled = exc.reason == "cancelled"
            message = "the call was ended: the run was stopped" if cancelled else f"{self.display_name} {exc.reason}"
            raise ModelInvocationError(message, ModelAvailability(
                False, AvailabilityState.UNKNOWN_ERROR if cancelled else AvailabilityState.PROVIDER_UNAVAILABLE,
                reason=message, failure_class=FailureClass.UNKNOWN if cancelled else FailureClass.TEMPORARY)) from exc
        except OSError as exc:
            message = f"could not run {self.CLI_NAME}: {exc}"
            raise ModelInvocationError(message, ModelAvailability(
                False, AvailabilityState.PROVIDER_UNAVAILABLE, reason=message,
                failure_class=FailureClass.USER_ACTION_REQUIRED)) from exc
        try:
            self._seen_in_output(done)
        except Exception:                          # pragma: no cover - a look, never in the way
            log.debug("%s's plan could not be read off its output", self.provider_id, exc_info=True)
        text, usage, failed = self._parse(done)
        if failed or (done.returncode != 0 and not text.strip()):
            detail = failed or (done.stderr or "").strip() or (done.stdout or "").strip() \
                or f"{self.CLI_NAME} exited with code {done.returncode}"
            verdict = self.translate(detail)
            if verdict.state is AvailabilityState.AUTHENTICATION_REQUIRED:
                self._set_status({"logged_in": False, "detail": detail[:200]})
            elif verdict.state is AvailabilityState.RATE_LIMITED:
                from .. import usage_budget
                usage_budget.seen_limit_hit(detail, provider=self.provider_id)
                self._read_plan_later(force=True)
            if self._changed("call", verdict.reason):
                log.warning("%s call failed (exit %s): %s", self.display_name, done.returncode,
                            str(verdict.reason or "")[:300])
            raise ModelInvocationError(verdict.reason or f"{self.display_name} failed", verdict)
        if not (self._status or {}).get("logged_in"):
            self._set_status({"logged_in": True, "detail": "it answered"})
        if self._changed("call", "answered"):
            log.info("%s calls answer", self.display_name)
        if not text.strip():
            verdict = ModelAvailability(False, AvailabilityState.UNKNOWN_ERROR,
                                        reason=f"{self.display_name} returned no answer",
                                        failure_class=FailureClass.UNKNOWN)
            raise ModelInvocationError(verdict.reason, verdict)
        tool_calls = leading_tool_call(text, request, self.provider_id)
        self._usage = UsageSnapshot(request_count=self._usage.request_count + 1,
                                    input_tokens=self._usage.input_tokens + usage.input_tokens,
                                    output_tokens=self._usage.output_tokens + usage.output_tokens,
                                    total_tokens=self._usage.total_tokens + usage.total_tokens)
        self._read_plan_later()
        return ModelResponse(text="" if tool_calls else text, tool_calls=tool_calls, usage=usage,
                             stop_reason="end_turn", raw_content=as_written(text, tool_calls), model=model,
                             provider=self.provider_id)

    # -- its plan ----------------------------------------------------------------------------------------------------
    def read_plan(self) -> Dict[str, Any]:
        """ITS PLAN, READ WHERE IT CAN BE (the user, 2026-11-23: "token plan extraction") - each client's own reader;
        {"windows", "credits", "read", "how"}."""
        return {"windows": {}, "credits": "", "read": False, "how": "it has no plan reader"}

    def _read_plan_later(self, force: bool = False) -> None:
        """Its plan read again in the background after a call - at most every PLAN_READ_SECONDS - while the room is
        kept (an application with a budget)."""
        from .. import usage_budget
        if usage_budget.BUDGET is None or self._plan_reading:
            return
        if not force and time.time() - self._plan_read_at < PLAN_READ_SECONDS:
            return
        self._plan_reading = True
        self._plan_read_at = time.time()

        def read() -> None:
            try:
                self.read_plan()
            except Exception:                      # pragma: no cover - a look, never in the way
                log.debug("%s's plan could not be read", self.provider_id, exc_info=True)
            finally:
                self._plan_reading = False
        threading.Thread(target=read, name=f"{self.provider_id}-plan", daemon=True).start()

    def usage(self) -> UsageSnapshot:
        return self._usage

    def capability_model(self) -> Dict[str, Any]:
        model = super().capability_model()
        cli = self.executable()
        with self._lock:
            known = dict(self._status or {})
        model.update({
            "runs_locally": True,
            "stores_no_credential": not bool(self.credentials is not None and self.credentials.get(self._key_name)),
            "key_page": self.KEY_PAGE,
            # FOR SETTINGS > MODELS (the user, 2026-11-23): installed? signed in? its desktop app, and whether it shares
            # the sign-in? - and how to install it, to copy (never run from here). Drawn by app.js cliClientStateHtml.
            "cli_client": {"name": self.display_name, "cli": self.CLI_NAME, "installed": bool(cli),
                           "cli_path": cli or "", "signed_in": known.get("logged_in"),
                           "signed_in_how": known.get("how") or "", "desktop_app": self.desktop_app(),
                           "install_command": self.install_command(), "install_url": self.DOCS_URL,
                           "plan": self.plan_note()},
        })
        return model

    def plan_note(self) -> str:
        """What of its plan is read, and how - said in Settings."""
        return ""


#: Words of a client's sign-in: a code to paste back (as over SSH).
_CODE_WORDS = ("authorization code", "paste the code", "enter the code", "paste code", "enter code", "code:",
               "verification code")
#: How often the probe asks, while a sign-in runs; how long the first link is waited for.
PROBE_EVERY, LINK_WAIT, SESSION_SECONDS, EXCHANGE_SECONDS = 10.0, 15.0, 900.0, 120.0


def _enter(transport: Any) -> str:
    """Enter, as the terminal takes it: a carriage return in a terminal, a new line down a pipe."""
    return "\r" if getattr(transport, "name", "") == "pty" else "\n"


class CliLogin:
    """ONE SIGN-IN THROUGH A CLIENT'S OWN LOGIN (the user, 2026-11-23), in a terminal this application owns: the link it
    prints shown here - and opened, where it asks for a code back (the code taken in this window and typed into it); a
    device-code sign-in's code shown beside its link; where it opens the browser itself, that is let be. Either way the
    probe says when it is signed in, and the client is stopped then."""

    def __init__(self, provider: CliClientProvider) -> None:
        self.provider = provider
        self.state = LoginState.IDLE
        self.detail = ""
        self.authorization_url: Optional[str] = None
        self.user_code = ""
        self.awaiting_code = False
        self.started_at = time.monotonic()
        self._transport: Any = None
        self._output: "queue.Queue" = queue.Queue()
        self._buffer = ""
        self._seen: set = set()
        self._opened = False
        self._asked_at = 0
        self._open_browser = True
        self._typed = False
        self._chose = False
        self._quiet_since = time.monotonic()
        self._lock = threading.RLock()

    def _type_into(self, lowered: str) -> None:
        """Its interactive sign-in (`LOGIN_TYPED`): typed once it has drawn itself and gone quiet - or after a few
        seconds of nothing drawn; then its menu's first entry taken (`LOGIN_MENU_WORDS`)."""
        provider, transport = self.provider, self._transport
        if transport is None or not provider.LOGIN_TYPED:
            return
        now = time.monotonic()
        if not self._typed and ((self._buffer and now - self._quiet_since > 1.0) or now - self.started_at > 5.0):
            self._typed = True
            self._typed_at = len(lowered)
            try:
                transport.write(provider.LOGIN_TYPED + _enter(transport))
            except Exception:                      # pragma: no cover - it ended
                pass
            return
        if self._typed and not self._chose and any(
                word in lowered[getattr(self, "_typed_at", 0):] for word in provider.LOGIN_MENU_WORDS):
            self._chose = True
            try:
                transport.write(_enter(transport))
            except Exception:                      # pragma: no cover - it ended
                pass

    def start(self, open_browser: bool = True) -> Dict[str, Any]:
        provider = self.provider
        cli = provider.executable()
        if not cli:
            self.state, self.detail = LoginState.FAILED, (
                f"{provider.display_name}'s {provider.CLI_NAME} is not installed. Install it with: "
                f"{provider.install_command()}")
            return self.describe()
        if provider._probe(force=True).get("logged_in"):
            self.state, self.detail = LoginState.COMPLETED, "already signed in"
            return self.describe()
        self._open_browser = open_browser
        self.state, self.detail = LoginState.STARTING, f"starting {provider.CLI_NAME}'s sign-in"
        try:
            self._transport = terminal_transport(provider._base(cli) + list(provider.LOGIN_ARGS),
                                                 env=provider._env(), cwd=provider._folder())
        except Exception as exc:
            self.state, self.detail = LoginState.FAILED, f"could not start {provider.CLI_NAME}: {exc}"
            return self.describe()
        threading.Thread(target=self._transport.read_stream, args=(self._output,), daemon=True,
                         name=f"{provider.provider_id}-sign-in-reader").start()
        until = time.monotonic() + LINK_WAIT
        while time.monotonic() < until and self.authorization_url is None and self._transport.alive():
            self._read(0.3)
        if self.state == LoginState.STARTING:
            self.state = LoginState.AWAITING_AUTHORIZATION
            if not self.authorization_url:
                self.detail = (f"Finish the sign-in in the browser page {provider.CLI_NAME} opened. This window notices "
                               "by itself.")
        threading.Thread(target=self._watch, daemon=True, name=f"{provider.provider_id}-sign-in-watch").start()
        return self.describe()

    def _read(self, timeout: float) -> bool:
        try:
            chunk = self._output.get(timeout=timeout)
        except queue.Empty:
            self._type_into(_plain(self._buffer).lower())
            return True
        if chunk is None:
            return False
        self._buffer += chunk
        self._quiet_since = time.monotonic()
        text = _plain(self._buffer)
        lowered = text.lower()
        self._type_into(lowered)
        for found in URL_PATTERN.findall(text):
            url = found.rstrip(".,)")
            if url in self._seen:
                continue
            self._seen.add(url)
            with self._lock:
                self.authorization_url, self.awaiting_code, self._asked_at = url, False, len(text)
                self._opened = False
                if self.state in (LoginState.STARTING, LoginState.AWAITING_AUTHORIZATION):
                    self.detail = "Finish the sign-in in the browser page. This window notices by itself."
        # A DEVICE CODE beside the link ("user code: ABCD-1234"): shown, so the page it opens can be answered.
        code = re.search(r"(?:user code|device code|your code|enter (?:the )?code)\W{0,6}([A-Z0-9]{3,5}-?[A-Z0-9]{3,5})",
                         text, re.I)
        if code and not self.user_code:
            self.user_code = code.group(1)
            with self._lock:
                self.detail = f"Open the page and enter the code {self.user_code}. This window notices by itself."
            if self.authorization_url and self._open_browser and not self._opened:
                self._opened = True
                self._open(self.authorization_url)
            return True
        if self.authorization_url and not self.awaiting_code and not self.user_code and self.state in (
                LoginState.STARTING, LoginState.AWAITING_AUTHORIZATION) and any(
                word in lowered[max(0, self._asked_at - 400):] for word in _CODE_WORDS):
            with self._lock:
                self.awaiting_code = True
                self.detail = "Approve the sign-in in your browser, then paste the code it gives you below."
            if self._open_browser and not self._opened:
                self._opened = True
                self._open(self.authorization_url)
        return True

    @staticmethod
    def _open(url: str) -> None:
        try:
            webbrowser.open(url)
        except Exception:                          # pragma: no cover - no browser
            log.debug("could not open a browser for a sign-in", exc_info=True)

    def _watch(self) -> None:
        deadline = self.started_at + SESSION_SECONDS
        asked = time.monotonic()
        heard = 0
        done_words = self.provider._login_done_words()
        while time.monotonic() < deadline:
            with self._lock:
                if self.state in (LoginState.COMPLETED, LoginState.FAILED, LoginState.CANCELLED):
                    return
            self._read(0.3)
            ended = self._transport is None or not self._transport.alive()
            said = _plain(self._buffer[heard:]).lower()
            done = any(word in said for word in done_words)
            heard = len(self._buffer) if done else heard
            if done or time.monotonic() - asked >= PROBE_EVERY or (ended and self._output.empty()):
                asked = time.monotonic()
                if self.provider._probe(force=True).get("logged_in"):
                    with self._lock:
                        self.state, self.awaiting_code = LoginState.COMPLETED, False
                        self.detail = f"signed in through {self.provider.CLI_NAME}"
                    self._stop()
                    return
                if ended and self._output.empty():
                    with self._lock:
                        if self.state != LoginState.CANCELLED:
                            self.state = LoginState.FAILED
                            self.detail = (f"{self.provider.CLI_NAME} ended before it was signed in. "
                                           f"{_tail(self._buffer)}").strip()
                    return
        with self._lock:
            self.state, self.detail = LoginState.FAILED, "the sign-in was not finished in time; start it again"
        self._stop()

    def submit_code(self, code: str) -> Dict[str, Any]:
        code = (code or "").strip()
        with self._lock:
            if self.state == LoginState.COMPLETED:
                return self.describe()
            if not code:
                self.detail = "enter the code from your browser first"
                return self.describe()
            transport = self._transport
            if transport is None or not transport.alive():
                self.state, self.detail = LoginState.FAILED, "the sign-in is no longer running; start it again"
                return self.describe()
            self.state, self.detail, self.awaiting_code = LoginState.EXCHANGING, "completing the sign-in", False
            try:
                transport.write(code + _enter(transport))
            except Exception as exc:
                self.state, self.detail = LoginState.FAILED, f"could not give {self.provider.CLI_NAME} the code: {exc}"
                return self.describe()
        until = time.monotonic() + EXCHANGE_SECONDS
        while time.monotonic() < until:
            if self.state in (LoginState.COMPLETED, LoginState.FAILED, LoginState.CANCELLED):
                return self.describe()
            time.sleep(0.2)
        return self.describe()

    def _stop(self) -> None:
        with self._lock:
            transport, self._transport = self._transport, None
        if transport is not None:
            try:
                transport.stop()
            except Exception:                      # pragma: no cover - already gone
                pass

    def cancel(self) -> Dict[str, Any]:
        with self._lock:
            before = self.state
        self._stop()
        if before not in (LoginState.COMPLETED, LoginState.FAILED):
            self.state, self.detail = LoginState.CANCELLED, "the sign-in was cancelled"
        return self.describe()

    def describe(self) -> Dict[str, Any]:
        return {"state": self.state, "authorization_url": self.authorization_url, "detail": self.detail,
                "tool": self.provider.CLI_NAME, "account_note": self.provider.ACCOUNT_NOTE,
                "user_code": self.user_code,
                "awaiting_code": bool(self.awaiting_code and self.state == LoginState.AWAITING_AUTHORIZATION),
                "finished": self.state in (LoginState.COMPLETED, LoginState.FAILED, LoginState.CANCELLED)}


__all__ = ["CliClientProvider", "CliLogin", "translate", "openai_usage", "rank_small", "UNREACHABLE", "ARG_MOST"]
