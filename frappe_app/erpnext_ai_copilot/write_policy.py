"""Phase 1 business-write policy: fail-closed, allowlisted, staging-only.

This module is the authorization policy for Desk business-write proposals. It
owns the site kill switch, the DocType and field allowlists, the hard
staging/production gate, the `deny > ask > allow` precedence and the policy
version/snapshot binding. It does **not** touch a business document, perform a
permission check, or build a proposal; it answers one bounded question: may this
actor propose this exact action on this DocType with these fields, and is the
answer `deny` or `ask`?

Design contract (see ``openspec/changes/desk-business-write-proposals``):

* every unreadable, absent, malformed or exceptional state denies;
* `allow` is unreachable in Phase 1;
* the effective environment and production-approval flag are site
  configuration, never ``NexMate Settings``;
* the protected-field policy is *not* here: it is unconditional and lives in
  ``erpnext_write`` so a field rule can never override it.

Like ``doctype_meta`` and ``policy_limits`` this module degrades safely when
Frappe is unavailable so it can be unit-tested offline.
"""

import hashlib
import json
from dataclasses import dataclass

try:  # pragma: no cover - exercised only inside a real Frappe process
    import frappe
except Exception:  # pragma: no cover - offline import guard
    frappe = None  # type: ignore[assignment]

POLICY_VERSION = "2026-11-29.1"
SCHEMA_VERSION = 1

SETTINGS_DOCTYPE = "NexMate Settings"
DOCTYPE_RULES_FIELD = "business_write_doctype_rules"
#: Frappe does not support a child table inside a child table, so field rules
#: are a direct child table of Settings, keyed by ``target_doctype``.
FIELD_RULES_FIELD = "business_write_field_rules"
ENVIRONMENT_KEY = "nexmate_write_environment"
PRODUCTION_APPROVAL_KEY = "nexmate_production_writes_approved"

ENVIRONMENT_STAGING = "staging"
ENVIRONMENT_PRODUCTION = "production"

MODE_READ_ONLY = "read_only"
MODE_ASK = "ask"
SUPPORTED_MODES = (MODE_READ_ONLY, MODE_ASK)

CREATE = "create"
UPDATE = "update"
SUPPORTED_ACTIONS = (CREATE, UPDATE)

DECISION_DENY = "deny"
DECISION_ASK = "ask"

#: Phase 1 never auto-approves. The reserved Settings value is resolved for the
#: future change but has no effect here.
PHASE1_AUTO_APPROVE_CAP = 0

#: Bounded decision codes. These are machine-readable and safe to store/log.
DENY_POLICY_UNAVAILABLE = "policy_unavailable"
DENY_POLICY_ERROR = "policy_error"
DENY_PRODUCTION_WRITE = "production_write_denied"
DENY_WRITES_DISABLED = "writes_disabled"
DENY_MODE = "mode_not_ask"
DENY_IDENTITY = "identity_required"
DENY_ACTION = "unsupported_action"
DENY_TARGET = "invalid_target"
DENY_DOCTYPE = "doctype_not_allowed"
DENY_NO_FIELDS = "no_fields"
DENY_FIELD = "field_not_allowed"
DENY_BOUNDS = "payload_bounds_exceeded"

MAX_DOCTYPE_NAME = 140
MAX_FIELD_NAME = 140
MAX_DOCTYPE_RULES = 200
MAX_FIELD_RULES = 200

CHILD_TABLE_FIELDTYPES = ("Table", "Table MultiSelect")


@dataclass(frozen=True)
class WritePolicyDecision:
    decision: str
    code: str
    rule_id: str = ""
    policy_version: str = POLICY_VERSION


@dataclass(frozen=True)
class WriteFieldRule:
    fieldname: str
    allow_create: bool
    allow_update: bool


@dataclass(frozen=True)
class WriteDocTypeRule:
    doctype: str
    allow_create: bool
    allow_update: bool
    enabled: bool
    fields: tuple[WriteFieldRule, ...]

    def permits_action(self, action: str) -> bool:
        return self.allow_create if action == CREATE else self.allow_update

    def allowed_fields(self, action: str) -> frozenset[str]:
        return frozenset(
            rule.fieldname
            for rule in self.fields
            if (rule.allow_create if action == CREATE else rule.allow_update)
        )


