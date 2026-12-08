"""Deny-by-default provider egress boundary (M4 provider-egress-policy).

Every provider call — generation, corrective retries, NLU, condensation,
embeddings, evaluation judges — passes `guarded_call`, which permits
transmission only under an explicit (data_class, provider, purpose) grant
and otherwise refuses loudly. There is no silent downgrade, reroute, or
provider switching: an unavailable granted provider fails safely.

Secrets (configured keys, 64-hex credential shapes, transport headers) are
excluded from every payload regardless of ordinary content approval.

Grants are explicit and auditable. A cloud provider has no implicit grant:
the request-scoped BYOK consent selects the data classes the owner enabled on
that connection, and the rebuilt RAG flow carries one owner-approved grant for
exactly one LiteLLM proxy (``rebuild_cloud_grants``). That grant covers only
the classes the rebuild is approved to transmit today; live ERP results and
write-intent payloads remain refused pending recorded owner approval
(SECURITY.md), and a refusal is never a silent downgrade. Local providers
remain the local default and need no cloud consent. Secrets are excluded from
every payload regardless of content consent.
"""

import os
import re
import threading
from typing import Any, Callable

import config

Hex64_RE = re.compile(r"\b[0-9a-fA-F]{64}\b")
LOCAL_PROVIDERS = frozenset({"ollama", "lm_studio"})
_SECRET_ENV_NAMES = (
    "NEXMATE_SERVICE_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY",
    "GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY", "GROQ_API_KEY", "LITELLM_API_KEY",
    "LITELLM_MASTER_KEY", "CUSTOM_OPENAI_API_KEY",
)


class EgressDenied(RuntimeError):
    """A provider transmission was refused by deny-by-default policy."""

    def __init__(self, message: str, code: str = "egress_denied") -> None:
        self.code = code
        super().__init__(message)


# (data_class, provider, purpose) triples explicitly permitted.
# None = uninitialized: check() installs default_generation_grants()
# lazily so tests (set_grants) and operators fully control the table,
# while ordinary startup keeps today's configured behavior working.
_grants: frozenset | None = None

# Every triple check() has actually seen, for the grant-completeness test:
# the test exercises the real call sites and asserts this set is classified by
# its rebuilt-transmission table. Read-only accessor; reset for tests only.
_USED_LOCK = threading.Lock()
_used_transmissions: set[tuple[str, str, str]] = set()


def reset_used_transmissions() -> None:
    """Clear the recorded transmissions (tests only)."""
    with _USED_LOCK:
        _used_transmissions.clear()


def used_transmissions() -> frozenset[tuple[str, str, str]]:
    """Every (data_class, provider, purpose) check() has seen since reset."""
    with _USED_LOCK:
        return frozenset(_used_transmissions)


def set_grants(grants) -> None:
    """Replace the grant table (tests / explicitly approved operators)."""
    global _grants
    _grants = frozenset(tuple(g) for g in grants)


def get_grants() -> frozenset:
    global _grants
    if _grants is None:
        _grants = default_generation_grants()
    return _grants


def default_generation_provider() -> str:
    """Provider selected by configuration (rebuilt default: the proxy)."""
    return os.environ.get("GENERATION_PROVIDER") or config.GENERATION_PROVIDER


def rebuild_cloud_grants() -> frozenset:
    """The explicit, owner-approved cloud grant for the rebuilt RAG flow.

    RAG_REBUILD_SPEC.md §2 approves cloud generation and judging for this
    rebuild through ONE LiteLLM proxy. The grant is provider-scoped: only
    ``config.EGRESS_REBUILD_CLOUD_PROVIDER`` receives it, only for the data
    classes and purposes approved so far, and only while
    ``config.EGRESS_REBUILD_CLOUD_APPROVED`` is true. It is never a template
    for another cloud provider.

    Only pairs an actual call site transmits are granted. Condensation carries
    prompt and history only (``rag.generator.condense_followup``), so company
    content is not granted for ``condense``. The independent evaluation judge
    (GLM-5.3-Flash, ``evaluation/ragas_glm.py``) transmits under the ``eval``
    data class with the ``evaluate`` purpose, so that one pair is granted. An
    unused grant is an over-grant: it widens what could leave the box without a
    caller needing it.

    It does NOT cover everything the rebuilt flow can transmit. Live ERP
    results (``live_result``) and write-intent payloads are deliberately
    excluded: SECURITY.md requires recorded owner approval before that data
    goes to the cloud, and none is recorded. Those calls are refused with
    ``EgressDenied`` until an owner approval is recorded in DECISIONS.md and
    this grant is extended in the same reviewed change.
    """
    if not config.EGRESS_REBUILD_CLOUD_APPROVED:
        return frozenset()
    provider = config.EGRESS_REBUILD_CLOUD_PROVIDER
    grants = {
        (data_class, provider, purpose)
        for data_class in ("prompt", "history")
        for purpose in ("answer", "retry", "condense", "nlu")
    }
    grants |= {
        ("company_content", provider, purpose)
        for purpose in ("answer", "retry", "nlu")
    }
    # Phase 5: the independent RAGAS judge runs through the same approved
    # proxy. "eval" is the judge's data class and "evaluate" its purpose;
    # nothing else is granted for them (deny-by-default stays intact).
    grants.add(("eval", provider, "evaluate"))
    return frozenset(grants)


