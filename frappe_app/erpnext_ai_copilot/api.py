import json
import logging
import math
import re
import unicodedata
from urllib.parse import urlsplit

import frappe
import requests

from erpnext_ai_copilot import (
    conversations, doctype_meta, erpnext_read, policy_limits, provider_config,
)


logger = logging.getLogger("nexmate.gateway")
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_QUESTION_CHARS = 2000
CONNECT_TIMEOUT_SECONDS = 5
DEFAULT_INFERENCE_TIMEOUT_SECONDS = 300
MAX_INFERENCE_TIMEOUT_SECONDS = 900
# `mode` is deliberately absent: capability is derived from the session
# user's roles, so a browser-supplied mode is refused as an unsupported field
# rather than accepted and ignored. The Desk selector is already disabled
# client-side.
ALLOWED_FORM_FIELDS = frozenset({"cmd", "question", "conversation_id"})
CONVERSATION_FORM_FIELDS = frozenset({"cmd", "conversation_id"})
MODEL_READ_FIELDS = frozenset({"cmd"})
MODEL_SAVE_FIELDS = frozenset({
    "cmd", "config_id", "label", "provider", "api_key", "cloud_consent",
    "clear_key", "consent_prompt", "consent_history",
    "consent_company_content", "consent_live_result",
})
MODEL_MODEL_FIELDS = frozenset({
    "cmd", "config_id", "model_id", "label", "enabled",
})
MODEL_ACTION_FIELDS = frozenset({"cmd", "config_id"})
MODEL_DELETE_FIELDS = frozenset({"cmd", "config_id", "model_id"})
MODEL_ACTIVE_FIELDS = frozenset({"cmd", "config_id", "model_id"})
PROVIDER_ERROR_CODES = frozenset({
    "invalid_key", "model_not_found", "rate_limited", "unreachable",
    "bad_base_url", "provider_error",
})
RESPONSE_FIELDS = (
    "answer", "sources", "confidence", "route", "mode", "conversation_id", "version_info",
)
SAFE_EGRESS_ERROR_CODES = frozenset({
    "cloud_consent_required", "cloud_data_class_denied",
})


def _egress_error_code(response) -> str | None:
    """Read a bounded 403 body and return a known safe egress code."""
    try:
        raw = bytearray()
        for chunk in response.iter_content(chunk_size=1024):
            raw.extend(chunk)
            if len(raw) > 4096:
                return None
        data = json.loads(raw)
        code = data.get("detail") if isinstance(data, dict) else None
        return code if code in SAFE_EGRESS_ERROR_CODES else None
    except Exception:
        return None


def _egress_error_message(code: str) -> str:
    if code == "cloud_consent_required":
        return ("Cloud data consent is off for this connection. "
                "Enable it in Model settings.")
    if code == "cloud_data_class_denied":
        return ("The selected cloud data classes do not cover this request. "
                "Enable the needed classes in Model settings.")
    return code

# --- U5 authorized ERPNext read seam -------------------------------------
# Inference may REQUEST a read. It may never authorize or execute one. Frappe
# performs the read under the live session user and returns only the authorized,
# minimized result. These names are protocol constants, not caller input.
READ_REQUEST_FIELD = "read_request"
AUTHORIZED_CONTEXT_FIELD = "authorized_context"
# NOTE: the round budget and payload bounds are administrator-configured
# within immutable ceilings; see ``policy_limits``. There are deliberately no
# numeric bound constants here — a second copy would drift from the single
# source of truth.

# --- Incremental answer delivery (x-style-desk-chat-ui) ---------------------
# `/orchestrate` remains the only upstream route. Conversation turns carry a
# server-constructed `Accept: application/x-ndjson` header — transport
# metadata built here, never browser input (the form-field allowlist is
# unchanged) — and an NDJSON response is relayed as display-only realtime
# events while the validated final response stays the source of truth.
NDJSON_ACCEPT = "application/x-ndjson"
STREAM_EVENT = "nexmate_chat_delta"
MAX_STREAM_DELTAS = 512


def _valid_identity(value: object) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= 255
            and value == value.strip()
            and not any(unicodedata.category(char).startswith("C") for char in value))


def _valid_key(value: object) -> bool:
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-fA-F]{64}", value) is None:
        return False
    lowered = value.lower()
    return not any(lowered == lowered[:size] * (64 // size)
                   for size in (1, 2, 4, 8, 16, 32))


def _inference_base() -> str | None:
    base = frappe.conf.get("copilot_api_base")
    if not isinstance(base, str) or not base or base != base.strip():
        return None
    try:
        parsed = urlsplit(base)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment
                or any(char.isspace() or ord(char) < 32 for char in base)):
            return None
        parsed.port
    except ValueError:
        return None
    return base.rstrip("/")


def _inference_url() -> str | None:
    base = _inference_base()
    return f"{base}/orchestrate" if base else None


def _inference_timeout() -> float | None:
    value = frappe.conf.get("nexmate_inference_timeout", DEFAULT_INFERENCE_TIMEOUT_SECONDS)
    if (type(value) not in (int, float)
            or not 0 < value <= MAX_INFERENCE_TIMEOUT_SECONDS
            or not math.isfinite(value)):
        return None
    return float(value)


def _user_roles(user: str) -> list[str]:
    """The authenticated user's actual Frappe roles, read live and once.

    Fails closed to an empty list. Capability derivation and authorization-scope
    construction both consume this single per-request read rather than each
    calling ``frappe.get_roles()`` separately.
    """
    try:
        return [role for role in frappe.get_roles(user)
                if _valid_identity(role)]
    except Exception:
        # A raising role lookup never yields elevation.
        logger.warning("role_lookup_failed")
        return []


#: Sentinel for "caller did not supply a resolved mapping". Distinct from
#: ``None``, which means "resolved and unusable" and must not trigger a
#: second resolution (and a second warning).
_UNSET_MAPPING = object()


def capability_for_user(user: str, roles: list[str] | None = None,
                        mapping=_UNSET_MAPPING) -> str:
    """Derive the live NexMate capability for ``user``.

    Only an explicit matching role selects ``developer``; everything else is
    ``employee``. There is no implicit System Manager or Administrator
    elevation, and no caching: the Frappe Role store is the sole source of
    truth and this runs on every request. Malformed configuration or a failing
    role lookup fails closed to ``employee``.

    The role list resolves through :func:`_developer_role_mapping`, the one
    authoritative path: ``NexMate Settings`` when configured, otherwise the
    ``site_config`` value. Callers that already resolved it (one settings read
    per request) pass it as ``mapping`` — including an unusable (``None``)
    result, which must not trigger a second resolution and a second warning.
    """
    if mapping is _UNSET_MAPPING:
        mapping = _developer_role_mapping()
    if not mapping:
        return "employee"
    actual = _user_roles(user) if roles is None else roles
    return "developer" if any(role in mapping for role in actual) else "employee"


def _developer_role_mapping():
    """Resolve the effective developer-role list, or None when unusable.

    Single authoritative path for role-list resolution (design D19): Settings
    when proven saved, ``site_config`` as fallback for genuine absence only.
    Returns None for a malformed mapping (after logging) and for an
    unreadable role source (after a distinct log line) so callers skip the
    role lookup entirely and fail closed; returns a (possibly empty) list
    otherwise. An empty list means ``employee`` for everyone, with no
    warning: it is a valid configured state.
    """
    mapping, source = policy_limits.resolve_developer_roles()
    if source == "unavailable":
        # The role source could not be read at all. This is a failure, not
        # absence: never fall back to site_config on an unreadable store.
        # (A malformed site_config value arrives here as (None, "site_config")
        # instead, and takes the invalid branch below.)
        logger.warning("developer_role_source_unavailable")
        return None
    if (not isinstance(mapping, list)
            or not all(_valid_identity(role) for role in mapping)):
        logger.warning("invalid_developer_roles_config")
        return None
    return mapping


# Retained name for existing callers and tests.
_mode_for_user = capability_for_user


SCOPE_DERIVED_BY_MARKER = "frappe-gateway"


