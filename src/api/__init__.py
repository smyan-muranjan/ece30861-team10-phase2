"""
High-level API facade for external services.

Exposes:
- hf_client: shared Hugging Face API client instance
- gh_client: shared GitHub API client instance
- llm_client: shared LLM API client instance
- _retry: internal retry decorator used by tests to exercise error-handling logic
"""

from __future__ import annotations

import functools
import logging
import time
from typing import Any, Callable, Iterable, Type, TypeVar

from .gh_client import GHClient  # adjust if class name differs
from .hf_client import HFClient  # adjust if class name differs
from .llm_client import LLMClient  # adjust if class name differs

logger = logging.getLogger(__name__)

T = TypeVar("T")


def _retry(
    exceptions: Iterable[Type[BaseException]] | Type[BaseException],
    retries: int = 3,
    delay: float = 0.1,
    backoff: float = 2.0,
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """
    Simple retry decorator used by tests.

    Parameters
    ----------
    exceptions:
        Exception type or iterable of types that should trigger a retry.
    retries:
        Maximum number of attempts (including the first call).
    delay:
        Initial delay between attempts in seconds.
    backoff:
        Multiplier applied to the delay after each failed attempt.
    """

    # Normalize exceptions parameter to a tuple of types
    if isinstance(exceptions, type) and issubclass(exceptions, BaseException):
        exc_types: tuple[Type[BaseException], ...] = (exceptions,)
    else:
        exc_types = tuple(exceptions)  # type: ignore[arg-type]

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            current_delay = delay
            last_exc: BaseException | None = None

            for attempt in range(1, retries + 1):
                try:
                    return func(*args, **kwargs)
                except exc_types as exc:  # type: ignore[misc]
                    last_exc = exc
                    logger.warning(
                        "Retryable error in %s (attempt %d/%d): %s",
                        func.__name__,
                        attempt,
                        retries,
                        exc,
                    )
                    if attempt == retries:
                        break
                    if current_delay > 0:
                        time.sleep(current_delay)
                        current_delay *= backoff

            # If we get here, all attempts failed
            assert last_exc is not None
            raise last_exc

        return wrapper

    return decorator


# Shared client singletons used throughout the app and in tests.
# Tests reference these as api.hf_client, api.gh_client, api.llm_client.

hf_client = HFClient()  # type: ignore[arg-type]
gh_client = GHClient()  # type: ignore[arg-type]
llm_client = LLMClient()  # type: ignore[arg-type]

__all__ = [
    "hf_client",
    "gh_client",
    "llm_client",
    "_retry",
]
