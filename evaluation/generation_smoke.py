"""Bounded smoke of the rebuilt generation path against the real LiteLLM proxy.

One short question, one call, a hard timeout and a small output budget. It
prints the model id, the answer length and the latency; it never prints the
proxy key. Exit code 0 only when a non-empty answer came back.

The key is read from LITELLM_MASTER_KEY in the environment, falling back to
the one line of /home/nexmate/nexmate-live/.env at runtime.

Run:
  /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m evaluation.generation_smoke
"""

import argparse
import os
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    # Direct execution (`python evaluation/generation_smoke.py`): put the
    # repository root on the path so `config` and `rag` import normally.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

LIVE_ENV = Path("/home/nexmate/nexmate-live/.env")
QUESTION = "In one short sentence, what is ERPNext used for?"
MAX_TOKENS = 512
TIMEOUT_SECONDS = 90


def _proxy_key() -> str:
    key = os.environ.get("LITELLM_MASTER_KEY")
    if key:
        return key
    if LIVE_ENV.exists():
        for line in LIVE_ENV.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "LITELLM_MASTER_KEY":
                return value.strip().strip('"').strip("'")
    raise SystemExit("LITELLM_MASTER_KEY is not configured")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default=None,
                        help="override GENERATION_MODEL")
    parser.add_argument("--base-url", default=None,
                        help="override GENERATION_BASE_URL")
    args = parser.parse_args(argv)

    import config
    from rag import egress, providers
    from rag.model_config import ModelConfig

    model = args.model or config.GENERATION_MODEL
    base_url = args.base_url or config.GENERATION_BASE_URL
    adapter = ModelConfig(provider="litellm_proxy", model=model,
                          base_url=base_url, api_key=_proxy_key())
    messages = [{"role": "user", "content": QUESTION}]
    payload = "\n".join(m["content"] for m in messages)
    egress.check("prompt", "litellm_proxy", "answer", payload)

    started = time.monotonic()
    answer = providers.complete_text(
        adapter, messages, timeout=TIMEOUT_SECONDS, num_retries=0,
        max_tokens=MAX_TOKENS)
    latency = time.monotonic() - started
    if not answer.strip():
        print(f"model={model} EMPTY_ANSWER latency_s={latency:.2f}",
              file=sys.stderr)
        return 1
    print(f"model={model} answer_chars={len(answer)} "
          f"latency_s={latency:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
