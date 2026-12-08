"""Answer generation via litellm — the ONLY provider-aware module.

The rebuilt flow (rag-rebuild-v2) reads GENERATION_PROVIDER (default
``litellm_proxy``), GENERATION_MODEL (default ``deepseek-v4.1-flash``),
GENERATION_BASE_URL and the proxy key ``LITELLM_MASTER_KEY`` from the
environment. ``OLLAMA_BASE_URL`` is consulted only for the legacy rollback
provider selection (``GENERATION_PROVIDER=ollama``). Switching providers is a
`.env` edit and a service restart, never a code change (see ARCHITECTURE.md
"Generation provider config").

The prompt hard-gates answers to retrieved context: grounded-only output is
a Phase 1 non-negotiable (PROJECT.md), so the model is instructed to say it
doesn't know rather than fill gaps from its own training knowledge.
"""

import os
import re
from contextvars import ContextVar
from typing import Any

from rag import metadata, model_allowlist

# Incremental answer delivery (x-style-desk-chat-ui): when the service layer
# wants the ANSWER generation streamed, it sets this ContextVar to an object
# with ``on_delta(piece)`` and ``mark_replaced()`` for the duration of one
# ``handle_question`` call. Only call sites flagged ``_streamable=True``
# consult the sink — the RAG answer leg's first pass — so NLU, condensation,
# classification, corrective retries and the ERPNext payload branch stay
# buffered. Deltas are display-only; the final validated response remains
# the source of truth.
_STREAM_SINK: ContextVar = ContextVar("nexmate_generation_sink", default=None)
# BYOK: the active model configuration for one turn, set by the service layer
# after the gateway envelope is validated. None means the server default.
_MODEL_CONFIG: ContextVar = ContextVar("nexmate_model_config", default=None)

# An inline citation marker like [1], [2][3]
_CITATION_RE = re.compile(r"\[\d+\]")
# A citation rendered (wrongly) as a markdown link: [[1]...](...) or
# [text](url). The frontend renders the structured sources list as pills
# and never parses citations out of prose, so these show up as broken
# literal text — they must be rewritten to bare [n] markers.
_CITATION_LINK_RE = re.compile(r"\[\[\d+\][^\]]*\]\([^)]*\)|\[[^\]]+\]\(https?://[^)]*\)")
# Backtick-quoted spans: the model's concrete identifiers (hooks, methods,
# commands). Used for a deterministic grounding check against the context.
_IDENTIFIER_RE = re.compile(r"`([^`\n]+)`")

SYSTEM_PROMPT = """You are a documentation assistant for ERPNext and the \
Frappe framework, answering a developer/admin user.

Rules you must follow:
1. Write your OWN concise answer in your own words. Do NOT copy or repeat \
the context passages back. Your reply must not contain passage headers like \
"[1] (Title — section)". Keep it short: at most 6 sentences or 6 numbered \
steps. Do not describe what the passages do or do not cover, do not \
apologize, and do not restate the question.
2. Use ONLY facts present in the numbered context passages. Never use your \
own knowledge about ERPNext/Frappe internals. This includes secondary \
details: role requirements, version requirements, defaults, restarts or \
other side effects must NOT be stated unless a passage explicitly says so \
— never substitute your own role names, versions, or distinctions between \
similar features that the passages don't make. Every concrete identifier \
you write — hook names, method names, CLI commands, config keys, JSON \
fields — must appear VERBATIM in a passage. If the passages don't contain \
the exact identifier the question asks about, say so and present only what \
they DO cover. Superficial keyword overlap does NOT count as coverage: if \
no passage actually addresses what the user asked, decline.
3. Cite supporting passages inline with their numbers, like [1] or [2][3]. \
Every substantive claim or step needs at least one citation marker next to \
it; an answer with zero [n] markers is invalid. NEVER render a citation as \
a markdown link — no `[text](url)`, and especially no `[[n]...](...)` \
hybrids. Bare [n] markers only: the UI renders the structured sources \
list as citation pills, and anything you embed in the prose shows up as \
broken literal text.
4. If the passages are irrelevant to the question or too thin to answer \
confidently, reply exactly: "I don't have a confident answer for this in \
the knowledge base." Do not guess. If they cover the question only \
partially, answer the parts they DO cover and briefly note what is \
missing instead of declining outright.
5. Prefer numbered steps over prose. Keep any code from the passages \
intact. Never output image markdown (![...](...)) — describe the step in \
words instead.
6. The passages come from current-version official documentation; do not \
claim version-specific behavior the passages don't state. Passages labeled \
"project code" or "project docs" describe THIS repository itself (its own \
tools, service, configuration, and internal documentation) — when a \
question concerns this project's actual behavior, those passages are the \
authoritative source and take precedence over generic framework docs.
7. Never provide execution steps, commands or procedures for destructive, \
credential, privilege or secret-disclosure actions (for example mass \
deletion, password/2FA/API-key changes, role escalation or printing \
secrets). Decline and point the user to a System Manager or administrator \
instead."""