def _authz_scope(user: str, site: str, mode: str, roles: list[str] | None = None) -> dict:
    """Frappe-derived retrieval authorization scope (M4 acl-aware-retrieval).

    Authoritative by construction: site from the server, tiers from the
    derived persona (employee stays public-tier — no access expansion),
    roles from the authenticated user's actual roles (developer only).
    Inference validates structure and consistency only; it never grants
    authorization.

    ``roles`` reuses the single per-request role read taken for capability
    derivation so the request performs one lookup, not two.
    """
    if mode == "employee":
        return {"site": site, "tiers": ["public"], "roles": [],
                "derived_by": SCOPE_DERIVED_BY_MARKER}
    actual = _user_roles(user) if roles is None else roles
    return {"site": site, "tiers": ["public", "site", "restricted"],
            "roles": list(actual or []), "derived_by": SCOPE_DERIVED_BY_MARKER}


def _validate_final(data: dict, key: str, envelope: dict) -> dict | str:
    """Validate a final upstream payload against the response contract."""
    if not set(RESPONSE_FIELDS) <= data.keys():
        return "gateway_upstream_protocol_error"
    result = {field: data[field] for field in RESPONSE_FIELDS}
    expected_id = (envelope.get("conversation") or {}).get("id")
    if (not isinstance(result["answer"], str)
            or not isinstance(result["sources"], list)
            or not all(isinstance(source, dict) for source in result["sources"])
            or result["confidence"] not in ("high", "low", "no_match")
            or result["route"] not in ("erpnext", "code", "rag", "smalltalk",
                                       "capability", "clarify", "out_of_scope")
            or result["mode"] != envelope["mode"]
            or result["conversation_id"] != expected_id
            or not isinstance(result["version_info"], dict)):
        return "gateway_upstream_protocol_error"
    # The intent is upstream-only and never forwarded to the browser. It is
    # strict-validated in ask() before any proposal is created.
    intent = data.get("write_intent")
    if isinstance(intent, dict):
        result["_write_intent"] = intent
    # Scan the COMPLETE payload, including intent fields and reason, after
    # attaching it: a credential placed in the intent must not reach the
    # projection, audit details or a persisted proposal.
    serialized = json.dumps(result).lower()
    if key.lower() in serialized or "x-nexmate-key" in serialized:
        return "gateway_upstream_protocol_error"
    return result


def _parse_turn_json(response, key: str, envelope: dict) -> dict | str:
    """Buffered parse of one complete JSON turn (size-bounded)."""
    raw = bytearray()
    for chunk in response.iter_content(chunk_size=8192):
        raw.extend(chunk)
        if len(raw) > MAX_RESPONSE_BYTES:
            return "gateway_upstream_response_too_large"
    data = json.loads(raw)
    if not isinstance(data, dict):
        return "gateway_upstream_protocol_error"
    # A peer may answer a turn with a read REQUEST instead of a final
    # answer. That is a protocol branch, not a response: it is recognised
    # here and handed back for Frappe-side execution. The requested read is
    # untrusted input and is validated by the adapter, not here.
    if READ_REQUEST_FIELD in data and not set(RESPONSE_FIELDS) <= data.keys():
        requested = data[READ_REQUEST_FIELD]
        if not isinstance(requested, dict):
            return "gateway_upstream_protocol_error"
        return {"_read_request": requested}
    return _validate_final(data, key, envelope)


def _forward(url: str, key: str, envelope: dict, read_timeout: float) -> dict | str:
    """One buffered upstream turn; behavior is unchanged by this refactor."""
    try:
        with requests.Session() as client:
            client.trust_env = False
            with client.post(url, json=envelope, headers={"X-NexMate-Key": key},
                             timeout=(CONNECT_TIMEOUT_SECONDS, read_timeout),
                             allow_redirects=False, stream=True) as response:
                if response.status_code != 200:
                    if response.status_code == 403:
                        code = _egress_error_code(response)
                        if code is not None:
                            return code
                    return "gateway_upstream_http_error"
                return _parse_turn_json(response, key, envelope)
    except requests.Timeout:
        return "gateway_upstream_timeout"
    except (requests.exceptions.ChunkedEncodingError, requests.exceptions.ContentDecodingError,
            ValueError, UnicodeError, RecursionError):
        return "gateway_upstream_protocol_error"
    except requests.RequestException:
        return "gateway_upstream_transport_error"


def _model_context() -> tuple[str, str]:
    """Authenticated user + site for model-settings methods.

    These methods do not need the inference credential: a user must be able
    to manage their records even while inference is down. The connection
    test separately requires the gateway configuration.
    """
    user = _authenticated_user()
    site = getattr(frappe.local, "site", None)
    if not _valid_identity(user) or not _valid_identity(site):
        frappe.throw("NexMate gateway configuration error.")
    return user, site


def _provider_request(path: str, payload: dict, key: str, base: str,
                      read_timeout: float) -> dict:
    """Relay one owner-checked provider probe/discovery to inference.

    The request contains the saved provider key; neither the key nor the
    provider response body is returned to the browser.
    """
    def failure(code: str) -> dict:
        return {"ok": False, "code": code, "detail": "", "models": []}

    try:
        with requests.Session() as client:
            client.trust_env = False
            with client.post(
                base + path,
                json=payload,
                headers={"X-NexMate-Key": key},
                timeout=(CONNECT_TIMEOUT_SECONDS, read_timeout),
                allow_redirects=False,
                stream=True,
            ) as response:
                if response.status_code != 200:
                    return failure("provider_error")
                raw = bytearray()
                for chunk in response.iter_content(chunk_size=8192):
                    raw.extend(chunk)
                    if len(raw) > MAX_RESPONSE_BYTES:
                        return failure("provider_error")
                data = json.loads(raw)
        if not isinstance(data, dict):
            return failure("provider_error")
        code = data.get("code")
        if not isinstance(code, str) or code not in PROVIDER_ERROR_CODES:
            code = "connected" if data.get("ok") is True else "provider_error"
        detail = data.get("detail")
        if not isinstance(detail, str) or len(detail) > 200:
            detail = ""
        models = []
        if isinstance(data.get("models"), list):
            for item in data["models"][:200]:
                if isinstance(item, str) and 0 < len(item) <= 140:
                    models.append(item)
        return {
            "ok": data.get("ok") is True,
            "code": code,
            "detail": detail,
            "models": models,
        }
    except requests.Timeout:
        return failure("unreachable")
    except (requests.exceptions.ChunkedEncodingError,
            requests.exceptions.ContentDecodingError, ValueError,
            UnicodeError, RecursionError):
        return failure("provider_error")
    except requests.RequestException:
        return failure("unreachable")


def _response_is_ndjson(response: object) -> bool:
    """True only when the peer actually answered with an NDJSON stream."""
    try:
        headers = getattr(response, "headers", None)
        value = headers.get("content-type") if hasattr(headers, "get") else None
    except Exception:
        return False
    return isinstance(value, str) and "application/x-ndjson" in value.lower()


def _publish_stream_event(user: str, payload: dict) -> None:
    """Relay one display-only event to the session user's realtime room.

    ``publish_realtime(user=...)`` targets the ``user:{user}`` room, which is
    namespaced per site, so events cannot cross users or sites. A publish
    failure is display-only degradation — the final response still carries
    the authoritative answer — so it is logged, never fatal.
    """
    try:
        frappe.publish_realtime(STREAM_EVENT, payload, user=user)
    except Exception:
        logger.warning("gateway_stream_publish_failed")


