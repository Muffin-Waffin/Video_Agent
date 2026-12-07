from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import os
from typing import Iterator, TypeVar, overload

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

_GEMINI_API_KEY: ContextVar[str | None] = ContextVar("gemini_api_key", default=None)


@contextmanager
def use_gemini_api_key(api_key: str | None) -> Iterator[None]:
    """Scope a per-request Gemini API key to the current execution context."""
    cleaned = api_key.strip() if api_key else None
    token = _GEMINI_API_KEY.set(cleaned or None)
    try:
        yield
    finally:
        _GEMINI_API_KEY.reset(token)


@overload
def get_gemini_llm(
    schema: type[T],
    *,
    model: str = "gemini-3.5-flash-lite",
    temperature: float = 0.3,
    max_retries: int = 4,
) -> Runnable: ...


@overload
def get_gemini_llm(
    schema: None = None,
    *,
    model: str = "gemini-3.5-flash-lite",
    temperature: float = 0.3,
    max_retries: int = 4,
) -> BaseChatModel: ...


def get_gemini_llm(
    schema: type[T] | None = None,
    *,
    model: str = "gemini-3.5-flash-lite",
    temperature: float = 0.3,
    max_retries: int = 4,
) -> Runnable | BaseChatModel:
    """Build a ChatGoogleGenerativeAI instance using the context key or GEMINI_API_KEY env."""
    api_key = _GEMINI_API_KEY.get() or os.getenv("GEMINI_API_KEY")
    kwargs: dict = {
        "model": model,
        "temperature": temperature,
        "max_retries": max_retries,
    }
    if api_key:
        kwargs["google_api_key"] = api_key
    llm = ChatGoogleGenerativeAI(**kwargs)
    if schema is not None:
        return llm.with_structured_output(schema)
    return llm
