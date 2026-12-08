"""Developer/employee intent classification (rag-rebuild-v2 Phase 4).

RAG_REBUILD_SPEC.md §3D: developer intent covers docs, source code, APIs and
custom apps; employee intent covers workflows, procedures and internal
policies. The classification only picks the ``audience`` values a query may
match (``developer``/``both`` or ``employee``/``both``) - it is a routing
hint, never authority: the authorization scope is applied unchanged.

The classifier is a deterministic lexicon, not a model: same question, same
verdict, explainable matched terms in the trace. Weights encode how strongly
a term signals developer work (a ``hook`` or ``bench`` is unambiguous) versus
an ERPNext business noun (``invoice`` also appears in developer questions, so
it weighs less). Ambiguity - a tie or no match at all - resolves to
``employee``, the least-privileged audience (it never includes
developer-only material).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

INTENTS = ("developer", "employee")

# Audience values each intent may retrieve. "both" is always included: it is
# the audience for material that serves either reader.
AUDIENCE_BY_INTENT = {
    "developer": ("developer", "both"),
    "employee": ("employee", "both"),
}

# Weighted lexicons. Developer terms: 3 = a technical construct that only
# appears when the asker is working on code/APIs; 2 = generic engineering
# vocabulary; 1 = weak signal. Employee terms are domain/workflow nouns (1):
# on their own a business noun says the asker is doing business work, but two
# of them still only tie a single strong developer construct.
DEVELOPER_LEXICON: dict[str, int] = {
    # Frappe/ERPNext internals and extension points.
    "hook": 3,
    "doc_events": 3,
    "override": 3,
    "override_doctype_class": 3,
    "controller": 3,
    "whitelist": 3,
    "whitelisted": 3,
    "doctype": 3,
    "child table": 3,
    "server script": 3,
    "client script": 3,
    "bench": 3,
    "migrate": 3,
    "jinja": 3,
    "fixture": 3,
    "orm": 3,
    "frappe.db": 3,
    "custom app": 3,
    "source code": 3,
    "codebase": 3,
    "internals": 3,
    "internally": 3,
    "developer": 3,
    "programmatically": 3,
    # Tooling / stack vocabulary.
    "python": 3,
    "javascript": 2,
    "api": 2,
    "endpoint": 2,
    "sql": 2,
    "patch": 2,
    "migration": 2,
    "git": 2,
    "github": 2,
    "pull request": 2,
    "code": 2,
    "function": 2,
    "class": 2,
    "method": 2,
    "module": 2,
    "import": 2,
    "traceback": 2,
    "stack trace": 2,
    "schema": 2,
    "implementation": 2,
}

EMPLOYEE_LEXICON: dict[str, int] = {
    # Business documents and masters.
    "invoice": 1,
    "payment": 1,
    "journal entry": 1,
    "quotation": 1,
    "purchase order": 1,
    "sales order": 1,
    "delivery note": 1,
    "material request": 1,
    "customer": 1,
    "supplier": 1,
    "item": 1,
    "price list": 1,
    "discount": 1,
    "territory": 1,
    # Stock / manufacturing.
    "stock": 1,
    "warehouse": 1,
    "serial number": 1,
    "batch": 1,
    "bom": 1,
    "manufacturing": 1,
    "quality": 1,
    "landed cost": 1,
    "shipping": 1,
    # Accounting.
    "accounting": 1,
    "ledger": 1,
    "tax": 1,
    "gst": 1,
    "budget": 1,
    "bank reconciliation": 1,
    "fiscal year": 1,
    "cost center": 1,
    # HR / payroll / projects / assets / CRM / POS.
    "leave": 1,
    "payroll": 1,
    "salary": 1,
    "salary slip": 1,
    "attendance": 1,
    "shift": 1,
    "timesheet": 1,
    "expense": 1,
    "appraisal": 1,
    "job applicant": 1,
    "employee": 1,
    "hr": 1,
    "onboarding": 1,
    "project": 1,
    "asset": 1,
    "maintenance": 1,
    "subscription": 1,
    "warranty": 1,
    "crm": 1,
    "lead": 1,
    "opportunity": 1,
    "pos": 1,
    "point of sale": 1,
    # UI / workflow vocabulary.
    "workflow": 1,
    "procedure": 1,
    "form": 1,
    "desk": 1,
    "submit": 1,
    "cancel": 1,
    "report": 1,
    "dashboard": 1,
    "setup": 1,
}


def _compile(term: str) -> re.Pattern:
    # Whole-word match with only plural/inflection suffixes: "hook" matches
    # "hooks", "class" matches "classes", but never "classification".
    return re.compile(
        r"\b" + re.escape(term) + r"(?:s|es)?\b", re.IGNORECASE)


_DEVELOPER_PATTERNS = tuple(
    (term, weight, _compile(term))
    for term, weight in sorted(DEVELOPER_LEXICON.items()))
_EMPLOYEE_PATTERNS = tuple(
    (term, weight, _compile(term))
    for term, weight in sorted(EMPLOYEE_LEXICON.items()))


@dataclass(frozen=True)
class Intent:
    """One classification with its evidence (recorded in the trace)."""

    intent: str
    matched_terms: tuple[str, ...]
    developer_score: int
    employee_score: int


def _matched(question: str, patterns) -> tuple[list[str], int]:
    terms: list[str] = []
    score = 0
    for term, weight, pattern in patterns:
        if pattern.search(question):
            terms.append(term)
            score += weight
    return terms, score


def classify_intent_detail(question: str) -> Intent:
    """Classify with evidence; ties and no evidence default to employee."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("classify_intent requires a non-empty question")
    # Collapse whitespace so multi-word terms match across line breaks.
    text = " ".join(question.split())
    developer_terms, developer_score = _matched(text, _DEVELOPER_PATTERNS)
    employee_terms, employee_score = _matched(text, _EMPLOYEE_PATTERNS)
    intent = "developer" if developer_score > employee_score else "employee"
    return Intent(
        intent=intent,
        matched_terms=tuple(sorted(developer_terms + employee_terms)),
        developer_score=developer_score,
        employee_score=employee_score,
    )


def classify_intent(question: str) -> str:
    """``"developer"`` or ``"employee"`` for one question."""
    return classify_intent_detail(question).intent


def audience_filter(intent: str) -> tuple[str, ...]:
    """Audience values an intent may retrieve (always includes ``both``)."""
    try:
        return AUDIENCE_BY_INTENT[intent]
    except KeyError as exc:
        raise ValueError(
            f"invalid intent {intent!r}; expected one of {INTENTS}") from exc