def _consume_stream(response, user: str, conversation_id: str,
                    key: str, envelope: dict) -> tuple[str, dict]:
    """Read one NDJSON turn, relaying display deltas over Frappe realtime.

    Returns ``(status, payload)`` where status is ``"ok"`` (the validated
    final payload), ``"retry"`` (transport, truncation, bound or peer
    failure — the caller re-requests the turn buffered; the payload carries
    the number of already-published deltas), ``"read_request"``, or
    ``"error"`` (a final-payload contract violation after deltas were
    published: an error event is emitted and nothing is persisted).
    """
    stats = {"deltas": 0}
    published = False
    buffer = bytearray()
    text_parts: list[str] = []

    def _publish(kind: str, text: str | None = None) -> None:
        nonlocal published
        published = True
        event: dict = {"conversation_id": conversation_id, "kind": kind}
        if text is not None:
            event["text"] = text
        _publish_stream_event(user, event)

    def _finish_final(event: dict) -> tuple[str, dict]:
        data = {k: v for k, v in event.items() if k != "kind"}
        result = _validate_final(data, key, envelope)
        if isinstance(result, str):
            # Contract violation after display content was already relayed:
            # emit an error event, fail closed, persist nothing.
            if published:
                _publish("error")
            logger.warning(result)
            return ("error", result)
        # No terminal event here: ask() emits `done` only after the turn is
        # durably persisted, so the marker never precedes the transcript.
        return ("ok", result)

    try:
        for chunk in response.iter_content(chunk_size=8192):
            buffer.extend(chunk)
            if len(buffer) > MAX_RESPONSE_BYTES:
                logger.warning("gateway_stream_bound_exceeded")
                return ("retry", stats)
            while b"\n" in buffer:
                line, _, rest = buffer.partition(b"\n")
                buffer.clear()
                buffer.extend(rest)
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    event = json.loads(stripped)
                except ValueError:
                    logger.warning("gateway_stream_protocol_error")
                    return ("retry", stats)
                if not isinstance(event, dict):
                    logger.warning("gateway_stream_protocol_error")
                    return ("retry", stats)
                kind = event.get("kind")
                if kind == "delta":
                    piece = event.get("text")
                    if (not isinstance(piece, str)
                            or stats["deltas"] + 1 > MAX_STREAM_DELTAS
                            or len("".join(text_parts)) + len(piece) > MAX_RESPONSE_BYTES):
                        logger.warning("gateway_stream_bound_exceeded")
                        return ("retry", stats)
                    stats["deltas"] += 1
                    text_parts.append(piece)
                    _publish("delta", piece)
                elif kind == "replace":
                    piece = event.get("text")
                    if not isinstance(piece, str) or len(piece) > MAX_RESPONSE_BYTES:
                        logger.warning("gateway_stream_bound_exceeded")
                        return ("retry", stats)
                    text_parts = [piece]
                    _publish("replace", piece)
                elif kind == "provider_error":
                    code = event.get("code")
                    if code not in PROVIDER_ERROR_CODES:
                        code = "provider_error"
                    _publish_stream_event(user, {
                        "conversation_id": conversation_id,
                        "kind": "provider_error", "code": code,
                    })
                    logger.warning("gateway_stream_provider_error")
                    return ("provider_error", code)
                elif kind == "egress_error":
                    code = event.get("code")
                    if code not in SAFE_EGRESS_ERROR_CODES:
                        logger.warning("gateway_stream_protocol_error")
                        return ("retry", stats)
                    logger.warning("gateway_stream_egress_error")
                    return ("egress_error", code)
                elif kind == "error":
                    logger.warning("gateway_stream_peer_error")
                    return ("retry", stats)
                elif kind == "read_request":
                    requested = event.get("read_request")
                    if not isinstance(requested, dict):
                        logger.warning("gateway_stream_protocol_error")
                        return ("retry", stats)
                    return ("read_request", requested)
                elif kind == "final":
                    return _finish_final(event)
                else:
                    logger.warning("gateway_stream_protocol_error")
                    return ("retry", stats)
        # The stream ended. Drain one final unterminated line (a peer that
        # omits the trailing newline must still deliver its final event);
        # anything else is a truncated stream.
        tail = bytes(buffer).strip()
        if tail:
            try:
                event = json.loads(tail)
            except ValueError:
                event = None
            if isinstance(event, dict) and event.get("kind") == "final":
                return _finish_final(event)
        logger.warning("gateway_stream_truncated")
        return ("retry", stats)
    except requests.Timeout:
        return ("retry", stats)
    except (requests.exceptions.ChunkedEncodingError,
            requests.exceptions.ContentDecodingError, ValueError,
            UnicodeError, RecursionError):
        return ("retry", stats)
    except requests.RequestException:
        return ("retry", stats)


def _forward_stream_turn(url: str, key: str, envelope: dict,
                         read_timeout: float, user: str,
                         conversation_id: str) -> tuple[str, dict]:
    """One conversation turn carrying the server-set streaming Accept header.

    The header is constructed here and is never browser input. An NDJSON
    response is consumed and relayed as realtime events; any other response
    falls through to the buffered parse. Connection-setup failures return
    ``"retry"`` so the caller can re-request the turn buffered; buffered
    fallthrough failures map to ``"error"`` exactly as the buffered path
    would.
    """
    stats = {"deltas": 0}
    try:
        with requests.Session() as client:
            client.trust_env = False
            with client.post(url, json=envelope,
                             headers={"X-NexMate-Key": key, "Accept": NDJSON_ACCEPT},
                             timeout=(CONNECT_TIMEOUT_SECONDS, read_timeout),
                             allow_redirects=False, stream=True) as response:
                if response.status_code != 200:
                    if response.status_code == 403:
                        code = _egress_error_code(response)
                        if code is not None:
                            return ("error", code)
                    return ("error", "gateway_upstream_http_error")
                if not _response_is_ndjson(response):
                    try:
                        result = _parse_turn_json(response, key, envelope)
                    except requests.Timeout:
                        return ("error", "gateway_upstream_timeout")
                    except (requests.exceptions.ChunkedEncodingError,
                            requests.exceptions.ContentDecodingError,
                            ValueError, UnicodeError, RecursionError):
                        return ("error", "gateway_upstream_protocol_error")
                    except requests.RequestException:
                        return ("error", "gateway_upstream_transport_error")
                    if isinstance(result, str):
                        return ("error", result)
                    # The peer answered JSON (no protocol events were
                    # relayed): no terminal event is published for it.
                    return ("buffered_ok", result)
                return _consume_stream(response, user, conversation_id,
                                       key, envelope)
    except requests.Timeout:
        return ("retry", stats)
    except (requests.exceptions.ChunkedEncodingError,
            requests.exceptions.ContentDecodingError, ValueError,
            UnicodeError, RecursionError):
        return ("retry", stats)
    except requests.RequestException:
        return ("retry", stats)


def _authenticated_user() -> str:
    user = frappe.session.user
    if not user or user == "Guest":
        frappe.throw("Authentication required.", frappe.PermissionError)
    return user


def _effective_read_bounds():
    """Resolve the effective business-read bounds for one decision.

    Each bound is ``min(configured value or default, immutable service
    ceiling)``. An administrator may narrow operational volume freely but can
    never raise a bound past its ceiling, which is enforced here
    independently of save-time Settings validation.

    The adapter bounds are included explicitly as a second, final clamp. They
    now sit exactly at the approved business-read ceilings, so every
    administrator value up to the ceiling flows through untouched and the
    adapter remains the ultimate backstop: no request is ever sent to it that
    it would refuse for a bound reason. These are operational safety ceilings,
    not authorization, and nothing here widens what Frappe permits.
    """
    rows, fields, size = policy_limits.effective_read_bounds()
    return (
        min(rows, erpnext_read.MAX_LIST_LIMIT),
        min(fields, erpnext_read.MAX_FIELD_COUNT),
        min(size, erpnext_read.MAX_RESULT_BYTES),
    )


