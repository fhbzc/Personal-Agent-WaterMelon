"""ALIBABA'S QWEN CODE, `qwen`, AS A MODEL (the user, 2026-11-23: "另外国内的agent是不是也有cli/desktop (比如deepseek, kimi之类的)"
- "可以的，你这些都加上。要注意要有对应的小模型，token plan extraction, 基于token plan的限制等等").

What its official repo and docs said (github.com/QwenLM/qwen-code, release v0.28.4, and qwenlm.github.io/qwen-code-docs,
read 2026-11-23) - Apache-2.0, first built on Google's Gemini CLI v0.8.2 - and how each is used here:

- THE PROGRAM: `qwen`. Its standalone installer puts it in ~/.local/bin (QWEN_INSTALL_BIN_DIR) or, on Windows,
  %LOCALAPPDATA%\\qwen-code\\bin\\qwen.cmd (QWEN_INSTALL_ROOT); npm's in npm's own folder (`npm install -g
  @qwen-code/qwen-code@latest`, Node 22+). Never installed from here: Settings shows the official command to copy.
- ITS SIGN-IN: the free Qwen OAuth tier ended 2026-04-15 (its auth.md, and src/config/auth.ts). Today: a "Qwen Account
  with Subscription" (Plus / Pro of chat.qwen.ai) signed in by a device code through its interactive /auth - there is
  no `qwen auth` command any more - kept in ~/.qwen/subscription_credentials.json (the old OAuth's
  ~/.qwen/oauth_creds.json); or an API key - a Coding Plan key (sk-sp-..., https://coding.dashscope.aliyuncs.com/v1)
  or a Model Studio one - given here, kept in the Credential Manager and handed to it for each call as OPENAI_API_KEY
  and OPENAI_BASE_URL with --auth-type openai. Whether it is signed in: a key given here, its credential file there
  (never read), or an auth type its own settings.json names (`security.auth.selectedType`, only that key read). Log
  out: its credential files let go, as /logout does - it has no command for it.
- A CALL: `qwen -p <text> -o json` - a JSON array whose last element is the result ({type: "result", subtype,
  is_error, result, usage: {input_tokens, output_tokens, cache_read_input_tokens}, error: {message}};
  src/nonInteractive/types.ts). Its system prompt by --system-prompt (stdin carries the conversation, -p a short
  word: -p is "appended to input on stdin"). ITS OWN TOOLS: headless, its default approval mode denies the shell, edit
  and write tools by itself (src/config/config.ts); every tool it has is excluded too (--exclude-tools), and nothing
  is recorded (--chat-recording false). It runs in an empty folder of its own.
- ITS MODELS (src/core/config/models.ts): coder-model (its default), qwen3.7-max, qwen3.8-max (the subscription's);
  the Coding Plan's qwen3.7-plus and others (alibabacloud.com/help/en/model-studio/coding-plan). No headless listing
  command: its own list is its settings.json's modelProviders ids, and every model its answers name (`modelUsage`).
  Its small model: a "flash" one it lists, else a "plus".
- ITS PLAN: the Coding Plan's limits are requests - 6,000 per rolling 5 hours, 45,000 a week, 90,000 a month (Pro) -
  shown only in Alibaba's console; the subscription's are weekly credits. No usage command or API answers headless
  (/stats is interactive, and of the session): its limits are read from its own words when it meets one ("You've
  used up your weekly credits. Your credits are expected to reset in 2 days" - src/core/utils/subscription-quota.ts;
  "hour / week / month allocated quota exceeded" - the Coding Plan FAQ), which close its room till it resets.
- ITS DESKTOP APP, Qwen Code Desktop (releases/tag/desktop-latest; packages/desktop/README.md): a shell that bundles
  the qwen CLI and runs `qwen serve`; whether its sign-in is the CLI's ~/.qwen is not documented - Settings says so.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..base import ModelDescriptor, ModelRequest, ModelUsage
from .cli_client import ARG_MOST, CliClientProvider, rank_small

PROVIDER_ID = "qwen_code"
CLI_NAME = "qwen"
DOCS_URL = "https://qwenlm.github.io/qwen-code-docs/en/users/quickstart/"
_ASSETS = "https://qwen-code-assets.oss-cn-hangzhou.aliyuncs.com/installation"
#: THE OFFICIAL ONE-LINE INSTALL, to copy - never run from here.
INSTALL = {"windows": f"irm {_ASSETS}/install-qwen-standalone.ps1 | iex",
           "posix": f"curl -fsSL {_ASSETS}/install-qwen-standalone.sh | bash"}
#: Where an API key given here is sent: a Coding Plan key (sk-sp-) to its own address, any other to Model Studio's.
CODING_PLAN_URL = "https://coding.dashscope.aliyuncs.com/v1"
MODEL_STUDIO_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

MODELS: List[ModelDescriptor] = [
    ModelDescriptor("default", "Qwen Code default model"),
    ModelDescriptor("coder-model", "Qwen coder-model"),
    ModelDescriptor("qwen3.8-max", "Qwen3.8 Max"),
    ModelDescriptor("qwen3.7-max", "Qwen3.7 Max"),
    ModelDescriptor("qwen3.7-plus", "Qwen3.7 Plus"),
]
FAST_WORDS = ("flash", "turbo", "lite", "mini", "plus")
#: Every tool it has (its docs' names) excluded from a call of the agent's: the agent's tools are offered as text.
OWN_TOOLS = ("run_shell_command", "write_file", "edit", "read_file", "read_many_files", "grep_search", "glob",
             "list_directory", "web_fetch", "web_search", "notebook_edit", "task", "skill", "save_memory",
             "todo_write", "monitor")


def qwen_home() -> Path:
    return Path(os.environ.get("QWEN_HOME") or Path.home() / ".qwen")


def parse_result(output: str) -> Dict[str, Any]:
    """Its `-o json` array's result element (or, as stream-json, its "result" line) - {} when there is none."""
    text = str(output or "").strip()
    found: Any = None
    try:
        found = json.loads(text) if text else None
    except ValueError:
        found = None
    events = found if isinstance(found, list) else [found] if isinstance(found, dict) else []
    if not events:
        for line in text.splitlines():
            try:
                one = json.loads(line)
            except ValueError:
                continue
            if isinstance(one, dict):
                events.append(one)
    result: Dict[str, Any] = {}
    models: List[str] = []
    for event in events:
        if not isinstance(event, dict):
            continue
        if event.get("type") == "result":
            result = dict(event)
        message = event.get("message") if isinstance(event.get("message"), dict) else {}
        for name in [event.get("model"), message.get("model")]:
            if isinstance(name, str) and name and name not in models:
                models.append(name)
    for name in (result.get("modelUsage") or {}) if isinstance(result.get("modelUsage"), dict) else {}:
        if name not in models:
            models.append(str(name))
    if result:
        result["_models"] = models
    return result


