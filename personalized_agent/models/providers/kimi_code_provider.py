"""MOONSHOT'S KIMI CODE CLI, `kimi`, AS A MODEL (the user, 2026-11-23: "另外国内的agent是不是也有cli/desktop (比如deepseek, kimi
之类的)" - "可以的，你这些都加上。要注意要有对应的小模型，token plan extraction, 基于token plan的限制等等").

What its official docs and source said (2026-11-23), and how each is used here:

- THE PROGRAM (github.com/MoonshotAI/kimi-code - the TypeScript CLI that replaced the archived Python MoonshotAI/kimi-cli;
  moonshotai.github.io/kimi-code/en/guides/getting-started): `kimi`; its install script puts it in ~/.kimi-code/bin
  (%USERPROFILE%\\.kimi-code\\bin\\kimi.exe on Windows; KIMI_INSTALL_DIR moves it); npm's puts it in npm's own folder.
  Never installed from here: Settings shows the official one-line command to copy (`INSTALL`). On Windows it needs Git
  for Windows (its shell is Git Bash).
- ITS DATA (configuration/data-locations): ~/.kimi-code (KIMI_CODE_HOME moves it); its sign-in a file,
  credentials/kimi-code.json - looked at for being there, never read (`credential_files`).
- SIGN-IN: `kimi login` - an OAuth device-code sign-in, no TUI, exit 0 once signed in (reference/kimi-command): its
  link and code shown here, the browser opened at its link (`CliLogin`). No `kimi logout` exists (only the TUI's
  /logout picker): Log out lets go of credentials/kimi-code.json, as that does. A Kimi Platform API key is not handed
  to it (it reads keys from its config only, never its environment - configuration/providers): such a key goes to the
  "Moonshot (Kimi)" API instead (openai_compatible.py).
- A CALL: `kimi -p <prompt> --output-format stream-json` - one JSON line per message (src/cli/prompt-render.ts
  PromptJsonWriter): {"role": "assistant", "content", "tool_calls"}; the answer is the last assistant line with content
  and no tool call. No system-prompt flag: the system text is the body of an agent file of this call's own
  (`--agent-file`, customization/agents - the body replaces its system prompt), whose `tools: []` gives it none of its
  own: print mode runs its tools without asking, and --plan is refused with -p. Its lines say no usage: the tokens are
  estimated from the words (about four characters a token), as said in the debugger's copy.
- ITS MODELS (kimi-code/models): k3.1-pro, k3.1-pro-highspeed, k3, k3-256k, kimi-for-coding, kimi-for-coding-highspeed
  - in the CLI as "kimi-code/<id>" (configuration/config-files). Its own list: the [models.<alias>] tables of its
  config.toml (`own_models`, read only when Refresh models is pressed). Its small model: a "highspeed" one it lists.
- ITS PLAN (kimi-code/membership, error-reference): a rolling 5-hour window and a monthly total (a weekly one on the
  legacy plans), shown by the TUI's /usage and at kimi.com/code/console. Its usage endpoint (GET .../coding/v1/usages,
  packages/oauth/src/managed-usage.ts) takes its OAuth token, which this application does not read: so its windows are
  read from `kimi -p /usage` where the CLI answers it headless (`read_plan`, on Refresh models only - not documented
  for print mode), and its 429s ("You've reached your 5-hour usage limit", "... weekly (7-day) usage limit") close its
  room till it resets.
- ITS DESKTOP APP, Kimi Code Desktop (kimi.com/news/kimi-code-desktop): found where it is put; whether it shares the
  CLI's sign-in is not documented - Settings says so.
"""

from __future__ import annotations

import os

import subprocess
import sys
import tempfile
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..base import AuthMethod, AuthMethodInfo, ModelDescriptor, ModelRequest, ModelUsage
from .cli_client import ARG_MOST, CliClientProvider

PROVIDER_ID = "kimi_code"
CLI_NAME = "kimi"
DOCS_URL = "https://moonshotai.github.io/kimi-code/en/guides/getting-started"
#: THE OFFICIAL ONE-LINE INSTALL, to copy - never run from here.
INSTALL = {"windows": "irm https://code.kimi.com/kimi-code/install.ps1 | iex",
           "posix": "curl -fsSL https://code.kimi.com/kimi-code/install.sh | bash"}

#: The picker's last resort, before it has listed its own: the docs' six (kimi.com/code/docs/en/kimi-code/models).
MODELS: List[ModelDescriptor] = [
    ModelDescriptor("default", "Kimi Code default model"),
    ModelDescriptor("kimi-code/k3.1-pro", "K3.1 Pro"),
    ModelDescriptor("kimi-code/k3.1-pro-highspeed", "K3.1 Pro Highspeed"),
    ModelDescriptor("kimi-code/k3", "K3"),
    ModelDescriptor("kimi-code/k3-256k", "K3 (256K)"),
    ModelDescriptor("kimi-code/kimi-for-coding", "K2.8 Preview"),
    ModelDescriptor("kimi-code/kimi-for-coding-highspeed", "K2.7 Code Highspeed"),
]
#: Its fast models' names, in order of preference (`small_model_for`).
FAST_WORDS = ("highspeed", "turbo", "flash", "lite", "mini")


