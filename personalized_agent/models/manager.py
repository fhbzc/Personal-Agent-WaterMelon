"""Model management (sections 70-97).

Responsibilities:

* map subsystem roles (primary, heartbeat, data heartbeat, scheduled task) to a
  provider and model, honouring optional overrides;
* expose one normalized availability verdict to every caller;
* emit ``model.*`` events on state transitions, including recovery;
* never silently substitute a provider (section 94/95).
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from ..common.observability.tracing import NullTracer
from .prices import cache_write_times, estimate
from .base import (
    AvailabilityState,
    CredentialState,
    FailureClass,
    ModelAvailability,
    ModelInvocationError,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    PLAN_STATES,
)

log = logging.getLogger(__name__)

ROLES = ("primary", "heartbeat", "scheduled_task")

#: The application's own stand-in (providers/offline_provider.py): no model of the list - it answers only while none is
#: on it, saying there is none.
OFFLINE, OFFLINE_MODEL = "offline", "offline-1"

_ROLE_OVERRIDE_KEYS = {
    "heartbeat": "heartbeat_model_override",
    "scheduled_task": "scheduled_task_model_override",
    "fast_reply": "chat_fast_model",
}

#: The quick reply in Chat (agent/two_speed.py), and the judgment system's look (heartbeat/judgment) - THE SMALL
#: MODEL - left unset: EACH MODEL ON THE LIST AS ITS PROVIDER'S WEAKER ONE (SMALL_MODELS), at the least effort it
#: takes (the user, 2026-11-17: "小模型的default改成对应版本的弱模型的low effort 模式（比如haiku)"; 2026-11-11 it
#: was the chat's own model); a provider with none known, its own model. Another is the user's choice
#: (chat_fast_model).
SMALL_MODELS = {"anthropic": "claude-haiku-5-5", "claude_code": "claude-haiku-5-5"}


def small_model_of(provider_id: str, model_id: str) -> str:
    """A model's weaker one, of its own provider and generation: Claude - Haiku; a GPT subscription (Codex; the user,
    2026-11-17: "如果用gpt subscription, 对应的小模型也要设置") - per learn.chatgpt.com/docs/models that day, GPT-6.1's
    Terra ("a fast, efficient model"), GPT-5.6's Luna, and GPT-6's Luna ("our most efficient model ... high-volume
    tasks") for the rest and for Codex's own default; any other, itself."""
    if provider_id in SMALL_MODELS:
        return SMALL_MODELS[provider_id]
    if provider_id == "codex":
        model = str(model_id or "").lower()
        if model.startswith("gpt-6.1"):
            return "gpt-6.1-terra"
        if model.startswith("gpt-5.6"):
            return "gpt-5.6-luna"
        return "gpt-6-luna"
    return model_id

#: What a usage limit says, for a provider that files it as a rate limit
#: (Claude Code's session limit): it does not pass in seconds, so the next
#: model on the list answers meanwhile.
_USAGE_LIMIT_WORDS = ("usage limit", "session limit", "weekly limit", "limit reached",
                      "hit your limit", "resets")


def switches(availability: ModelAvailability) -> bool:
    """Whether a model that failed so hands the call to the NEXT ON THE LIST:
    what only the user can mend - a sign-in, a key, credit, a model not
    offered, a client not installed - and a usage limit. Not a timeout or a
    busy moment: that call is tried again, not passed on."""
    if availability.requires_user_action():
        return True
    if availability.state is AvailabilityState.QUOTA_EXHAUSTED:
        return True
    reason = str(availability.reason or "").lower()
    return (availability.state is AvailabilityState.RATE_LIMITED
            and any(word in reason for word in _USAGE_LIMIT_WORDS))


def _is_limit(availability: ModelAvailability) -> bool:
    """A usage limit or spent quota - not a sign-in, a key or a client missing (those are the user's to mend, said so)."""
    if availability.state is AvailabilityState.QUOTA_EXHAUSTED:
        return True
    reason = str(availability.reason or "").lower()
    return availability.state is AvailabilityState.RATE_LIMITED and any(word in reason for word in _USAGE_LIMIT_WORDS)


_STATE_EVENTS = {
    AvailabilityState.AVAILABLE: "model.available",
    AvailabilityState.AUTHENTICATION_REQUIRED: "model.authentication_required",
    AvailabilityState.CREDENTIAL_INVALID: "model.authentication_failed",
    AvailabilityState.QUOTA_EXHAUSTED: "model.quota_exhausted",
    AvailabilityState.SUBSCRIPTION_REQUIRED: "model.subscription_required",
    AvailabilityState.RATE_LIMITED: "model.rate_limited",
    AvailabilityState.MODEL_UNAVAILABLE: "model.unavailable",
    AvailabilityState.PROVIDER_UNAVAILABLE: "model.unavailable",
    AvailabilityState.NETWORK_UNAVAILABLE: "model.unavailable",
    AvailabilityState.PERMISSION_DENIED: "model.unavailable",
    AvailabilityState.UNKNOWN_ERROR: "model.unavailable",
}


@dataclass
class ResolvedModel:
    role: str
    provider_id: str
    model_id: str
    is_override: bool

    @property
    def label(self) -> str:
        return f"{self.provider_id}/{self.model_id}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "role": self.role,
            "provider": self.provider_id,
            "model": self.model_id,
            "is_override": self.is_override,
            "label": self.label,
        }


#: CLIENTS THAT READ BY THEMSELVES, WHERE NOTHING CONFINES THEM. Codex runs
#: its own commands in its own sandbox, which keeps it from writing and NOT
#: from reading - so the folders a run may not read (another way's, another
#: try's) are open to it. Claude Code is told every place it may not read
#: (`ModelRequest.native_read`); a model reached by its API reads nothing
#: but what it is sent. Until Codex runs inside the run's own isolation, a
#: call whose reading must stay sealed is not given to it - unless the
#: installed Codex is found confined to the agent's own tools, as the agent
#: starts it: its own tools off, and none left that it can read with
#: (`CodexProvider.confined`, asked once per program and version).
#: GOOGLE ANTIGRAVITY'S agy (the user, 2026-11-23) reads with its own file tools wherever its default mode lets it -
#: nothing here can tell where that stops - so it is never given such a call either. Its work sessions (the user,
#: 2026-11-24) keep it here: what bounds its reading are settings of the user's own that no call can override
#: (`AntigravityProvider.confined` says which).
#: KIMI CODE AND QWEN CODE (the user, 2026-11-23): their own tools are taken away by name (an agent file's `tools: []`,
#: --exclude-tools) - a name a later version adds would stay on - so never such a call either.
READS_UNCONFINED = frozenset({"codex", "antigravity", "kimi_code", "qwen_code"})


class ModelUnavailable(Exception):
    def __init__(self, resolved: ResolvedModel, availability: ModelAvailability) -> None:
        super().__init__(f"{resolved.label}: {availability.reason or availability.state.value}")
        self.resolved = resolved
        self.availability = availability


class CallCancelled(ModelUnavailable):
    """CALLED OFF BY WHOEVER ASKED (`ModelRequest.cancelled` - the chat's full agent when the quick voice answered alone,
    the user, 2026-11-22: "快慢两个同时开始"): not the model failing - nothing is marked against it, and the call is never
    passed down the list."""


def _called_off(request: Any) -> bool:
    """Whether the call's caller has called it off."""
    cancelled = getattr(request, "cancelled", None)
    try:
        return bool(callable(cancelled) and cancelled())
    except Exception:                    # pragma: no cover - a caller's question
        return False