def default_generation_grants() -> frozenset:
    """Baseline grants for a LOCAL generation provider + local tools.

    A cloud provider is never granted implicitly. It needs either the
    request-scoped BYOK consent with the exact data classes selected on that
    connection, or the one explicit owner-approved rebuild grant
    (``rebuild_cloud_grants``). Local embeddings and the local eval judge
    never leave the box. Local generation providers (Ollama, LM Studio)
    remain the local default and need no cloud consent.
    """
    provider = default_generation_provider()
    grants = {
        ("embedding", config.EGRESS_LOCAL_PROVIDER, "embed"),
        ("embedding", config.EGRESS_LOCAL_PROVIDER, "evaluate"),
        ("eval", "ollama", "evaluate"),
    }
    if provider in LOCAL_PROVIDERS:
        for data_class in ("prompt", "history", "company_content",
                           "live_result"):
            for purpose in ("answer", "retry", "nlu", "condense",
                            "write_intent"):
                grants.add((data_class, provider, purpose))
    grants.update(rebuild_cloud_grants())
    return frozenset(grants)


def _secret_values(extra: tuple[str, ...] = ()) -> list[str]:
    values = []
    for name in _SECRET_ENV_NAMES:
        value = os.environ.get(name)
        if value:
            values.append(value)
    for value in extra:
        if isinstance(value, str) and value:
            values.append(value)
    return values


def assert_no_secrets(text: str, extra_secrets: tuple[str, ...] = ()) -> None:
    """Fail loud if payload text carries secret material.

    ``extra_secrets`` carries the active BYOK key for this turn; it is not an
    environment variable and must never reach a provider prompt or audit body.
    """
    if not isinstance(text, str) or not text:
        return
    lowered = text.lower()
    for secret in _secret_values(extra_secrets):
        if secret.lower() in lowered:
            raise EgressDenied("payload contains secret material")
    if "x-nexmate-key" in lowered:
        raise EgressDenied("payload contains transport credential")
    if Hex64_RE.search(text):
        raise EgressDenied("payload contains credential-shaped material")


def check(data_class: str, provider: str, purpose: str,
          payload_text: str = "", grant: dict | None = None,
          secret_values: tuple[str, ...] = ()) -> None:
    """Permit or refuse a provider transmission (raises EgressDenied).

    ``grant`` is the request-scoped BYOK consent supplied by Frappe for the
    active user model configuration. A local grant is local; a cloud grant
    requires the connection master switch and covers only the declared data
    classes. Provider A's grant never applies to provider B. Without a grant
    the global table is authoritative and only grants local providers.
    """
    global _grants
    if data_class not in config.EGRESS_DATA_CLASSES:
        raise EgressDenied(f"unknown data class {data_class!r}")
    if purpose not in config.EGRESS_PURPOSES:
        raise EgressDenied(f"unknown purpose {purpose!r}")
    with _USED_LOCK:
        _used_transmissions.add((data_class, provider, purpose))
    assert_no_secrets(payload_text, secret_values)
    if grant is not None:
        if not isinstance(grant, dict) or grant.get("provider") != provider:
            raise EgressDenied("model grant does not match the provider")
        if grant.get("local") is True:
            if provider not in LOCAL_PROVIDERS:
                raise EgressDenied("local grant for a non-local provider")
            return
        if grant.get("cloud_consent") is not True:
            raise EgressDenied("cloud data consent is off for this connection", "cloud_consent_required")
        classes = grant.get("data_classes")
        if (not isinstance(classes, (list, tuple))
                or not all(isinstance(item, str)
                           for item in classes)):
            raise EgressDenied("model grant has no valid data classes")
        if data_class not in classes:
            raise EgressDenied(
                f"model grant does not cover data class {data_class!r}",
                "cloud_data_class_denied")
        return
    if _grants is None:
        _grants = default_generation_grants()
    if (data_class, provider, purpose) not in _grants:
        raise EgressDenied(
            f"no grant for {data_class}/{provider}/{purpose}")


def guarded_call(data_class: str, provider: str, purpose: str, fn: Callable,
                 *args: Any, payload_text: str = "", grant: dict | None = None,
                 secret_values: tuple[str, ...] = (), **kwargs: Any) -> Any:
    """Run fn only when the transmission is granted; otherwise refuse."""
    check(data_class, provider, purpose, payload_text, grant=grant,
          secret_values=secret_values)
    return fn(*args, **kwargs)


def contains_marker(text: str) -> bool:
    """Synthetic sensitive-data markers for the test harness (never real)."""
    return isinstance(text, str) and config.EGRESS_MARKER_PREFIX in text