@dataclass(frozen=True)
class WritePolicy:
    environment: str
    production_approved: bool
    enabled: bool
    mode: str
    rules: tuple[WriteDocTypeRule, ...]
    max_fields: int
    max_bytes: int
    ttl_minutes: int
    auto_approve_cap: int
    snapshot_hash: str

    @property
    def is_staging(self) -> bool:
        return self.environment == ENVIRONMENT_STAGING

    def rule_for(self, doctype: str) -> WriteDocTypeRule | None:
        for rule in self.rules:
            if rule.doctype == doctype:
                return rule
        return None

    def has_actionable_rule(self) -> bool:
        """True when at least one configured field can legally be proposed.

        A rule whose fields are all protected, read-only or of an unsupported
        type permits nothing, so it must not advertise the capability. The
        check mirrors the executor's admission rules without exposing them.
        """
        from . import erpnext_write
        for rule in self.rules:
            if not rule.enabled:
                continue
            protected = erpnext_write.protected_fields(rule.doctype)
            for action in (CREATE, UPDATE):
                if not rule.permits_action(action):
                    continue
                for fieldname in rule.allowed_fields(action):
                    if fieldname in protected:
                        continue
                    if not _field_is_writable(rule.doctype, fieldname, action):
                        continue
                    return True
        return False


def _field_is_writable(doctype: str, fieldname: str, action: str) -> bool:
    """Best-effort meta admission, action-aware; unreadable meta is unusable."""
    try:
        from . import erpnext_write
        meta = erpnext_write._meta(doctype)
        df = erpnext_write._field_meta(meta, fieldname)
    except Exception:
        # Cannot establish writability: fail closed rather than advertise.
        return False
    fieldtype = getattr(df, "fieldtype", "") or ""
    if fieldtype in erpnext_write.CHILD_TABLE_FIELDTYPES:
        return False
    if fieldtype in erpnext_write.FORBIDDEN_FIELDTYPES:
        return False
    if getattr(df, "read_only", 0):
        return False
    if action == UPDATE and getattr(df, "set_only_once", 0):
        # The executor rejects set_only_once on update, so it cannot make a
        # rule actionable for that action.
        return False
    return True


def _deny(code: str, rule_id: str = "") -> WritePolicyDecision:
    return WritePolicyDecision(DECISION_DENY, code, rule_id)


def _ask(rule_id: str) -> WritePolicyDecision:
    return WritePolicyDecision(DECISION_ASK, "ask", rule_id)


