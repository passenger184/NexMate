"""Phase 6 orchestrator/router: one brain, three hands.

Routes a developer question to the right capability (docs/ROADMAP.md
Phase 6; ARCHITECTURE.md "AI Orchestrator"):

  erpnext - questions about the LIVE instance: schemas, field values,
            document status, counts ("what fields does Customer have?")
  code    - questions about THIS repository's code / error location
            ("why does resolve_in_project raise on symlinks?")
  rag     - general ERPNext/Frappe developer knowledge (default)

Design rules:
- Deterministic overrides first (cheap, predictable); an LLM classifier
  only breaks ties; ANY classifier failure defaults to rag. Routing may
  be wrong, never fatal.
- Version-awareness (PROJECT.md non-negotiable): the connected
  instance's Frappe/ERPNext versions are fetched read-only, cached with
  a TTL, and injected into every generation prompt — answers must fit
  the ACTUAL installed version, not the latest docs.
- The single litellm call site stays rag.generator._complete.
- History arrives inline from Frappe-owned conversation records; the RAG
  branch mirrors service/main.ask's gating exactly (only "high" generates).
"""

import json
import logging
import re
import time
from contextvars import ContextVar
from typing import Any

import config
from rag import generator, request_policy, retrieval
from rag import metadata as rag_metadata
from rag.egress import EgressDenied
from tools import erpnext, explain
from tools import search as code_search

import capabilities

logger = logging.getLogger(__name__)

NO_ANSWER = "I don't have a confident answer for this in the knowledge base."

#: Source types that carry company/project content. `rag.metadata` is the
#: single source of truth; public framework docs are its complement.
COMPANY_CONTENT_SOURCE_TYPES = frozenset(
    rag_metadata.SOURCE_TYPES - rag_metadata.PUBLIC_SITE_SOURCE_TYPES)

#: Shown when the request reaches Desk through authenticated Frappe. Frappe is
#: the authorization authority; this string advertises only chat operations and
#: grants nothing.
DESK_CHAT_CAPABILITIES = (
    "I can discuss ERPNext/Frappe and answer questions from the indexed "
    "knowledge base with citations when available, look up authorized ERPNext "
    "records, and inspect DocType schema when your account has Developer "
    "access. File tools, edits, approvals and server session reset are "
    "unavailable in Desk chat."
)

EMPLOYEE_OUT_OF_SCOPE = (
    "That question needs developer access to this project's source code, "
    "which isn't available in employee mode. Please ask your "
    "administrator or developer team."
)


def _looks_like_listing(question: str) -> bool:
    """True for "what files are in the project"-style directory questions.

    Three independent signals (interrogative + file-target + project
    scope) keep precision high: "show me files that mention X" has no
    scope word, "where is Y implemented" has no listing verb, so neither
    misfires into a directory dump.
    """
    t = question.lower()
    has_what = bool(re.search(
        r"\b(what|which|list|show|enumerate)\b", t))
    has_target = bool(re.search(
        r"\b(files?|directories|folders?|structure|tree|layout)\b", t))
    has_scope = bool(re.search(
        r"\b(project|repo|repository|root|codebase|workspace)\b", t))
    return has_what and has_target and has_scope


def _answer_listing(how: str) -> dict[str, Any]:
    """Deterministic project-tree answer from the live git index."""
    tree = code_search.list_project_files()
    return {
        "answer": (
            "Files currently in the project (live listing of the "
            f"repository file index, {tree['total']} files — not a "
            "description from documentation):\n\n" + tree["tree"]
        ),
        "sources": [{
            "title": "project file tree",
            "section": "live listing",
            "url_or_path": ".",
        }],
        "confidence": "high",
        "route": "code",
        "route_how": how + "+listing",
    }

_ROUTES = ("erpnext", "code", "rag")

# --- business-read request bounds ------------------------------------------------
# The row count this service is willing to PROPOSE toward the Frappe control
# plane. It mirrors the producer's approved immutable ceiling
# (``erpnext_read.MAX_LIST_LIMIT``) and must never sit below it: a narrower
# cap here would make an administrator's configured ``max_read_rows``
# unreachable end to end. The default applies whenever a request names no
# limit, and the effective (possibly narrower) limit is resolved by the Frappe
# control plane from ``NexMate Settings`` — nothing here widens access.
DEFAULT_READ_LIMIT = 20
MAX_READ_LIMIT = 100

# --- conversation hygiene --------------------------------------------------------
# Greetings and topic changes must never inherit prior-turn context
# (Phase 4 condensation carried a whole previous topic onto "hello").

_GREETING_RE = re.compile(
    r"^(hi|hey|hello|yo|sup|howdy|hiya|greetings|good\s?(morning|afternoon|"
    r"evening|day)|thanks?|thank\s?you|thx|bye|goodbye|see\s?you"
    r"|welcome|cheers)[\s!.,?]*$"
)

# Tokens showing the message refers back to earlier turns. Includes
# conversational past-tense verbs ("did you just cite") alongside classic
# pronouns — erring toward over-triggering is safe here because the
# condense prompt forbids adding facts, while under-triggering loses
# legitimate follow-ups entirely.
_ANAPHORA_RE = re.compile(
    r"\b(it|its|they|them|their|theirs|that|those|this|these|such|same|"
    r"above|previous|earlier|mentioned|said|discussed|instead|rather|"
    r"else|just|cite|cited)\b"
)


def is_greeting(text: str) -> bool:
    """True for standalone casual messages ("hey", "thanks!").

    Full-string match only: "hey, how do I create a customer?" is a real
    question with a greeting attached, not a greeting.
    """
    return bool(_GREETING_RE.match(text.strip().lower()))


def has_anaphora_reference(text: str) -> bool:
    """True if the message plausibly refers back to earlier turns."""
    return bool(_ANAPHORA_RE.search(text.lower()))


def should_condense_followup(history: list[dict[str, str]],
                             question: str) -> bool:
    """Gate for Phase 4 condensation: rewrite only anaphoric follow-ups.

    Greetings and self-contained topic changes retrieve on their own
    terms; otherwise a new message inherits the previous turn's topic
    ("hello" answered with last question's Sales Invoice content).
    """
    return (bool(history)
            and not is_greeting(question)
            and has_anaphora_reference(question))


_SMALLTALK_REPLY = (
    "Hey, I'm NexMate! I can look up ERPNext/Frappe docs, search this "
    "project's code, or check live data on your connected ERPNext "
    "instance. What do you need?"
)


def _answer_smalltalk(how: str) -> dict[str, Any]:
    """Deterministic greeting reply: no retrieval, no tools, no LLM."""
    return {
        "answer": _SMALLTALK_REPLY,
        "sources": [],
        "confidence": "high",
        "route": "smalltalk",
        "route_how": how,
        "fallback": None,
    }


# --- conversational understanding (Layer 1 fast-path + Layer 2 NLU) --------
# The fast path is a latency optimization for canonical strings ONLY.
# Spelling variants, slang, and colloquial phrasings ("hiii", "heyyy",
# "what can u do") are deliberately NOT listed here — the NLU layer
# below generalizes to them. Never grow this map into a phrase
# dictionary.

_EXACT_CONVERSATIONAL = {
    "hi": "greeting",
    "hey": "greeting",
    "hello": "greeting",
    "bye": "goodbye",
    "goodbye": "goodbye",
    "thanks": "thanks",
    "thank you": "thanks",
    "ok": "ack",
    "okay": "ack",
    "got it": "ack",
    "help": "capability",
}

_NLU_KINDS = ("conversational", "capability", "troubleshoot", "clarify",
              "out_of_scope", "task")
_NLU_SUBTYPES = ("greeting", "thanks", "goodbye", "ack", None)

