"""Provider registry/adapter for BYOK and local models.

One preset table owns the LiteLLM route, completion base, model-discovery
URL/headers/parser, locality and consent rules. Frappe owns credentials and
the active connection/model; the service layer passes a bounded, server-derived
config for one turn. No provider key is ever browser state.

The single LiteLLM ``completion`` call site lives here so the egress guard
still has one transmission point to audit.
"""

import os
from dataclasses import dataclass

import requests
from litellm import completion

CONSENT_DATA_CLASSES = ("prompt", "history", "company_content", "live_result")
LOCAL_PROVIDERS = frozenset({"ollama", "lm_studio"})
CLOUD_PROVIDERS = frozenset({
    "litellm_proxy", "openai", "anthropic", "gemini", "openrouter",
    "deepseek", "groq", "custom_openai",
})
PROVIDER_KEYS = (
    "ollama", "lm_studio", "litellm_proxy", "openai", "anthropic",
    "gemini", "openrouter", "deepseek", "groq", "custom_openai",
)
ERROR_CODES = (
    "invalid_key", "model_not_found", "rate_limited", "unreachable",
    "bad_base_url", "provider_error",
)
ANTHROPIC_VERSION = "2023-06-01"
MODELS_TIMEOUT_SECONDS = 10


class ProviderError(RuntimeError):
    """Sanitized provider failure; only a known code crosses the boundary."""

    def __init__(self, code: str, detail: str = ""):
        self.code = code if code in ERROR_CODES else "provider_error"
        self.detail = detail if isinstance(detail, str) else ""
        super().__init__(self.code)


@dataclass(frozen=True)
class ProviderPreset:
    key: str
    label: str
    litellm_prefix: str
    base_setting: str | None = None
    fixed_base: str | None = None
    local: bool = False
    consent_required: bool = True
    key_required: bool = True
    base_required: bool = False
    base_style: str = "root"          # root | v1 | fixed | none
    models_url: str | None = None     # absolute; dynamic ones use models_kind
    models_kind: str = "openai"       # openai | ollama | anthropic | gemini
    models_auth: str = "bearer"       # bearer | none | anthropic | gemini

    def model_string(self, model: str) -> str:
        return f"{self.litellm_prefix}{model}"


PROVIDER_PRESETS = {
    "ollama": ProviderPreset(
        "ollama", "Ollama (local)", "ollama_chat/",
        base_setting="ollama_base_url", local=True, consent_required=False,
        key_required=False, base_required=False, base_style="root",
        models_kind="ollama", models_auth="none"),
    "lm_studio": ProviderPreset(
        "lm_studio", "LM Studio (local)", "lm_studio/",
        base_setting="lm_studio_base_url", local=True, consent_required=False,
        key_required=False, base_required=True, base_style="v1",
        models_kind="openai", models_auth="none"),
    "litellm_proxy": ProviderPreset(
        "litellm_proxy", "LiteLLM Proxy", "litellm_proxy/",
        base_setting="litellm_proxy_base_url", local=False, consent_required=True,
        key_required=True, base_required=True, base_style="root",
        models_kind="openai", models_auth="bearer"),
    "openai": ProviderPreset(
        "openai", "OpenAI", "openai/", fixed_base="https://api.openai.com/v1",
        local=False, consent_required=True, key_required=True,
        base_required=False, base_style="fixed",
        models_url="https://api.openai.com/v1/models",
        models_kind="openai", models_auth="bearer"),
    "anthropic": ProviderPreset(
        "anthropic", "Anthropic", "anthropic/", local=False,
        consent_required=True, key_required=True, base_required=False,
        base_style="none", models_url="https://api.anthropic.com/v1/models",
        models_kind="anthropic", models_auth="anthropic"),
    "gemini": ProviderPreset(
        "gemini", "Google Gemini", "gemini/", local=False,
        consent_required=True, key_required=True, base_required=False,
        base_style="none",
        models_url="https://generativelanguage.googleapis.com/v1beta/models",
        models_kind="gemini", models_auth="gemini"),
    "openrouter": ProviderPreset(
        "openrouter", "OpenRouter", "openrouter/", local=False,
        consent_required=True, key_required=True, base_required=False,
        base_style="none",
        models_url="https://openrouter.ai/api/v1/models",
        models_kind="openai", models_auth="bearer"),
    "deepseek": ProviderPreset(
        "deepseek", "DeepSeek", "deepseek/", local=False,
        consent_required=True, key_required=True, base_required=False,
        base_style="none", models_url="https://api.deepseek.com/models",
        models_kind="openai", models_auth="bearer"),
    "groq": ProviderPreset(
        "groq", "Groq", "groq/", local=False, consent_required=True,
        key_required=True, base_required=False, base_style="none",
        models_url="https://api.groq.com/openai/v1/models",
        models_kind="openai", models_auth="bearer"),
    "custom_openai": ProviderPreset(
        "custom_openai", "Custom OpenAI-compatible", "openai/",
        base_setting="custom_openai_base_url", local=False,
        consent_required=True, key_required=True, base_required=True,
        base_style="v1", models_kind="openai", models_auth="bearer"),
}

