"""Provider connection probes for the BYOK settings UI.

The gateway is the only caller (service-authenticated). The probe contacts the
provider's models endpoint with the saved key and never sends a question,
conversation history or company content. Errors are reduced to a known code;
the provider response body, headers and key are never returned or logged.
"""

from types import SimpleNamespace

from rag.providers import validate_connection


def check_provider(payload: dict, *, include_models: bool = True) -> dict:
    config = SimpleNamespace(
        provider=payload["provider"],
        base_url=payload.get("base_url"),
        api_key=payload.get("api_key"),
    )
    check = validate_connection(config)
    result = {
        "ok": check.ok,
        "code": check.code,
        "detail": check.detail,
    }
    if include_models:
        result["models"] = list(check.models)
    return result