class ModelManager:
    ROLE_CONNECTIONS = {
        "primary": "agent_core->model_provider",
        "heartbeat": "heartbeat->model_provider",
        "scheduled_task": "scheduler->model_provider",
    }

    def __init__(self, config: Any, credentials: Any, bus: Any = None,
                 observability: Any = None, availability_ttl: float = 60.0,
                 tracer: Any = None) -> None:
        self.config = config
        self.tracer = tracer or NullTracer()
        self.credentials = credentials
        self.bus = bus
        self.observability = observability
        self.availability_ttl = availability_ttl
        self._lock = threading.RLock()
        self._providers: Dict[str, ModelProvider] = {}
        self._availability: Dict[str, Tuple[float, ModelAvailability]] = {}
        self._last_state: Dict[str, AvailabilityState] = {}
        #: The model that last answered each role - on the list, the first
        #: that worked.
        self.answered: Dict[str, str] = {}
        #: NO SUBSCRIPTION, KEPT TILL IT ANSWERS (the user, 2026-11-22): each model's last refusal for its plan
        #: (PLAN_STATES) - (when, the refusal) - for the side panel's line (/api/models/attention); gone once it answers.
        self.plan_refused: Dict[str, Tuple[float, ModelAvailability]] = {}
        #: Every call kept for testing, in a build with the Debugger (models/call_history.py; the
        #: user, 2026-11-11): set by the application; None keeps nothing.
        self.history: Any = None
        #: EACH CALL'S CACHE AND COST, in the Debugger's mode (models/call_cache.py; the user, 2026-11-24: "所有prompt
        #: 调用在debugger模式运行的情况下都记录cache cost, 真实cost, 是否hit cache之类"): set by the application; None
        #: records nothing.
        self.call_cache: Any = None
        #: THE CHAT TURNS IN FLIGHT, which what is not foreground waits for (`invoke`; the user, 2026-11-24).
        from .usage_budget import ChatFirst
        self.chat_first = ChatFirst()
        self._register_defaults()
        # A stored provider/model pair that cannot work is repaired here rather
        # than at every use: it outlives the edit that created it (section 82).
        try:
            self.reconcile_primary()
        except Exception:                          # pragma: no cover - defensive
            log.debug("could not reconcile the primary model", exc_info=True)

    # -- registry -----------------------------------------------------------
    def _register_defaults(self) -> None:
        from .providers.anthropic_provider import AnthropicProvider
        from .providers.claude_code_provider import ClaudeCodeProvider, ClaudeDesktopProvider
        from .providers.codex_provider import CodexProvider
        from .providers.offline_provider import OfflineProvider

        self.register(OfflineProvider(self.credentials))
        self.register(AnthropicProvider(self.credentials))
        # Section 76.1: a licensed client already on the machine can answer,
        # which is how a subscription is used without borrowing its credential.
        self.register(ClaudeCodeProvider(self.credentials, settings=self.config))
        self.register(ClaudeDesktopProvider(self.credentials, settings=self.config))
        self._desktop_chosen_before()
        self._claude_models_by_name()
        self.register(CodexProvider(self.credentials,
                                    data_dir=getattr(self.config, "data_dir", None)))
        self._codex_models_by_name()
        # GOOGLE ANTIGRAVITY'S CLI, agy - and so its desktop application's sign-in, which it shares (the user,
        # 2026-11-23: "要支持google antigravity 的cli和desktop").
        from .providers.antigravity_provider import AntigravityProvider
        self.register(AntigravityProvider(self.credentials,
                                          data_dir=getattr(self.config, "data_dir", None)))
        # KIMI CODE CLI AND QWEN CODE, AS ANTIGRAVITY'S agy (the user, 2026-11-23: "另外国内的agent是不是也有cli/desktop
        # (比如deepseek, kimi之类的)" - "你这些都加上"); DeepSeek has no CLI of its own: its API, below.
        from .providers.kimi_code_provider import KimiCodeProvider
        from .providers.qwen_code_provider import QwenCodeProvider
        self.register(KimiCodeProvider(self.credentials, data_dir=getattr(self.config, "data_dir", None)))
        self.register(QwenCodeProvider(self.credentials, data_dir=getattr(self.config, "data_dir", None)))
        # The services that speak the OpenAI chat API - OpenAI, Gemini,
        # DeepSeek, the relays like OpenRouter, and one at any address.
        from .providers.openai_compatible import providers as openai_compatible
        for provider in openai_compatible(self.credentials):
            self.register(provider)

    def register(self, provider: ModelProvider) -> None:
        with self._lock:
            self._providers[provider.provider_id] = provider

    def providers(self) -> List[ModelProvider]:
        with self._lock:
            return list(self._providers.values())

    def provider(self, provider_id: str) -> Optional[ModelProvider]:
        with self._lock:
            return self._providers.get(provider_id)

    # -- resolution ---------------------------------------------------------
    def _parse_override(self, raw: str) -> Optional[Tuple[str, str]]:
        raw = (raw or "").strip()
        if not raw or "/" not in raw:
            return None
        provider_id, model_id = raw.split("/", 1)
        provider_id, model_id = provider_id.strip(), model_id.strip()
        if not provider_id or not model_id or self.provider(provider_id) is None:
            return None
        return provider_id, model_id

    # -- the list of models, in order -----------------------------------------
    def _claude_models_by_name(self) -> None:
        """A Claude Code model kept by its alias ("opus") is kept by the name
        of the model it means (claude-opus-5-5): the list offers names, so
        the setting shows the model that answers."""
        from .providers.claude_code_provider import ALIASES

        clients = ("claude_code", "claude_desktop")
        try:
            if (self.config.get("primary_provider") in clients
                    and self.config.get("primary_model") in ALIASES):
                self.config.set("primary_model", ALIASES[self.config.get("primary_model")])
            chain = self.config.get("model_chain") or []
            if isinstance(chain, list) and any(
                    isinstance(one, dict) and one.get("provider") in clients
                    and one.get("model") in ALIASES for one in chain):
                self.config.set("model_chain", [
                    dict(one, model=ALIASES[one["model"]])
                    if isinstance(one, dict) and one.get("provider") in clients
                    and one.get("model") in ALIASES else one
                    for one in chain])
            for key in ("heartbeat_model_override", "data_heartbeat_model_override",
                        "scheduled_task_model_override"):
                said = str(self.config.get(key) or "")
                provider, _, model = said.partition("/")
                if provider in clients and model in ALIASES:
                    self.config.set(key, f"{provider}/{ALIASES[model]}")
        except Exception:                                   # pragma: no cover
            log.warning("could not name the Claude Code model", exc_info=True)

    def _codex_models_by_name(self) -> None:
        """CODEX'S "DEFAULT", KEPT FROM BEFORE, BY ITS NAME (the user, 2026-12-21: "两边都去掉 default，只能选具体型号。
        现在选着 default 的，改成 Codex 目录里排第一的那个"): the model it names (codex_provider `named`). Left as it was
        while Codex has no catalog here to name one from."""
        codex = self.provider("codex")
        try:
            named = codex.named("default") if codex is not None else "default"
            if named == "default":
                return
            if self.config.get("primary_provider") == "codex" and self.config.get("primary_model") == "default":
                self.config.set("primary_model", named)
            chain = self.config.get("model_chain") or []
            if isinstance(chain, list) and any(isinstance(one, dict) and one.get("provider") == "codex"
                                               and one.get("model") == "default" for one in chain):
                self.config.set("model_chain", [
                    dict(one, model=named) if isinstance(one, dict) and one.get("provider") == "codex"
                    and one.get("model") == "default" else one for one in chain])
                log.info("Codex's default model is now named: %s", named)
            for key in ("heartbeat_model_override", "data_heartbeat_model_override",
                        "scheduled_task_model_override"):
                if str(self.config.get(key) or "") == "codex/default":
                    self.config.set(key, f"codex/{named}")
        except Exception:                                   # pragma: no cover
            log.warning("could not name Codex's default model", exc_info=True)

    def _desktop_chosen_before(self) -> None:
        """The desktop application's client, chosen before it was a model of
        its own (local_client = desktop): what was Claude Code there is now
        the desktop application."""
        try:
            if str(self.config.get("local_client") or "") != "desktop":
                return
            if self.config.get("primary_provider") == "claude_code":
                self.config.set("primary_provider", "claude_desktop")
            chain = self.config.get("model_chain") or []
            if isinstance(chain, list) and any(
                    isinstance(one, dict) and one.get("provider") == "claude_code" for one in chain):
                self.config.set("model_chain", [
                    dict(one, provider="claude_desktop")
                    if isinstance(one, dict) and one.get("provider") == "claude_code" else one
                    for one in chain])
            self.config.set("local_client", "auto")
        except Exception:                                   # pragma: no cover
            log.warning("could not carry the desktop client over", exc_info=True)

    def chain(self, role: str = "primary") -> List[ResolvedModel]:
        """The models, in order (`_chain`) - for the small model's calls, each as its provider's weaker one first, and
        then the list as it is: a weaker one the account may not use hands the call on to the model it stood for."""
        found = self._chain(role)
        if role != "fast_reply":
            return found
        chosen = self.small_chosen()
        out: List[ResolvedModel] = []
        for one in [ResolvedModel(role, one.provider_id, chosen.get((one.provider_id, one.model_id))
                                  or self.small_default(one.provider_id, one.model_id), False)
                    for one in found] + list(found):
            if all(one.label != kept.label for kept in out):
                out.append(one)
        return out

    def small_default(self, provider_id: str, model_id: str) -> str:
        """A model's small one when none is chosen: its provider's own pick from what it lists, where it makes one
        (`small_model_for` - Google Antigravity's fast model, read off `agy models`; the user, 2026-11-23: "要注意要有对应的
        小模型"), else `small_model_of`."""
        pick = getattr(self.provider(provider_id), "small_model_for", None)
        if callable(pick):
            try:
                found = pick(model_id)
                if found:
                    return str(found)
            except Exception:                           # pragma: no cover - its list unreadable: as below
                log.debug("%s could not pick its small model", provider_id, exc_info=True)
        return small_model_of(provider_id, model_id)

    def _small_effort_on(self, one: ResolvedModel) -> str:
        raw = self.config.get("model_chain") or []
        for entry in raw if isinstance(raw, list) else []:
            if isinstance(entry, dict) and entry.get("provider") == one.provider_id and entry.get("model") == one.model_id:
                return str(entry.get("small_effort") or "")
        return ""

    def small_chosen(self) -> Dict[Tuple[str, str], str]:
        """The small model the user chose for each model on the list - by its provider and model."""
        raw = self.config.get("model_chain") or []
        return {(str(one.get("provider") or ""), str(one.get("model") or "")): str(one.get("small"))
                for one in (raw if isinstance(raw, list) else []) if isinstance(one, dict) and one.get("small")}

    def small_effort_for(self, provider_id: str, model_id: str) -> str:
        """The effort the user chose for a small model, as it stands on the list - "" when none (the least, then)."""
        raw = self.config.get("model_chain") or []
        for one in raw if isinstance(raw, list) else []:
            if not isinstance(one, dict) or str(one.get("provider") or "") != provider_id:
                continue
            small = str(one.get("small") or "") or self.small_default(provider_id, str(one.get("model") or ""))
            if small == model_id and one.get("small_effort"):
                return str(one["small_effort"])
        return ""

    def _chain(self, role: str = "primary") -> List[ResolvedModel]:
        """THE MODELS, IN ORDER (Settings > General > Models): each call goes
        to the first that works (`invoke`). From before the list: the primary
        model, then the fallback when it was turned on."""
        raw = self.config.get("model_chain") or []
        out: List[ResolvedModel] = []
        for one in raw if isinstance(raw, list) else []:
            if not isinstance(one, dict):
                continue
            provider_id = str(one.get("provider") or "").strip()
            model_id = str(one.get("model") or "").strip()
            if self.provider(provider_id) is not None and model_id:
                out.append(ResolvedModel(role, provider_id, model_id, False))
        if out:
            return out
        if self.config.get("model_chain_emptied"):
            return []
        # NO LOCAL MODEL ON THE LIST (the user, 2026-12-16: "默认的local model 取消 ... 直接是没有model的时候那么做就行了"):
        # the offline stand-in is no model of the list - with none chosen the list is empty, and `invoke` hands the
        # call to the stand-in unseen. A primary model set before the list still stands.
        primary = self._primary(role)
        out = [primary] if primary.provider_id != OFFLINE else []
        fallback = self._fallback(role)
        # Kept as it was set, the same model too: asked afresh, by its own check.
        if fallback is not None and fallback.provider_id != OFFLINE:
            out.append(ResolvedModel(role, fallback.provider_id, fallback.model_id, False))
        return out

    def set_chain(self, entries: List[Dict[str, Any]]) -> List[Dict[str, str]]:
        """The list, as the user ordered it: kept, and the first of it made the
        primary model too, for whatever reads that."""
        kept: List[Dict[str, str]] = []
        for one in entries or []:
            provider_id = str((one or {}).get("provider") or "").strip()
            model_id = str((one or {}).get("model") or "").strip()
            if self.provider(provider_id) is None:
                raise ValueError(f"no provider {provider_id!r}")
            if not model_id:
                raise ValueError(f"choose a model for {provider_id}")
            if any(k["provider"] == provider_id and k["model"] == model_id for k in kept):
                continue
            entry = {"provider": provider_id, "model": model_id}
            # How hard it thinks: one of the levels the model takes, or its
            # own default when none is chosen.
            effort = str((one or {}).get("effort") or "").strip()
            if effort and effort != "default":
                if effort not in self.efforts_of(provider_id, model_id):
                    raise ValueError(f"{provider_id}/{model_id} does not take the "
                                     f"reasoning effort {effort!r}")
                entry["effort"] = effort
            # ITS SMALL MODEL, AS THE USER CHOSE IT (the user, 2026-11-17: "setting里显示小模型并且允许用户设置，一开始是
            # default"): one of the same provider's - none chosen, its weaker one (`small_model_of`).
            small = str((one or {}).get("small") or "").strip()
            if small and small != "default":
                entry["small"] = small
            # And how hard it thinks (the user, 2026-11-17: "small model的effort也是可以选的"): none chosen, the least.
            small_effort = str((one or {}).get("small_effort") or "").strip()
            if small_effort and small_effort != "default":
                entry["small_effort"] = small_effort
            kept.append(entry)
        self.config.set("model_chain", kept)
        # EMPTIED BY THE USER, and so empty: not the models from before the
        # list (`chain`), which would come back as if never removed.
        self.config.set("model_chain_emptied", not kept, internal=True)
        if kept:
            self.config.set("primary_provider", kept[0]["provider"])
            self.config.set("primary_model", kept[0]["model"])
        self.invalidate()
        return kept

    #: THE SMALL MODEL THINKS AT MEDIUM UNLESS TOLD OTHERWISE (the user, 2026-11-24: "default改成medium" - measured that
    #: day: Haiku at low effort missed merges and "done"s the main model found, at medium matched it almost exactly, at
    #: no more cost). The chat's quick reply too, the same as every other (the user, 2026-11-24: "不用except, 都是一样的").
    SMALL_DEFAULT_EFFORT = "medium"
    #: One word back, at once, while the user waits: the least thinking whatever was chosen (the user, 2026-12-11 - whether a
    #: message goes on with the one above it, agent/chat_queue.py).
    LEAST_THOUGHT = frozenset({"chat_goes_on"})

    def small_default_effort(self, provider_id: str, model_id: str, task: Any = "") -> str:
        """A small model's effort when the user chose none: medium where the model takes it, for every call."""
        if self.SMALL_DEFAULT_EFFORT in self.efforts_of(provider_id, model_id):
            return self.SMALL_DEFAULT_EFFORT
        return self.lowest_effort(provider_id, model_id)

    def lowest_effort(self, provider_id: str, model_id: str) -> str:
        """The least thinking this model can be asked for; "" if it has no say."""
        offered = self.efforts_of(provider_id, model_id)
        return next((one for one in ("none", "minimal", "low") if one in offered), "")

    def efforts_of(self, provider_id: str, model_id: str) -> List[str]:
        """The levels of thinking a model on the list may be asked for."""
        provider = self.provider(provider_id)
        if provider is None:
            return []
        if hasattr(provider, "reasoning_options"):
            try:
                return [one for one in provider.reasoning_options(model_id).get("efforts") or []
                        if one != "default"]
            except Exception:                           # pragma: no cover
                return []
        descriptor = next((m for m in provider.list_models() if m.id == model_id), None)
        if descriptor is None and hasattr(provider, "_efforts_of"):
            # Its catalog not read: as the model's family takes it.
            return provider._efforts_of(model_id)
        return list(getattr(descriptor, "reasoning_efforts", None) or [])

    def _output_limit(self, provider: Any, model_id: str, asked: int) -> int:
        """ONE OUTPUT LIMIT FOR EVERY CALL (the user, 2026-11-07): the setting - at least 20000 -
        whatever a call asked for, since a limit of a few hundred was cut off, or spent on the
        model's thinking before a word was written, and its answer read as saying nothing; never
        more than the model itself can write, where its catalog says."""
        try:
            limit = max(int(asked or 0), int(self.config.get("max_output_tokens", 20000) or 20000))
        except (TypeError, ValueError):
            limit = 20000
        try:
            descriptor = next((m for m in provider.list_models() if m.id == model_id), None)
        except Exception:                               # pragma: no cover - its catalog away
            descriptor = None
        most = getattr(descriptor, "max_output_tokens", None)
        return min(limit, int(most)) if most else limit

    def _as_configured(self, request: ModelRequest) -> ModelRequest:
        """THE MODEL'S OWN WEB SEARCH, WHERE IT HAS ONE - never a setting
        (the user, 2026-10-27): a provider with search of its own takes it in
        place of the app's web_search, and is never offered ours beside it
        (claude_code_provider, codex_provider); one with none is given ours."""
        if request.tools:
            return replace(request, builtin_web=True)
        return request

    def _reads_confined(self, provider_id: str, model_id: str, why: Dict[str, str]) -> bool:
        """Whether a call whose reading must stay sealed may go to this
        provider: any that reads nothing by itself; one that does
        (READS_UNCONFINED) only when it says it is confined now - and why
        not, into `why`, when it is not."""
        if provider_id not in READS_UNCONFINED:
            return True
        check = getattr(self.provider(provider_id), "confined", None)
        if not callable(check):
            return False
        try:
            ok, said = check(model_id)
        except Exception:                            # pragma: no cover - not confined
            log.debug("could not ask %s whether it is confined", provider_id, exc_info=True)
            return False
        if not ok and said:
            why[provider_id] = str(said)
        return bool(ok)

    def effort_on_list(self, resolved: ResolvedModel) -> str:
        """The effort chosen for this model on the list, or ""."""
        for one in self.config.get("model_chain") or []:
            if (isinstance(one, dict) and one.get("provider") == resolved.provider_id
                    and one.get("model") == resolved.model_id):
                return str(one.get("effort") or "")
        return ""

    def resolve(self, role: str = "primary") -> ResolvedModel:
        override_key = _ROLE_OVERRIDE_KEYS.get(role)
        if override_key:
            parsed = self._parse_override(self.config.get(override_key, ""))
            if parsed:
                return ResolvedModel(role, parsed[0], parsed[1], True)
        chain = self.chain(role)
        # With the list emptied, what there was before it - only to be named:
        # `invoke` asks none.
        return chain[0] if chain else self._primary(role)

    def _primary(self, role: str = "primary") -> ResolvedModel:
        primary_provider = str(self.config.get("primary_provider"))
        primary_model = str(self.config.get("primary_model"))
        # The model list offers "provider/model", and the override settings use
        # that form, so the primary model may carry its provider too. Reading it
        # as a bare model id would send "anthropic/claude-opus-5" to Anthropic
        # as a model name.
        if "/" in primary_model:
            parsed = self._parse_override(primary_model)
            if parsed:
                primary_provider, primary_model = parsed
            else:
                primary_model = primary_model.split("/", 1)[1].strip()
        if self.provider(primary_provider) is None:
            primary_provider, primary_model = OFFLINE, OFFLINE_MODEL
        return ResolvedModel(role, primary_provider, primary_model, False)

    # -- availability -------------------------------------------------------
    def _emit_state(self, resolved: ResolvedModel, availability: ModelAvailability) -> None:
        key = resolved.label
        previous = self._last_state.get(key)
        state = availability.state
        if previous == state:
            return
        self._last_state[key] = state
        topic = _STATE_EVENTS.get(state, "model.unavailable")
        payload = {
            "provider": resolved.provider_id,
            "model": resolved.model_id,
            "role": resolved.role,
            "previous_state": previous.value if previous else None,
            **availability.to_dict(),
        }
        if self.bus is not None:
            self.bus.publish(topic, payload)
            if previous is not None and state is AvailabilityState.AVAILABLE:
                self.bus.publish("model.recovered", payload)  # section 92
        if self.observability is not None:
            self.observability.set_state(f"model.{resolved.role}", payload)

    def reconcile_primary(self) -> Dict[str, Any]:
        """Make the configured provider and model a pair that can work.

        Section 82, as amended. This runs at startup and after anything that
        can change the provider, because the mismatch is not only created by a
        settings edit: a configuration written before, or by authenticating with
        a different provider, leaves the previous provider's model in place and
        every role resolves to something the provider has never heard of.
        """
        provider_id = str(self.config.get("primary_provider") or "")
        configured = str(self.config.get("primary_model") or "")
        # The Settings picker exposes provider-qualified model values. Selecting
        # one is a provider choice too: keeping the old provider and later
        # repairing the impossible pair back to its first model silently turns
        # a deliberate Codex choice into offline/offline-1.
        embedded = self._parse_override(configured) if "/" in configured else None
        if embedded:
            provider_id, model_id = embedded
            if self.model_belongs_to_provider(provider_id, model_id):
                changes: Dict[str, Any] = {"was": configured}
                if self.config.get("primary_provider") != provider_id:
                    self.config.set("primary_provider", provider_id)
                    changes["primary_provider"] = provider_id
                if configured != model_id:
                    self.config.set("primary_model", model_id)
                    changes["primary_model"] = model_id
                return changes
            # A provider-qualified value can outlive its provider catalogue.
            # Keep the provider the user chose, then repair the unavailable
            # model below instead of reverting to the previously selected one.
            self.config.set("primary_provider", provider_id)
            configured = model_id

        provider = self.provider(provider_id)
        if provider is None:
            return {}
        model_id = configured
        if model_id and self.model_belongs_to_provider(provider_id, model_id):
            if configured != model_id:
                self.config.set("primary_model", model_id)
                return {"primary_model": model_id, "was": configured}
            return {}
        try:
            models = provider.list_models()
        except Exception:                          # pragma: no cover - discovery failed
            return {}
        if not models:
            return {}
        replacement = models[0].id
        self.config.set("primary_model", replacement)
        log.warning("primary model %r is not offered by %r; using %r instead",
                    configured, provider_id, replacement)
        return {"primary_model": replacement, "was": configured}

    def cached_availability(self, resolved: "ResolvedModel"):
        """What is already known about a model, without checking (section 7.5)."""
        cached = self._availability.get(resolved.label)
        return cached[1] if cached else None

    def refused_since(self, role: str, seconds: float) -> str:
        """The state a role's model was last refused with, if that was within
        the last `seconds` - a rate limit, an exhausted quota, an
        unreachable provider - else "". The same for every provider: it is
        what each call left behind, not a question asked of the provider."""
        try:
            resolved = self.resolve(role)
        except Exception:            # pragma: no cover - nothing configured
            return ""
        with self._lock:
            cached = self._availability.get(resolved.label)
        if not cached:
            return ""
        at, availability = cached
        if availability.available or time.time() - at > seconds:
            return ""
        return str(getattr(availability.state, "value", availability.state))

    def model_belongs_to_provider(self, provider_id: str, model_id: str) -> bool:
        """Whether this model id may be sent to this provider.

        The provider decides. For most that is "it is in my list"; for one
        whose list is a cached picker hint (Codex), a newer model missing
        from a stale cache is still sent, and the client - the authority on
        what the account may use - answers for it.
        """
        provider = self.provider(provider_id)
        if provider is None:
            return False
        try:
            return provider.accepts_model_id(model_id)
        except Exception:                          # discovery is best effort
            return True

    def _misconfigured(self, resolved: ResolvedModel) -> Optional[ModelAvailability]:
        """A model that does not belong to its provider is a settings mistake.

        Sending it anyway produces a bare 404 naming a model the user never
        chose - the provider has no idea what "offline-1" is - which reads as a
        fault in the agent rather than as a setting to correct.
        """
        if self.model_belongs_to_provider(resolved.provider_id, resolved.model_id):
            return None
        provider = self.provider(resolved.provider_id)
        try:
            choices = ", ".join(d.id for d in provider.list_models()[:4]) if provider else ""
        except Exception:                          # pragma: no cover - discovery failed
            choices = ""
        reason = (f"{resolved.model_id!r} is not a model offered by "
                  f"{resolved.provider_id!r}")
        if choices:
            reason += f". Choose one of: {choices}"
        return ModelAvailability(
            available=False,
            state=AvailabilityState.MODEL_UNAVAILABLE,
            reason=reason,
            authentication_valid=True,
            failure_class=FailureClass.USER_ACTION_REQUIRED,
        )

    def check_availability(self, role: str = "primary", force: bool = False) -> ModelAvailability:
        return self._check(self.resolve(role), force)

    def _check(self, resolved: ResolvedModel, force: bool = False) -> ModelAvailability:
        mistake = self._misconfigured(resolved)
        if mistake is not None:
            self._emit_state(resolved, mistake)
            return mistake
        key = resolved.label
        now = time.time()
        with self._lock:
            cached = self._availability.get(key)
            if cached and not force and (now - cached[0]) < self.availability_ttl:
                return cached[1]
        provider = self.provider(resolved.provider_id)
        if provider is None:
            availability = ModelAvailability(
                available=False,
                state=AvailabilityState.PROVIDER_UNAVAILABLE,
                reason=f"provider {resolved.provider_id} is not registered",
                failure_class=FailureClass.USER_ACTION_REQUIRED,
            )
        else:
            try:
                availability = provider.check_availability(resolved.model_id)
            except Exception as exc:  # provider adapters must not leak
                log.debug("availability check raised", exc_info=True)
                availability = ModelAvailability(
                    available=False,
                    state=AvailabilityState.UNKNOWN_ERROR,
                    reason=str(exc)[:300],
                    failure_class=FailureClass.UNKNOWN,
                )
        with self._lock:
            self._availability[key] = (now, availability)
        self._emit_state(resolved, availability)
        return availability

    def invalidate(self, role: Optional[str] = None) -> None:
        with self._lock:
            if role is None:
                self._availability.clear()
            else:
                self._availability.pop(self.resolve(role).label, None)

    # -- fallback (section 94) ---------------------------------------------
    def _fallback(self, role: str) -> Optional[ResolvedModel]:
        if not bool(self.config.get("model_fallback_enabled")):
            return None
        parsed = self._parse_override(self.config.get("model_fallback_target", ""))
        if not parsed:
            return None
        return ResolvedModel(role, parsed[0], parsed[1], True)

    # -- the subscription's room, and the plan ------------------------------
    @staticmethod
    def _held(task: str, candidates: List[Any], from_chat: bool = False, module: str = "", record: bool = True) -> str:
        from . import usage_budget
        # THE ROOM OF THE PROVIDER THE CALL GOES TO (the user, 2026-11-23: "基于token plan的限制"): each whose plan is
        # read (usage_budget.PLAN_KEPT - Claude Code, Google Antigravity, Kimi Code, Qwen Code, Codex; DeepSeek's and
        # Moonshot's balance), by its own windows; any other, none kept.
        if usage_budget.BUDGET is None or not candidates \
                or candidates[0].provider_id not in usage_budget.PLAN_KEPT:
            return ""
        # A CALL HELD IS RECORDED, with the module it was made for (the user, 2026-11-23: resumed once the room is back);
        # only asked (`held`), nothing is.
        return usage_budget.BUDGET.check(task, from_chat, module=module, record=record,
                                         provider=candidates[0].provider_id)

    def held(self, task: str, role: str = "primary") -> str:
        """WHY A CALL OF THIS TASK WOULD BE HELD NOW for the room kept (models/usage_budget.py) - "" when it would go.
        Asked by what would rather say it waits than try (Play, 2026-11-22)."""
        try:
            resolved = self.resolve(role)
            return self._held(task, [resolved] if resolved.is_override else self.chain(role), record=False)
        except Exception:                          # pragma: no cover - a look, not a call
            return ""

    def plan_trouble(self, role: str = "primary") -> Optional[Dict[str, Any]]:
        """THE FIRST MODEL ON THE LIST REFUSED FOR ITS PLAN (the user, 2026-11-22: "token不够的时候和没有subscription处理的情况
        应该分开"): {"provider", "model", "label", "state", "reason", "at"} until it answers again - else None."""
        try:
            resolved = self.resolve(role)
            first = resolved if resolved.is_override else (self.chain(role) or [resolved])[0]
        except Exception:                          # pragma: no cover - nothing configured
            return None
        with self._lock:
            kept = self.plan_refused.get(first.label)
        if not kept:
            return None
        at, availability = kept
        return {"provider": first.provider_id, "model": first.model_id, "label": first.label,
                "state": availability.state.value, "reason": availability.reason or "",
                "at": datetime.fromtimestamp(at, timezone.utc).isoformat()}

    # -- invocation ---------------------------------------------------------
    def invoke(self, request: ModelRequest, role: str = "primary") -> ModelResponse:
        """ONE CALL, DOWN THE LIST: to the first model that works. One that
        cannot answer as things stand (`switches`) - known so already, or
        found so now - passes the call to the next; a passing failure is
        raised, for the caller to try again. When none can, the first one's
        failure is raised: it is the one the user put first."""
        resolved = self.resolve(role)
        candidates = [resolved] if resolved.is_override else self.chain(role)
        # NO MODEL ON THE LIST: ANSWERED BY THE STAND-IN (the user, 2026-12-16: "如果只是不管什么都回复的话，直接是没有model的
        # 时候那么做就行了") - what needs a model is told there is none; nothing is refused for it.
        if not candidates and self.provider(OFFLINE) is not None:
            candidates = [ResolvedModel(role, OFFLINE, OFFLINE_MODEL, False)]
        # THE SUBSCRIPTION'S ROOM KEPT (models/usage_budget.py; the user, 2026-11-22: "订阅用量方案开始做"): a call
        # through Claude Code that can wait, held while the room is short - refused as a limit is, tried again later.
        # What the user started from the chat never waits (the user, 2026-11-23: "通过chat启动的事情，都算前台").
        # ONE WHOSE LIMIT IS HIT, PASSED OVER TILL IT IS SEEN BACK (the user, 2026-12-01: "如果model token用完，如果有多个
        # model, 自动切换到第二个model ... detect不成功之前不要切回"): the list from the first not spent - all spent, as it is.
        candidates = self._not_spent(candidates)
        held = self._held(getattr(request, "task", ""), candidates, _from_chat(request), module=_module_for(request))
        # AT A REAL LIMIT (its window's reset not come), the next on the list; held at "pause" it waits, as ever (the user:
        # "这个是对的，不要改这个").
        while held and len(candidates) > 1 and self._at_its_limit(candidates[0]):
            self._spent(candidates[0], held, candidates[1])
            candidates = candidates[1:]
            held = self._held(getattr(request, "task", ""), candidates, _from_chat(request),
                              module=_module_for(request))
        if held:
            raise ModelUnavailable(candidates[0], ModelAvailability(
                False, AvailabilityState.RATE_LIMITED, reason=held, failure_class=FailureClass.TEMPORARY))
        # THE CHAT FIRST (models/usage_budget.py ChatFirst; the user, 2026-11-24: "为什么这个也花了10秒"): while a chat
        # turn is in flight (agent/two_speed.py marks it on `chat_first`), a call that is not foreground does not start -
        # it waits for the answer, at most a minute. The foreground never waits; a call already running is never stopped.
        chat_first = getattr(self, "chat_first", None)
        if chat_first is not None:
            chat_first.wait(getattr(request, "task", ""), _from_chat(request))
        if not candidates:
            raise ModelUnavailable(resolved, ModelAvailability(
                False, AvailabilityState.MODEL_UNAVAILABLE,
                reason="there is no model on your list - add one in Settings > General > Models",
                failure_class=FailureClass.USER_ACTION_REQUIRED))
        if getattr(request, "sealed_reading", False):
            why: Dict[str, str] = {}
            confined = [one for one in candidates
                        if self._reads_confined(one.provider_id, one.model_id, why)]
            if not confined:
                said = why.get(candidates[0].provider_id)
                raise ModelUnavailable(candidates[0], ModelAvailability(
                    False, AvailabilityState.PERMISSION_DENIED,
                    reason=("this run's folders are kept apart from one another, and "
                            f"{candidates[0].label} reads by itself where nothing keeps "
                            "it out" + (f" ({said})" if said else "")
                            + " - put Claude Code or a model reached by its API on "
                            "your list of models (Settings > General) for this run"),
                    failure_class=FailureClass.USER_ACTION_REQUIRED))
            if len(confined) != len(candidates):
                request.emit_debug("model_resolution", {
                    "role": role, "requested": candidates[0].to_dict(),
                    "chosen": confined[0].to_dict(), "fallback_used": True,
                    "decision": "passed over: it reads where this run may not"})
            candidates = confined
        first: Optional[ModelUnavailable] = None
        for at, one in enumerate(candidates):
            last = at == len(candidates) - 1
            if _called_off(request):
                raise CallCancelled(one, ModelAvailability(
                    False, AvailabilityState.UNKNOWN_ERROR, reason="the call was called off",
                    failure_class=FailureClass.TEMPORARY))
            try:
                response = self._invoke_one(request, role, one, passed_on=at > 0)
            except CallCancelled:
                raise                                    # called off: never the next on the list
            except ModelUnavailable as exc:
                first = first or exc
                if last or not switches(exc.availability):
                    if first is not exc and not switches(exc.availability):
                        raise
                    raise first
                log.info("%s cannot answer (%s): the next on the list, %s",
                         one.label, exc.availability.state.value, candidates[at + 1].label)
                if _is_limit(exc.availability):
                    self._spent(one, str(exc.availability.reason or exc.availability.state.value), candidates[at + 1])
                request.emit_debug("model_resolution", {
                    "role": role, "requested": one.to_dict(),
                    "availability": exc.availability.to_dict(),
                    "chosen": candidates[at + 1].to_dict(), "fallback_used": True,
                    "decision": "next on the list"})
                continue
            self.answered[role] = one.label
            return response
        raise first or RuntimeError("no model on the list")    # pragma: no cover

    # -- a model whose limit is hit: passed over, and looked at again (the user, 2026-12-01) ----------------------
    #: How often the ones passed over are tried again, in the list's order (sooner when a window's reset is known).
    RECHECK_SECONDS = 2 * 3600

    def spent(self) -> Dict[str, Dict[str, Any]]:
        """The models passed over for their limit, by label: since when, why, and their provider and model."""
        said = self.config.get("models_spent", {}) or {}
        return dict(said) if isinstance(said, dict) else {}

    def _not_spent(self, candidates: List[ResolvedModel]) -> List[ResolvedModel]:
        gone = self.spent()
        if not gone:
            return candidates
        left = [one for one in candidates if one.label not in gone]
        return left or candidates                     # every one spent: as it is, the first's failure said

    def _at_its_limit(self, one: ResolvedModel) -> bool:
        from . import usage_budget
        try:
            return usage_budget.BUDGET is not None and usage_budget.BUDGET.level(provider=one.provider_id) == "blocked"
        except Exception:
            return False

    def _spent(self, one: ResolvedModel, why: str, instead: Optional[ResolvedModel]) -> None:
        """Its limit hit: passed over from now, the user told once - which model is used instead."""
        with self._lock:
            gone = self.spent()
            if one.label in gone:
                return
            gone[one.label] = {"since": time.time(), "why": str(why or "")[:300], "provider": one.provider_id,
                               "model": one.model_id}
            self.config.set("models_spent", gone)
        log.info("%s passed over for its limit (%s): %s used instead", one.label, why,
                 instead.label if instead is not None else "none")
        if self.bus is not None:
            try:
                self.bus.publish("model.switched", {"from": one.label, "to": instead.label if instead else "",
                                                    "from_provider": one.provider_id,
                                                    "to_provider": instead.provider_id if instead else "",
                                                    "why": str(why or "")[:300]})
            except Exception:
                log.debug("a model's switch could not be told", exc_info=True)

    def recheck_due(self, now: Optional[float] = None) -> bool:
        """Whether the ones passed over are to be tried again: RECHECK_SECONDS since they were last, or a window's reset
        come for one of them."""
        gone = self.spent()
        if not gone:
            return False
        now = now if now is not None else time.time()
        last = float(self.config.get("models_spent_checked", 0) or 0)
        if now - max(last, min(float(one.get("since") or 0) for one in gone.values())) >= self.RECHECK_SECONDS:
            return True
        from . import usage_budget
        for one in gone.values():
            try:
                back = usage_budget.BUDGET.standing(provider=one.get("provider")).get("back") \
                    if usage_budget.BUDGET is not None else None
            except Exception:
                back = None
            if back is not None and back.timestamp() <= now and last < back.timestamp():
                return True
        return False

    def recheck(self, role: str = "primary") -> Optional[str]:
        """THE ONES PASSED OVER TRIED AGAIN, IN THE LIST'S ORDER (the user: "按照顺序detect, detect不成功之前不要切回"): a
        small call to each above the one used now; the first that answers is used again - the user told - and the rest
        below it are left as they are. Its label, None when none came back."""
        from ..common.languages import in_english
        self.config.set("models_spent_checked", time.time())
        gone = self.spent()
        for one in self.chain(role):
            if one.label not in gone:
                return None                           # the one used now reached: nothing above it came back
            with self._lock:
                self._availability.pop(one.label, None)   # asked anew, not as it was a minute ago
            # Its language said as every call's is (the user, 2026-12-03: "修").
            probe = ModelRequest(messages=[{"role": "user", "content": "Answer with the one word: ok"}],
                                 system="Answer with one word.", max_tokens=8, task="model_recheck",
                                 language=in_english("the one word"))
            try:
                self._invoke_one(probe, role, one, passed_on=True)
            except Exception as err:
                log.info("%s still cannot answer: %s", one.label, err)
                continue
            with self._lock:
                gone = self.spent()
                gone.pop(one.label, None)
                self.config.set("models_spent", gone)
            log.info("%s answers again: used again", one.label)
            if self.bus is not None:
                try:
                    self.bus.publish("model.switched_back", {"to": one.label, "to_provider": one.provider_id})
                except Exception:
                    log.debug("a model's return could not be told", exc_info=True)
            return one.label
        return None

    def prepare(self, request: ModelRequest, role: str = "primary") -> bool:
        """A CLIENT MADE READY FOR A CALL LIKE THIS ONE, before it is made (the user, 2026-11-24: the quick voice's 10 s -
        claude_warm.py): the request shaped as a call of `role` would be (`_shaped`) and handed to the first model's
        provider to get ready, where it can (`provider.prepare`). Nothing is called; True when one was made ready."""
        try:
            resolved = self.resolve(role)
            candidates = [resolved] if resolved.is_override else self.chain(role)
            if not candidates:
                return False
            one = candidates[0]
            provider = self.provider(one.provider_id)
            ready = getattr(provider, "prepare", None)
            if not callable(ready):
                return False
            return bool(ready(self._shaped(request, one, provider), one.model_id))
        except Exception:                          # a readiness, never in the way
            log.debug("a client could not be made ready", exc_info=True)
            return False

    def _shaped(self, request: ModelRequest, resolved: ResolvedModel, provider: Any,
                fallback_used: bool = False) -> ModelRequest:
        """The request as the provider is handed it: its effort, as configured, its language said, its pictures where
        the model sees none, its output limit - for a call (`_invoke_one`) and for a client made ready for one
        (`prepare`) alike, so that both are the same."""
        # How hard the primary model thinks goes with the primary model: a
        # role that inherits it inherits its effort too. A role with a model
        # of its own, or the fallback, keeps that model's defaults - an
        # effort chosen for one model is not a statement about another.
        # Applied to a copy, so the caller's request is never changed.
        # HOW HARD IT THINKS: as chosen for this model on the list. From
        # before the list, the primary Codex model's effort.
        effort = self.effort_on_list(resolved)
        if not effort and not self.config.get("model_chain"):
            effort = str(self.config.get("primary_reasoning_effort", "default") or "default")
            # Not the fallback's: chosen for the primary model alone.
            if resolved.provider_id != "codex" or resolved.is_override or fallback_used:
                effort = ""
        # THE QUICK REPLY THINKS AS LITTLE AS THE MODEL ALLOWS (the user, 2026-11-04):
        # where there is no small model it runs on the large one, and it must
        # still be quick.
        if resolved.role == "fast_reply":
            effort = (self.lowest_effort(resolved.provider_id, resolved.model_id) if request.task in self.LEAST_THOUGHT else ""
                      ) or (self.small_effort_for(resolved.provider_id, resolved.model_id)
                      or self.small_default_effort(resolved.provider_id, resolved.model_id, request.task) or effort)
        if effort and effort != "default" and request.reasoning_effort is None:
            request = replace(request, reasoning_effort=effort)
        request = self._as_configured(request)
        # WHICH LANGUAGE IT WRITES IN, as the call said it (`language=`):
        # said first in the system prompt, whole - the display language and
        # each exception to it (Language.compose) - the one place the words
        # are made.
        if request.language is not None:
            request = replace(request, system=request.language.compose(
                request.system, self.config) or None)
            # A live session's own system text (ModelRequest.live) - told the language the same.
            if request.live and request.live.get("system"):
                request = replace(request, live={**request.live, "system": request.language.compose(
                    request.live["system"], self.config) or request.live["system"]})
        # A MODEL THAT READS TEXT ONLY is given no picture: each is said
        # where it was, its words read here being in the text already
        # (models/vision.py, runtime/documents.py).
        from .vision import sees_images, without_pictures
        if not sees_images(resolved.provider_id, resolved.model_id, self.config) and any(
                isinstance(message.get("content"), list) for message in request.messages):
            request = replace(request, messages=[
                dict(message, content=without_pictures(message.get("content")))
                for message in request.messages])
            if request.live:
                request = replace(request, live={**request.live, "opening_pictures": [],
                                                 "message": without_pictures(request.live.get("message"))})
        request = replace(request, max_tokens=self._output_limit(provider, resolved.model_id,
                                                                 request.max_tokens))
        return request

    def _invoke_one(self, request: ModelRequest, role: str, resolved: ResolvedModel,
                    passed_on: bool = False) -> ModelResponse:
        requested = resolved
        # The role's own model through `check_availability`, as asked of it
        # anywhere else; the others on the list by their own check.
        availability = (self._check(resolved) if passed_on
                        else self.check_availability(role))
        fallback_used = passed_on
        # A condition the user must act on - no credential, an invalid one, a
        # model the provider does not offer - means the request cannot work,
        # and saying so is better than failing at the provider.
        #
        # A temporary one does not. Refusing a request the user just made
        # because an earlier probe saw a rate limit answers with stale news:
        # the probe costs the same quota as the attempt, the limit may already
        # have passed, and the attempt is the authoritative answer. So try it,
        # and let the provider decide (sections 80, 89).
        if not availability.available and availability.requires_user_action():
            # What was refused, and why, before the refusal itself: a watcher
            # reading only the error sees the reason and never which model
            # was asked. The next on the list answers (`invoke`).
            request.emit_debug("model_resolution", {
                "role": role, "requested": requested.to_dict(),
                "availability": availability.to_dict(), "chosen": None,
                "fallback_used": False, "decision": "denied",
            })
            raise ModelUnavailable(resolved, availability)
        elif not availability.available:
            log.info("attempting %s despite a temporary condition (%s)",
                     resolved.label, availability.state.value)
        provider = self.provider(resolved.provider_id)
        if provider is None:
            request.emit_debug("model_resolution", {
                "role": role, "requested": requested.to_dict(),
                "availability": availability.to_dict(),
                "chosen": resolved.to_dict(), "fallback_used": fallback_used,
                "decision": "provider_unavailable",
            })
            raise ModelUnavailable(
                resolved,
                ModelAvailability(False, AvailabilityState.PROVIDER_UNAVAILABLE,
                                  reason="provider not registered",
                                  failure_class=FailureClass.USER_ACTION_REQUIRED),
            )
        request.emit_debug("model_resolution", {
            "role": role, "requested": requested.to_dict(),
            "availability": availability.to_dict(),
            "chosen": resolved.to_dict(), "fallback_used": fallback_used,
            "decision": "fallback" if fallback_used else "attempt",
        })
        request = self._shaped(request, resolved, provider, fallback_used)
        if passed_on:
            # NOT THE FIRST ON THE LIST, said to the provider (the user, 2026-11-24: Google Antigravity runs a work
            # session's turns - its tools over MCP, its conversation carried on - only when it is first; passed the call,
            # it answers as text).
            request = replace(request, metadata={**(request.metadata or {}), "passed_on": True})
        started = time.perf_counter()
        try:
            with self.tracer.span(
                "model.invoke", event_type="model.invoke",
                connection_id=self.ROLE_CONNECTIONS.get(role),
                inputs={"model": resolved.label, "task": request.task,
                        "messages": len(request.messages)},
                metadata={"role": role, "model": resolved.label, "kind": "model"},
            ) as span:
                response = provider.invoke(request, resolved.model_id)
                span.output_summary = (
                    f"{response.usage.total_tokens} tokens, "
                    f"stop={response.stop_reason}"
                )
        except ModelInvocationError as exc:
            latency = (time.perf_counter() - started) * 1000
            if _called_off(request):
                # CALLED OFF, NOT FAILED (2026-11-22): nothing marked against the model; what it had used, counted.
                self._record_called_off(request, resolved, exc, latency)
                raise CallCancelled(resolved, exc.availability) from exc
            self.tracer.event(
                "model.unavailable", severity="error", status="error",
                connection_id=self.ROLE_CONNECTIONS.get(role),
                error=str(exc)[:200], event_type="model.unavailable",
                metadata={"role": role, "model": resolved.label,
                          "state": exc.availability.state.value},
            )
            with self._lock:
                self._availability[resolved.label] = (time.time(), exc.availability)
                if exc.availability.state in PLAN_STATES:
                    self.plan_refused[resolved.label] = (time.time(), exc.availability)
            self._emit_state(resolved, exc.availability)
            if self.observability is not None:
                self.observability.record_model_call(
                    provider=resolved.provider_id, model=resolved.model_id, task=request.task,
                    input_tokens=0, output_tokens=0, latency_ms=latency, ok=False,
                    error=str(exc)[:200],
                    **({"language": _language_of(request)}
                       if _takes(self.observability.record_model_call, "language") else {}),
                    **({"by_user": _by_user(request)}
                       if _takes(self.observability.record_model_call, "by_user") else {}),
                    **({"module": _module_for(request)}
                       if _takes(self.observability.record_model_call, "module") else {}),
                    **(_made_in(request) if _takes(self.observability.record_model_call, "run") else {}),
                )
            raise ModelUnavailable(resolved, exc.availability) from exc

        latency = (time.perf_counter() - started) * 1000
        good = ModelAvailability(available=True, state=AvailabilityState.AVAILABLE,
                                 authentication_valid=True,
                                 failure_class=FailureClass.TEMPORARY)
        with self._lock:
            self._availability[resolved.label] = (time.time(), good)
            self.plan_refused.pop(resolved.label, None)
        self._emit_state(resolved, good)
        kept_cost: Optional[float] = None
        call_id: Any = None
        if self.observability is not None:
            descriptor = next(
                (m for m in provider.list_models() if m.id == resolved.model_id), None
            )
            usage = response.usage
            cached = int(getattr(usage, "cached_input_tokens", 0) or 0)
            written = int(getattr(usage, "cache_written_tokens", 0) or 0)
            # WHICH MODEL ANSWERED, by its own name where the provider gives
            # it ("claude-opus-5-5" for "opus"), and WHAT IT COST: as the
            # provider says, else at the model's list price (prices.py).
            answered = str(getattr(response, "model", "") or "") or resolved.model_id
            cost = getattr(usage, "cost_usd", None)
            if cost is None:
                cost = estimate(answered, usage.input_tokens, usage.output_tokens,
                                cached, written, write_times=cache_write_times(
                                    resolved.provider_id, getattr(usage, "details", None)))
            if cost is None and descriptor and descriptor.input_cost_per_mtok is not None:
                # Input read from the cache is billed at a tenth of the input
                # price and input written to it at a quarter more. Left out,
                # a cached call looked almost free: `input_tokens` is only
                # what was neither, a handful on a prompt that repeats.
                price_in = descriptor.input_cost_per_mtok or 0
                cost = round(
                    (usage.input_tokens + 0.1 * cached + 1.25 * written) / 1e6 * price_in
                    + usage.output_tokens / 1e6 * (descriptor.output_cost_per_mtok or 0),
                    6,
                )
            kept_cost = cost
            figures = dict(
                provider=resolved.provider_id, model=answered, task=request.task,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                latency_ms=latency, ok=True, estimated_cost=cost,
            )
            # The cached input goes along wherever it can be written down.
            # It was dropped here: 4,139 calls on one machine recorded 11,084
            # input tokens between them, because the input that mattered -
            # read from the cache or written to it - was never passed on.
            if _takes(self.observability.record_model_call, "cached_input_tokens"):
                figures.update(cached_input_tokens=cached,
                               cache_written_tokens=written)
            # And which language it was told to write in: what was sent, for
            # the Language debugger to set beside what the code says.
            if _takes(self.observability.record_model_call, "language"):
                figures.update(language=_language_of(request))
            # And whether the user started the run it was made in.
            if _takes(self.observability.record_model_call, "by_user"):
                figures.update(by_user=_by_user(request))
            # And the module it was made for, where its run said (the plan's own work).
            if _takes(self.observability.record_model_call, "module"):
                figures.update(module=_module_for(request))
            # And the run and the project it was made in, where it said (a work session's, per project).
            if _takes(self.observability.record_model_call, "run"):
                figures.update(_made_in(request))
            call_id = self.observability.record_model_call(**figures)
        # EACH CALL'S CACHE AND COST, in the Debugger's mode only (models/call_cache.py; the user, 2026-11-24: "这样之后
        # 就不用replay, 可以直接看到cost"): keyed to the row just written; the provider's own cost beside the app's
        # estimate at list price - worked out here whether or not the provider said one.
        if self.call_cache is not None and self.call_cache.on():
            usage = response.usage
            answered = str(getattr(response, "model", "") or "") or resolved.model_id
            try:
                estimated = estimate(answered, usage.input_tokens, usage.output_tokens,
                                     int(getattr(usage, "cached_input_tokens", 0) or 0),
                                     int(getattr(usage, "cache_written_tokens", 0) or 0),
                                     write_times=cache_write_times(resolved.provider_id,
                                                                   getattr(usage, "details", None)))
            except Exception:                    # pragma: no cover - a record, not the call
                estimated = None
            self.call_cache.record(call_id=call_id if isinstance(call_id, str) else None, request=request,
                                   response=response, provider=resolved.provider_id, model=answered,
                                   latency_ms=latency, estimated_cost=estimated)
        # KEPT FOR TESTING, in a build with the Debugger only (models/call_history.py).
        if self.history is not None:
            self.history.keep(request, role=role, provider=resolved.provider_id,
                              model=resolved.model_id,
                              answered=str(getattr(response, "model", "") or "") or resolved.model_id,
                              response=response, latency_ms=latency, cost=kept_cost,
                              module=str(_module_for(request) or ""), by_user=_by_user(request))
        return response

    def _record_called_off(self, request: ModelRequest, resolved: ResolvedModel, exc: Exception,
                    latency: float) -> None:
        """A call called off, recorded as one that did not answer - with what it had used, where its provider said
        (a live session's turn stopped: its usage)."""
        if self.observability is None:
            return
        usage = getattr(exc, "usage", None)
        figures: Dict[str, Any] = dict(
            provider=resolved.provider_id, model=resolved.model_id, task=request.task,
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
            latency_ms=latency, ok=False, error="called off")
        record = self.observability.record_model_call
        if usage is not None and _takes(record, "cached_input_tokens"):
            figures.update(cached_input_tokens=int(getattr(usage, "cached_input_tokens", 0) or 0),
                           cache_written_tokens=int(getattr(usage, "cache_written_tokens", 0) or 0))
        for name, value in (("language", _language_of(request)), ("by_user", _by_user(request)),
                            ("module", _module_for(request))) + tuple(_made_in(request).items()):
            if _takes(record, name):
                figures[name] = value
        try:
            record(**figures)
        except Exception:                    # pragma: no cover - measurement
            log.debug("a call called off could not be recorded", exc_info=True)

    # -- settings surface ---------------------------------------------------
    def describe(self) -> Dict[str, Any]:
        providers = []
        for provider in self.providers():
            try:
                auth = provider.get_auth_status().to_dict()
            except Exception as exc:
                auth = {"state": CredentialState.ERROR.value, "detail": str(exc)[:200]}
            providers.append(
                {
                    **provider.capability_model(),
                    "models": [m.to_dict() for m in provider.list_models()],
                    "auth_status": auth,
                    "usage": provider.usage().to_dict(),
                }
            )
        roles = {}
        for role in ROLES:
            resolved = self.resolve(role)
            cached = self._availability.get(resolved.label)
            # A model that does not belong to its provider is knowable without
            # asking anyone, so report it rather than "not checked": it is a
            # setting to correct, and waiting for a probe to say so hides it.
            availability = cached[1] if cached else self._misconfigured(resolved)
            roles[role] = {
                **resolved.to_dict(),
                "availability": availability.to_dict() if availability else None,
            }
        chain = []
        for one in self.chain("primary"):
            provider = self.provider(one.provider_id)
            cached = self._availability.get(one.label)
            availability = cached[1] if cached else self._misconfigured(one)
            try:
                auth = provider.get_auth_status().to_dict() if provider else {}
            except Exception as exc:          # pragma: no cover - said as an error
                auth = {"state": CredentialState.ERROR.value, "detail": str(exc)[:200]}
            from .vision import sees_images
            chain.append({**one.to_dict(),
                          # Whether it is given pictures, or their words only.
                          "sees_images": sees_images(one.provider_id, one.model_id,
                                                     self.config),
                          "effort": self.effort_on_list(one),
                          "efforts": self.efforts_of(one.provider_id, one.model_id),
                          # Its small model: the one chosen, else the default (its weaker one).
                          "small": self.small_chosen().get((one.provider_id, one.model_id), ""),
                          "small_default": self.small_default(one.provider_id, one.model_id),
                          "small_effort": self._small_effort_on(one),
                          "small_efforts": self.efforts_of(
                              one.provider_id, self.small_chosen().get((one.provider_id, one.model_id))
                              or self.small_default(one.provider_id, one.model_id)),
                          "display_name": getattr(provider, "display_name", one.provider_id),
                          "kind": getattr(provider, "kind", "api"), "auth_status": auth,
                          "availability": availability.to_dict() if availability else None})
        return {
            "providers": providers,
            "chain": chain,
            "answered": self.answered.get("primary", ""),
            "roles": roles,
            "fallback_enabled": bool(self.config.get("model_fallback_enabled")),
            "fallback_target": self.config.get("model_fallback_target"),
            "credential_backend": self.credentials.describe(),
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }


