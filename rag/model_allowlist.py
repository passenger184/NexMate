"""Allowlist enforcement for the rebuilt RAG models (rag-rebuild-v2 Phase 3).

RAG_REBUILD_SPEC.md §2 approves exactly two cloud model families for the
rebuilt flow:

- generation: DeepSeek V4.1 Flash 1017 (``deepseek-v4.1-flash``);
- evaluation judge: GLM-5.3-Flash (``glm-5.3-flash``).

The judge must always be a different model from the generator: self-judging
would make every RAGAS gate meaningless. Configuration is not enforcement, so
this helper is checked at service startup when the rebuilt proxy provider is
selected, and immediately before the rebuilt generation path calls the proxy.
The allowlist governs the rebuilt cloud path; local/legacy rollback providers
(``GENERATION_PROVIDER=ollama``) are not cloud transmissions and are outside
it, so they still boot.
"""

from __future__ import annotations

import config

GENERATION_MODELS = frozenset({"deepseek-v4.1-flash"})
RAGAS_JUDGE_MODELS = frozenset({"glm-5.3-flash"})


class ModelNotAllowed(RuntimeError):
    """A configured model is outside the approved allowlist."""


def assert_model_allowlist(generation_model: str | None = None,
                           judge_model: str | None = None) -> None:
    """Raise ``ModelNotAllowed`` unless both models are allowlisted and differ.

    Explicit arguments let a call site check the model it is about to use
    (an environment override can differ from ``config``); omitted values are
    read from configuration.
    """
    generation = (config.GENERATION_MODEL if generation_model is None
                  else generation_model)
    judge = config.RAGAS_JUDGE_MODEL if judge_model is None else judge_model
    if generation == judge:
        raise ModelNotAllowed(
            f"generation and RAGAS judge must be different models "
            f"(never self-judge); both are {generation!r}")
    if generation not in GENERATION_MODELS:
        raise ModelNotAllowed(
            f"generation model {generation!r} is not allowlisted; "
            f"allowed: {sorted(GENERATION_MODELS)}")
    if judge not in RAGAS_JUDGE_MODELS:
        raise ModelNotAllowed(
            f"RAGAS judge model {judge!r} is not allowlisted; "
            f"allowed: {sorted(RAGAS_JUDGE_MODELS)}")