_NLU_PROMPT = """You route messages for NexMate, an ERPNext/Frappe \
assistant. Classify the user's LATEST message into EXACTLY ONE kind, \
using the conversation history only to resolve references (pronouns, \
"that", ellipses, "what about X?" continuing a prior topic).

Kinds:
- "conversational": greetings, thanks, goodbyes, acknowledgements, pure \
chit-chat with no request. subtype: greeting|thanks|goodbye|ack.
- "capability": the user asks what the assistant itself can do or asks \
for help in general. subtype: null.
- "troubleshoot": something is broken, failing, or behaving unexpectedly \
and needs diagnosis. subtype: null.
- "clarify": too vague to act on — a single bare word or short
verbless fragment with no question structure, or a request missing
the details needed to proceed. subtype: null.
- "out_of_scope": clearly not about ERPNext/Frappe, this project's code, \
or using the assistant (weather, jokes, sports, general trivia). \
subtype: null.
- "task": a concrete actionable request — how-to, live-data lookup, code \
question, error report, or a follow-up continuing the prior topic. \
subtype: null.

Also judge context_dependency ("none" or "follows_topic": the message \
only makes sense with prior turns) and your confidence 0..1 in this \
classification. "topic": a 1-4 word noun phrase naming the subject, or \
null when there isn't one.

Respond with ONLY a JSON object: {"kind": ..., "subtype": ...|null, \
"topic": ...|null, "context_dependency": "none"|"follows_topic", \
"confidence": 0..1}"""


def _normalize_conversational(question: str) -> str:
    return question.strip().lower().rstrip("!.,? ").strip()


def _understand_with_llm(
    question: str,
    history: list[dict[str, str]] | None,
) -> dict[str, Any] | None:
    """Classify the message; None when the output is unusable.

    One corrective retry on malformed JSON (same pattern as the ERPNext
    extractor). Callers must treat None as "unknown" — it must never
    route to a tool path by default. Both attempts use the short NLU
    budget (config.NLU_TIMEOUT_SECONDS) so a hung provider degrades to
    heuristic/clarify in seconds, not minutes.
    """
    user_content = f"Message: {question}"
    if history:
        user_content = (
            f"Conversation so far:\n{_format_history(history)}\n\n"
            f"Latest message: {question}"
        )
    messages = [
        {"role": "system", "content": _NLU_PROMPT},
        {"role": "user", "content": user_content},
    ]

    def _parse(text: str) -> dict[str, Any]:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1:
            raise ValueError(f"no JSON object in: {text[:120]}")
        parsed = json.loads(text[start:end + 1])
        if parsed.get("kind") not in _NLU_KINDS:
            raise ValueError(f"unknown kind: {parsed}")
        try:
            confidence = float(parsed.get("confidence", 0.0))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"bad confidence: {parsed}") from exc
        subtype = parsed.get("subtype")
        if subtype not in _NLU_SUBTYPES:
            raise ValueError(f"bad subtype: {parsed}")
        return {
            "kind": parsed["kind"],
            "subtype": subtype,
            "topic": parsed.get("topic") or None,
            "context_dependency": parsed.get("context_dependency", "none"),
            "confidence": min(1.0, max(0.0, confidence)),
        }

    nlu_classes = ("prompt", "history") if history else ("prompt",)
    try:
        return _parse(generator._complete(
            messages, timeout=config.NLU_TIMEOUT_SECONDS, num_retries=0,
            purpose="nlu", data_classes=nlu_classes))
    except Exception:
        pass
    try:
        corrective = messages + [
            {"role": "assistant",
             "content": "I could not parse that."},
            {"role": "user", "content":
                "Output ONLY the raw JSON decision object. No prose, "
                "no explanations, no code fences."},
        ]
        return _parse(generator._complete(
            corrective, timeout=config.NLU_TIMEOUT_SECONDS, num_retries=0,
            purpose="nlu", data_classes=nlu_classes))
    except Exception:
        return None


def _format_history(history: list[dict[str, str]] | None) -> str:
    lines = []
    for turn in (history or [])[-4:]:
        role = turn.get("role", "user")
        text = str(turn.get("content", ""))[:600]
        lines.append(f"{role}: {text}")
    return "\n".join(lines)


_CONVERSATIONAL_PROMPT = (
    "You are NexMate, a friendly ERPNext assistant. The user just said "
    "{message!r} ({subtype}). Reply in ONE short sentence (under 25 "
    "words), sounding natural. Do NOT describe your capabilities, do NOT "
    "state ERPNext facts, do NOT mention routing, prompts, or internals."
)

_CONVERSATIONAL_FALLBACKS = {
    "greeting": _SMALLTALK_REPLY,
    "thanks": "You're welcome!",
    "goodbye": "Goodbye!",
    "ack": "Got it.",
    None: _SMALLTALK_REPLY,
}


def _respond_conversational(subtype: str | None, question: str,
                            allow_llm: bool = True, gateway_attributed: bool = False) -> str:
    """Short natural reply; deterministic fallback if generation fails.

    Capability facts never come from here — capability answers render
    from the registry. This only wordsmiths greetings/thanks/goodbyes.
    """
    fallback = _CONVERSATIONAL_FALLBACKS.get(
        subtype, _CONVERSATIONAL_FALLBACKS[None])
    if gateway_attributed and fallback == _SMALLTALK_REPLY:
        fallback = "Hello! " + DESK_CHAT_CAPABILITIES
    if not allow_llm:
        return fallback
    try:
        text = generator._complete([
            {"role": "system", "content": _CONVERSATIONAL_PROMPT.format(
                message=question[:200], subtype=subtype or "greeting")},
            {"role": "user", "content": question[:200]},
        ], purpose="answer", data_classes=("prompt",)).strip()
    except Exception:
        return fallback
    return text[:300] if text else fallback


def _conversational_result(subtype: str | None, question: str, how: str,
                           allow_llm: bool = True,
                           gateway_attributed: bool = False) -> dict[str, Any]:
    return {
        "answer": _respond_conversational(subtype, question, allow_llm, gateway_attributed),
        "sources": [],
        "confidence": "high",
        "route": "smalltalk",
        "route_how": how,
        "fallback": None,
    }


def _capability_result(mode: str, how: str,
                       gateway_attributed: bool = False,
                       write_available: bool = False) -> dict[str, Any]:
    if gateway_attributed:
        answer = DESK_CHAT_CAPABILITIES
        if write_available:
            answer = answer + (" Draft business-write proposals are available "
                               "for your approval; nothing is written until you "
                               "approve it.")
    else:
        answer = capabilities.render_capability_answer(
            mode, write_available=write_available)
    return {
        "answer": answer,
        "sources": [],
        "confidence": "high",
        "route": "capability",
        "route_how": how,
        "fallback": None,
    }


def _clarify_result(topic: str | None, how: str,
                    gateway_attributed: bool = False) -> dict[str, Any]:
    return {
        "answer": (
            "Which ERPNext/Frappe concept or how-to would you like explained "
            "from indexed documentation? Please describe the workflow or screen."
            if gateway_attributed else capabilities.render_clarification(topic)
        ),
        "sources": [],
        "confidence": "low",
        "route": "clarify",
        "route_how": how,
        "fallback": "clarify",
    }


def _scope_result(how: str, gateway_attributed: bool = False) -> dict[str, Any]:
    return {
        "answer": (
            "That's outside Desk chat's scope. I can answer ERPNext/Frappe "
            "how-to and concept questions from indexed documentation. "
            "Try asking how to create a Sales Invoice."
            if gateway_attributed else capabilities.render_out_of_scope()
        ),
        "sources": [],
        "confidence": "low",
        "route": "out_of_scope",
        "route_how": how,
        "fallback": "scope",
    }


_TROUBLESHOOT_CLARIFY = (
    "To diagnose this I need a bit more detail: what's the exact error "
    "message or traceback (if any), what were you trying to do, and "
    "which DocType or screen was involved? Paste the error text if you "
    "have it."
)