def _by_user(request: Any) -> bool:
    """Whether the call is made by a run the user started with a button."""
    try:
        from ..common.observability.started import by_user
        return by_user(getattr(request, "task", ""))
    except Exception:                    # pragma: no cover - measurement
        return False


def _from_chat(request: Any) -> bool:
    """Whether the call is made for something the user started from the chat (common/observability/started.py) -
    foreground in the subscription's room (models/usage_budget.py tier_of; the user, 2026-11-23)."""
    try:
        from ..common.observability.started import started_from_chat
        return started_from_chat(request)
    except Exception:                    # pragma: no cover - then weighed by its task alone
        return False


def _made_in(request: Any) -> Dict[str, str]:
    """THE RUN AND THE PROJECT A CALL WAS MADE IN, where its request said (`metadata["run"]` - a work run's every call;
    `metadata["project"]`): the usage panel's Work sessions per project (common/modules.py by_class; the user,
    2026-11-22, the redesign's section 39: "work sessions ALSO per project")."""
    said = getattr(request, "metadata", None) or {}
    if not isinstance(said, dict):
        return {"run": "", "project": ""}
    return {"run": str(said.get("run") or ""), "project": str(said.get("project") or "")}


def _module_for(request: Any) -> str:
    """The module the call was made for, where it was said (common/observability/started.py)."""
    try:
        from ..common.observability.started import module_for
        return module_for(request)
    except Exception:                    # pragma: no cover - measurement
        return ""


def _language_of(request: Any) -> str:
    """Which language a call was told to write in, as JSON rows - "" when
    it was not told."""
    language = getattr(request, "language", None)
    if language is None:
        return ""
    try:
        import json
        return json.dumps(language.rules(), ensure_ascii=False)
    except Exception:                    # pragma: no cover - measurement
        return ""


def _takes(function: Any, name: str) -> bool:
    """Whether a callable accepts a keyword of this name.

    The recorder lives with the observability layer and learns new figures
    on its own schedule; passing one it does not take would fail the call
    being recorded, which is a far worse outcome than a missing figure.
    """
    import inspect

    try:
        parameters = inspect.signature(function).parameters
    except (TypeError, ValueError):
        return False
    return name in parameters or any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values())