assert set(PROVIDER_PRESETS) == set(PROVIDER_KEYS)
assert set(CLOUD_PROVIDERS) == {k for k, p in PROVIDER_PRESETS.items() if not p.local}


@dataclass(frozen=True)
class ProviderCheck:
    ok: bool
    code: str
    detail: str = ""
    models: tuple[str, ...] = ()


def preset_for(provider: object) -> ProviderPreset:
    preset = PROVIDER_PRESETS.get(provider) if isinstance(provider, str) else None
    if preset is None:
        raise ProviderError("provider_error", "unknown provider")
    return preset


provider_for = preset_for


def _clean_base(base: object) -> str:
    if not isinstance(base, str) or not base or base != base.strip():
        raise ProviderError("bad_base_url")
    if any(ch.isspace() or ord(ch) < 32 for ch in base):
        raise ProviderError("bad_base_url")
    from urllib.parse import urlsplit
    try:
        parsed = urlsplit(base)
    except ValueError:
        raise ProviderError("bad_base_url") from None
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or len(base) > 500):
        raise ProviderError("bad_base_url")
    try:
        parsed.port
    except ValueError:
        raise ProviderError("bad_base_url") from None
    return base.rstrip("/")


def _with_v1(base: str) -> str:
    base = _clean_base(base)
    return base if base.endswith("/v1") else base + "/v1"


def _root(base: str) -> str:
    base = _clean_base(base)
    return base[:-3] if base.endswith("/v1") else base


def resolve_base(preset: ProviderPreset, base: object) -> str | None:
    """Administrator/site base for a connection; env fallback only for Ollama."""
    value = base if isinstance(base, str) else ""
    if not value.strip() and preset.key == "ollama":
        value = os.environ.get("OLLAMA_BASE_URL") or ""
    if not value.strip():
        if preset.base_required:
            raise ProviderError("bad_base_url", "endpoint unconfigured")
        return preset.fixed_base
    value = _clean_base(value)
    if preset.base_style == "v1":
        return _with_v1(value)
    if preset.base_style == "root":
        return _root(value)
    if preset.base_style == "fixed":
        return value
    return value


def completion_kwargs(preset: ProviderPreset, config) -> dict:
    kwargs = {}
    base = resolve_base(preset, getattr(config, "base_url", None))
    if base:
        kwargs["api_base"] = base
    key = getattr(config, "api_key", None)
    if key:
        kwargs["api_key"] = key
    return kwargs


def _models_url(preset: ProviderPreset, config) -> str:
    if preset.models_url:
        return preset.models_url
    base = resolve_base(preset, getattr(config, "base_url", None))
    if not base:
        raise ProviderError("bad_base_url", "endpoint unconfigured")
    if preset.models_kind == "ollama":
        return base + "/api/tags"
    return _with_v1(base) + "/models"


def _headers(preset: ProviderPreset, key: object) -> dict:
    headers = {"Accept": "application/json"}
    if preset.models_auth == "bearer" and isinstance(key, str) and key:
        headers["Authorization"] = f"Bearer {key}"
    elif preset.models_auth == "anthropic":
        headers["x-api-key"] = key if isinstance(key, str) else ""
        headers["anthropic-version"] = ANTHROPIC_VERSION
    elif preset.models_auth == "gemini":
        headers["x-goog-api-key"] = key if isinstance(key, str) else ""
    return headers


def _parse_models(preset: ProviderPreset, data: object) -> list[str]:
    if not isinstance(data, dict):
        raise ProviderError("provider_error", "invalid models response")
    names: list[str] = []
    if preset.models_kind == "ollama":
        values = data.get("models")
        if not isinstance(values, list):
            raise ProviderError("provider_error", "invalid models response")
        for item in values:
            name = ((item.get("name") or item.get("model"))
                    if isinstance(item, dict) else None)
            if isinstance(name, str) and name:
                names.append(name)
    elif preset.models_kind == "gemini":
        values = data.get("models")
        if not isinstance(values, list):
            raise ProviderError("provider_error", "invalid models response")
        for item in values:
            name = item.get("name") if isinstance(item, dict) else None
            if isinstance(name, str) and name:
                names.append(name.removeprefix("models/"))
    else:
        values = data.get("data")
        if not isinstance(values, list):
            raise ProviderError("provider_error", "invalid models response")
        for item in values:
            name = item.get("id") if isinstance(item, dict) else None
            if isinstance(name, str) and name:
                names.append(name)
    seen = set()
    out = []
    for name in names:
        if name not in seen and len(name) <= 140:
            seen.add(name)
            out.append(name)
    return sorted(out)