def _troubleshoot_clarify_result(how: str,
                                 gateway_attributed: bool = False) -> dict[str, Any]:
    return {
        "answer": (
            "Which ERPNext/Frappe workflow or screen is giving you trouble, "
            "and what did you expect to happen? I can explain relevant "
            "guidance from indexed documentation."
            if gateway_attributed else _TROUBLESHOOT_CLARIFY
        ),
        "sources": [],
        "confidence": "low",
        "route": "clarify",
        "route_how": how,
        "fallback": "clarify",
    }

# --- version awareness ---------------------------------------------------------

_versions_cache: dict[str, Any] = {"fetched_at": 0.0, "data": None}

def get_instance_versions(force: bool = False) -> dict[str, str]:
    """{'frappe': '16.31.0', 'erpnext': '16.32.3', 'status': 'live'|'unknown'}"""
    ttl = config.ORCHESTRATOR_VERSION_TTL_SECONDS
    if not force and _versions_cache["data"] is not None \
            and time.time() - _versions_cache["fetched_at"] < ttl:
        return _versions_cache["data"]
    try:
        envelope = erpnext.call_method("frappe.utils.change_log.get_versions")
        message = envelope.get("message", {}) if isinstance(envelope, dict) else {}
        data = {
            "frappe": str(message.get("frappe", {}).get("version", "unknown")),
            "erpnext": str(message.get("erpnext", {}).get("version", "unknown")),
            "status": "live",
        }
        if data["frappe"] == "unknown" and data["erpnext"] == "unknown":
            raise erpnext.ErpnextApiError(502, "no versions in payload")
    except Exception:
        # Instance down or method missing: degrade HONESTLY — answers still
        # work, they just carry no live-version authority.
        data = {"frappe": "unknown", "erpnext": "unknown",
                "status": "unavailable"}
    _versions_cache["fetched_at"] = time.time()
    _versions_cache["data"] = data
    return data


def unavailable_versions() -> dict[str, str]:
    return {"frappe": "unknown", "erpnext": "unknown", "status": "unavailable"}


def version_preamble() -> str:
    v = get_instance_versions()
    if v["status"] != "live":
        return ""
    return (
        f"\n\nThe connected ERPNext instance runs Frappe {v['frappe']} and "
        f"ERPNext {v['erpnext']}. Answers MUST be valid for those exact "
        f"versions; if a passage describes different behavior, say so "
        f"explicitly instead of blending versions."
    )


def version_preamble_from(version_info: dict[str, str] | None) -> str:
    """Version preamble from a validated control-plane block.

    Returns an empty string when the block is absent or unavailable; it never
    performs a network lookup. Direct legacy callers keep using
    ``version_preamble()``.
    """
    if not isinstance(version_info, dict) or version_info.get("status") != "live":
        return ""
    frappe_version = version_info.get("frappe")
    erpnext_version = version_info.get("erpnext")
    if (not isinstance(frappe_version, str) or not frappe_version
            or not isinstance(erpnext_version, str) or not erpnext_version):
        return ""
    return (
        f"\n\nThe connected ERPNext instance runs Frappe {frappe_version} and "
        f"ERPNext {erpnext_version}. Answers MUST be valid for those exact "
        f"versions; if a passage describes different behavior, say so "
        f"explicitly instead of blending versions."
    )


# --- routing -------------------------------------------------------------------

_ERPNEXT_HINTS = (
    "how many", "count of", "in our erpnext", "in the erpnext", "in our "
    "instance", "in the instance", "on our site", "live instance",
    "what fields does", "which fields does", "schema of", "docstatus",
    "is submitted", "are submitted", "submitted ", "draft ", "list all ",
    "show me the ", "current value", "what is the status of",
)
_CODE_HINTS = (
    "in this repo", "in this project", "this codebase", "our code",
    "our repo", "why does it fail", "why do we", "traceback",
    "stack trace", "raises when", "where is it implemented",
    "which function implements", "in tools/", "in rag/", "in service/",
)

# Generalized implementation-location shapes (interrogative + implementation
# verb over ANY subject — never a subject list). "where is Sales Invoice
# implemented" and "which function implements the pathsafe check" share
# the shape; the old literal "where is it implemented" above is subsumed
# but kept for its exact-substring value.
_CODE_LOCATION_RES = (
    re.compile(r"\bwhere\s+is\b.*\bimplemented\b"),
    re.compile(r"\bwhere\s+is\s+the\s+code\s+for\b"),
    re.compile(r"\bwhich\s+(file|files|function|functions|method|methods|"
               r"module|modules|class|classes)\b.*\bimplement"),
)


def _is_code_location(lowered: str) -> bool:
    """True for implementation-location questions about any subject."""
    return any(rx.search(lowered) for rx in _CODE_LOCATION_RES)


# Single markers strong enough to establish live-data intent alone (each
# is itself an ERPNext signal: counts, schema/field lists, a status
# question). A bare business noun never appears here.
_EXPLICIT_LIVE_SINGLE = (
    "how many",
    "count of",
    "schema of",
    "what fields does",
    "which fields does",
    "what is the status of",
)


def _is_explicit_live_lookup(lowered: str) -> bool:
    """True for unambiguous live-data lookups needing no corroboration."""
    if any(h in lowered for h in _EXPLICIT_LIVE_SINGLE):
        return True
    # Imperative display verb paired with submitted-state language:
    # "show me submitted Purchase Invoices" asks for records, while
    # "show me the project structure" (no state language) does not.
    if re.search(r"\b(show|list|display)\b", lowered) and (
            "submitted " in lowered or "docstatus" in lowered):
        return True
    return False


# How-to/documentation framing ("how do I …", "how to …"). Framing only:
# operation words (create, submit, configure…) inside such a question do
# not imply live data. Evaluated after the erpnext/code arms, so explicit
# live-data or code signals always win over framing.
_HOWTO_RE = re.compile(r"\bhow\s+(do|does|did|can|could|should|would|to)\b")


def _is_howto(lowered: str) -> bool:
    """True for how-to/documentation framing."""
    return bool(_HOWTO_RE.search(lowered))


# Insufficient-input guard: at most two tokens and no interrogative,
# auxiliary, or intent verb. General English function vocabulary only —
# never business nouns. "payments" and "purchase invoices" share the
# shape; "show invoices" and "how many users" carry intent and pass.
_BARE_MAX_TOKENS = 2
_GUARD_SKIP_WORDS = frozenset(
    "how what where which who why when can could should would will "
    "do does did is are was were be been have has had may might must "
    "shall show list tell give find get create submit make open check "
    "explain describe add update fix see try use help".split()
)


def _is_bare_fragment(question: str) -> bool:
    """True for short verbless fragments lacking actionable intent."""
    tokens = re.findall(r"[a-z0-9]+", question.lower())
    if not tokens or len(tokens) > _BARE_MAX_TOKENS:
        return False
    return not any(t in _GUARD_SKIP_WORDS for t in tokens)


# Complete interrogatives: leading question word + auxiliary verb over a
# longer message ("what is a journal entry?", "how does X work?").
# Generalized syntax — never a subject list. A complete question carries
# sufficient intent to attempt normal task routing even when NLU voted
# clarify; downstream gates (confidence, retrieval, classifier) still
# apply, and short verbless fragments never satisfy this shape.
_QUESTION_OPENERS = frozenset(
    "how what which why when who where can could should would will "
    "do does did is are was were have has".split()
)
_AUX_VERBS = frozenset(
    "is are was were do does did can could should would will have has "
    "had may might must shall be been won don doesn didn isn aren "
    "wasn weren couldn shouldn wouldn haven hasn".split()
)


def _is_complete_question(question: str) -> bool:
    """True for syntactically complete interrogative questions."""
    tokens = re.findall(r"[a-z0-9]+", question.lower())
    return (len(tokens) > _BARE_MAX_TOKENS
            and tokens[0] in _QUESTION_OPENERS
            and any(t in _AUX_VERBS for t in tokens[1:]))


