"""Frappe-owned provider connections and model catalogs (BYOK).

One connection carries one credential and many models. The owner (authenticated
Frappe user) and site are stored on the record and checked on every read or
mutation. Keys are Password fields: write-only here — every summary exposes
only ``has_key`` and the plaintext is decrypted at request time for the
gateway envelope or a connection probe.

Provider endpoints for local/custom services are administrator settings, never
per-user fields. Cloud presets use fixed provider endpoints. A cloud
connection's key is not consent: a master switch plus four per-class switches
(prompt, history, company content, live results) select what may leave the
machine, all default off. This module has no repository imports so the packaged
app stays self-contained.
"""

import re
from datetime import datetime

import frappe

CONNECTION_DOCTYPE = "NexMate Provider Connection"
SETTINGS_DOCTYPE = "NexMate Settings"
CONNECTION_ID_PATTERN = r"[A-Za-z0-9_.~@-]{1,140}"
MAX_LABEL = 120
MAX_MODEL_ID = 140
MAX_KEY = 500
MAX_CONNECTIONS = 50
CONSENT_CLASSES = ("prompt", "history", "company_content", "live_result")
CONSENT_FIELDS = {
    "prompt": "consent_prompt",
    "history": "consent_history",
    "company_content": "consent_company_content",
    "live_result": "consent_live_result",
}

# Mirror of the inference registry (rag/providers.py). Keeping the table here
# preserves app self-containment; the service validates the same keys again.
PROVIDERS = {
    "ollama": {
        "label": "Ollama (local)", "local": True, "consent_required": False,
        "key_required": False, "base_setting": "ollama_base_url",
        "base_required": False, "endpoint": "Inference default",
    },
    "lm_studio": {
        "label": "LM Studio (local)", "local": True, "consent_required": False,
        "key_required": False, "base_setting": "lm_studio_base_url",
        "base_required": True, "endpoint": "",
    },
    "litellm_proxy": {
        "label": "LiteLLM Proxy", "local": False, "consent_required": True,
        "key_required": True, "base_setting": "litellm_proxy_base_url",
        "base_required": True, "endpoint": "",
    },
    "openai": {
        "label": "OpenAI", "local": False, "consent_required": True,
        "key_required": True, "base_setting": None, "base_required": False,
        "endpoint": "https://api.openai.com/v1",
    },
    "anthropic": {
        "label": "Anthropic", "local": False, "consent_required": True,
        "key_required": True, "base_setting": None, "base_required": False,
        "endpoint": "https://api.anthropic.com",
    },
    "gemini": {
        "label": "Google Gemini", "local": False, "consent_required": True,
        "key_required": True, "base_setting": None, "base_required": False,
        "endpoint": "https://generativelanguage.googleapis.com",
    },
    "openrouter": {
        "label": "OpenRouter", "local": False, "consent_required": True,
        "key_required": True, "base_setting": None, "base_required": False,
        "endpoint": "https://openrouter.ai/api/v1",
    },
    "deepseek": {
        "label": "DeepSeek", "local": False, "consent_required": True,
        "key_required": True, "base_setting": None, "base_required": False,
        "endpoint": "https://api.deepseek.com",
    },
    "groq": {
        "label": "Groq", "local": False, "consent_required": True,
        "key_required": True, "base_setting": None, "base_required": False,
        "endpoint": "https://api.groq.com/openai/v1",
    },
    "custom_openai": {
        "label": "Custom OpenAI-compatible", "local": False,
        "consent_required": True, "key_required": True,
        "base_setting": "custom_openai_base_url", "base_required": True,
        "endpoint": "",
    },
}

assert all(spec["local"] != spec["consent_required"] for spec in PROVIDERS.values())


class ProviderConfigError(Exception):
    """Safe, throw-ready failure with no key or provider body."""


class UnknownConnection(ProviderConfigError):
    """Identifier malformed or names no record."""


class NotOwnedConnection(ProviderConfigError):
    """Record exists but belongs to another user or site."""


def _now() -> str:
    try:
        return frappe.utils.now()
    except Exception:
        return datetime.utcnow().isoformat(sep=" ")