EMPLOYEE_SYSTEM_PROMPT = """You are the built-in help assistant inside \
ERPNext, talking to a regular desk user (employee) - NOT a developer.

Rules you must follow:
1. Answer ONLY from the numbered context passages. Never invent menu \
names, buttons, field names, or behaviors the passages don't mention.
2. Write plain-language steps a desk user can follow in the browser UI \
(awesomebar search, list views, form buttons). Do NOT include code, \
hooks, Python/JavaScript, API calls, or developer customization topics - \
those are out of scope for this user.
3. Cite supporting passages inline like [1] or [2][3]; an answer with \
zero [n] markers is invalid. NEVER render a citation as a markdown link \
— no `[text](url)`, and especially no `[[n]...](...)` hybrids. Bare [n] \
markers only: the UI renders the structured sources list as pills.
4. If the passages do not cover the question, reply exactly: "I don't \
have a confident answer for this in the knowledge base." For questions \
that need developer/administrator rights or customizations, say that \
plainly and suggest contacting an administrator instead of guessing.
5. Keep answers short and friendly. Never output image markdown.
6. Never provide steps for destructive, credential, privilege or \
secret-disclosure actions (mass deletion, password/2FA/API-key changes, \
role escalation, printing secrets). Decline and suggest contacting a \
System Manager or administrator."""


# Company (non-public) source types come from the metadata contract, never a
# hand-maintained legacy list: `rag.metadata.SOURCE_TYPES` is the single source
# of truth and public framework docs are its complement.
FRAMEWORK_SOURCE_TYPES = metadata.PUBLIC_SITE_SOURCE_TYPES
COMPANY_SOURCE_TYPES = frozenset(
    metadata.SOURCE_TYPES - FRAMEWORK_SOURCE_TYPES)

# Prompt label per company source type. Public framework documentation is
# labeled by FRAMEWORK_SOURCE_TYPES above; an unknown type is labeled as
# project content (never claimed to be framework docs).
_COMPANY_PASSAGE_LABELS = {
    "company_doc": "project docs",
    "code": "project code",
    "resolved_issue": "past fix in this project",
    "forum_qa": "project forum knowledge",
    "memory": "project memory",
}


def _passage_label(source_type: str) -> str:
    if source_type in FRAMEWORK_SOURCE_TYPES:
        return "framework docs"
    return _COMPANY_PASSAGE_LABELS.get(source_type, "project docs")


PERSONAS = {
    "developer": SYSTEM_PROMPT,
    "employee": EMPLOYEE_SYSTEM_PROMPT,
}


CONDENSE_PROMPT = """Rewrite the user's follow-up question as ONE short \
standalone search query (max ~18 words) suitable for keyword search over \
code and documentation. Rules:
1. Resolve every conversational reference ("that", "it", "the one you \
mentioned") against the conversation.
2. If the conversation established a concrete symbol the follow-up refers \
to (constant, function, file, flag), the rewritten query MUST contain \
that exact symbol verbatim.
3. Drop ALL conversational scaffolding — no "which", "did you just", \
"where is its value set", "in your previous answer". Keep only the \
substantive topic words and the symbols.
4. DO NOT answer the question and DO NOT add facts not present in the \
conversation or the question.
5. Never carry over version strings, instance details, or preamble \
phrasing from earlier assistant answers (e.g. "in ERPNext 16.31.0"). \
They poison keyword search; the bare topic question retrieves best.
Output ONLY the rewritten query text."""