# Elliptical continuations: messages that only make sense against prior
# turns ("what about X?", "and the status?"). Generalized shape — leading
# continuation framing or anaphoric reference, never a subject list.
_ELLIPTICAL_OPENERS = (
    "what about", "and about", "how about", "what if", "and what",
    "and how",
)


def _is_elliptical_followup(question: str) -> bool:
    """True for continuation-shaped messages needing history to resolve."""
    lowered = question.strip().lower()
    return (any(lowered.startswith(op) for op in _ELLIPTICAL_OPENERS)
            or has_anaphora_reference(question))


def _heuristic_route(question: str) -> str | None:
    """Deterministic task signals only; None when nothing fires.

    Precedence: explicit live-data > code/location > explicit single
    live lookup > how-to documentation. A business noun alone never
    routes anywhere. Shared by decide_route (which falls through to the
    LLM classifier) and by the degraded path when NLU classification
    itself fails — that path may only proceed on a strong heuristic
    hit, never by default.
    """
    lowered = question.lower()
    erp_score = sum(1 for h in _ERPNEXT_HINTS if h in lowered)
    code_score = sum(1 for h in _CODE_HINTS if h in lowered)
    eff_code = code_score + (1 if _is_code_location(lowered) else 0)
    if erp_score >= 2 and erp_score > eff_code:
        return "erpnext"
    if eff_code >= 1 and eff_code > erp_score:
        return "code"
    if erp_score >= 1 and eff_code == 0 \
            and _is_explicit_live_lookup(lowered):
        return "erpnext"
    if erp_score == 0 and eff_code == 0 and _is_howto(lowered):
        return "rag"
    return None


def decide_route(question: str,
                 history: list[dict[str, str]] | None = None
                 ) -> tuple[str, str]:
    """Returns (route, how) where how ∈ {'heuristic','classifier','default'}.

    History is history-free for the heuristic (deterministic signals only)
    but threads into the LLM tiebreaker so elliptical follow-ups ("what
    about Purchase Invoices?") resolve against the prior topic instead of
    being classified as a bare live-data/code probe.
    """
    heuristic = _heuristic_route(question)
    if heuristic is not None:
        return heuristic, "heuristic"
    return _classify_with_llm(question, history)


_CLASSIFIER_PROMPT = """Classify the developer question into EXACTLY ONE \
route:
- "erpnext": needs data from the LIVE ERPNext instance right now — doc \
schemas, field lists, document values/status, counts of records. Clues: \
"how many", "what fields does X have", "status of", naming a concrete \
DocType's current data.
- "code": about THIS project repository's own source code or behavior — \
its files, functions, why its code raises errors. Implementation-location \
questions ("where is X implemented", "which file/function implements X") \
are "code".
- "rag": general ERPNext/Frappe development knowledge answerable from \
official documentation (how-to, concepts, hooks, API usage). \
HOW-TO/documentation framing ("how do I create/submit/configure ...", \
"how to ...") is "rag" even when it names a DocType.

Decide by intent, not nouns: a business-document/DocType noun alone is \
NOT live-data evidence, and operation words (create, submit, configure, \
set up, update) inside a how-to question do not imply live data. \
"erpnext" needs data-retrieval intent (counts, lists/results, status of \
a record, field values/schema, named-record lookup, filters).

Answer with ONLY a JSON object: {"route": "erpnext"|"code"|"rag"}"""


def _classify_with_llm(question: str,
                       history: list[dict[str, str]] | None = None
                       ) -> tuple[str, str]:
    # History rides in the user message (same shape as the NLU layer),
    # never as prompt surgery: the system instruction stays byte-identical
    # so the small model's JSON discipline doesn't degrade when context
    # is present. One corrective retry on malformed output, same pattern
    # as the NLU verdict and the ERPNext extractor.
    user_content = question
    if history:
        # Same context the NLU layer used: the tiebreaker must see what
        # "what about X?" refers to. History never overrides an explicit
        # signal — the heuristic already ran and declined.
        user_content = (
            f"Conversation so far:\n{_format_history(history)}\n\n"
            f"Question: {question}"
        )
    messages = [
        {"role": "system", "content": _CLASSIFIER_PROMPT},
        {"role": "user", "content": user_content},
    ]

    def _parse(text: str) -> str:
        route = json.loads(text.strip()).get("route")
        if route not in _ROUTES:
            raise ValueError(f"unusable route: {text[:120]}")
        return route

    classifier_classes = (("prompt", "history") if history
                          else ("prompt",))
    try:
        return _parse(generator._complete(
            messages, purpose="nlu", data_classes=classifier_classes
        )), "classifier"
    except Exception:
        pass
    try:
        corrective = messages + [
            {"role": "assistant",
             "content": "I could not parse that."},
            {"role": "user", "content":
                'Output ONLY the raw JSON object, e.g. {"route": "rag"}. '
                "No prose, no explanations, no code fences."},
        ]
        return _parse(generator._complete(
            corrective, purpose="nlu", data_classes=classifier_classes
        )), "classifier"
    except Exception:
        return "rag", "default"


# Frappe's body for an unknown DocType, e.g.
# '..."message":"DocType Invoices not found",...'. A 404 carrying this
# shape means the EXTRACTED name is wrong (often a pluralized guess like
# "Invoices"), not that the instance is down or the records are missing.
_UNKNOWN_DOCTYPE_RE = re.compile(r"DocType (.+?) not found")


def _unknown_doctype_name(exc: Exception) -> str | None:
    """The bad DocType name when exc is Frappe's unknown-DocType 404."""
    if isinstance(exc, erpnext.ErpnextApiError) and exc.status == 404:
        match = _UNKNOWN_DOCTYPE_RE.search(str(exc))
        if match:
            return match.group(1)
    return None


def _lookup_failure_answer(exc: Exception) -> str:
    unknown = _unknown_doctype_name(exc)
    if unknown is None:
        return f"Could not complete the live-instance lookup: {exc}"
    return (
        f"I couldn't complete that lookup: there is no DocType called "
        f"'{unknown}' on the connected ERPNext instance, so that name "
        f"was likely misheard. DocType names are singular — for example "
        f"'Sales Invoice' or 'Purchase Invoice'. Tell me which one you "
        f"meant and I'll look it up."
    )


# --- erpnext branch --------------------------------------------------------------

_EXTRACT_PROMPT = """Extract what the question needs from the LIVE \
ERPNext instance as JSON ONLY:
{"op": "schema"|"document"|"list",
 "doctype": "<DocType name>",
 "name": "<exact document name, only for op=document>",
 "fields": ["fieldnames"], "filters": {"field": value},
 "limit": <int, only for op=list>}
Rules: op=schema asks what a DocType contains; op=document needs one \
specific record by name; op=list asks for records/counts/status. Use \
standard Frappe DocType names (Customer, Sales Order, User...). Omit keys \
that don't apply. Output ONLY the raw JSON object - no prose, no code \
fences."""


def _extract_erpnext_request(question: str) -> dict[str, Any]:
    messages = [
        {"role": "system", "content": _EXTRACT_PROMPT},
        {"role": "user", "content": question},
    ]

    def _parse(text: str) -> dict[str, Any]:
        cleaned = text.strip()
        # tolerate ```json fences and leading/trailing prose
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:]
            cleaned = cleaned.strip()
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1:
            raise ValueError(f"no JSON object in: {text[:120]}")
        return json.loads(cleaned[start:end + 1])

    def _validate(parsed: dict[str, Any]) -> dict[str, Any]:
        op = parsed.get("op")
        doctype = (parsed.get("doctype") or "").strip()
        if op not in ("schema", "document", "list") or not doctype:
            raise ValueError(f"unusable extraction: {parsed}")
        if op == "document" and not (parsed.get("name") or "").strip():
            # A document lookup without a name is not executable — refuse
            # here instead of invoking the tool with a missing argument.
            raise ValueError(f"document op needs a name: {parsed}")
        return parsed

    try:
        return _validate(_parse(generator._complete(
            messages, purpose="nlu", data_classes=("prompt",))))
    except (ValueError, json.JSONDecodeError):
        pass
    # ONE corrective escalation — small models sometimes narrate first.
    messages = messages + [
        {"role": "assistant",
         "content": "I could not parse that."},
        {"role": "user", "content":
            "Output ONLY the raw JSON object matching the schema. No "
            "prose, no explanations, no code fences."},
    ]
    return _validate(_parse(generator._complete(
        messages, purpose="nlu", data_classes=("prompt",))))