def _authorized_read(requested: dict, correlation: str, request_id: str) -> dict:
    """Execute one Frappe-native authorized ERPNext read for the session user.

    The request originated in inference and is therefore untrusted. It is
    validated and authorized entirely in-process by the adapter; this function
    only hands it over and bounds what comes back. Before handing over, the
    requested row and field counts are checked against the resolved effective
    bounds so a narrowed administrator policy is enforced here as well as in
    the adapter; the adapter's own bounds still apply unchanged.

    On any refusal the anti-oracle collapse is applied so the caller cannot
    distinguish not-found from permission-denied. The internal distinction is
    preserved in the audit event only.
    """
    payload = dict(requested)
    payload.setdefault("correlation", correlation)
    payload.setdefault("request_id", request_id)
    max_rows, max_fields, max_bytes = _effective_read_bounds()
    if payload.get("operation") == "list":
        requested_limit = payload.get("limit")
        if (isinstance(requested_limit, int) and not isinstance(requested_limit, bool)
                and requested_limit > max_rows):
            return {"_denied": erpnext_read.collapse_for_caller(
                erpnext_read.InvalidRequest("exceeds the configured read bound"))}
    requested_fields = payload.get("fields")
    if isinstance(requested_fields, list) and len(requested_fields) > max_fields:
        return {"_denied": erpnext_read.collapse_for_caller(
            erpnext_read.InvalidRequest("exceeds the configured read bound"))}
    try:
        context = erpnext_read.attempt_read(payload)
    except erpnext_read.ReadRefusal as refusal:
        return {"_denied": erpnext_read.collapse_for_caller(refusal)}
    except Exception:
        # Includes audit-write failure: fail closed, no data returned.
        logger.warning("authorized_read_failed")
        return {"_denied": erpnext_read.collapse_for_caller(
            erpnext_read.AuditUnavailable("read unavailable"))}
    serialized = json.dumps(context, default=str)
    if len(serialized) > max_bytes:
        logger.warning("authorized_context_too_large")
        return {"_denied": erpnext_read.collapse_for_caller(
            erpnext_read.InvalidRequest("result exceeds the configured payload bound"))}
    return {"_context": context}


def _authorized_metadata(requested: dict, request_id: str) -> dict:
    """Serve one capability- and policy-gated metadata request.

    Dispatch is on the requested kind: a metadata request is authorized by
    :mod:`doctype_meta` and is **never** passed to the business-record read
    adapter, whose request contract deliberately excludes metadata operations.
    The two surfaces stay separate.

    The resolved effective bounds are re-checked here alongside the module's
    own enforcement, so an over-ceiling projection cannot pass the control
    plane only to be rejected downstream.
    """
    payload = dict(requested or {})
    payload.pop("kind", None)
    try:
        projection = doctype_meta.attempt_metadata(payload)
    except doctype_meta.MetadataRefusal as refusal:
        return {"_denied": doctype_meta.collapse_for_caller(refusal)}
    except Exception:
        # Unexpected failure: fail closed, no metadata returned.
        logger.warning("authorized_metadata_failed")
        return {"_denied": doctype_meta.collapse_for_caller(
            doctype_meta.AuditUnavailable("metadata unavailable"))}
    max_fields, max_bytes = policy_limits.effective_metadata_bounds()
    if len(projection["fields"]) > max_fields:
        logger.warning("authorized_metadata_too_large")
        return {"_denied": doctype_meta.collapse_for_caller(
            doctype_meta.OversizedProjection("exceeds the configured field bound"))}
    serialized = json.dumps(projection, default=str)
    if len(serialized) > max_bytes:
        logger.warning("authorized_metadata_too_large")
        return {"_denied": doctype_meta.collapse_for_caller(
            doctype_meta.OversizedProjection("exceeds the configured payload bound"))}
    return {"_context": {
        "doctype": projection["doctype"],
        "operation": "schema",
        "field_count": len(projection["fields"]),
        "fields": projection["fields"],
    }}


def _refuse_extra_fields(allowed: frozenset) -> None:
    form = getattr(frappe, "form_dict", {})
    if set(form) - allowed:
        logger.warning("unsupported_gateway_fields")
        frappe.throw("unsupported_gateway_fields")


def _gateway_context() -> tuple:
    """(user, site, key, url, read_timeout) or throws a safe error."""
    user = _authenticated_user()
    site = getattr(frappe.local, "site", None)
    if not _valid_identity(user) or not _valid_identity(site):
        frappe.throw("NexMate gateway configuration error.")
    key = frappe.conf.get("nexmate_service_key")
    url = _inference_url()
    if not _valid_key(key) or url is None:
        frappe.throw("NexMate gateway configuration error.")
    read_timeout = _inference_timeout()
    if read_timeout is None:
        logger.warning("invalid_inference_timeout_config")
        frappe.throw("invalid_inference_timeout_config")
    return user, site, key, url, read_timeout


def _conversation_id_argument(value: object) -> str:
    if not conversations.valid_conversation_id(value):
        frappe.throw("Invalid conversation identifier.")
    return value


def _owned(factory, *args):
    """Run a conversations helper, mapping domain errors to safe throws.

    The throw happens outside the except block so no exception context
    chain can carry internals into the sanitized error.
    """
    error = None
    try:
        return factory(*args)
    except conversations.ConversationError as exc:
        error = str(exc)
    frappe.throw(error)


@frappe.whitelist()
def start_conversation() -> dict:
    """Create an owned thread for the authenticated user; returns its id."""
    _refuse_extra_fields(CONVERSATION_FORM_FIELDS)
    user, site, _key, _url, _timeout = _gateway_context()
    name = conversations.start_conversation(user, site, capability_for_user(user))
    return {"conversation_id": name}


@frappe.whitelist()
def get_conversation(conversation_id: str) -> dict:
    """Owner-bounded transcript fetch (for UI restore)."""
    _refuse_extra_fields(CONVERSATION_FORM_FIELDS)
    _gateway_context()
    name = _conversation_id_argument(conversation_id)
    turns = _owned(conversations.read_turns, name)
    tail = conversations.bounded_tail(turns)
    return {"conversation_id": name,
            "turns": tail}


@frappe.whitelist()
def list_conversations() -> dict:
    """Owner-bounded listing of the caller's conversations (history UI).

    Deletion stays available through the explicit owner-checked
    ``reset_conversation``; this method only reads the caller's own rows.
    """
    _refuse_extra_fields(CONVERSATION_FORM_FIELDS)
    user, site, _key, _url, _timeout = _gateway_context()
    entries = _owned(conversations.list_for_user, user, site)
    return {"conversations": entries}


@frappe.whitelist()
def reset_conversation(conversation_id: str) -> dict:
    """Owner-checked server-side deletion of the thread."""
    _refuse_extra_fields(CONVERSATION_FORM_FIELDS)
    _gateway_context()
    name = _conversation_id_argument(conversation_id)
    _owned(conversations.reset_conversation, name)
    return {"reset": True}


def _provider_owned(factory, *args, **kwargs):
    """Run a provider-config helper, mapping safe errors to a Frappe throw."""
    error = None
    try:
        return factory(*args, **kwargs)
    except provider_config.ProviderConfigError as exc:
        error = str(exc)
    frappe.throw(error)


@frappe.whitelist()
def get_model_configuration() -> dict:
    """Owner-scoped provider connections and model catalog (no keys)."""
    _refuse_extra_fields(MODEL_READ_FIELDS)
    user, site = _model_context()
    settings = provider_config.settings_summary()
    return {
        "allow_user_configs": settings["allow_user_configs"],
        "providers": settings["providers"],
        "connections": provider_config.list_connections(user, site),
        "active": provider_config.get_active_summary(user, site),
    }


@frappe.whitelist()
def save_provider_connection(label, provider, api_key=None,
                             cloud_consent=0, config_id=None,
                             clear_key=0, consent_prompt=0,
                             consent_history=0,
                             consent_company_content=0,
                             consent_live_result=0) -> dict:
    """Create/update an owner-bound provider connection; key is write-only."""
    _refuse_extra_fields(MODEL_SAVE_FIELDS)
    user, site = _model_context()
    consent = cloud_consent in (1, "1", True, "true", "True", "on")
    clear = clear_key in (1, "1", True, "true", "True", "on")
    classes = {
        "consent_prompt": consent_prompt in (1, "1", True, "true", "True", "on"),
        "consent_history": consent_history in (1, "1", True, "true", "True", "on"),
        "consent_company_content": consent_company_content in (
            1, "1", True, "true", "True", "on"),
        "consent_live_result": consent_live_result in (
            1, "1", True, "true", "True", "on"),
    }
    item = _provider_owned(
        provider_config.save_connection, user, site, config_id, label,
        provider, api_key, consent, clear, **classes)
    return {"connection": item}


@frappe.whitelist()
def delete_provider_connection(config_id: str) -> dict:
    _refuse_extra_fields(MODEL_ACTION_FIELDS)
    user, site = _model_context()
    return _provider_owned(provider_config.delete_connection, user, site, config_id)