def _clean_text(value: object, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > limit:
        return None
    if any(ord(char) < 32 for char in value):
        return None
    return value


def valid_connection_id(value: object) -> bool:
    return (isinstance(value, str)
            and re.fullmatch(CONNECTION_ID_PATTERN, value) is not None)


def settings_doc():
    try:
        return frappe.get_doc(SETTINGS_DOCTYPE, SETTINGS_DOCTYPE)
    except Exception:
        return None


def allow_user_configs() -> bool:
    settings = settings_doc()
    return bool(settings and settings.get("allow_user_model_configs"))


def _admin_base(provider: str, settings=None) -> str | None:
    spec = PROVIDERS[provider]
    setting = spec["base_setting"]
    settings = settings if settings is not None else settings_doc()
    value = settings.get(setting) if settings and setting else None
    return value.strip().rstrip("/") if isinstance(value, str) and value.strip() else None


def settings_summary() -> dict:
    settings = settings_doc()
    providers = {}
    for key, spec in PROVIDERS.items():
        base = _admin_base(key, settings)
        endpoint = base or spec["endpoint"]
        providers[key] = {
            "key": key,
            "label": spec["label"],
            "local": spec["local"],
            "consent_required": spec["consent_required"],
            "key_required": spec["key_required"],
            "base_required": spec["base_required"],
            "base_configured": bool(base) if spec["base_setting"] else True,
            "endpoint": endpoint,
        }
    return {
        "allow_user_configs": bool(settings and settings.get("allow_user_model_configs")),
        "providers": providers,
    }


def _owned(name: str):
    if not valid_connection_id(name):
        raise UnknownConnection("Unknown provider connection.")
    try:
        doc = frappe.get_doc(CONNECTION_DOCTYPE, name, ignore_permissions=True)
    except frappe.DoesNotExistError:
        raise UnknownConnection("Unknown provider connection.") from None
    if (getattr(doc, "owner_user", None) != frappe.session.user
            or getattr(doc, "site", None) != getattr(frappe.local, "site", None)):
        raise NotOwnedConnection(
            "Provider connection is not owned by this user on this site.")
    return doc


def _provider(provider: object) -> str:
    if not isinstance(provider, str) or provider not in PROVIDERS:
        raise ProviderConfigError("Unknown provider.")
    return provider


def _model_row(doc, model_id: str):
    for row in (doc.get("models") or []):
        if getattr(row, "model_id", None) == model_id:
            return row
    return None


def _row_summary(row) -> dict:
    return {
        "model_id": getattr(row, "model_id", "") or "",
        "label": getattr(row, "label", "") or "",
        "enabled": bool(getattr(row, "enabled", 0)),
        "source": getattr(row, "source", "synced") or "synced",
    }


def _consent_flags(doc) -> dict:
    return {
        key: bool(getattr(doc, field, 0))
        for key, field in CONSENT_FIELDS.items()
    }


def _connection_summary(doc) -> dict:
    master = bool(getattr(doc, "cloud_consent", 0))
    flags = _consent_flags(doc) if master else {
        key: False for key in CONSENT_CLASSES
    }
    return {
        "id": doc.name,
        "label": getattr(doc, "label", "") or "",
        "provider": getattr(doc, "provider", "") or "",
        "has_key": bool(getattr(doc, "api_key", None)),
        "cloud_consent": master,
        "consent": {"master": master, **flags},
        "data_classes": [key for key in CONSENT_CLASSES if flags[key]],
        "active_model": getattr(doc, "active_model", "") or "",
        "last_test_status": getattr(doc, "last_test_status", "") or "",
        "last_test_at": getattr(doc, "last_test_at", None),
        "last_sync_at": getattr(doc, "last_sync_at", None),
        "models": [_row_summary(row) for row in (doc.get("models") or [])],
    }


def list_connections(user: str, site: str) -> list[dict]:
    try:
        names = frappe.get_all(
            CONNECTION_DOCTYPE,
            filters={"owner_user": user, "site": site},
            pluck="name",
            limit=MAX_CONNECTIONS,
            order_by="modified desc",
        )
    except Exception:
        raise ProviderConfigError("Provider connections are unavailable.") from None
    result = []
    for name in names:
        try:
            result.append(_connection_summary(_owned(name)))
        except ProviderConfigError:
            continue
    return result


def get_active_summary(user: str, site: str) -> dict | None:
    try:
        rows = frappe.get_all(
            CONNECTION_DOCTYPE,
            filters={"owner_user": user, "site": site},
            fields=["name", "active_model", "label", "provider"],
            limit=MAX_CONNECTIONS,
        )
    except Exception:
        return None
    for row in rows:
        model_id = row.get("active_model")
        if not model_id:
            continue
        return {
            "connection": row.get("name"),
            "label": row.get("label") or "",
            "provider": row.get("provider") or "",
            "model": model_id,
        }
    return None


def _valid_key(key: object) -> bool:
    return (isinstance(key, str) and 0 < len(key) <= MAX_KEY
            and not any(ord(char) < 32 for char in key))


def active_payload(user: str, site: str) -> dict | None:
    """Server-derived config for one turn, or None to use the server default."""
    if not allow_user_configs():
        return None
    active = get_active_summary(user, site)
    if active is None:
        return None
    try:
        doc = _owned(active["connection"])
    except ProviderConfigError:
        return None
    provider = doc.provider
    spec = PROVIDERS.get(provider)
    model_id = active["model"]
    row = _model_row(doc, model_id)
    if spec is None or row is None or not row.enabled:
        return None
    if spec["key_required"]:
        try:
            key = doc.get_password("api_key")
        except Exception:
            return None
        if not _valid_key(key):
            return None
    else:
        key = None
    base = _admin_base(provider)
    if spec["base_required"] and not base:
        return None
    master = bool(spec["consent_required"] and doc.cloud_consent)
    data_classes = []
    if master:
        data_classes = [
            key_name for key_name in CONSENT_CLASSES
            if bool(getattr(doc, CONSENT_FIELDS[key_name], 0))
        ]
    if spec["consent_required"] and not master:
        # The key is not consent. Do not put it in an envelope that cannot
        # use it; the gateway refuses the turn with a settings message.
        key = None
    return {
        "provider": provider,
        "model": model_id,
        "base_url": base,
        "api_key": key,
        "cloud_consent": master,
        "data_classes": data_classes,
    }


def save_connection(user: str, site: str, name: str | None, label: object,
                    provider: object, api_key: object, cloud_consent: bool,
                    clear_key: bool, *, consent_prompt: bool = False,
                    consent_history: bool = False,
                    consent_company_content: bool = False,
                    consent_live_result: bool = False) -> dict:
    provider = _provider(provider)
    spec = PROVIDERS[provider]
    label = _clean_text(label, MAX_LABEL) or spec["label"]
    if name:
        doc = _owned(name)
    else:
        doc = frappe.new_doc(CONNECTION_DOCTYPE)
        doc.owner_user = user
        doc.site = site
    if getattr(doc, "provider", None) != provider:
        doc.set("models", [])
        doc.active_model = None
    doc.provider = provider
    doc.label = label

    if api_key in (None, ""):
        api_key = None
    elif not _valid_key(api_key) or not isinstance(api_key, str):
        raise ProviderConfigError("Invalid API key.")
    if spec["key_required"]:
        if api_key is not None:
            doc.api_key = api_key
        elif clear_key:
            doc.api_key = None
            doc.active_model = None
        elif not getattr(doc, "api_key", None):
            raise ProviderConfigError("An API key is required for this provider.")
    else:
        if api_key is not None:
            raise ProviderConfigError("This provider does not use an API key.")
        doc.api_key = None

    if not spec["consent_required"] and cloud_consent:
        raise ProviderConfigError("This provider does not use cloud consent.")
    flags = {
        "prompt": bool(consent_prompt),
        "history": bool(consent_history),
        "company_content": bool(consent_company_content),
        "live_result": bool(consent_live_result),
    }
    if not spec["consent_required"]:
        flags = {key: False for key in CONSENT_CLASSES}
    master = bool(spec["consent_required"] and cloud_consent)
    doc.cloud_consent = 1 if master else 0
    for key_name, field in CONSENT_FIELDS.items():
        setattr(doc, field, 1 if master and flags[key_name] else 0)
    doc.consent_at = _now() if master else None
    doc.save(ignore_permissions=True)
    return _connection_summary(doc)


def delete_connection(user: str, site: str, name: str) -> dict:
    doc = _owned(name)
    frappe.delete_doc(CONNECTION_DOCTYPE, doc.name, ignore_permissions=True)
    return {"deleted": True}


def save_model(user: str, site: str, name: str, model_id: object,
               label: object, enabled: bool) -> dict:
    doc = _owned(name)
    model_id = _clean_text(model_id, MAX_MODEL_ID)
    if model_id is None:
        raise ProviderConfigError("Invalid model ID.")
    row = _model_row(doc, model_id)
    if row is None:
        doc.append("models", {
            "model_id": model_id,
            "label": _clean_text(label, MAX_LABEL) or "",
            "enabled": 1 if enabled else 0,
            "source": "manual",
        })
    else:
        row.enabled = 1 if enabled else 0
        cleaned = _clean_text(label, MAX_LABEL)
        if cleaned:
            row.label = cleaned
        if not enabled and doc.active_model == model_id:
            doc.active_model = None
    doc.save(ignore_permissions=True)
    row = _model_row(doc, model_id)
    return _row_summary(row)


def delete_model(user: str, site: str, name: str, model_id: object) -> dict:
    doc = _owned(name)
    model_id = _clean_text(model_id, MAX_MODEL_ID)
    row = _model_row(doc, model_id) if model_id else None
    if row is None:
        raise ProviderConfigError("Unknown model.")
    doc.set("models", [item for item in doc.models
                       if getattr(item, "model_id", None) != model_id])
    if doc.active_model == model_id:
        doc.active_model = None
    doc.save(ignore_permissions=True)
    return {"deleted": True}


def set_active(user: str, site: str, name: str | None,
               model_id: str | None) -> dict:
    if name is None or model_id is None:
        for row in frappe.get_all(
                CONNECTION_DOCTYPE,
                filters={"owner_user": user, "site": site,
                         "active_model": ("is", "set")},
                pluck="name", limit=MAX_CONNECTIONS):
            doc = _owned(row)
            doc.active_model = None
            doc.save(ignore_permissions=True)
        return {"active": None}
    doc = _owned(name)
    row = _model_row(doc, _clean_text(model_id, MAX_MODEL_ID) or "")
    if row is None or not row.enabled:
        raise ProviderConfigError("Choose an enabled model for this connection.")
    for other in frappe.get_all(
            CONNECTION_DOCTYPE,
            filters={"owner_user": user, "site": site,
                     "active_model": ("is", "set")},
            pluck="name", limit=MAX_CONNECTIONS):
        if other == doc.name:
            continue
        other_doc = _owned(other)
        other_doc.active_model = None
        other_doc.save(ignore_permissions=True)
    doc.active_model = row.model_id
    doc.save(ignore_permissions=True)
    return {"active": {"connection": doc.name, "model": row.model_id}}


def connection_payload(user: str, site: str, name: str) -> dict:
    """Bounded provider probe payload; the key never leaves this boundary."""
    doc = _owned(name)
    spec = PROVIDERS.get(doc.provider)
    if spec is None:
        raise ProviderConfigError("Unknown provider.")
    key = None
    if spec["key_required"]:
        try:
            key = doc.get_password("api_key")
        except Exception:
            key = None
        if not _valid_key(key):
            raise ProviderConfigError("This provider needs a saved key.")
    base = _admin_base(doc.provider)
    if spec["base_required"] and not base:
        raise ProviderConfigError(
            "The administrator has not configured this provider endpoint.")
    return {
        "provider": doc.provider,
        "base_url": base,
        "api_key": key,
        "cloud_consent": bool(spec["consent_required"] and doc.cloud_consent),
    }


def set_test_status(user: str, site: str, name: str, result: dict) -> dict:
    doc = _owned(name)
    code = result.get("code") if isinstance(result, dict) else None
    doc.last_test_at = _now()
    doc.last_test_status = code if isinstance(code, str) and len(code) <= 40 else "provider_error"
    doc.save(ignore_permissions=True)
    return _connection_summary(doc)


def apply_models(user: str, site: str, name: str, result: dict) -> dict:
    """Merge discovered IDs into the catalog; manual rows and choices survive."""
    doc = _owned(name)
    ok = isinstance(result, dict) and result.get("ok") is True
    models = result.get("models") if ok and isinstance(result, dict) else None
    if isinstance(models, list):
        existing = {getattr(row, "model_id", None)
                    for row in (doc.get("models") or [])}
        for item in models[:200]:
            model_id = _clean_text(item, MAX_MODEL_ID)
            if model_id is None or model_id in existing:
                continue
            doc.append("models", {
                "model_id": model_id, "label": "", "enabled": 1,
                "source": "synced",
            })
            existing.add(model_id)
        doc.last_sync_at = _now()
    doc.last_test_at = _now()
    code = result.get("code") if isinstance(result, dict) else None
    doc.last_test_status = code if isinstance(code, str) and len(code) <= 40 else "provider_error"
    doc.save(ignore_permissions=True)
    return _connection_summary(doc)