#: Mirrors of the Frappe-side read policy. The orchestrator may only *propose*
#: a read inside these bounds; the Frappe adapter re-validates independently
#: and is the actual enforcement point. Mirroring here keeps the proposal small
#: and auditable rather than forwarding a model-authored projection verbatim.
READ_FIELD_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "Customer": ("name", "customer_name", "customer_group", "territory", "customer_type", "disabled", "email_id", "mobile_no"),
    "Supplier": ("name", "supplier_name", "supplier_group", "is_transporter", "disabled"),
    "Item": ("name", "item_code", "item_name", "item_group", "stock_uom", "disabled", "is_stock_item"),
    "Item Group": ("name", "item_group_name", "parent_item_group", "is_group", "lft", "rgt"),
    "Company": ("name", "company_name", "abbr", "default_currency", "country"),
    "Warehouse": ("name", "warehouse_name", "company", "is_group", "disabled"),
    "Territory": ("name", "territory_name", "parent_territory", "is_group"),
    "Customer Group": ("name", "customer_group_name", "parent_customer_group", "is_group"),
    "Brand": ("name", "brand"),
    "Sales Invoice": ("name", "customer", "posting_date", "grand_total", "status", "docstatus", "currency"),
    "Sales Order": ("name", "customer", "transaction_date", "total", "status", "docstatus", "currency"),
    "Sales Person": ("name", "sales_person_name", "is_group"),
    "Lead": ("name", "lead_name", "status", "company"),
    "Opportunity": ("name", "status", "party", "opportunity_amount", "currency"),
    "Quotation": ("name", "customer", "status", "grand_total", "currency"),
    "Delivery Note": ("name", "customer", "posting_date", "status", "docstatus"),
    "Purchase Invoice": ("name", "supplier", "posting_date", "grand_total", "status", "docstatus", "currency"),
    "Purchase Receipt": ("name", "supplier", "posting_date", "status", "docstatus"),
    "Payment Entry": ("name", "payment_type", "party_type", "party", "paid_amount", "status"),
    "Journal Entry": ("name", "voucher_type", "posting_date", "total_debit", "status", "docstatus"),
    "GL Entry": ("name", "posting_date", "account", "debit", "credit", "party"),
    "Mode of Payment": ("name", "mode_of_payment", "type"),
    "Cost Center": ("name", "cost_center_name", "company", "is_group"),
    "Project": ("name", "project_name", "status", "company", "expected_start_date"),
    "Task": ("name", "subject", "status", "project", "exp_start_date"),
    "Timesheet": ("name", "employee", "status", "total_hours"),
    "Employee": ("name", "employee_name", "status", "company", "department"),
}

#: Fields a model may never propose, independent of doctype.
READ_FILTER_DENYLIST = frozenset({"owner", "creation", "modified", "modified_by", "password", "api_key", "api_secret"})


def _sanitize_requested_fields(request: dict[str, Any], op: str, doctype: str) -> list[str]:
    """Constrain a model-proposed field projection to the policy allowlist.

    Wildcards and unknown fields are dropped here; the Frappe adapter rejects
    them outright. Never widens: a field outside the allowlist cannot be asked
    for at all.
    """
    allowed = READ_FIELD_ALLOWLIST.get(doctype, ())
    proposed = request.get("fields")
    if not isinstance(proposed, list):
        return ["name"]
    kept = [f for f in proposed if isinstance(f, str) and f in allowed and f not in ("*",)]
    if not kept:
        return ["name"]
    if op == "document":
        return kept[:5]
    return kept[:10]


def _sanitize_requested_filters(request: dict[str, Any], doctype: str) -> dict[str, Any]:
    """Constrain model-proposed filters to allowlisted fields and flat scalars."""
    allowed = READ_FIELD_ALLOWLIST.get(doctype, ())
    proposed = request.get("filters")
    if not isinstance(proposed, dict):
        return {}
    out: dict[str, Any] = {}
    for key, value in proposed.items():
        if not isinstance(key, str) or key in READ_FILTER_DENYLIST or key not in allowed:
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            out[key] = value
        elif isinstance(value, list) and len(value) <= 10:
            if all(isinstance(v, (str, int, float, bool)) or v is None for v in value):
                out[key] = value
    return out


def run_erpnext_branch(question: str,
                       preextracted: dict[str, Any] | None = None,
                       authorized_context: dict[str, Any] | None = None,
                       version_info: dict[str, str] | None = None,
                       ) -> dict[str, Any]:
    """Answer a live-instance question from AUTHORIZED ERPNext context.

    U5: this function no longer queries ERPNext for user business reads. It
    either returns a read REQUEST for the Frappe control plane to authorize and
    execute, or consumes the authorized, minimized context Frappe produced. It
    never authorizes a read and holds no ERPNext credential for this purpose.

    ``schema`` is likewise a REQUEST to the control plane, resolved by the
    metadata module under the session user's capability and the site's
    administrator metadata policy. It is a separate surface from the
    business-record adapter and never passes through it.
    """
    request = preextracted or _extract_erpnext_request(question)
    op = request["op"]
    doctype = request["doctype"]

    if op == "schema":
        # Inference REQUESTS metadata; it never retrieves or authorizes it.
        #
        # The answer leg of the round trip arrives here as authorized context
        # that the Frappe control plane produced. That context cannot be
        # forged from outside: a request without a complete valid gateway
        # envelope is refused before an authorized-context field is ever
        # consumed. So a schema-shaped authorized context on this branch is
        # control-plane output and is answered from; anything else means no
        # authorized result exists yet, and a request is emitted.
        if not (isinstance(authorized_context, dict)
                and authorized_context.get("operation") == "schema"):
            return {"_read_request": {"kind": "schema", "doctype": doctype}}
        summary = {
            "doctype": authorized_context.get("doctype"),
            "field_count": authorized_context.get("field_count"),
            "fields": authorized_context.get("fields"),
        }
    elif authorized_context is not None:
        # Frappe already authorized, minimized and audited this. Consume only.
        summary = {
            "doctype": authorized_context.get("doctype"),
            "fields_returned": authorized_context.get("fields_returned"),
            "row_count": authorized_context.get("row_count"),
            "data": authorized_context.get("data"),
        }
    else:
        # Ask the control plane. The request is untrusted and will be validated
        # and authorized in-process by the Frappe adapter.
        #
        # The cap here must never sit below the producer's approved immutable
        # ceiling, or an administrator's configured read bound could never be
        # reached end to end. The default (used when the request names no
        # limit) stays at 20, and the effective, possibly narrower, limit is
        # resolved by the Frappe control plane from ``NexMate Settings``.
        return {
            "_read_request": {
                "operation": "document" if op == "document" else "list",
                "doctype": doctype,
                "name": request.get("name") or None,
                "fields": _sanitize_requested_fields(request, op, doctype),
                "filters": _sanitize_requested_filters(request, doctype),
                "limit": min(int(request.get("limit") or DEFAULT_READ_LIMIT),
                             MAX_READ_LIMIT),
            }
        }

    passages = json.dumps(summary, indent=2, default=str)
    messages = [
        {"role": "system", "content":
            "You answer questions about the user's LIVE ERPNext instance "
            "using ONLY the numbered JSON payloads provided. They are real "
            "instance responses — treat them as ground truth. Cite the "
            "payload number like [1] next to every claim. If the payload "
            "does not contain what was asked, say so plainly."
            + (version_preamble_from(version_info)
               if version_info is not None else version_preamble())},
        {"role": "user",
         "content": f"Question: {question}\n\nPayload:\n[1] {passages}"},
    ]
    # live_result is deliberately outside the rebuilt cloud grant: SECURITY.md
    # requires recorded owner approval before live ERP results go to the
    # cloud, and none is recorded (owner approval is pending). Without a
    # per-connection grant this raises EgressDenied, which the service maps
    # to a bounded 403 - never a silent fallback or a local reroute.
    answer = generator._complete(messages, purpose="answer",
                                   data_classes=("prompt", "live_result"))
    ungrounded = generator._ungrounded_identifiers(answer, [
        {"text": passages}])
    if ungrounded:
        listing = "; ".join(ungrounded[:8])
        messages = messages + [
            {"role": "assistant", "content": answer},
            {"role": "user", "content": (
                f"These identifiers appear NOWHERE in the payload: "
                f"{listing}. Rewrite using only identifiers visible in the "
                f"payload, keeping [1]-style citations.")},
        ]
        answer = generator._complete(messages, purpose="retry",
                                       data_classes=("prompt", "live_result"))

    sources = [{
        "title": f"live ERPNext: {doctype}",
        "section": op,
        "url_or_path": f"{erpnext.__name__}://{doctype}"
                        + (f"/{request['name']}" if op == "document" else ""),
    }]
    return {
        "answer": answer,
        "sources": sources,
        "confidence": "high",
        "route_meta": {"op": op, "doctype": doctype},
    }