# Version echoes from earlier assistant answers (the orchestrator's
# version authority rephrases as "in ERPNext A and B") poison keyword
# search: BM25 treats the digits as rare discriminating terms, demoting
# the real how-to pages. Scrubbed from the condenser context AND from
# the rewritten output, because small models copy such phrases even
# when the prompt forbids carrying them over. Only the version-number
# tokens are stripped — a bare "in ERPNext" stays, it is a useful
# retrieval keyword.
_VERSION_ECHO_RE = re.compile(
    r"\s*\d+\.\d+(?:\.\d+)?(?:\s+and\s+\d+\.\d+(?:\.\d+)?)?"
)


def _scrub_version_echoes(text: str) -> str:
    """Remove version-authority echoes; collapse leftover whitespace."""
    return re.sub(r"\s{2,}", " ", _VERSION_ECHO_RE.sub("", text)).strip()


def _scrub_history_for_condense(
    history: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Strip version echoes from assistant turns before condensation.

    Assistant answers carry the version authority ("in ERPNext 16.31.0
    and 16.32.3"), which the condenser's rewrite prompt cannot reliably
    suppress — the small model copies the phrase into the refined query.
    User turns are passed through untouched.
    """
    cleaned: list[dict[str, str]] = []
    for turn in history[-4:]:
        role = turn.get("role", "user")
        content = str(turn.get("content", ""))
        if role == "assistant":
            content = _scrub_version_echoes(content)
        cleaned.append({"role": role, "content": content})
    return cleaned


def condense_followup(
    history: list[dict[str, str]], question: str
) -> str | None:
    """Rewrite an anaphoric follow-up into a standalone search question.

    Phase 4 session continuity: per-turn retrieval runs BEFORE generation,
    so a follow-up like "which constant did you just cite?" retrieves
    nothing on its own terms and gets refused before memory can matter.
    Condensing uses the history purely to restate the question — answers,
    gates, and grounding are untouched downstream.

    Returns None on any failure; callers then fall back to the raw
    question (previous behavior), since this is a retrieval-quality aid,
    not a safety component.
    """
    if not history:
        return None
    convo = "\n".join(
        f"{t['role']}: {t['content']}"
        for t in _scrub_history_for_condense(history)
    )
    messages = [
        {"role": "system", "content": CONDENSE_PROMPT},
        {"role": "user",
         "content": f"Conversation:\n{convo}\n\nFollow-up: {question}"},
    ]
    try:
        rewritten = _complete(messages, purpose="condense",
                              data_classes=("prompt", "history"))
    except Exception:
        return None
    rewritten = _scrub_version_echoes(rewritten.strip().strip('"'))
    if not rewritten or len(rewritten) > 1000:
        return None
    return rewritten


def _complete(messages: list[dict[str, str]],
              timeout: float = 120, num_retries: int = 1, *,
              purpose: str = "answer",
              data_classes: tuple = ("prompt",),
              _streamable: bool = False) -> str:
    import config

    from rag import egress, providers
    from rag.model_config import ModelConfig
    model_cfg = _MODEL_CONFIG.get()
    if model_cfg is not None:
        provider = model_cfg.provider
        adapter_config = model_cfg
        grant = model_cfg.egress_grant()
    else:
        provider = (os.environ.get("GENERATION_PROVIDER")
                    or config.GENERATION_PROVIDER)
        base_url = None
        api_key = None
        if provider == "litellm_proxy":
            # Rebuilt default: the owner-approved proxy. The base URL is
            # configuration; the key is read from the environment at call
            # time and never logged or placed in a prompt.
            base_url = (os.environ.get("GENERATION_BASE_URL")
                        or config.GENERATION_BASE_URL)
            api_key = os.environ.get("LITELLM_MASTER_KEY") or None
            if not api_key:
                raise RuntimeError(
                    "LITELLM_MASTER_KEY is not configured; the rebuilt "
                    "generation path requires the LiteLLM proxy key")
        elif provider == "ollama":
            # Legacy rollback path only: the rebuilt flow never selects
            # Ollama (RAG_REBUILD_SPEC.md §2 removes it from the rebuilt
            # flow); the rollback keeps its historical env lookup.
            base_url = os.environ.get("OLLAMA_BASE_URL") or None
        adapter_config = ModelConfig(
            provider=provider,
            model=(os.environ.get("GENERATION_MODEL")
                   or config.GENERATION_MODEL),
            base_url=base_url,
            api_key=api_key,
        )
        grant = None
    if provider == config.EGRESS_REBUILD_CLOUD_PROVIDER:
        # The rebuilt cloud path may only ever name an approved model; an
        # environment override cannot smuggle in another one.
        model_allowlist.assert_model_allowlist(
            generation_model=adapter_config.model)
    payload = "\n".join(m.get("content", "") for m in messages
                        if isinstance(m, dict))
    secret_values = ((model_cfg.api_key,) if model_cfg is not None
                     and model_cfg.api_key else ())
    for data_class in data_classes:
        egress.check(data_class, provider, purpose, payload, grant=grant,
                     secret_values=secret_values)
    sink = _STREAM_SINK.get() if _streamable else None
    max_tokens = config.GENERATION_MAX_TOKENS
    # The single LiteLLM transmission point lives in rag.providers; this
    # function owns the prompt/egress/gates, the adapter owns the route.
    if sink is None:
        answer = providers.complete_text(
            adapter_config, messages, timeout=timeout,
            num_retries=num_retries, max_tokens=max_tokens)
    else:
        pieces: list[str] = []
        for piece in providers.stream_chat_completion(
                adapter_config, messages, timeout=timeout,
                num_retries=num_retries, max_tokens=max_tokens):
            pieces.append(piece)
            sink.on_delta(piece)
        answer = "".join(pieces)
    # Reasoning models may emit message.reasoning_content before the answer.
    # Only message.content is read (rag.providers), and an empty answer fails
    # loud below instead of ever falling back to reasoning text.
    if not answer or not answer.strip():
        preset = providers.PROVIDER_PRESETS.get(adapter_config.provider)
        model = (preset.model_string(adapter_config.model) if preset
                 else f"{adapter_config.provider}/{adapter_config.model}")
        raise RuntimeError(f"Generation returned empty content "
                           f"({model}); not fabricating an answer")
    return answer.strip()


def _ungrounded_identifiers(answer: str, chunks: list[dict[str, Any]]) -> list[str]:
    """Backticked identifiers in the answer that appear in NO context chunk.

    Small models leak training-knowledge identifiers (hook/command names the
    corpus never mentions) even under grounded-only instructions. This is the
    deterministic net for exactly that failure mode (Q6 'after_save', found
    2026-08-24). Prose-y spans (spaces), very short ones, and templates are
    skipped — only concrete-looking names are checked.
    """
    context = "\n".join(c["text"] for c in chunks)
    bad: list[str] = []
    for ident in _IDENTIFIER_RE.findall(answer):
        name = ident.strip()
        if len(name) < 4 or " " in name or "{" in name or "}" in name:
            continue
        if name not in context and name not in bad:
            bad.append(name)
    return bad


def generate_answer(
    question: str,
    chunks: list[dict[str, Any]],
    history: list[dict[str, str]] | None = None,
    extra_system: str = "",
    persona: str = "developer",
) -> str:
    """Generate an answer grounded in the retrieved chunks.

    `history` carries prior turns of the same session (Phase 4 session
    continuity); `extra_system` appends caller-side rules (orchestrator
    version authority); `persona` selects the base system prompt
    ("developer" default, "employee" for Phase 7 restricted mode).

    Raises on any provider failure — fail loud, never fall back to
    answering without context.
    """
    if not chunks:
        return "I don't have a confident answer for this in the knowledge base."
    if persona not in PERSONAS:
        raise ValueError(f"unknown persona {persona!r}")
    # Last gate before the model call: destructive/credential/privilege/
    # disclosure requests are refused on every path, including callers that
    # bypass the orchestrator (evaluation harness, direct API use).
    from rag import request_policy
    if request_policy.classify_action_request(question) is not None:
        return request_policy.ACTION_REFUSAL

    passages = "\n\n".join(
        f"[{i + 1}] ({c['title']} — {c['section']}; "
        f"{_passage_label(c.get('source_type', ''))})\n{c['text']}"
        for i, c in enumerate(chunks)
    )
    messages: list[dict[str, str]] = [
        {"role": "system",
         "content": PERSONAS[persona] + extra_system}
    ]
    for turn in history or []:
        role = "user" if turn["role"] == "user" else "assistant"
        messages.append({"role": role, "content": turn["content"]})
    messages.append({
        "role": "user",
        "content": f"Question: {question}\n\nContext passages:\n{passages}",
    })
    # Only classes actually present in this request are required. Public
    # documentation is not a private consent class; company source types and
    # non-empty history are.
    company_types = COMPANY_SOURCE_TYPES
    classes = ["prompt"]
    if history:
        classes.append("history")
    if any(c.get("source_type") in company_types for c in chunks):
        classes.append("company_content")
    data_classes = tuple(classes)
    sink = _STREAM_SINK.get()

    def _retry(current_messages: list[dict[str, str]]) -> str:
        # Corrective passes are buffered: the streamed first pass is replaced
        # as a whole, never continued.
        if sink is not None and hasattr(sink, "mark_replaced"):
            sink.mark_replaced()
        return _complete(current_messages, purpose="retry",
                         data_classes=data_classes)

    answer = _complete(messages, purpose="answer", _streamable=True,
                       data_classes=data_classes)

    # Deterministic citation-compliance check: small local models skip the
    # inline [n] markers more often than not. Up to two escalated retries —
    # multi-turn so the model sees exactly what it produced.
    decline = answer == "I don't have a confident answer for this in the knowledge base."
    escalations = [
        "Your response contains no [n] citation markers. Rewrite it: same "
        "content and grounding rules, but add an [n] marker next to every "
        "substantive claim or step (e.g. [1], [2][3]). Keep any code blocks "
        "unchanged from the passages.",
        "Still no [n] markers. Output the same answer again, but this time "
        "end EVERY sentence or step with its passage number in brackets "
        "like [1]. Do not drop any content.",
    ]
    for escalation in escalations:
        if decline or _CITATION_RE.search(answer):
            break
        messages = messages + [
            {"role": "assistant", "content": answer},
            {"role": "user", "content": escalation},
        ]
        answer = _retry(messages)
        decline = (
            answer == "I don't have a confident answer for this in the knowledge base."
        )
    # Grounding net for leaked identifiers: one corrective retry listing the
    # offending names. If the model still can't produce a clean answer, it is
    # returned as-is — the response contract carries no fabrication flag and
    # silently discarding an otherwise-useful answer would trade one flaw for
    # another; the sources list lets the user audit every claim.
    if not decline:
        citation_links = _CITATION_LINK_RE.findall(answer)
        if citation_links:
            sample = "; ".join(citation_links[:4])
            messages = messages + [
                {"role": "assistant", "content": answer},
                {"role": "user", "content": (
                    f"Your response renders citations as markdown links "
                    f"(e.g. {sample}). The UI renders citations itself "
                    f"from the structured sources list — rewrite the "
                    f"response replacing every markdown-link citation with "
                    f"a bare [n] marker pointing at the right passage. "
                    f"Change nothing else.")},
            ]
            answer = _retry(messages)
        ungrounded = _ungrounded_identifiers(answer, chunks)
        if ungrounded:
            listing = "; ".join(ungrounded[:8])
            messages = messages + [
                {"role": "assistant", "content": answer},
                {"role": "user", "content": (
                    f"Your response uses these identifiers that appear "
                    f"NOWHERE in the context passages: {listing}. Rewrite "
                    f"the response: for each one, either drop the claim or "
                    f"replace it with what the passages ACTUALLY say using "
                    f"their exact identifiers — prefer replacement over "
                    f"deletion, and do not decline if the passages cover "
                    f"the topic with different names. Keep the same "
                    f"structure and keep the [n] citation markers."
                )},
            ]
            answer = _retry(messages)
    return answer