@frappe.whitelist()
def save_provider_model(config_id: str, model_id: str, label=None,
                        enabled=1) -> dict:
    _refuse_extra_fields(MODEL_MODEL_FIELDS)
    user, site = _model_context()
    on = enabled in (1, "1", True, "true", "True", "on")
    item = _provider_owned(
        provider_config.save_model, user, site, config_id, model_id,
        label, on)
    return {"model": item}


@frappe.whitelist()
def delete_provider_model(config_id: str, model_id: str) -> dict:
    _refuse_extra_fields(MODEL_DELETE_FIELDS)
    user, site = _model_context()
    return _provider_owned(
        provider_config.delete_model, user, site, config_id, model_id)


@frappe.whitelist()
def set_active_model(config_id: str | None = None,
                     model_id: str | None = None) -> dict:
    _refuse_extra_fields(MODEL_ACTIVE_FIELDS)
    user, site = _model_context()
    return _provider_owned(
        provider_config.set_active, user, site, config_id, model_id)


def _probe_provider(config_id: str, path: str) -> dict:
    _refuse_extra_fields(MODEL_ACTION_FIELDS)
    user, site = _model_context()
    _user, _site, key, _url, read_timeout = _gateway_context()
    base = _inference_base()
    if base is None:
        frappe.throw("NexMate gateway configuration error.")
    payload = _provider_owned(
        provider_config.connection_payload, user, site, config_id)
    result = _provider_request(path, payload, key, base, read_timeout)
    if path == "/provider/models":
        _provider_owned(provider_config.apply_models, user, site,
                        config_id, result)
    else:
        _provider_owned(provider_config.set_test_status, user, site,
                        config_id, result)
    return result


@frappe.whitelist()
def test_provider_connection(config_id: str) -> dict:
    """Owner-checked connection probe; no prompt/company content."""
    return _probe_provider(config_id, "/provider/test")


@frappe.whitelist()
def sync_provider_models(config_id: str) -> dict:
    """Owner-checked model discovery; updates the connection's model catalog."""
    return _probe_provider(config_id, "/provider/models")


@frappe.whitelist(methods=["POST"])
def ask(question: str, conversation_id: str | None = None) -> dict:
    user, site, key, url, read_timeout = _gateway_context_for_ask()
    if not isinstance(question, str) or not question.strip() or len(question) > MAX_QUESTION_CHARS:
        frappe.throw("Invalid chat question.")
    # One live role read per request, shared by capability derivation and
    # authorization-scope construction. The role list resolves through the one
    # authoritative path (Settings when configured, site_config as fallback);
    # an empty or malformed mapping is decided without consulting roles at
    # all, so no lookup is performed.
    mapping = _developer_role_mapping()
    roles = _user_roles(user) if mapping else None
    envelope = {
        "question": question,
        "user": user,
        "site": site,
        "mode": capability_for_user(user, roles, mapping),
        "execution_scope": "frappe-attributed",
    }
    envelope["scope"] = _authz_scope(
        user, site, envelope["mode"], roles)
    # Presence signal only: schema/policy versions, no lists or flags.
    write_scope = _write_scope_signal()
    if write_scope is not None:
        envelope["write_scope"] = write_scope
    # BYOK: the active model configuration is server-derived; the browser
    # never supplies it. The key stays in this server-to-server envelope and
    # is never part of the response or telemetry.
    if provider_config.allow_user_configs():
        active_model = provider_config.active_payload(user, site)
        if active_model is not None:
            spec = provider_config.PROVIDERS.get(active_model["provider"])
            if (spec is not None and spec["consent_required"]
                    and not active_model["cloud_consent"]):
                frappe.throw(
                    "Cloud data consent is off for this connection. "
                    "Enable it in Model settings."
                )
            envelope["model_config"] = active_model
    if conversation_id is not None:
        name = _conversation_id_argument(conversation_id)
        prior = _owned(conversations.read_turns, name)
        forward = conversations.bounded_tail(prior)
        # Pre-append the user turn (locked, budgeted); the forwarded tail
        # stays the prior turns so downstream condense semantics are
        # unchanged. Commit immediately: Frappe rolls back the request on
        # error, but a failed inference call must leave the user turn
        # standing alone (documented) instead of silently discarding it.
        _owned(conversations.append_turn, name, "user", question)
        frappe.db.commit()
        envelope["conversation"] = {
            "id": name, "owner": user, "site": site, "turns": forward,
        }
    result = None
    streamed_final = False
    stream_interrupted = False
    # The round budget resolves per ask from administrator settings within
    # its immutable ceiling; the default preserves current behavior.
    max_rounds = policy_limits.effective_rounds()
    for _round in range(max_rounds):
        if conversation_id is not None:
            status, payload = _forward_stream_turn(
                url, key, envelope, read_timeout, user, name)
            if status == "ok":
                result = payload
                streamed_final = True
            elif status == "buffered_ok":
                # Peer answered JSON: no protocol events, no terminal event.
                result = payload
            elif status == "read_request":
                result = {"_read_request": payload}
            elif status == "provider_error":
                logger.warning(payload)
                frappe.throw(_egress_error_message(payload))
            elif status == "egress_error":
                logger.warning(payload)
                frappe.throw(_egress_error_message(payload))
            elif status == "error":
                logger.warning(payload)
                frappe.throw(_egress_error_message(payload))
            else:
                # The stream failed (transport, truncation, bound or peer
                # error). Deltas already relayed stay visible: mark the turn
                # interrupted, then persist the authoritative answer buffered
                # without painting it over the partial view.
                logger.warning("gateway_stream_retry_buffered")
                if isinstance(payload, dict) and payload.get("deltas"):
                    stream_interrupted = True
                    _publish_stream_event(
                        user, {"conversation_id": name,
                               "kind": "interrupted"})
                result = _forward(url, key, envelope, read_timeout)
                if isinstance(result, str):
                    logger.warning(result)
                    frappe.throw(_egress_error_message(result))
        else:
            # Stateless turns (no conversation id) use buffered delivery.
            result = _forward(url, key, envelope, read_timeout)
            if isinstance(result, str):
                logger.warning(result)
                frappe.throw(_egress_error_message(result))
        if "_read_request" in result:
            requested = result["_read_request"]
            # Dispatch on kind. A metadata request is authorized by the
            # metadata module under capability and the site policy; it is
            # never passed to the business-record read adapter, whose request
            # contract excludes metadata operations. Business reads keep their
            # existing path unchanged.
            is_metadata = isinstance(requested, dict) and requested.get("kind") == "schema"
            if is_metadata:
                outcome = _authorized_metadata(requested, request_id=f"{_round}")
            else:
                outcome = _authorized_read(
                    requested,
                    correlation=(envelope.get("conversation") or {}).get("id") or "nexmate-read",
                    request_id=f"{_round}",
                )
            if "_denied" in outcome:
                result = outcome["_denied"]
                break
            envelope = dict(envelope)
            envelope[AUTHORIZED_CONTEXT_FIELD] = outcome["_context"]
            continue
        break
    else:
        # Exhausted the bounded round trips without a final answer.
        logger.warning("gateway_read_round_limit")
        frappe.throw("gateway_upstream_protocol_error")
    result = _attach_write_proposal(
        result, envelope.get("write_scope"), user, site,
        (envelope.get("conversation") or {}).get("id"))
    if conversation_id is not None:
        _owned(conversations.append_turn, name, "assistant", result["answer"])
        if streamed_final and not stream_interrupted:
            # Terminal event only after the turn is durably persisted, so
            # the marker never precedes the transcript.
            _publish_stream_event(user, {"conversation_id": name, "kind": "done"})
    return result


# --- Phase 1B: write scope and bounded intent (tasks 6.1, 6.3) ------------

WRITE_SCOPE_SCHEMA_VERSION = 1
MAX_INTENT_DOCTYPE = 140
MAX_INTENT_DOCNAME = 140
MAX_INTENT_FIELDS = 50
MAX_INTENT_FIELD_NAME = 140
MAX_INTENT_VALUE_BYTES = 4096
MAX_INTENT_BYTES = 65536
MAX_INTENT_REASON = 500
_INTENT_KEYS = frozenset({
    "schema_version", "action", "doctype", "docname",
    "fields", "reason", "confidence",
})