def usage_of(raw: Any) -> ModelUsage:
    """Its usage: input_tokens (what it read from the cache, cache_read_input_tokens, taken as inside it - as Gemini's
    prompt count holds it - where it fits), output_tokens."""
    raw = raw if isinstance(raw, dict) else {}

    def number(key: str) -> int:
        try:
            return max(0, int(raw.get(key) or 0))
        except (TypeError, ValueError):
            return 0
    given, cache = number("input_tokens"), number("cache_read_input_tokens")
    cached = min(given, cache)
    return ModelUsage(input_tokens=given - cached, output_tokens=number("output_tokens"), cached_input_tokens=cached,
                      cache_written_tokens=number("cache_creation_input_tokens"))


class QwenCodeProvider(CliClientProvider):
    provider_id = PROVIDER_ID
    display_name = "Qwen Code"
    CLI_NAME = CLI_NAME
    DOCS_URL = DOCS_URL
    INSTALL = INSTALL
    MODELS = MODELS
    #: Its sign-in is its interactive /auth: typed, and its first entry - "Qwen Account with Subscription" - taken.
    LOGIN_ARGS = ()
    LOGIN_TYPED = "/auth"
    LOGIN_MENU_WORDS = ("qwen account", "subscription", "coding plan", "modelstudio")
    LOGOUT_ARGS = ()
    KEY_ENV = ()
    KEY_PAGE = "https://bailian.console.aliyun.com/"
    #: Its own words (src/config/auth.ts, validateNonInterActiveAuth.ts, subscription-errors.ts; the Coding Plan FAQ).
    AUTH_EXTRA = ("/auth", "no auth type is selected", "credentials are no longer valid", "credentials expired",
                  "invalid access token", "invalid api-key", "incorrect api key")
    LIMIT_EXTRA = ("used up your", "allocated quota exceeded", "credits are expected to reset", "waiting for api capacity")
    ACCOUNT_NOTE = ("Signs in to your Qwen account (a Plus or Pro subscription of chat.qwen.ai) through Qwen Code's own "
                    "/auth - a code to approve in your browser. The sign-in is kept by qwen in ~/.qwen. Or give a "
                    "Coding Plan or Model Studio API key.")

    def cli_places(self) -> List[str]:
        if sys.platform.startswith("win"):
            local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
            root = os.environ.get("QWEN_INSTALL_ROOT") or str(Path(local) / "qwen-code")
            bin_dir = os.environ.get("QWEN_INSTALL_BIN_DIR") or str(Path(root) / "bin")
            return [str(Path(bin_dir) / "qwen.cmd")]
        bin_dir = os.environ.get("QWEN_INSTALL_BIN_DIR") or str(
            Path(os.environ.get("QWEN_INSTALL_ROOT") or Path.home() / ".local") / "bin")
        return [str(Path(bin_dir) / "qwen")]

    def desktop_places(self) -> List[str]:
        """WHERE QWEN CODE DESKTOP IS PUT - not documented; where its installer (Tauri) puts an app by its name."""
        if sys.platform.startswith("win"):
            local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
            program_files = os.environ.get("ProgramFiles") or r"C:\Program Files"
            return [str(Path(root) / folder / exe) for root in (Path(local), Path(local) / "Programs",
                                                                 Path(program_files))
                    for folder in ("Qwen Code", "QwenCode", "qwen-code-desktop")
                    for exe in ("Qwen Code.exe", "QwenCode.exe", "qwen-code-desktop.exe")]
        if sys.platform == "darwin":
            return ["/Applications/Qwen*Code*.app", str(Path.home() / "Applications" / "Qwen*Code*.app")]
        return []

    def desktop_app(self) -> Dict[str, Any]:
        path = self._found_in(self.desktop_places())
        return {"found": bool(path), "name": "Qwen Code Desktop", "path": path, "shares_sign_in": False,
                "note": "It runs its own bundled qwen; whether its sign-in is the CLI's ~/.qwen is not documented."}

    def credential_files(self) -> List[Path]:
        home = qwen_home()
        return [home / "subscription_credentials.json", home / "oauth_creds.json"]

    def _settings_auth(self) -> str:
        """The auth type its own settings.json names - only that one key read of it."""
        try:
            said = json.loads((qwen_home() / "settings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ""
        auth = ((said.get("security") or {}).get("auth") or {}) if isinstance(said, dict) else {}
        return str(auth.get("selectedType") or "") if isinstance(auth, dict) else ""

    def _signed_in(self, cli: str) -> Dict[str, Any]:
        said = super()._signed_in(cli)
        if said.get("logged_in"):
            return said
        chosen = self._settings_auth()
        if chosen and chosen != "qwen-oauth":
            # An API key, or a provider, set up in its own settings - its own to use.
            return {"logged_in": True, "detail": f"its settings choose {chosen}", "how": "account"}
        return said

    def _key_env(self, key: str) -> Dict[str, str]:
        return {"OPENAI_API_KEY": key,
                "OPENAI_BASE_URL": CODING_PLAN_URL if key.startswith("sk-sp-") else MODEL_STUDIO_URL}

    # -- its models --------------------------------------------------------------------------------------------------
    def own_models(self) -> List[ModelDescriptor]:
        """Its settings.json's modelProviders ids - names only - and the models its answers named."""
        out: List[ModelDescriptor] = []
        try:
            said = json.loads((qwen_home() / "settings.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            said = {}
        providers = said.get("modelProviders") if isinstance(said, dict) else None
        for entries in (providers.values() if isinstance(providers, dict) else []):
            for one in entries if isinstance(entries, list) else []:
                if isinstance(one, dict) and one.get("id"):
                    out.append(ModelDescriptor(str(one["id"]), str(one.get("name") or one["id"])))
        for name in getattr(self, "_seen_models", []):
            out.append(ModelDescriptor(name, name))
        seen, kept = set(), []
        for one in out:
            if one.id not in seen:
                seen.add(one.id)
                kept.append(one)
        return kept

    def small_model_for(self, model_id: str) -> str:
        """ITS SMALL MODEL, PICKED FROM WHAT IT LISTS (the user, 2026-11-23: "要注意要有对应的小模型"): a "flash" one, else a
        "plus" - of the same family and version where it has one. Nothing listed by it yet: the model itself."""
        listed = self.listed_by_it()
        lowered = str(model_id or "").lower()
        if not listed or any(word in lowered for word in FAST_WORDS[:-1]):
            return model_id
        return rank_small([one for one in listed if one != model_id], model_id, FAST_WORDS) or model_id

    # -- a call ------------------------------------------------------------------------------------------------------
    def _command(self, cli: str, request: ModelRequest, model: str) -> Tuple[List[str], Optional[str], str]:
        system = self._system(request)
        apart = bool(system) and len(system) <= ARG_MOST
        conversation = self._prompt(request, with_system=not apart)
        flags: List[str] = ["-o", "json", "--approval-mode", "default", "--chat-recording", "false"]
        for tool in OWN_TOOLS:
            flags += ["--exclude-tools", tool]
        if apart:
            flags += ["--system-prompt", system]
        if model and model != "default":
            flags += ["-m", model]
        if self.credentials is not None and self.credentials.get(self._key_name):
            flags += ["--auth-type", "openai"]
        return (self._base(cli) + ["-p", "Answer as the Assistant.", *flags], conversation,
                (f"[system prompt]\n{system}\n\n" if apart else "") + conversation)

    def _parse(self, done: subprocess.CompletedProcess) -> Tuple[str, ModelUsage, str]:
        result = parse_result(done.stdout or "")
        names = [one for one in result.get("_models") or [] if one]
        known = list(getattr(self, "_seen_models", []))
        new = [one for one in names if one not in known]
        if new:
            # A model its answer named, kept in its list - the picker's and the small model's.
            self._seen_models = known + new
            self._keep_models(self.own_models())
        if not result:
            return "", ModelUsage(), (done.stderr or "").strip() or (done.stdout or "").strip()
        if result.get("is_error") or str(result.get("subtype") or "success") != "success":
            error = result.get("error") if isinstance(result.get("error"), dict) else {}
            return "", ModelUsage(), str(error.get("message") or result.get("result") or
                                         (done.stderr or "").strip() or "Unknown error")
        return str(result.get("result") or ""), usage_of(result.get("usage")), ""

    # -- its plan ----------------------------------------------------------------------------------------------------
    def read_plan(self) -> Dict[str, Any]:
        """NOTHING TO READ HEADLESS (the user, 2026-11-23: "token plan extraction"): its usage is shown only in
        Alibaba's console and in its interactive /stats - its limits come from its own words when it meets one."""
        return {"windows": {}, "credits": "", "read": False,
                "how": "no usage command or API answers headless: its limits are read from its errors"}

    def _read_plan_later(self, force: bool = False) -> None:
        """Nothing to read after a call."""

    def plan_note(self) -> str:
        return ("no usage is readable headless (Alibaba's console and its interactive /stats only); a limit it meets - "
                "the 5-hour, weekly or monthly quota, or the subscription's weekly credits - closes its room till it "
                "resets")

    def capability_model(self) -> Dict[str, Any]:
        model = super().capability_model()
        model["note"] = ("Answers come from Alibaba's Qwen Code CLI with its own sign-in or an API key given here, in "
                         "an empty folder of its own, with none of its own tools.")
        return model


__all__ = ["QwenCodeProvider", "parse_result", "usage_of", "qwen_home", "INSTALL", "DOCS_URL", "MODELS"]
