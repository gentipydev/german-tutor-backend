"""The text models the brain asks: a small protocol (so tests can stand in a
fake) and OpenAI's Responses API behind it.

Calls never retry on their own (`max_retries=0`); a caller that wants a
second try makes it. `timeout` covers the wait for a free slot as well as
the call itself. Nothing is stored at OpenAI (`store=False`)."""

import asyncio
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Generic, Literal, Protocol, TypeVar

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.core.config import Settings
from app.watch.reports import report

T = TypeVar("T", bound=BaseModel)

# USD per million tokens: input, cached input, output (reasoning included).
PRICES = {
    "gpt-6-luna": (0.10, 0.01, 0.50),
    "gpt-6-sol": (2.00, 0.20, 10.00),
}


class ModelFailed(Exception):
    """The model gave nothing usable (a refusal, or no parsed output)."""


class ModelRefused(ModelFailed):
    """It won't write an answer to this."""


@dataclass(frozen=True)
class Usage:
    model: str
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0

    @property
    def cost_usd(self) -> float:
        prices = next((p for name, p in PRICES.items() if self.model.startswith(name)), None)
        if prices is None:
            return 0.0
        fresh = self.input_tokens - self.cached_tokens
        return (fresh * prices[0] + self.cached_tokens * prices[1]
                + self.output_tokens * prices[2]) / 1_000_000


@dataclass(frozen=True)
class Parsed(Generic[T]):
    value: T
    usage: Usage | None
    seconds: float


class TextModel(Protocol):
    async def parse(
        self,
        schema: type[T],
        *,
        model: str,
        instructions: str,
        input: str,
        effort: str,
        timeout: float,
        cache_key: str | None = None,
    ) -> Parsed[T]: ...


@dataclass(frozen=True)
class Message:
    """One line of a written conversation, as the model reads it."""

    role: Literal["user", "assistant"]
    content: str


class WritingModel(Protocol):
    def write(
        self,
        *,
        model: str,
        instructions: str,
        messages: Sequence[Message],
        effort: str,
        max_tokens: int,
        timeout: float,
        cache_key: str | None = None,
    ) -> AsyncIterator[str]:
        """The answer, piece by piece as it is written. Raises ModelRefused if the
        model won't, ModelFailed if it breaks off or none comes, TimeoutError if it
        takes too long. (`timeout` counts the reader's own time between two pieces,
        too: whoever reads must not wait for anything there.)"""


class OpenAITextModel:
    def __init__(self, api_key: str, concurrency: int = 16) -> None:
        # The key comes from Settings: pydantic-settings reads .env without
        # putting it in the environment, where the SDK would look.
        self._client = AsyncOpenAI(api_key=api_key, max_retries=0)
        self._gate = asyncio.Semaphore(concurrency)

    async def parse(
        self,
        schema: type[T],
        *,
        model: str,
        instructions: str,
        input: str,
        effort: str,
        timeout: float,
        cache_key: str | None = None,
    ) -> Parsed[T]:
        began = time.monotonic()
        extra = {"prompt_cache_key": cache_key} if cache_key else {}
        try:
            async with asyncio.timeout(timeout):
                async with self._gate:
                    response = await self._client.responses.parse(
                        model=model,
                        instructions=instructions,
                        input=input,
                        text_format=schema,
                        reasoning={"effort": effort},
                        store=False,
                        timeout=timeout,
                        **extra,
                    )
            value = response.output_parsed
            if value is None:
                raise ModelFailed(f"{model} gave no parsed output")
        except Exception as e:
            report("model", what=schema.__name__, model=model, ok=False,
                   s=time.monotonic() - began, error=repr(e)[:300])
            raise
        usage, seconds = usage_of(response, model), time.monotonic() - began
        report("model", what=schema.__name__, model=model, ok=True, s=seconds,
               usd=usage.cost_usd if usage else None)
        return Parsed(value, usage, seconds)

    async def write(
        self,
        *,
        model: str,
        instructions: str,
        messages: Sequence[Message],
        effort: str,
        max_tokens: int,
        timeout: float,
        cache_key: str | None = None,
    ) -> AsyncIterator[str]:
        extra = {"prompt_cache_key": cache_key} if cache_key else {}
        async with asyncio.timeout(timeout), self._gate:
            stream = await self._client.responses.create(
                model=model,
                instructions=instructions,
                input=[{"role": m.role, "content": m.content} for m in messages],
                reasoning={"effort": effort},
                max_output_tokens=max_tokens,
                store=False,
                stream=True,
                timeout=timeout,
                **extra,
            )
            async with stream:
                async for event in stream:
                    if event.type == "response.output_text.delta":
                        yield event.delta
                    elif event.type == "response.completed":
                        return
                    elif event.type == "response.refusal.delta":
                        raise ModelRefused(f"{model} refused")
                    elif event.type in ("response.failed", "response.incomplete", "error"):
                        raise ModelFailed(f"{model} broke off: {event.type}")
        raise ModelFailed(f"{model} never finished its answer")


def usage_of(response: object, model: str) -> Usage | None:
    u = getattr(response, "usage", None)
    if u is None:
        return None
    details = getattr(u, "input_tokens_details", None)
    out_details = getattr(u, "output_tokens_details", None)
    return Usage(
        model=model,
        input_tokens=u.input_tokens or 0,
        cached_tokens=getattr(details, "cached_tokens", 0) or 0,
        output_tokens=u.output_tokens or 0,
        reasoning_tokens=getattr(out_details, "reasoning_tokens", 0) or 0,
    )


@lru_cache
def _openai(api_key: str) -> OpenAITextModel:
    return OpenAITextModel(api_key)


def text_model_for(settings: Settings) -> OpenAITextModel:
    return _openai(settings.openai_api_key.get_secret_value())