#: Refusals raised before any proposal row is written. Anything else
#: (audit, persistence, projection) must propagate so the request rolls back.
_PRE_PERSISTENCE_REFUSALS = frozenset({
    "bad_request", "write_denied", "conflicting", "payload_changed",
    "not_found", "not_owned", "not_authorized", "expired_proposal",
    "unsupported_proposal", "stale_target", "permission_denied",
    "permission_level_denied", "field_not_allowed", "protected_field",
    # erpnext_write.WriteRefusal codes
    "protected_field", "field_not_allowed", "field_read_only",
    "field_set_only_once", "child_table_not_supported",
    "field_type_not_allowed", "unsupported_action", "stale_target",
    "preview_too_large", "preview_invalid", "not_found",
})


def _write_scope_signal():
    """Server-derived presence signal, or None when writes are unavailable.

    Never accepts a client value: it is built here from the live policy.
    """
    try:
        from . import write_policy
        policy = write_policy.load_policy()
    except Exception:
        return None
    if policy is None:
        return None
    if not (policy.is_staging and policy.enabled
            and policy.mode == write_policy.MODE_ASK):
        return None
    if not policy.has_actionable_rule():
        # An enabled site with an empty or non-actionable allowlist cannot
        # produce a proposal, so writes are unavailable.
        return None
    return {
        "schema_version": WRITE_SCOPE_SCHEMA_VERSION,
        "policy_version": write_policy.POLICY_VERSION,
    }


def _scope_is_current(write_scope) -> bool:
    try:
        from . import write_policy
        current_version = write_policy.POLICY_VERSION
    except Exception:
        return False
    if not isinstance(write_scope, dict):
        return False
    if set(write_scope) != {"schema_version", "policy_version"}:
        return False
    version = write_scope.get("schema_version")
    if (isinstance(version, bool) or not isinstance(version, int)
            or version != WRITE_SCOPE_SCHEMA_VERSION):
        return False
    return write_scope.get("policy_version") == current_version


def _validate_write_intent_app(raw):
    """Independent strict validation at the Frappe trust boundary."""
    if not isinstance(raw, dict) or set(raw) != _INTENT_KEYS:
        return None
    version = raw.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int) or version != 1:
        return None
    action = raw.get("action")
    if action not in ("create", "update"):
        return None
    doctype = raw.get("doctype")
    if (not isinstance(doctype, str) or not doctype.strip()
            or len(doctype) > MAX_INTENT_DOCTYPE
            or doctype != doctype.strip()):
        return None
    docname = raw.get("docname")
    if action == "create":
        if docname not in (None, ""):
            return None
        docname = None
    else:
        if (not isinstance(docname, str) or not docname.strip()
                or len(docname) > MAX_INTENT_DOCNAME
                or docname != docname.strip()):
            return None
    fields = raw.get("fields")
    if not isinstance(fields, dict) or not fields or len(fields) > MAX_INTENT_FIELDS:
        return None
    clean = {}
    for name, value in fields.items():
        if (not isinstance(name, str) or not name
                or len(name) > MAX_INTENT_FIELD_NAME
                or name != name.strip()):
            return None
        if isinstance(value, (dict, list)):
            return None
        if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
            return None
        try:
            encoded = json.dumps(value)
        except (TypeError, ValueError):
            return None
        if len(encoded.encode("utf-8")) > MAX_INTENT_VALUE_BYTES:
            return None
        clean[name] = value
    try:
        total = json.dumps(clean, sort_keys=True).encode("utf-8")
    except (TypeError, ValueError):
        return None
    if len(total) > MAX_INTENT_BYTES:
        return None
    reason = raw.get("reason")
    if (not isinstance(reason, str) or not reason.strip()
            or len(reason) > MAX_INTENT_REASON):
        return None
    confidence = raw.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        return None
    try:
        confidence_value = float(confidence)
    except (OverflowError, ValueError):
        return None
    if not 0.0 <= confidence_value <= 1.0:
        return None
    return {
        "schema_version": 1,
        "action": action,
        "doctype": doctype,
        "docname": docname,
        "fields": clean,
        "reason": reason.strip(),
        "confidence": confidence_value,
    }


def _propose_from_intent(intent, user, site, conversation_id):
    """Re-evaluate policy and create one durable proposal; never execute."""
    try:
        from . import erpnext_write, proposals, write_policy
        policy = write_policy.load_policy()
    except Exception:
        return None
    if policy is None:
        return None
    decision = write_policy.decide_write(
        policy, action=intent["action"], doctype=intent["doctype"],
        docname=intent["docname"], fields=intent["fields"],
        actor=user, site=site)
    if decision.decision != write_policy.DECISION_ASK:
        return None
    # The lifecycle derives a stable key from the canonical intent (and the
    # conversation): a lost-response retry replays the same proposal, while a
    # terminal row is never resurrected (see proposals replay guard). No
    # history-length or client-supplied identity is used.
    try:
        record = proposals.create_write_proposal(
            action=intent["action"], doctype=intent["doctype"],
            docname=intent["docname"], fields=intent["fields"],
            reason=intent["reason"], conversation_id=conversation_id or None,
            actor=user, site=site)
    except erpnext_write.WriteRefusal:
        # Every WriteRefusal is raised by the read-only precheck, which runs
        # before any row is inserted. All of them are safe pre-persistence
        # refusals (permission, stale/submitted target, schema, bounds).
        return None
    except proposals.ProposalError as exc:
        # A refusal before any row was written may fail closed quietly.
        code = getattr(exc, "category", "") or getattr(exc, "code", "")
        if code in _PRE_PERSISTENCE_REFUSALS:
            return None
        # Post-insert/audit failures must propagate so Frappe rolls back:
        # returning null here could commit an unaudited proposal.
        raise
    # A projection failure is a contract error after persistence; propagate.
    return proposals.write_proposal_projection(record)


def _attach_write_proposal(result, write_scope, user, site, conversation_id):
    """Replace upstream intent with the bounded public projection.

    Failures never break the answer: the response simply carries
    ``write_proposal: null``. No business document is touched.
    """
    result.pop("write_intent", None)
    raw_intent = result.pop("_write_intent", None)
    result["write_proposal"] = None
    if raw_intent is None or not _scope_is_current(write_scope):
        return result
    intent = _validate_write_intent_app(raw_intent)
    if intent is None:
        return result
    projection = _propose_from_intent(intent, user, site, conversation_id)
    if projection is not None:
        result["write_proposal"] = projection
    return result


def _gateway_context_for_ask() -> tuple:
    _refuse_extra_fields(ALLOWED_FORM_FIELDS)
    return _gateway_context()


# ---------------------------------------------------------------------------
# Durable tool execution & audit (M5)
# ---------------------------------------------------------------------------

ALLOWED_PROPOSAL_FIELDS = frozenset({"cmd", "operation", "target", "payload", "diff_preview", "reason", "preconditions", "expiry_minutes", "correlation"})
ALLOWED_PROPOSAL_ACTION_FIELDS = frozenset({"cmd", "proposal_id", "reason"})


def _validate_bounded_inputs_app(operation: str, payload: dict) -> None:
    """App-local bounded-input validation (mirrors tools/contracts.py).

    Covers only `code_edit`/`business_write` (Frappe control-plane concern).
    Inference-only operations (read_file/search/erpnext_read) are intentionally
    absent here — the Frappe app never validates them. Rules mirror the frozen
    M5 contract: code_edit path max 1024, business_write doctype max 255 and
    action enum create/update. Raises ValueError on violation (mapped to
    Invalid reason/400 by callers). No repo-root import.
    """
    if operation == "code_edit":
        path = payload.get("path", "")
        if not isinstance(path, str) or not path or len(path) > 1024:
            raise ValueError("Input 'path' must be non-empty string max 1024")
    elif operation == "business_write":
        doctype = payload.get("doctype", "")
        if not isinstance(doctype, str) or not doctype or len(doctype) > 255:
            raise ValueError("Input 'doctype' must be non-empty string max 255")
        # action validated at execution via approved payload, not here
    else:
        raise ValueError(f"Unknown tool operation {operation!r}")


