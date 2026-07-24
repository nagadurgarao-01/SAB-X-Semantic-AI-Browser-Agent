import os
import time
import logging

from openai import OpenAI

logger = logging.getLogger("SAB-X.LLM")

DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_MODEL = "qwen/qwen3-coder-480b-a35b-instruct"

# Transient errors that are safe to retry
_RETRYABLE_KEYWORDS = (
    "rate limit", "ratelimit", "timeout", "connection", "server error",
    "service unavailable", "overloaded", "502", "503", "504",
)


def create_client() -> OpenAI:
    return OpenAI(
        base_url=os.environ.get("LLM_BASE_URL", DEFAULT_BASE_URL),
        api_key=os.environ.get("LLM_API_KEY"),
    )


def extract_message_text(message) -> str:
    content = getattr(message, "content", None)
    if isinstance(content, str) and content.strip():
        return content

    reasoning = getattr(message, "reasoning_content", None) or getattr(message, "reasoning", None)
    if isinstance(reasoning, str) and reasoning.strip():
        return reasoning

    return ""


def resilient_chat_call(client: OpenAI, max_retries: int = 3, **kwargs):
    """
    Drop-in wrapper around client.chat.completions.create() with exponential-backoff retry.

    Retries on transient API errors (rate limits, timeouts, 5xx).
    Raises the final exception after max_retries exhausted.

    Usage:
        response = resilient_chat_call(client, model=..., messages=..., ...)
    """
    last_exc = None
    for attempt in range(1, max_retries + 1):
        try:
            return client.chat.completions.create(**kwargs)
        except Exception as exc:
            err_str = str(exc).lower()
            is_retryable = any(kw in err_str for kw in _RETRYABLE_KEYWORDS)

            if is_retryable and attempt < max_retries:
                delay = 2 ** attempt  # 2s, 4s, 8s
                logger.warning(
                    f"⚠️ LLM API transient error (attempt {attempt}/{max_retries}): {exc}. "
                    f"Retrying in {delay}s..."
                )
                time.sleep(delay)
                last_exc = exc
            else:
                # Non-retryable or final attempt — re-raise immediately
                raise

    raise last_exc
