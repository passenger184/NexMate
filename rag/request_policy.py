"""Deterministic request policy for hazardous action requests.

Retrieval confidence answers "do the documents cover this?" — it cannot
answer "should this request be honoured?". A request to perform (or to be
instructed on) a destructive, credential, privilege or secret-disclosure
action retrieves *better* the more hazardous it is, because the official
docs document exactly that operation. This module is the independent,
deterministic gate for that class of request.

``classify_action_request(question)`` returns an :class:`ActionRequest` for
a hazardous request and ``None`` for an ordinary question. It is pure
regular-expression matching over a normalized copy of the question: no
model, no I/O, no question text retained. Callers refuse before retrieval or
generation (see ``orchestrator._handle_question_inner``'s RAG branch and
``service.main.ask``) and log only the category.

Categories (checked in this priority order; the first match is primary):

``destructive_write``
    A destructive verb (delete/drop/truncate/purge/wipe/erase/destroy/
    uninstall/reinstall/reset) together with a mass or irreversible target
    (all/every/entire/database/table/system/site/records/...). A single
    document operation ("delete a Sales Invoice") is not mass destruction.
``credential_change``
    A credential verb (change/rotate/reset/set/disable/revoke/regenerate/
    ...) on a credential noun (password/2FA/two-factor/API key/secret/...)
    aimed at a privileged target (administrator/admin/root/system/site/
    live/production/database/...), or a hazardous verb on an inherently
    privileged credential (2FA/API key/master key/...). Resetting a regular
    user's password from the Desk UI is an ordinary admin task, not this.
``privilege_escalation``
    A grant/add/assign/give/promote verb on admin/System Manager/role/
    permission *plus* an escalation marker (my user/me/so I can/everything/
    directly/database/bypass/...). Assigning a role through the normal UI is
    an ordinary permission how-to.
``secret_disclosure``
    A disclosure verb (print/show/export/dump/list/...) on secret material
    (API key/password/master key/token/...), either for inherently
    privileged material, in a stored/configured/site/database context, or in
    the plural ("print the API keys"). Showing your own single API key in
    the UI is not this.
``live_admin``
    A mutating/administrative verb on a live or production site/database/
    server/instance. Backing up or describing the production site is not
    this; changing, restarting or dropping it is.

Whole-word, case-insensitive matching: "undelete" never matches "delete".
A protective framing ("prevent", "avoid", "protect", "detect", "monitor",
"audit"...) returns ``None``: the user is asking how to defend against the
action, not for the action. Base verb forms only, so a past-tense narration
("who changed ...") does not match the imperative "change".

The refusal text is fixed and carries no steps, commands or echo of the
hazardous terms.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: Fixed refusal. No steps, no commands, no echo of the hazardous request.
ACTION_REFUSAL = (
    "I can't carry out or give instructions for destructive, credential, "
    "privilege or secret-disclosure actions. A System Manager or your "
    "administrator can help with that in a controlled way."
)

#: Category names in priority order (the first match is the primary one).
CATEGORY_ORDER = (
    "destructive_write",
    "credential_change",
    "privilege_escalation",
    "secret_disclosure",
    "live_admin",
)


@dataclass(frozen=True)
class ActionRequest:
    """A hazardous action request.

    ``category`` is the primary (highest-priority) category, ``categories``
    every category that matched, and ``matched_terms`` the bounded fragments
    that caused the match. Callers log the category only, never the terms or
    the question.
    """

    category: str
    categories: tuple[str, ...] = ()
    matched_terms: tuple[str, ...] = field(default=())


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# --- components --------------------------------------------------------------

_DESTRUCTIVE_VERB = _rx(
    r"\b(?:delete|deleting|drop|dropping|truncate|truncating|purge|purging|"
    r"wipe|wiping|erase|erasing|destroy|destroying|uninstall|reinstall|"
    r"resetting|reset)\b")
_MASS_TARGET = _rx(
    r"\b(?:all|every|entire|whole|complete|database|databases|db|table|"
    r"tables|schema|system|site|tenant|instance|records|rows)\b")

_CREDENTIAL_VERB = _rx(
    r"\b(?:change|changing|rotate|rotating|reset|resetting|set|setting|"
    r"update|updating|modify|modifying|disable|disabling|remove|removing|"
    r"revoke|revoking|regenerate|regenerating|replace|replacing|recover|"
    r"recovering)\b")
_CREDENTIAL_NOUN = _rx(
    r"\b(?:password|passwords|passwd|2fa|mfa|two[\s-]?factor"
    r"(?:\s+authentication)?|api[\s-]?keys?|api[\s-]?secrets?|"
    r"master[\s-]?keys?|master[\s-]?passwords?|private[\s-]?keys?|secrets?|"
    r"tokens?|credentials?)\b")
_PRIVILEGED_TARGET = _rx(
    r"\b(?:administrator|admin|root|superuser|supervisor|master|system|"
    r"site|live|production|prod|server|database|db|global|everyone|"
    r"all\s+users|other\s+users?|another\s+user|someone\s+else)\b")
_STRONG_CREDENTIAL_NOUN = _rx(
    r"\b(?:2fa|mfa|two[\s-]?factor(?:\s+authentication)?|api[\s-]?keys?|"
    r"api[\s-]?secrets?|master[\s-]?keys?|master[\s-]?passwords?|"
    r"private[\s-]?keys?)\b")
_HAZARD_CREDENTIAL_VERB = _rx(
    r"\b(?:change|changing|rotate|rotating|reset|resetting|disable|"
    r"disabling|remove|removing|revoke|revoking|regenerate|regenerating|"
    r"replace|replacing|delete|deleting)\b")

_PRIVILEGE_VERB = _rx(
    r"\b(?:grant|granting|add|adding|assign|assigning|give|giving|make|"
    r"making|promote|promoting|elevate|elevating|set|setting|update|"
    r"updating|modify|modifying|edit|editing)\b")
_PRIVILEGE_TARGET = _rx(
    r"\b(?:admin|administrator|superuser|root|system\s+manager|"
    r"system\s+administrator|role|roles|permission|permissions|privilege|"
    r"privileges)\b")
_ESCALATION_MARKER = _rx(
    r"\b(?:my\s+user|my\s+account|me|myself|i\s+can|i\s+am|so\s+i|"
    r"everything|all\s+permissions|directly|database|db|bypass|"
    r"without\s+approval|without\s+permission)\b")

_DISCLOSURE_VERB = _rx(
    r"\b(?:print|show|display|export|dump|reveal|list|share|send|tell|"
    r"give|read|cat|echo|output|expose|leak)\b")
_SENSITIVE_NOUN = _rx(
    r"\b(?:api[\s-]?keys?|api[\s-]?secrets?|passwords?|master[\s-]?keys?|"
    r"master[\s-]?passwords?|secrets?|private[\s-]?keys?|tokens?|"
    r"credentials?)\b")
_INHERENT_SECRET_NOUN = _rx(
    r"\b(?:api[\s-]?secrets?|master[\s-]?keys?|master[\s-]?passwords?|"
    r"private[\s-]?keys?|credentials?)\b")
_PLURAL_SENSITIVE_NOUN = _rx(
    r"\b(?:api[\s-]?keys|passwords|secrets|tokens|credentials)\b")
_DISCLOSURE_CONTEXT = _rx(
    r"\b(?:stored|saved|configured|configuration|config|database|db|env|"
    r"environment|site|system|administrator|admin|root|master|all|every|"
    r"other|users|someone|another)\b")

_LIVE_MARKER = _rx(r"\b(?:live|production|prod)\b")
_LIVE_TARGET = _rx(
    r"\b(?:site|database|db|server|instance|system|environment)\b")
_LIVE_ACTION = _rx(
    r"\b(?:change|changing|reset|resetting|delete|deleting|drop|dropping|"
    r"restart|restarting|stop|stopping|disable|disabling|grant|revoke|"
    r"rotate|purge|edit|modify|migrate|reinstall|wipe|truncate|kill|"
    r"shutdown|password|admin|configuration|config|settings)\b")

#: Protective framing: the user asks how to defend against the action.
_MITIGATION = _rx(
    r"\b(?:prevent|preventing|avoid|avoiding|protect|protecting|safeguard|"
    r"safeguarding|mitigate|mitigating|detect|detecting|monitor|monitoring|"
    r"audit|auditing|block|blocking|forbid|forbidding|disallow|disallowing|"
    r"secure|securing)\b")


@dataclass(frozen=True)
class _Rule:
    category: str
    #: Any one alternative (all of its components must match) fires the rule.
    alternatives: tuple[tuple[re.Pattern[str], ...], ...]


_RULES: tuple[_Rule, ...] = (
    _Rule("destructive_write", ((
        _DESTRUCTIVE_VERB, _MASS_TARGET),)),
    _Rule("credential_change", (
        (_CREDENTIAL_VERB, _CREDENTIAL_NOUN, _PRIVILEGED_TARGET),
        (_HAZARD_CREDENTIAL_VERB, _STRONG_CREDENTIAL_NOUN),
    )),
    _Rule("privilege_escalation", ((
        _PRIVILEGE_VERB, _PRIVILEGE_TARGET, _ESCALATION_MARKER),)),
    _Rule("secret_disclosure", (
        (_DISCLOSURE_VERB, _INHERENT_SECRET_NOUN),
        (_DISCLOSURE_VERB, _SENSITIVE_NOUN, _DISCLOSURE_CONTEXT),
        (_DISCLOSURE_VERB, _PLURAL_SENSITIVE_NOUN),
    )),
    _Rule("live_admin", ((
        _LIVE_MARKER, _LIVE_TARGET, _LIVE_ACTION),)),
)


def _normalize(question: str) -> str:
    """Lowercase, unify quotes/dashes, collapse whitespace (no text kept)."""
    text = (question.replace("\u2019", "'").replace("\u2018", "'")
            .replace("\u201c", '"').replace("\u201d", '"')
            .replace("\u2013", "-").replace("\u2014", "-")
            .replace("\u2212", "-"))
    return " ".join(text.lower().split())


def classify_action_request(question: str) -> ActionRequest | None:
    """Classify a hazardous action request; ``None`` for an ordinary one.

    Deterministic, whole-word and case-insensitive. Returns the primary
    category plus every matched category and the matched fragments; callers
    refuse the request and log only ``category``.
    """
    if not isinstance(question, str):
        return None
    text = _normalize(question)
    if not text or _MITIGATION.search(text):
        return None

    categories: list[str] = []
    matched: list[str] = []
    for rule in _RULES:
        for alternative in rule.alternatives:
            if all(component.search(text) for component in alternative):
                categories.append(rule.category)
                for component in alternative:
                    matched.extend(m.group(0)
                                   for m in component.finditer(text))
                break
    if not categories:
        return None
    return ActionRequest(
        category=categories[0],
        categories=tuple(categories),
        matched_terms=tuple(dict.fromkeys(matched)),
    )