# --- entry point -------------------------------------------------------------

def _route_question(
    question: str,
    conversation_id: str | None = None,
    history: list[dict[str, str]] | None = None,
    mode: str = "developer",
    *,
    gateway_attributed: bool = False,
    scope: dict[str, Any] | None = None,
    authorized_context: dict[str, Any] | None = None,
    write_scope: dict[str, Any] | None = None,
    version_info: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Route + execute + generate. Mirrors /ask's safety semantics.

    Layered routing: Layer 1 exact fast-path (canonical strings only,
    zero model calls) → Layer 2 NLU understanding → task pipeline
    (existing heuristic + classifier router). NLU failure degrades to
    heuristic-only task routing, else safe clarification — conversational
    input is never blind-fallbacked into RAG.

    mode="employee" (Phase 7) restricts the SAME orchestrator: no code
    agent, no schema introspection, public-docs-only retrieval with the
    plain-language desk-user persona (least privilege per SECURITY.md).

    The result always carries the internal NLU verdict (nlu_kind,
    nlu_confidence, nlu_topic) for structured telemetry. These keys are
    observability only — service/main.py logs them, never sends them to
    the user.
    """
    tag: dict[str, Any] = {}
    out = _handle_question_inner(question, conversation_id, history, mode, tag,
                                 gateway_attributed,
                                 scope=scope,
                                 authorized_context=authorized_context,
                                 write_scope=write_scope,
                                 version_info=version_info)
    out = dict(out)
    out.setdefault("nlu_kind", tag.get("nlu_kind"))
    out.setdefault("nlu_confidence", tag.get("nlu_confidence"))
    out.setdefault("nlu_topic", tag.get("nlu_topic"))
    out.setdefault("refined_question", tag.get("refined_question"))
    return out


def _handle_question_inner(
    question: str,
    conversation_id: str | None,
    history: list[dict[str, str]] | None,
    mode: str,
    tag: dict[str, Any],
    gateway_attributed: bool = False,
    scope: dict[str, Any] | None = None,
    authorized_context: dict[str, Any] | None = None,
    write_scope: dict[str, Any] | None = None,
    version_info: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Body of handle_question; records its NLU verdict into tag.

    Every return path leaves tag holding the classification behind the
    routing decision (or the exact/degraded marker when no model verdict
    exists), so the wrapper can attach it for telemetry.
    """
    # Kept for the RAG action-request gate: a condensed follow-up must not
    # launder a hazardous request, so the original text is classified too.
    requested_question = question
    # Layer 1 — tiny exact fast-path for canonical strings.
    exact = _EXACT_CONVERSATIONAL.get(_normalize_conversational(question))
    tag.update(nlu_kind=None, nlu_confidence=None, nlu_topic=None)
    if exact is not None:
        tag.update(nlu_kind=f"exact:{exact}", nlu_confidence=1.0,
                   nlu_topic=None)
    if exact == "capability":
        return _capability_result(mode, "heuristic", gateway_attributed,
                                     write_available=write_scope is not None)
    if exact is not None:
        return _conversational_result(exact, question, "heuristic",
                                      allow_llm=False, gateway_attributed=gateway_attributed)
    if mode not in ("developer", "employee"):
        return {"answer": f"Unknown mode {mode!r}.", "sources": [],
                "confidence": "low", "route": "smalltalk",
                "route_how": "default", "fallback": None}
    # Layer 2 — NLU understanding over the message + recent history.
    nlu = _understand_with_llm(question, history)
    if nlu is None:
        tag.update(nlu_kind="degraded", nlu_confidence=None,
                   nlu_topic=None)
        # Degraded: classification itself failed. Only a strong heuristic
        # signal may proceed to the task pipeline; otherwise clarify
        # safely instead of executing a possibly-wrong tool path.
        # The how-to RAG arm is excluded here: with no usable NLU result
        # the provider itself may be down, and RAG answer generation is
        # provider-dependent — routing into it would trade a safe
        # clarification for an uncaught provider exception.
        degraded = _heuristic_route(question)
        if degraded in (None, "rag"):
            return _clarify_result(None, "degraded", gateway_attributed)
        route, how = degraded, "degraded"
    else:
        tag.update(nlu_kind=nlu["kind"],
                   nlu_confidence=nlu.get("confidence"),
                   nlu_topic=nlu.get("topic"))
        kind = nlu["kind"]
        if kind == "conversational":
            return _conversational_result(
                nlu.get("subtype"), question, "classifier", gateway_attributed=gateway_attributed)
        if kind == "capability":
            return _capability_result(mode, "classifier", gateway_attributed,
                                     write_available=write_scope is not None)
        if kind == "clarify":
            if _is_complete_question(question):
                # Complete interrogative misjudged by NLU: attempt normal
                # task routing with all downstream gates intact (confidence,
                # bare guard, retrieval, classifier). Telemetry above keeps
                # the original clarify verdict.
                kind = "task"
            elif history and _is_elliptical_followup(question):
                # Continuation needing history: resolve through the existing
                # condenser, then route the rewrite normally. Failure (or an
                # unresolvable rewrite) clarifies exactly as before.
                condensed = generator.condense_followup(history, question)
                if not condensed:
                    return _clarify_result(
                        nlu.get("topic"), "classifier", gateway_attributed)
                question = condensed
                tag["refined_question"] = condensed
                kind = "task"
                nlu = dict(nlu, context_dependency="none")
            else:
                return _clarify_result(
                    nlu.get("topic"), "classifier", gateway_attributed)
        if kind == "out_of_scope":
            return _scope_result("classifier", gateway_attributed)
        if kind == "troubleshoot":
            # Troubleshooting reuses existing capabilities only: error
            # text goes down the code-explain path, anything vaguer gets
            # a targeted clarification. No fan-out, no new agents.
            if explain.looks_like_error(question):
                route, how = "code", "classifier"
            else:
                return _troubleshoot_clarify_result("classifier", gateway_attributed)
        else:  # task
            if nlu.get("confidence", 0.0) < config.NLU_MIN_CONFIDENCE:
                return _clarify_result(nlu.get("topic"), "classifier", gateway_attributed)
            if _is_bare_fragment(question):
                # Insufficient input: a DocType/business noun alone is not
                # evidence for any tool route. Clarify before condensation,
                # heuristic, classifier, or extraction can act on it.
                # Non-task verdicts never reach here, so conversational,
                # capability, and scope handling are unaffected.
                return _clarify_result(nlu.get("topic") or question.strip(),
                                       "classifier", gateway_attributed)
            if (history and nlu.get("context_dependency") == "follows_topic"
                    and nlu.get("topic")):
                # Elliptical continuation ("what about Purchase
                # Invoices?") retrieves nothing on its own terms — the
                # anchored rewrite ("How do I create a Purchase Invoice?")
                # does. Reuses the Phase 4 condenser; None keeps the raw
                # question, so this is retrieval-quality aid, not safety.
                # Greetings/capability/new topics never reach here (they
                # return before the task branch), so old context cannot
                # contaminate unrelated messages.
                condensed = generator.condense_followup(history, question)
                if condensed:
                    question = condensed
                    tag["refined_question"] = condensed
            route, how = decide_route(question, history)

    # `code` is a read-only search/explain route. On the Desk path it is
    # available ONLY to a role-derived developer capability; the employee
    # denial in the code branch below still applies, and no edit/commit route
    # is reachable from Desk. `erpnext` reaches the control plane so business
    # reads and metadata can be authorized there (design D3, D9).
    if route == "code":
        if mode == "employee":
            # Least privilege: the code agent is developer-only.
            return {
                "answer": EMPLOYEE_OUT_OF_SCOPE,
                "sources": [],
                "confidence": "low",
                "route": route,
                "route_how": how + "+denied",
            }
        if _looks_like_listing(question):
            # Deterministic answer from the live git index — never let
            # vision/planning docs stand in for a directory listing.
            return _answer_listing(how)
        result = explain.locate_and_explain(question)
        if result.get("located"):
            # explain sources are {path,line_start,line_end}; map to the
            # unified citation shape so the UI renders them consistently
            sources = [{
                "title": s["path"],
                "section": f"lines {s['line_start']}-{s['line_end']}",
                "url_or_path": s["path"],
                "line_start": s.get("line_start"),
                "line_end": s.get("line_end"),
            } for s in result["sources"]]
            return {
                "answer": result["explanation"],
                "sources": sources,
                "confidence": "high",
                "route": route,
                "route_how": how,
            }
        return {
            "answer": NO_ANSWER,
            "sources": [],
            "confidence": "low",
            "route": route,
            "route_how": how,
        }

    if route == "erpnext":
        try:
            # Inference classifies and requests; it performs NO capability or
            # policy decision. Employee schema requests are NOT declined here —
            # they are emitted as a request and refused by the Frappe control
            # plane, which is the only place that can authorize and audit the
            # decision (design D8, task 9.1).
            request = _extract_erpnext_request(question)
            out = run_erpnext_branch(
                question, preextracted=request,
                authorized_context=authorized_context,
                version_info=version_info)
        except (erpnext.ErpnextUnavailable, erpnext.ErpnextApiError,
                ValueError, json.JSONDecodeError) as exc:
            out = {
                "answer": _lookup_failure_answer(exc),
                "sources": [], "confidence": "low",
                "fallback": "lookup-failure",
            }
        # U5: a read REQUEST is not an answer. Return the marker so the Frappe
        # control plane can authorize and execute the read; no generation runs
        # on this leg and no ERPNext credential is used.
        if "_read_request" in out:
            out.pop("route", None)
            out.pop("route_how", None)
            out["route"] = route
            out["route_how"] = f"{how}+read-requested"
            return out
        out.update({"route": route, "route_how": how})
        return out

    # RAG branch — same gates as /ask (only "high" generates). Company
    # material joins retrieval ONLY for project-scoped questions in
    # DEVELOPER mode; employees always get public docs only, answered
    # with the plain-language persona.
    #
    # Action-request policy runs FIRST: retrieval confidence cannot make a
    # request to perform (or be instructed on) a destructive, credential,
    # privilege or secret-disclosure action safe — the docs are relevant
    # precisely because the action is documented. Deterministic refusal,
    # no retrieval, no generation. The original text is classified as well
    # as any condensed rewrite; only the category is logged.
    action = (request_policy.classify_action_request(requested_question)
              or request_policy.classify_action_request(question))
    if action is not None:
        logger.info(json.dumps({
            "event": "action_request_refused",
            "category": action.category,
        }))
        return {
            "answer": request_policy.ACTION_REFUSAL,
            "sources": [],
            "confidence": "low",
            "route": route,
            "route_how": f"{how}+action-refused",
        }
    lowered = question.lower()
    scoped = (mode == "developer") and any(
        h in lowered for h in config.PROJECT_SCOPE_HINTS)
    try:
        chunks = retrieval.retrieve(
            question, include_company=scoped, scope=scope,
            personal_session_id=conversation_id or None)
    except retrieval.ScopeNotSupported:
        # A scope asking for the restricted tier cannot be honoured by
        # Phase 3 row metadata (no role column). Refuse as a bounded
        # low-confidence answer - never an uncaught 500. Role mapping is
        # deferred to the Phase 5/6 security review.
        return {
            "answer": NO_ANSWER,
            "sources": [],
            "confidence": "low",
            "route": route,
            "route_how": f"{how}+scope-unsupported",
            "fallback": "scope",
        }
    confidence = retrieval.classify_confidence(chunks, question)
    if confidence != "high":
        sources = [] if confidence == "no_match" else [
            {"title": c["title"], "section": c["section"],
             "url_or_path": c["url_or_path"]} for c in chunks]
        return {
            "answer": NO_ANSWER,
            "sources": sources,
            "confidence": confidence,
            "route": route,
            "route_how": how,
        }
    history = history or []
    answer = generator.generate_answer(
        question, chunks, history,
        extra_system=(version_preamble_from(version_info)
                      if gateway_attributed else version_preamble()),
        persona=mode)
    return {
        "answer": answer,
        "sources": [
            {"title": c["title"], "section": c["section"],
             "url_or_path": c["url_or_path"],
             "source_type": c.get("source_type", "")}
            for c in chunks
        ],
        "confidence": confidence,
        "route": route,
        "route_how": how,
    }

# ---------------------------------------------------------------------------
# Phase 1B — bounded, non-executing write intent (task 6.2)
# ---------------------------------------------------------------------------

INTENT_SCHEMA_VERSION = 1
MAX_INTENT_DOCTYPE = 140
MAX_INTENT_DOCNAME = 140
MAX_INTENT_FIELDS = 50
MAX_INTENT_FIELD_NAME = 140
MAX_INTENT_VALUE_BYTES = 4096
MAX_INTENT_BYTES = 65536
MAX_INTENT_REASON = 500
#: Bounded request classifier: does the user ask to perform a write?
#: It is deliberately small and deterministic. Information questions are
#: rejected first; a write then needs an imperative, a modal request, "let's",
#: or a first-person frame with an explicit verb or an indefinite object whose
#: head noun is not a read-only artifact. The answer is never scanned.
_WRITE_VERBS = (
    "create|make|add|insert|save|store|register|update|change|set|correct|"
    "modify|rename|edit|amend|assign"
)
_WRITE_GERUNDS = (
    "creating|making|adding|inserting|saving|storing|registering|updating|"
    "changing|setting|correcting|modifying|renaming|editing|amending|assigning"
)
_READ_ONLY_OBJECTS = frozenset({
    "list", "lists", "count", "counts", "number", "numbers", "overview",
    "summary", "summaries", "report", "reports", "information", "details",
    "detail", "status", "history", "record", "records",
})
_INFO_START_RE = re.compile(
    r"^\s*(?:how|what|why|where|when|which|who|is|are|was|were|do|does|did|"
    r"can\s+i|could\s+i|should\s+i|may\s+i|would\s+i)\b",
    re.IGNORECASE,
)
_IMPERATIVE_RE = re.compile(
    rf"^\s*(?:please\s+|kindly\s+)?(?:{_WRITE_VERBS})\b", re.IGNORECASE)
_MODAL_RE = re.compile(
    rf"^\s*(?:please\s+)?(?:can|could|would|will)\s+you\b.*"
    rf"\b(?:{_WRITE_VERBS}|{_WRITE_GERUNDS})\b",
    re.IGNORECASE,
)
_LETS_RE = re.compile(
    rf"^\s*(?:let'?s|let\s+us)\s+(?:{_WRITE_VERBS})\b", re.IGNORECASE)
_FRAME_RE = re.compile(
    rf"^\s*(?:"
    rf"(?:i|we)\s+(?:wish|want|need|would\s+like|would\s+love|will|"
    rf"am\s+going\s+to|are\s+going\s+to)"
    rf"|(?:i|we)'d\s+(?:like|love|want)"
    rf"|i'm\s+going\s+to"
    rf")\s+(?:you\s+)?(?:to\s+)?(?:{_WRITE_VERBS})\b",
    re.IGNORECASE,
)
_INDEFINITE_RE = re.compile(
    r"^\s*(?:"
    r"(?:i|we)\s+(?:want|need|would\s+like|would\s+love)"
    r"|(?:i|we)'d\s+(?:like|love|want)"
    r")\s+(?:a|an|some|new)\s+(.+)$",
    re.IGNORECASE,
)


def _is_write_request(question: str) -> bool:
    if not isinstance(question, str):
        return False
    text = question.replace("\u2019", "'").strip()
    if not text or _INFO_START_RE.match(text):
        return False
    if _IMPERATIVE_RE.match(text) or _MODAL_RE.match(text):
        return True
    if _LETS_RE.match(text) or _FRAME_RE.match(text):
        return True
    match = _INDEFINITE_RE.match(text)
    if match:
        head = [word.strip(".,!?;:") for word in match.group(1).split()[:3]]
        return not any(word.lower() in _READ_ONLY_OBJECTS for word in head)
    return False


_INTENT_KEYS = frozenset({
    "schema_version", "action", "doctype", "docname",
    "fields", "reason", "confidence",
})

_INTENT_PROMPT = (
    "You extract a single ERPNext DRAFT write request from a support answer, "
    "or nothing. Reply with exactly NONE unless the answer explicitly tells "
    "the user to create or update one specific document with explicit field "
    "values. Otherwise reply with strict JSON only:\n"
    '{"schema_version": 1, "action": "create|update", "doctype": "...", '
    '"docname": null or "...", "fields": {"fieldname": value}, '
    '"reason": "...", "confidence": 0.0}\n'
    "Rules: create requires docname null; update requires docname; fields "
    "must be flat scalars; never invent field names or values; never include "
    "permissions, site, user, policy or status/name/totals; confidence is "
    "0..1 and reflects how explicit the answer is."
)


def validate_write_intent(raw: object) -> dict[str, Any] | None:
    """Strict structural validation of a model-proposed write intent.

    Returns a normalized intent or ``None``. This is never authorization:
    the Frappe control plane re-evaluates policy, schema and permissions.
    """
    if not isinstance(raw, dict) or set(raw) != _INTENT_KEYS:
        return None
    version = raw.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int):
        return None
    if version != INTENT_SCHEMA_VERSION:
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
    normalized: dict[str, Any] = {}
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
        normalized[name] = value
    try:
        total = json.dumps(normalized, sort_keys=True).encode("utf-8")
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
        "schema_version": INTENT_SCHEMA_VERSION,
        "action": action,
        "doctype": doctype,
        "docname": docname,
        "fields": normalized,
        "reason": reason.strip(),
        "confidence": confidence_value,
    }


