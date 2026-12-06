"""Model layer: a primary model with a fallback, and LangSmith tags per node.

Order matters: bind the schema or the tools to EACH model first, then call
.with_fallbacks([...]). Doing it the other way round does not work.
"""
import os
from functools import lru_cache

import yaml
from langchain.chat_models import init_chat_model
from langchain_core.rate_limiters import InMemoryRateLimiter
from groq import BadRequestError as GroqBadRequest, RateLimitError as GroqRateLimit
from pydantic import ValidationError
from langchain_google_genai.chat_models import GoogleAPIError

import config

# Harmless noise: LangSmith's tracer loses track of a run when a model is retried or falls back, and the
# MCP client logs every tool-list request at INFO. Neither affects an answer.
import logging
logging.getLogger("langchain_core.callbacks.manager").setLevel(logging.CRITICAL)
logging.getLogger("mcp").setLevel(logging.WARNING)


def has_key(model_id: str) -> bool:
    key_name = config.KEY_NAMES.get(model_id.split(":", 1)[0])
    return key_name is None or bool(os.getenv(key_name))


# One limiter for ALL Gemini models: the quota belongs to the key, not to each model object.
GEMINI_LIMITER = InMemoryRateLimiter(requests_per_second=config.GEMINI_RPS,
                                     max_bucket_size=config.GEMINI_BURST)


def _make(model_id: str, timeout: int = config.REQUEST_TIMEOUT_S, max_tokens: int = config.MAX_OUTPUT_TOKENS):
    return init_chat_model(
        model_id,
        rate_limiter=GEMINI_LIMITER if model_id.startswith("google_genai:") else None,
        timeout=timeout,
        # Groq's client honours the server's "try again in 29s" on a 429 (free tier: 8,000 tokens a minute).
        max_retries=config.GROQ_SDK_RETRIES if model_id.startswith("groq:") else config.MAX_RETRIES,
        # Groq counts max_tokens against its 8,000 tokens-a-minute limit, so ask for less there.
        max_tokens=min(max_tokens, config.GROQ_MAX_OUTPUT_TOKENS) if model_id.startswith("groq:") else max_tokens,
    )


def _models() -> list:
    """The models in config.MODELS order; any model without a key is left out."""
    ids = [m for m in config.MODELS if has_key(m)]
    if not ids:
        raise RuntimeError("No API key found: set GEMINI_API_KEY (or OPENAI_API_KEY) in .env")
    return [_make(m) for m in ids]


def _with_fallbacks(bound: list):
    """Retry each model with backoff on provider errors, then fall back to the next one.
    (Gemini answers 503 "high demand" at busy times; Groq's gpt-oss sometimes answers a structured-output call as
    plain text, a 400 error, and a model sometimes returns an empty object; trying again works.)"""
    bound = [b.with_retry(retry_if_exception_type=(GoogleAPIError, GroqBadRequest, GroqRateLimit, ValidationError),
                          stop_after_attempt=config.RETRY_ATTEMPTS,
                          exponential_jitter_params={"initial": 3, "max": 30})
             for b in bound]
    return bound[0].with_fallbacks(bound[1:]) if len(bound) > 1 else bound[0]


@lru_cache
def structured(schema: type):
    """A model that returns `schema` objects, primary first and then the fallback."""
    return _with_fallbacks([m.with_structured_output(schema) for m in _models()])


def with_tools(tools: tuple):
    """A model that can call `tools`, primary first and then the fallback."""
    return _with_fallbacks([m.bind_tools(list(tools)) for m in _models()])


def plain():
    """A model for free text."""
    return _with_fallbacks(_models())


# ── prompts: prompts.yml, each with a version ──────────────────────────

@lru_cache
def _prompts() -> dict:
    return yaml.safe_load((config.ROOT / "prompts.yml").read_text(encoding="utf-8"))


def prompt(name: str, **values) -> str:
    return _prompts()[name]["text"].format(**values)


def tag(node: str, prompt_name: str | None = None) -> dict:
    """The `config=` that labels a run in LangSmith with its node and its prompt version."""
    meta = {"prompt": prompt_name, "prompt_version": _prompts()[prompt_name]["version"]} if prompt_name else {}
    return {"tags": [f"node:{node}"], "run_name": node, "metadata": meta}


if __name__ == "__main__":
    print("models:", [m for m in config.MODELS if has_key(m)])
    print(plain().invoke("Say hello in Bangla, one short sentence.", config=tag("smoke_test")).text)