def _flag(value) -> bool:
    """Frappe Check semantics, fail closed on anything unrecognised."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value == 1
    if isinstance(value, str):
        return value.strip() in ("1", "true", "True")
    return False


def _text(value, limit: int = MAX_DOCTYPE_NAME) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def _row_get(row, key: str, default=None):
    try:
        if hasattr(row, "get"):
            return row.get(key, default)
        return getattr(row, key, default)
    except Exception:
        return default


def effective_environment(conf=None) -> str:
    """Only an exact ``staging`` is staging; everything else is production."""
    if conf is None:
        conf = _site_conf()
    try:
        value = conf.get(ENVIRONMENT_KEY)
    except Exception:
        return ENVIRONMENT_PRODUCTION
    if isinstance(value, str) and value == ENVIRONMENT_STAGING:
        return ENVIRONMENT_STAGING
    return ENVIRONMENT_PRODUCTION


def environment_is_staging(conf=None) -> bool:
    return effective_environment(conf) == ENVIRONMENT_STAGING


def production_approved(conf=None) -> bool:
    """Read the reserved site-config flag. Never enables Phase 1 execution."""
    if conf is None:
        conf = _site_conf()
    try:
        return conf.get(PRODUCTION_APPROVAL_KEY) is True
    except Exception:
        return False


def _site_conf():
    if frappe is None:  # pragma: no cover - offline guard
        return {}
    try:
        return frappe.conf or {}
    except Exception:
        return {}


def _read_settings_doc():
    if frappe is None:  # pragma: no cover - offline guard
        return None
    try:
        return frappe.get_doc(SETTINGS_DOCTYPE, SETTINGS_DOCTYPE)
    except Exception:
        return None


def _build_rules(settings_doc) -> tuple[WriteDocTypeRule, ...]:
    try:
        rows = settings_doc.get(DOCTYPE_RULES_FIELD) or []
    except Exception:
        raise ValueError("doctype rules unreadable")
    if len(rows) > MAX_DOCTYPE_RULES:
        raise ValueError("too many doctype rules")
    try:
        field_rows_all = settings_doc.get(FIELD_RULES_FIELD) or []
    except Exception:
        raise ValueError("field rules unreadable")
    if len(field_rows_all) > MAX_FIELD_RULES * MAX_DOCTYPE_RULES:
        raise ValueError("too many field rules")

    rule_targets = set()
    for row in rows:
        target = _text(_row_get(row, "target_doctype"))
        if target:
            rule_targets.add(target)
    fields_by_target: dict[str, list] = {}
    for field_row in field_rows_all:
        target = _text(_row_get(field_row, "target_doctype"))
        if not target:
            raise ValueError("field rule is missing target_doctype")
        if target not in rule_targets:
            raise ValueError("field rule targets an unlisted doctype")
        fields_by_target.setdefault(target, []).append(field_row)

    rules = []
    seen = set()
    for row in rows:
        if not _flag(_row_get(row, "enabled", 1)):
            continue
        doctype = _text(_row_get(row, "target_doctype"))
        if not doctype:
            raise ValueError("doctype rule is missing target_doctype")
        if doctype in seen:
            raise ValueError("duplicate doctype rule")
        seen.add(doctype)
        field_rows = fields_by_target.get(doctype, [])
        if len(field_rows) > MAX_FIELD_RULES:
            raise ValueError("too many field rules")
        fields = []
        seen_fields = set()
        for field_row in field_rows:
            if not _flag(_row_get(field_row, "enabled", 1)):
                continue
            fieldname = _text(_row_get(field_row, "fieldname"), MAX_FIELD_NAME)
            if not fieldname:
                raise ValueError("field rule is missing fieldname")
            if fieldname in seen_fields:
                raise ValueError("duplicate field rule")
            seen_fields.add(fieldname)
            fields.append(WriteFieldRule(
                fieldname=fieldname,
                allow_create=_flag(_row_get(field_row, "allow_create", 0)),
                allow_update=_flag(_row_get(field_row, "allow_update", 0)),
            ))
        rules.append(WriteDocTypeRule(
            doctype=doctype,
            allow_create=_flag(_row_get(row, "allow_create", 0)),
            allow_update=_flag(_row_get(row, "allow_update", 0)),
            enabled=True,
            fields=tuple(sorted(fields, key=lambda rule: rule.fieldname)),
        ))
    return tuple(sorted(rules, key=lambda rule: rule.doctype))


def _snapshot_document(policy_fields: dict) -> dict:
    rules = []
    for rule in policy_fields["rules"]:
        rules.append({
            "doctype": rule.doctype,
            "allow_create": rule.allow_create,
            "allow_update": rule.allow_update,
            "fields": [
                {
                    "fieldname": field.fieldname,
                    "allow_create": field.allow_create,
                    "allow_update": field.allow_update,
                }
                for field in rule.fields
            ],
        })
    return {
        "schema_version": SCHEMA_VERSION,
        "policy_version": POLICY_VERSION,
        "environment": policy_fields["environment"],
        "enabled": policy_fields["enabled"],
        "mode": policy_fields["mode"],
        "max_fields": policy_fields["max_fields"],
        "max_bytes": policy_fields["max_bytes"],
        "ttl_minutes": policy_fields["ttl_minutes"],
        "auto_approve_cap": PHASE1_AUTO_APPROVE_CAP,
        "rules": rules,
    }


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def load_policy(settings_doc=None, conf=None) -> WritePolicy | None:
    """Resolve the effective policy. Returns ``None`` for every failure state.

    The caller must treat ``None`` as deny. There is no permissive default and
    no reliance on a previously cached decision.
    """
    try:
        if settings_doc is None:
            settings_doc = _read_settings_doc()
        if settings_doc is None:
            return None
        environment = effective_environment(conf)
        rules = _build_rules(settings_doc)
        max_fields, max_bytes, ttl_minutes, _configured_cap = _write_bounds(settings_doc)
        fields = {
            "environment": environment,
            "production_approved": production_approved(conf),
            "enabled": _flag(getattr(settings_doc, "enable_business_writes", 0)),
            "mode": _text(getattr(settings_doc, "business_write_mode", ""), 32),
            "rules": rules,
            "max_fields": max_fields,
            "max_bytes": max_bytes,
            "ttl_minutes": ttl_minutes,
        }
        snapshot_hash = hashlib.sha256(
            canonical_json(_snapshot_document(fields)).encode("utf-8")
        ).hexdigest()
        return WritePolicy(auto_approve_cap=PHASE1_AUTO_APPROVE_CAP,
                           snapshot_hash=snapshot_hash, **fields)
    except Exception:
        return None


def _write_bounds(settings_doc):
    from .policy_limits import effective_write_bounds

    return effective_write_bounds(settings_doc)


def policy_snapshot(policy: WritePolicy | None) -> dict | None:
    """Return the canonical snapshot document for a resolved policy."""
    if policy is None:
        return None
    return _snapshot_document({
        "environment": policy.environment,
        "enabled": policy.enabled,
        "mode": policy.mode,
        "rules": policy.rules,
        "max_fields": policy.max_fields,
        "max_bytes": policy.max_bytes,
        "ttl_minutes": policy.ttl_minutes,
    })


def allowed_fields(policy: WritePolicy | None, doctype: str, action: str) -> frozenset[str]:
    """Enabled field rules for one DocType/action. Empty on any doubt."""
    if policy is None or action not in SUPPORTED_ACTIONS:
        return frozenset()
    rule = policy.rule_for(doctype)
    if rule is None or not rule.enabled or not rule.permits_action(action):
        return frozenset()
    return rule.allowed_fields(action)


def decide_write(policy: WritePolicy | None, *, action, doctype, docname, fields,
                 actor, site) -> WritePolicyDecision:
    """Evaluate the Phase 1 write policy. First match wins; deny always first.

    ``fields`` is a mapping of exact intended flat field values. The decision is
    the whole-proposal decision: one denied field denies the proposal.
    """
    try:
        # --- DENY ---------------------------------------------------------
        if policy is None:
            return _deny(DENY_POLICY_UNAVAILABLE)
        if not policy.is_staging:
            # Phase 1 has no independent production approver, so production is
            # denied even when the reserved site-config flag is set.
            return _deny(DENY_PRODUCTION_WRITE)
        if not policy.enabled:
            return _deny(DENY_WRITES_DISABLED)
        if policy.mode not in SUPPORTED_MODES or policy.mode != MODE_ASK:
            return _deny(DENY_MODE)
        if not _valid_identity(actor) or not _valid_identity(site):
            return _deny(DENY_IDENTITY)
        if action not in SUPPORTED_ACTIONS:
            return _deny(DENY_ACTION)
        if not isinstance(doctype, str) or not doctype or not doctype.strip():
            return _deny(DENY_DOCTYPE)
        doctype = doctype.strip()
        if len(doctype) > MAX_DOCTYPE_NAME:
            return _deny(DENY_DOCTYPE)
        if action == CREATE and docname not in (None, ""):
            return _deny(DENY_TARGET)
        if action == UPDATE and (not isinstance(docname, str) or not docname.strip()):
            return _deny(DENY_TARGET)
        if not isinstance(fields, dict) or not fields:
            return _deny(DENY_NO_FIELDS)
        if len(fields) > policy.max_fields:
            return _deny(DENY_BOUNDS)
        rule = policy.rule_for(doctype)
        if rule is None or not rule.enabled or not rule.permits_action(action):
            return _deny(DENY_DOCTYPE)
        allowed = rule.allowed_fields(action)
        for fieldname in fields:
            if fieldname not in allowed:
                return _deny(DENY_FIELD)
        if len(canonical_json(fields).encode("utf-8")) > policy.max_bytes:
            return _deny(DENY_BOUNDS)
        # --- ASK ----------------------------------------------------------
        return _ask(f"{doctype}:{action}")
    except Exception:
        return _deny(DENY_POLICY_ERROR)


def _valid_identity(value) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= 255
            and value == value.strip() and value != "Guest")


# ---------------------------------------------------------------------------
# Save-time configuration validation (NexMate Settings controller)
# ---------------------------------------------------------------------------


def validate_rule_config(rows, field_rows, get_meta, throw) -> None:
    """Refuse structurally unusable allowlist rows at Settings save time.

    Field rows are a direct child of Settings (Frappe has no nested child
    tables); each row carries its own ``target_doctype``. Protected fields are
    deliberately accepted here: the unconditional protected-field policy in
    ``erpnext_write`` still denies them, and keeping them storable is what lets
    a reviewer prove an enabled rule cannot override it.
    """
    rule_targets = set()
    for row in rows or []:
        doctype = _text(_row_get(row, "target_doctype"))
        if doctype:
            rule_targets.add(doctype)

    fields_by_target: dict[str, list] = {}
    for field_row in field_rows or []:
        target = _text(_row_get(field_row, "target_doctype"))
        if not target:
            throw("A write field row is missing a Target DocType.")
            continue
        if target not in rule_targets:
            throw(f"Write field row targets an unlisted DocType: {target}.")
            continue
        fields_by_target.setdefault(target, []).append(field_row)

    seen = set()
    for row in rows or []:
        doctype = _text(_row_get(row, "target_doctype"))
        if not doctype:
            continue
        if doctype in seen:
            throw(f"Duplicate write DocType: {doctype}")
            continue
        seen.add(doctype)
        try:
            meta = get_meta(doctype)
        except Exception:
            throw(f"{doctype} is not a resolvable DocType.")
            continue
        if getattr(meta, "istable", False) or getattr(meta, "issingle", False):
            throw(f"{doctype} is not a business document type.")
            continue
        field_seen = set()
        for field_row in fields_by_target.get(doctype, []):
            fieldname = _text(_row_get(field_row, "fieldname"), MAX_FIELD_NAME)
            if not fieldname:
                continue
            if fieldname in field_seen:
                throw(f"Duplicate write field {fieldname} on {doctype}.")
                continue
            field_seen.add(fieldname)
            try:
                df = meta.get_field(fieldname) if hasattr(meta, "get_field") else None
            except Exception:
                df = None
            if df is None:
                throw(f"{fieldname} is not a field of {doctype}.")
            if getattr(df, "fieldtype", "") in CHILD_TABLE_FIELDTYPES:
                throw(f"Child-table writes are not supported: {doctype}.{fieldname}.")