def _status_error(status: int) -> ProviderError:
    if status in (401, 403):
        return ProviderError("invalid_key")
    if status == 404:
        return ProviderError("bad_base_url")
    if status == 429:
        return ProviderError("rate_limited")
    if 500 <= status <= 599:
        return ProviderError("provider_error")
    return ProviderError("provider_error", f"http_{status}")


def fetch_available_models(config) -> tuple[str, ...]:
    preset = preset_for(getattr(config, "provider", None))
    url = _models_url(preset, config)
    headers = _headers(preset, getattr(config, "api_key", None))
    try:
        with requests.Session() as client:
            client.trust_env = False
            response = client.get(url, headers=headers, timeout=MODELS_TIMEOUT_SECONDS,
                                  allow_redirects=False, stream=True)
            try:
                status = response.status_code
                if status != 200:
                    raise _status_error(status)
                raw = response.content
            finally:
                response.close()
        import json
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeError):
            raise ProviderError("provider_error", "invalid models response") from None
        return tuple(_parse_models(preset, data))
    except ProviderError:
        raise
    except requests.Timeout:
        raise ProviderError("unreachable", "timeout") from None
    except requests.RequestException:
        raise ProviderError("unreachable") from None


def validate_connection(config) -> ProviderCheck:
    try:
        models = fetch_available_models(config)
        return ProviderCheck(True, "connected", "", models)
    except ProviderError as exc:
        return ProviderCheck(False, exc.code, exc.detail)


def map_completion_error(exc: Exception) -> ProviderError:
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    if status in (401, 403) or "authentication" in name:
        return ProviderError("invalid_key")
    if status == 404 or "notfound" in name or (
            status == 400 and "model" in text):
        return ProviderError("model_not_found")
    if status == 429 or "ratelimit" in name:
        return ProviderError("rate_limited")
    if "timeout" in name:
        return ProviderError("unreachable", "timeout")
    if "apiconnection" in name or "connectionerror" in name:
        return ProviderError("unreachable")
    return ProviderError("provider_error")


def _call(config, messages, *, stream: bool, timeout: float,
          num_retries: int, max_tokens: int | None = None):
    provider = getattr(config, "provider", None)
    preset = PROVIDER_PRESETS.get(provider) if isinstance(provider, str) else None
    if preset is None:
        # Server-default `GENERATION_PROVIDER` stays configurable for any
        # LiteLLM route; only the BYOK matrix is a fixed preset table.
        if not isinstance(provider, str) or not provider:
            raise ProviderError("provider_error", "unknown provider")
        model = f"{provider}/{config.model}"
        kwargs = {}
    else:
        model = preset.model_string(config.model)
        kwargs = completion_kwargs(preset, config)
    if max_tokens is not None:
        if (not isinstance(max_tokens, int) or isinstance(max_tokens, bool)
                or max_tokens <= 0):
            raise ProviderError("provider_error", "invalid max_tokens")
        kwargs["max_tokens"] = max_tokens
    try:
        return completion(
            model=model,
            messages=messages,
            temperature=0.2,
            timeout=timeout,
            num_retries=num_retries,
            stream=stream,
            **kwargs,
        )
    except ProviderError:
        raise
    except Exception as exc:
        raise map_completion_error(exc) from None


def complete_text(config, messages, *, timeout: float = 120,
                  num_retries: int = 1, max_tokens: int | None = None) -> str:
    response = _call(config, messages, stream=False, timeout=timeout,
                     num_retries=num_retries, max_tokens=max_tokens)
    try:
        answer = response.choices[0].message.content
    except Exception:
        raise ProviderError("provider_error") from None
    return answer if isinstance(answer, str) else ""


def stream_chat_completion(config, messages, *, timeout: float = 120,
                           num_retries: int = 1,
                           max_tokens: int | None = None):
    response = _call(config, messages, stream=True, timeout=timeout,
                     num_retries=num_retries, max_tokens=max_tokens)
    try:
        for chunk in response:
            choices = getattr(chunk, "choices", None)
            if not choices:
                continue
            delta = getattr(choices[0], "delta", None)
            piece = getattr(delta, "content", None) if delta else None
            if isinstance(piece, str) and piece:
                yield piece
    except ProviderError:
        raise
    except Exception as exc:
        raise map_completion_error(exc) from None