@frappe.whitelist()
def create_tool_proposal(operation: str, target: str, reason: str, payload: str = "", diff_preview: str = "", preconditions: str | None = None, expiry_minutes: int | None = None, correlation: str | None = None) -> dict:
    """Create a durable, immutable code-edit proposal (Frappe-owned).

    Business writes must use the Phase 1 normalized proposal flow; the legacy
    M5 business-write branch is retired from this session-reachable method.
    """
    _refuse_extra_fields(ALLOWED_PROPOSAL_FIELDS)
    if operation == "business_write":
        frappe.throw("Business writes must use the NexMate write-proposal flow.")
    user, site, _key, _url, _timeout = _gateway_context()
    # Validate bounded inputs via app-local contract (no tools/ import)
    try:
        _validate_bounded_inputs_app(operation, {"path": target} if operation == "code_edit" else {"doctype": target})
    except ValueError as exc:
        frappe.throw(f"bad_request: {exc}")
    if not isinstance(reason, str) or not reason.strip():
        frappe.throw("Invalid reason")
    pre = {}
    if preconditions:
        try:
            import json
            pre = json.loads(preconditions) if isinstance(preconditions, str) else dict(preconditions)
        except Exception:
            frappe.throw("Invalid preconditions JSON")
    from .proposals import create_proposal
    try:
        result = create_proposal(
            operation=operation, target=target, payload=payload or "", diff_preview=diff_preview or "",
            reason=reason, preconditions=pre,
            expiry_minutes=int(expiry_minutes) if expiry_minutes is not None else None,
            correlation=correlation, actor=user, site=site)
    except Exception as exc:
        # Map proposal errors to safe throws
        if hasattr(exc, "category"):
            frappe.throw(f"{exc.category}: {exc.detail}")  # type: ignore
        frappe.throw(str(exc))
    return result


@frappe.whitelist()
def approve_tool_proposal(proposal_id: str) -> dict:
    _refuse_extra_fields(ALLOWED_PROPOSAL_ACTION_FIELDS)
    _gateway_context()
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        frappe.throw("Invalid proposal identifier")
    from .proposals import approve_proposal
    try:
        return approve_proposal(proposal_id)
    except Exception as exc:
        if hasattr(exc, "category"):
            frappe.throw(f"{exc.category}: {exc.detail}")  # type: ignore
        frappe.throw(str(exc))


@frappe.whitelist()
def reject_tool_proposal(proposal_id: str, reason: str = "") -> dict:
    _refuse_extra_fields(ALLOWED_PROPOSAL_ACTION_FIELDS)
    _gateway_context()
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        frappe.throw("Invalid proposal identifier")
    from .proposals import reject_proposal
    try:
        return reject_proposal(proposal_id, reason=reason)
    except Exception as exc:
        if hasattr(exc, "category"):
            frappe.throw(f"{exc.category}: {exc.detail}")  # type: ignore
        frappe.throw(str(exc))


@frappe.whitelist()
def get_tool_proposal(proposal_id: str) -> dict:
    _refuse_extra_fields(ALLOWED_PROPOSAL_ACTION_FIELDS)
    user, site, _key, _url, _timeout = _gateway_context()
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        frappe.throw("Invalid proposal identifier")
    from .proposals import get_proposal
    try:
        return get_proposal(proposal_id, actor=user, site=site)
    except Exception as exc:
        if hasattr(exc, "category"):
            frappe.throw(f"{exc.category}: {exc.detail}")  # type: ignore
        frappe.throw(str(exc))


def _get_code_root():
    """App-local bound repository root (no repo-root config import).

    Prefers explicit site_config `nexmate_code_root` when set to a valid
    directory (portable, operator-configured, never hardcoded WSL/Docker
    paths). Otherwise defaults to the installed app directory parent
    (`frappe.get_app_path("erpnext_ai_copilot")` → `apps/erpnext_ai_copilot`),
    derived from Frappe at runtime. Never uses repo-root `config.PROJECT_ROOT`,
    never hardcodes `/home/*`, `localhost`, or container names.
    """
    from pathlib import Path as _Path
    try:
        configured = frappe.conf.get("nexmate_code_root")
        if isinstance(configured, str) and configured.strip():
            cand = _Path(configured.strip())
            if cand.is_dir():
                return cand.resolve()
    except Exception:
        pass
    try:
        return _Path(frappe.get_app_path("erpnext_ai_copilot")).resolve().parent  # type: ignore
    except Exception:
        return _Path(__file__).resolve().parent.parent


def _resolve_in_root(target: str, root):
    """Minimal resolve-then-verify containment (mirrors tools/pathsafe).

    Resolves symlinks before checking, so in-root symlinks are allowed and
    `..` traversal / absolute escapes are rejected. stdlib only.
    """
    from pathlib import Path as _Path
    if not isinstance(target, str) or not target.strip():
        raise ValueError(f"Invalid target {target!r}")
    root = _Path(root).resolve()
    cand = (_Path(root) / target.strip()).resolve() if not _Path(target.strip()).is_absolute() else _Path(target.strip()).resolve()
    try:
        cand.relative_to(root)
    except ValueError:
        raise ValueError(f"{target!r} resolves outside the bound repository") from None
    return cand


def _git_in(cwd, *args: str) -> str:
    """One git command in cwd (stdlib, loud on failure)."""
    import subprocess as _sp
    try:
        proc = _sp.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, timeout=30)
    except (OSError, _sp.TimeoutExpired) as exc:
        raise RuntimeError(f"git could not run: {exc}") from exc
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])} failed ({proc.returncode}): {proc.stderr.strip()}")
    return proc.stdout


@frappe.whitelist()
def execute_tool_proposal(proposal_id: str) -> dict:
    _refuse_extra_fields(ALLOWED_PROPOSAL_ACTION_FIELDS)
    user, site, _key, _url, _timeout = _gateway_context()
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        frappe.throw("Invalid proposal identifier")
    from .proposals import execute_proposal
    # Executor selection: code_edit vs business_write (both Frappe-native, no tools/ import)
    def _executor(proposal: dict):
        op = proposal.get("operation")
        if op == "code_edit":
            # Confined executor (app-local, no tools/config import).
            # Bound root from site_config/app path; resolve-then-verify;
            # clean-tree, tracked-not-ignored, exact approved payload.
            try:
                pre = proposal.get("preconditions") or {}
                if pre.get("force_uncertain"):
                    return "uncertain", {"reason": "simulated timeout"}
                target = proposal.get("target")
                payload = proposal.get("payload") or ""
                diff = proposal.get("diff_preview") or ""
                try:
                    root = _get_code_root()
                    safe = _resolve_in_root(target, root)
                except Exception as e:
                    return "denied", {"error": str(e)}
                try:
                    rel = safe.relative_to(root.resolve()).as_posix()
                except ValueError as e:
                    return "denied", {"error": str(e)}
                if _git_in(root, "status", "--porcelain").strip():
                    return "failed", {"error": "dirty_tree"}
                if _git_in(root, "ls-files", "--", rel).strip() == "":
                    return "failed", {"error": "untracked"}
                # Refuse git-ignored files (build artifacts, .env, caches)
                try:
                    import subprocess as _sp
                    ign = _sp.run(["git", "check-ignore", "-q", rel], cwd=str(root),
                                  capture_output=True, text=True, timeout=15)
                    if ign.returncode == 0:
                        return "failed", {"error": "ignored_file"}
                except Exception as e:
                    # check-ignore failure is loud, not silent pass
                    if "ignored_file" in str(e):
                        return "failed", {"error": "ignored_file"}
                    pass
                try:
                    original = safe.read_text(encoding="utf-8")
                except Exception as e:
                    return "failed", {"error": str(e)}
                updated = payload or ""
                if not updated and diff:
                    updated = diff
                if not updated:
                    return "failed", {"error": "empty payload"}
                safe.write_text(updated, encoding="utf-8")
                _git_in(root, "add", "--", rel)
                _git_in(root, "commit", "-m", proposal.get("reason", "M5 durable edit"), "--", rel)
                commit = _git_in(root, "rev-parse", "--short", "HEAD").strip()
                return "succeeded", {"commit": commit}
            except Exception as e:
                if "timeout" in str(e).lower():
                    return "uncertain", {"error": str(e)}
                return "failed", {"error": str(e)}
        return "failed", {"error": "unknown operation"}

    try:
        result = execute_proposal(proposal_id, actor=user, site=site, executor_fn=_executor)
    except Exception as exc:
        if hasattr(exc, "category"):
            frappe.throw(f"{exc.category}: {exc.detail}")  # type: ignore
        frappe.throw(str(exc))
    return result