def kimi_home() -> Path:
    return Path(os.environ.get("KIMI_CODE_HOME") or Path.home() / ".kimi-code")


def parse_stream(output: str) -> Tuple[str, str]:
    """Its stream-json lines: (the answer - the last assistant line with content and no tool call -, an error said)."""
    answer, error = "", ""
    for line in str(output or "").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("role") == "assistant" and isinstance(event.get("content"), str) and event["content"].strip() \
                and not event.get("tool_calls"):
            answer = event["content"]
        elif event.get("type") == "error":
            error = " ".join(str(event.get(key) or "") for key in ("code", "message")).strip()
    return answer, error


def estimate_tokens(text: str) -> int:
    """About four characters a token - its lines say no usage."""
    return (len(str(text or "")) + 3) // 4


class KimiCodeProvider(CliClientProvider):
    provider_id = PROVIDER_ID
    display_name = "Kimi Code CLI"
    CLI_NAME = CLI_NAME
    DOCS_URL = DOCS_URL
    INSTALL = INSTALL
    MODELS = MODELS
    LOGIN_ARGS = ("login",)
    LOGOUT_ARGS = ()
    KEY_PAGE = ""
    #: Its own words (src/cli/run-prompt.ts, oauth-manager.ts; kimi-code/error-reference).
    AUTH_EXTRA = ("/login", "no token for", "re-login required", "invalid authentication", "appears to be invalid",
                  "no model configured")
    LIMIT_EXTRA = ("usage limit", "concurrent request limit", "too many requests", "engine is currently overloaded")
    ACCOUNT_NOTE = ("Signs in to your Kimi account for Kimi Code with `kimi login` - a code to enter on a page of "
                    "kimi.com. The sign-in is kept by kimi in ~/.kimi-code/credentials.")

    def cli_places(self) -> List[str]:
        name = "kimi.exe" if sys.platform.startswith("win") else "kimi"
        places = [str(Path(os.environ["KIMI_INSTALL_DIR"]) / "bin" / name)] if os.environ.get("KIMI_INSTALL_DIR") else []
        return places + [str(Path.home() / ".kimi-code" / "bin" / name)]

    def desktop_places(self) -> List[str]:
        """WHERE KIMI CODE DESKTOP IS PUT - its installers are KimiCode-win-x64.exe and KimiCode-mac-*.dmg
        (kimi.com/code/docs/kimi-code-desktop/help); the folder names are not documented: looked for by its name."""
        if sys.platform.startswith("win"):
            local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
            program_files = os.environ.get("ProgramFiles") or r"C:\Program Files"
            return [str(Path(root) / folder / exe) for root in (Path(local) / "Programs", Path(program_files))
                    for folder in ("KimiCode", "Kimi Code", "kimi-code") for exe in ("KimiCode.exe", "Kimi Code.exe")]
        if sys.platform == "darwin":
            return ["/Applications/Kimi*Code*.app", str(Path.home() / "Applications" / "Kimi*Code*.app")]
        return []

    def desktop_app(self) -> Dict[str, Any]:
        path = self._found_in(self.desktop_places())
        return {"found": bool(path), "name": "Kimi Code Desktop", "path": path, "shares_sign_in": False,
                "note": "Whether it shares its sign-in with the kimi CLI is not documented."}

    def credential_files(self) -> List[Path]:
        return [kimi_home() / "credentials" / "kimi-code.json"]

    def get_auth_methods(self) -> List[AuthMethod]:
        return [AuthMethod.ACCOUNT_LOGIN]

    def describe_auth_methods(self) -> List[AuthMethodInfo]:
        return [one for one in super().describe_auth_methods() if one.method is AuthMethod.ACCOUNT_LOGIN]

    def _key_env(self, key: str) -> Dict[str, str]:
        return {}                                  # it takes no key from its environment

    # -- its models --------------------------------------------------------------------------------------------------
    def own_models(self) -> List[ModelDescriptor]:
        """The [models.<alias>] tables of its config.toml - names, never its credentials."""
        try:
            import tomllib
        except ImportError:                        # pragma: no cover - Python 3.10
            return []
        try:
            with open(kimi_home() / "config.toml", "rb") as handle:
                said = tomllib.load(handle)
        except (OSError, ValueError):
            return []
        tables = said.get("models") if isinstance(said.get("models"), dict) else {}
        out = []
        for alias, one in tables.items():
            name = str((one or {}).get("display_name") or (one or {}).get("name") or alias) if isinstance(one, dict) \
                else str(alias)
            out.append(ModelDescriptor(str(alias), name))
        return out

    def small_model_for(self, model_id: str) -> str:
        """ITS SMALL MODEL, PICKED FROM WHAT IT LISTS (the user, 2026-11-23: "要注意要有对应的小模型"): a "highspeed" one of
        the same family where there is one. Nothing listed by it yet - never a name written here: the model itself."""
        from .cli_client import rank_small
        listed = self.listed_by_it()
        if not listed or any(word in str(model_id or "").lower() for word in FAST_WORDS):
            return model_id
        return rank_small(listed, model_id, FAST_WORDS) or model_id

    # -- a call ------------------------------------------------------------------------------------------------------
    def _agent_file(self, system: str) -> str:
        """THIS CALL'S AGENT FILE (customization/agents): its body the system prompt; `tools: []` - none of its own."""
        folder = Path(self._folder()).parent / "agents"
        folder.mkdir(parents=True, exist_ok=True)
        handle, path = tempfile.mkstemp(prefix="answer-", suffix=".md", dir=str(folder))
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write("---\nname: pa-answer\ndescription: Answers what it is asked, with no tools of its own.\n"
                      "tools: []\n---\n" + (system or "Answer as you are asked.") + "\n")
        return path

    def _command(self, cli: str, request: ModelRequest, model: str) -> Tuple[List[str], Optional[str], str]:
        conversation = self._prompt(request, with_system=False)
        system = self._system(request)
        if len(conversation) > ARG_MOST:
            # Longer than a command line holds: the conversation in the agent file too, after the instructions.
            system = f"{system}\n\nThe conversation so far:\n\n{conversation}".strip()
            conversation = "Answer the conversation in your instructions, as the Assistant."
        agent = self._agent_file(system)
        self._last_agent = agent
        self._last_sent = system + "\n\n" + conversation
        flags = ["--model", model] if model and model != "default" else []
        return (self._base(cli) + ["-p", conversation, "--output-format", "stream-json", "--agent-file", agent,
                                   *flags], None, f"[agent file]\n{system}\n\n[prompt]\n{conversation}")

    def _parse(self, done: subprocess.CompletedProcess) -> Tuple[str, ModelUsage, str]:
        agent = getattr(self, "_last_agent", "")
        if agent:
            try:
                os.unlink(agent)
            except OSError:
                pass
        text, error = parse_stream(done.stdout or "")
        if done.returncode != 0 or (error and not text):
            return "", ModelUsage(), error or (done.stderr or "").strip() or (done.stdout or "").strip()
        usage = ModelUsage(input_tokens=estimate_tokens(getattr(self, "_last_sent", "")),
                           output_tokens=estimate_tokens(text))
        return text, usage, ""

    # -- its plan ----------------------------------------------------------------------------------------------------
    def read_plan(self) -> Dict[str, Any]:
        """ITS PLAN, WHERE IT ANSWERS HEADLESS (the user, 2026-11-23: "token plan extraction"): `kimi -p /usage` - its
        TUI's /usage ("token usage, context consumption, and quota information") is not documented for print mode; read
        by its words (antigravity_provider.parse_usage_report: "5-hour ... 42% used ... resets in 2h"), its 5-hour and
        weekly windows told to the room kept for it. Asked only when Refresh models is pressed, never after each call."""
        from .. import usage_budget
        from .antigravity_provider import parse_usage_report
        cli = self.executable()
        if not cli:
            return {"windows": {}, "credits": "", "read": False, "how": "kimi is not installed"}
        try:
            done = self._run(cli, ["-p", "/usage", "--output-format", "stream-json"])
        except (OSError, subprocess.SubprocessError) as exc:
            return {"windows": {}, "credits": "", "read": False, "how": str(exc)[:200]}
        text, _error = parse_stream(done.stdout or "")
        windows, credits = parse_usage_report(text or done.stdout or "")
        if windows:
            usage_budget.seen_windows(PROVIDER_ID, windows, credits=credits)
        return {"windows": windows, "credits": credits, "read": bool(windows), "how": "kimi -p /usage"}

    def _read_plan_later(self, force: bool = False) -> None:
        """Never after a call: /usage may be a call itself. A limit it meets closes its room by its own words."""

    def plan_note(self) -> str:
        return ("its 5-hour and weekly windows from `kimi -p /usage` on Refresh models, where it answers; a limit it "
                "meets closes its room till it resets")

    def capability_model(self) -> Dict[str, Any]:
        model = super().capability_model()
        model["note"] = ("Answers come from Moonshot's Kimi Code CLI with its own sign-in, in an empty folder of its "
                         "own, with no tools of its own. A Kimi Platform API key goes to the Moonshot (Kimi) API.")
        return model


__all__ = ["KimiCodeProvider", "parse_stream", "kimi_home", "INSTALL", "DOCS_URL", "MODELS"]