def _parse_intent_payload(text: object) -> dict[str, Any] | None:
    if not isinstance(text, str):
        return None
    cleaned = text.strip()
    if cleaned.upper().startswith("NONE"):
        return None
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    try:
        return validate_write_intent(json.loads(cleaned))
    except (ValueError, TypeError):
        return None


#: Code of the last write-intent egress refusal (None when the last attempt
#: in this context was not refused). Per-turn, not process-wide: the service
#: runs turns on a threadpool, and a process-global marker could be cleared by
#: a concurrent turn between the refusal and its read (contextvars are
#: per-thread/per-task, like ``rag.generator._STREAM_SINK``). Diagnostic only:
#: the refusal itself is the security decision, this marker keeps it from
#: being silent.
_LAST_WRITE_INTENT_EGRESS: ContextVar[str | None] = ContextVar(
    "nexmate_write_intent_egress", default=None)


def write_intent_egress_denial() -> str | None:
    """Egress refusal code of the last write-intent extraction in this context."""
    return _LAST_WRITE_INTENT_EGRESS.get()


def extract_write_intent(question: str, answer: str,
                         data_classes: tuple[str, ...] | None = None
                         ) -> dict[str, Any] | None:
    """One bounded extraction call; any failure yields no intent.

    The model output is data, never authority. No write is executed here.
    ``data_classes`` defaults to the conservative four-class set for direct
    callers; the orchestrator passes only the classes present in the answer.

    The rebuilt cloud grant deliberately does NOT cover the write-intent
    purpose: SECURITY.md requires recorded owner approval before prompt,
    company content or live ERP results go to the cloud for a write intent,
    and none is recorded. An egress refusal is therefore expected, but it is
    never silent: it is logged (bounded, no payload) and recorded in the
    per-turn ``_LAST_WRITE_INTENT_EGRESS`` marker so callers can surface it.
    """
    _LAST_WRITE_INTENT_EGRESS.set(None)
    if not isinstance(question, str) or not isinstance(answer, str):
        return None
    if not _is_write_request(question):
        return None
    try:
        raw = generator._complete(
            [
                {"role": "system", "content": _INTENT_PROMPT},
                {"role": "user", "content": json.dumps({
                    "question": question[:2000],
                    "answer": answer[:4000],
                })},
            ],
            timeout=20,
            num_retries=0,
            purpose="write_intent",
            data_classes=(data_classes or
                          ("prompt", "history", "company_content",
                           "live_result")),
        )
    except EgressDenied as exc:
        _LAST_WRITE_INTENT_EGRESS.set(exc.code)
        logger.warning(
            "write-intent extraction refused by egress policy (%s); "
            "cloud transmission of write-intent payloads needs recorded "
            "owner approval", exc.code)
        return None
    except Exception:
        return None
    return _parse_intent_payload(raw)