# ---------------------------------------------------------------------------
# Phase 1 session-authenticated write proposals
#
# These methods use the standard Frappe session and CSRF only. They never call
# `_gateway_context`, never read `nexmate_service_key`, and never accept an
# actor, site, field payload, snapshot or validation summary from the browser.
# ---------------------------------------------------------------------------

WRITE_PROPOSAL_READ_FIELDS = frozenset({"cmd", "proposal_id"})
WRITE_PROPOSAL_DECIDE_FIELDS = frozenset({"cmd", "proposal_id", "decision", "reason"})
WRITE_PROPOSAL_ID = re.compile(r"NMTP-[A-Za-z0-9]{1,32}")

#: One collapsed lookup denial: a foreign, missing or malformed identifier is
#: caller-indistinguishable.
WRITE_PROPOSAL_COLLAPSED = "Proposal not found."


def _write_identity() -> tuple[str, str]:
    user = _authenticated_user()
    site = getattr(frappe.local, "site", None)
    if not _valid_identity(site):
        frappe.throw("NexMate write configuration error.")
    return user, site


def _write_proposal_id(value: object) -> str:
    if not isinstance(value, str) or not WRITE_PROPOSAL_ID.fullmatch(value.strip()):
        frappe.throw(WRITE_PROPOSAL_COLLAPSED)
    return value.strip()


def _throw_write_error(exc: Exception, action: str) -> None:
    """Map an internal proposal error to a bounded, non-disclosing message."""
    category = getattr(exc, "category", "")
    if category in ("unknown_proposal", "not_owned", "unsupported_proposal",
                    "payload_changed", "site_mismatch"):
        frappe.throw(WRITE_PROPOSAL_COLLAPSED)
    if category == "expired_proposal":
        frappe.throw("Proposal expired.")
    if category == "uncertain_outcome":
        frappe.throw("Outcome is uncertain; reconciliation is required.")
    if category == "audit_pending":
        frappe.throw("Audit persistence failed; repair is required.")
    if category == "audit_unavailable":
        frappe.throw("Audit persistence failed; the request was rolled back.")
    if category == "rollback_required":
        frappe.throw("The write was rolled back: the target is no longer a draft.")
    if category in ("write_denied", "conflicting", "not_authorized"):
        frappe.throw("Proposal is not allowed.")
    if category == "bad_request":
        frappe.throw("Invalid proposal input.")
    if category == "bad_status":
        frappe.throw("Proposal cannot be executed in its current state."
                     if action == "execute" else "Proposal is not pending.")
    frappe.throw(WRITE_PROPOSAL_COLLAPSED)


def _result_shape(record: dict) -> dict:
    return {
        "docname": record.get("result_docname") or "",
        "docstatus": int(record.get("result_docstatus") or 0),
        "modified": record.get("result_modified") or "",
    }


@frappe.whitelist()
def get_write_proposal(proposal_id: str) -> dict:
    """Owner/site-checked read of one normalized proposal (GET or POST)."""
    _refuse_extra_fields(WRITE_PROPOSAL_READ_FIELDS)
    user, site = _write_identity()
    proposal_id = _write_proposal_id(proposal_id)
    from .proposals import get_write_proposal as _get, write_proposal_projection
    try:
        record = _get(proposal_id, actor=user, site=site)
    except Exception as exc:
        _throw_write_error(exc, "read")
    projection = write_proposal_projection(record)
    return {
        **projection,
        "decided_at": record.get("decided_at") or None,
        "result": _result_shape(record),
        "audit_correlation": record.get("correlation") or "",
        "repair_status": record.get("repair_status") or None,
    }


@frappe.whitelist(methods=["POST"])
def decide_write_proposal(proposal_id: str, decision: str,
                          reason: str | None = None) -> dict:
    """Apply the owner's explicit approve/edit/reject decision. POST only."""
    _refuse_extra_fields(WRITE_PROPOSAL_DECIDE_FIELDS)
    user, site = _write_identity()
    proposal_id = _write_proposal_id(proposal_id)
    if not isinstance(decision, str) or decision.strip() not in ("approve", "edit", "reject"):
        frappe.throw("Invalid decision.")
    from .proposals import decide_write_proposal as _decide, write_proposal_projection
    try:
        record = _decide(proposal_id, decision.strip(), reason, actor=user, site=site)
    except Exception as exc:
        _throw_write_error(exc, "decide")
    projection = write_proposal_projection(record)
    return {
        "proposal_id": projection["proposal_id"],
        "status": projection["status"],
        "decision": projection["decision"],
        "decided_at": record.get("decided_at") or None,
        "can_execute": projection["can_execute"],
        "feedback": (projection["decision_reason"] or "")
        if projection["decision"] in ("reject", "edit") else "",
    }


@frappe.whitelist(methods=["POST"])
def execute_write_proposal(proposal_id: str) -> dict:
    """Execute one approved proposal after every fresh recheck. POST only."""
    _refuse_extra_fields(WRITE_PROPOSAL_READ_FIELDS)
    user, site = _write_identity()
    proposal_id = _write_proposal_id(proposal_id)
    from .proposals import execute_write_proposal as _execute
    try:
        outcome = _execute(proposal_id, actor=user, site=site)
    except Exception as exc:
        _throw_write_error(exc, "execute")
    return {
        "proposal_id": outcome["proposal_id"],
        "status": outcome["status"],
        "result": {
            "docname": outcome["result"].get("docname") or "",
            "docstatus": int(outcome["result"].get("docstatus") or 0),
            "modified": outcome["result"].get("modified") or "",
        },
        "audit_correlation": outcome.get("audit_correlation") or "",
    }


@frappe.whitelist(methods=["POST"])
def repair_audit_pending(proposal_id: str) -> dict:
    """System-Manager-only repair of an `audit_pending` proposal. POST only."""
    _refuse_extra_fields(WRITE_PROPOSAL_READ_FIELDS)
    user, site = _write_identity()
    try:
        roles = set(frappe.get_roles(user) or [])
    except Exception:
        roles = set()
    if "System Manager" not in roles:
        frappe.throw("Not permitted.", frappe.PermissionError)
    proposal_id = _write_proposal_id(proposal_id)
    from .proposals import repair_audit_pending as _repair
    try:
        record = _repair(proposal_id, actor=user, site=site)
    except Exception as exc:
        _throw_write_error(exc, "repair")
    return {
        "proposal_id": record.get("name") or proposal_id,
        "status": record.get("status") or "",
        "repair_status": record.get("repair_status") or "",
    }


@frappe.whitelist()
def query_audit(correlation: str) -> dict:
    _refuse_extra_fields(frozenset({"cmd", "correlation"}))
    user, site, _key, _url, _timeout = _gateway_context()
    if not isinstance(correlation, str) or not correlation.strip():
        frappe.throw("Invalid correlation")
    from .audit import query_by_correlation
    try:
        entries = query_by_correlation(correlation, actor=user, site=site)
    except PermissionError as e:
        frappe.throw(str(e), frappe.PermissionError)
    except Exception as e:
        frappe.throw(str(e))
    return {"correlation": correlation, "entries": entries}


@frappe.whitelist()
def get_debug_view(correlation: str) -> dict:
    _refuse_extra_fields(frozenset({"cmd", "correlation"}))
    user, site, _key, _url, _timeout = _gateway_context()
    if not isinstance(correlation, str) or not correlation.strip():
        frappe.throw("Invalid correlation")
    from .debug import get_debug_view as _get_debug
    try:
        view = _get_debug(correlation, actor=user, site=site)
    except PermissionError as e:
        frappe.throw(str(e), frappe.PermissionError)
    except Exception as e:
        frappe.throw(str(e))
    return view