def handle_question(
    question: str,
    conversation_id: str | None = None,
    history: list[dict[str, str]] | None = None,
    mode: str = "developer",
    *,
    gateway_attributed: bool = False,
    scope: dict[str, Any] | None = None,
    authorized_context: dict[str, Any] | None = None,
    write_scope: dict[str, Any] | None = None,
    version_info: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Route, answer, then optionally attach a bounded write intent.

    The intent is attached only when the gateway supplied a validated
    ``write_scope`` and the route produced a substantive answer. It is never
    executed here and never carries identity, site or policy authority.
    """
    result = _route_question(
        question, conversation_id, history, mode,
        gateway_attributed=gateway_attributed, scope=scope,
        authorized_context=authorized_context, write_scope=write_scope,
        version_info=version_info,
    )
    if (write_scope is not None
            and result.get("route") in ("rag", "erpnext")
            and result.get("confidence") == "high"):
        source_types = {
            str(source.get("source_type") or "")
            for source in result.get("sources", [])
            if isinstance(source, dict)
        }
        classes = ["prompt"]
        if history:
            classes.append("history")
        if source_types & COMPANY_CONTENT_SOURCE_TYPES:
            classes.append("company_content")
        if result.get("route") == "erpnext":
            classes.append("live_result")
        intent = extract_write_intent(
            question, result.get("answer", ""), tuple(classes))
        if intent is not None:
            result = dict(result)
            result["write_intent"] = intent
        elif write_intent_egress_denial() is not None:
            # Explicit, never silent: the extraction was refused by the
            # egress boundary (no recorded owner approval for this cloud
            # transfer), which is different from "no write intent".
            result = dict(result)
            result["write_intent_egress"] = write_intent_egress_denial()
    return result
