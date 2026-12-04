"""Provider-agnostic LLM layer.

Week 3's theme is "prove it survives a model swap", so no node imports a vendor
SDK directly. Nodes call `get_llm().structured(...)`; switching provider/model is
a config change (LLM_PROVIDER / LLM_MODEL), which the eval runner can sweep.
"""

from __future__ import annotations

import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Protocol, TypeVar

from pydantic import BaseModel

from app.core.config import get_settings

T = TypeVar("T", bound=BaseModel)


@dataclass
class LLMUsage:
    """Accumulated per-run usage — feeds latency/token/cost metrics in Week 3."""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    models: set[str] = field(default_factory=set)


class LLMRefusal(RuntimeError):
    pass


# Per-node call log. The graph sets a list here while a node runs (agent/graph.py, `traced`), and every model
# call made through get_llm() appends one entry, so each trace step can show its model, tokens and latency.
LLM_CALLS: ContextVar[list[dict] | None] = ContextVar("llm_calls", default=None)


class RecordedProvider:
    """Wraps a provider: every structured() call is timed and logged to LLM_CALLS, success or failure."""

    def __init__(self, inner):
        self.inner = inner
        self.name = inner.name

    def structured(self, *, system, user, schema, fast=False, usage=None):
        own = LLMUsage()
        start = time.perf_counter()
        error = None
        try:
            return self.inner.structured(system=system, user=user, schema=schema, fast=fast, usage=own)
        except Exception as exc:
            error = type(exc).__name__
            raise
        finally:
            if usage is not None:
                usage.calls += own.calls
                usage.input_tokens += own.input_tokens
                usage.output_tokens += own.output_tokens
                usage.latency_ms += own.latency_ms
                usage.models |= own.models
            log = LLM_CALLS.get()
            if log is not None:
                log.append({"model": next(iter(own.models), getattr(self.inner, "fast_model" if fast else "model", "?")),
                            "input_tokens": own.input_tokens, "output_tokens": own.output_tokens,
                            "latency_ms": int((time.perf_counter() - start) * 1000),
                            **({"error": error} if error else {})})


class LLMProvider(Protocol):
    name: str

    def structured(
        self, *, system: str, user: str, schema: type[T], fast: bool = False, usage: LLMUsage | None = None
    ) -> T: ...


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model: str, fast_model: str, api_key: str | None = None):
        import anthropic

        self._client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        self.model = model
        self.fast_model = fast_model

    def structured(self, *, system, user, schema, fast=False, usage=None):
        model = self.fast_model if fast else self.model
        start = time.perf_counter()
        response = self._client.messages.parse(
            model=model,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_format=schema,
        )
        if usage is not None:
            usage.calls += 1
            usage.input_tokens += response.usage.input_tokens
            usage.output_tokens += response.usage.output_tokens
            usage.latency_ms += int((time.perf_counter() - start) * 1000)
            usage.models.add(model)
        if response.stop_reason == "refusal":
            raise LLMRefusal(f"{model} declined the request")
        return response.parsed_output


class OpenAIProvider:
    name = "openai"

    def __init__(self, model: str, fast_model: str, api_key: str | None = None):
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key) if api_key else OpenAI()
        self.model = model
        self.fast_model = fast_model

    def structured(self, *, system, user, schema, fast=False, usage=None):
        model = self.fast_model if fast else self.model
        start = time.perf_counter()
        response = self._client.responses.parse(
            model=model,
            instructions=system,
            input=user,
            text_format=schema,
        )
        if usage is not None:
            usage.calls += 1
            if response.usage:
                usage.input_tokens += response.usage.input_tokens
                usage.output_tokens += response.usage.output_tokens
            usage.latency_ms += int((time.perf_counter() - start) * 1000)
            usage.models.add(model)
        if response.output_parsed is None:
            raise LLMRefusal(f"{model} returned no parsable output (refusal or incomplete response)")
        return response.output_parsed


class ChatCompletionsProvider:
    """Any OpenAI-compatible Chat Completions endpoint.

    Used for SubAPI (Arjun's local gateway that runs requests on the signed-in
    Claude Code / Codex CLI subscription). SubAPI implements only
    /v1/chat/completions, rejects max_tokens/temperature, and leaves schema
    enforcement to the CLI, so the output is validated here with Pydantic.
    """

    name = "subapi"

    def __init__(self, model: str, fast_model: str, base_url: str, api_key: str | None = None, timeout: float = 150):
        from openai import OpenAI

        # max_retries=0: SubAPI pauses a provider on usage limits; retry loops only burn allowance.
        self._client = OpenAI(base_url=base_url, api_key=api_key or "local-dev", max_retries=0, timeout=timeout)
        self.model = model
        self.fast_model = fast_model

    def structured(self, *, system, user, schema, fast=False, usage=None):
        model = self.fast_model if fast else self.model
        start = time.perf_counter()
        response = self._client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
            },
        )
        if usage is not None:
            usage.calls += 1
            if response.usage:
                usage.input_tokens += response.usage.prompt_tokens
                usage.output_tokens += response.usage.completion_tokens
            usage.latency_ms += int((time.perf_counter() - start) * 1000)
            usage.models.add(model)
        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise LLMRefusal(f"{model} returned no output")
        try:
            return schema.model_validate_json(content)
        except ValueError as exc:
            raise LLMRefusal(f"{model} output did not match {schema.__name__}: {exc}") from exc


_provider: LLMProvider | None = None


def llm_available() -> bool:
    import os

    s = get_settings()
    if s.llm_provider == "openai":
        return bool(s.openai_api_key or os.environ.get("OPENAI_API_KEY"))
    if s.llm_provider == "subapi":
        return bool(s.openai_base_url)
    if s.llm_provider == "anthropic":
        return bool(s.anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
    return False


def get_llm() -> LLMProvider:
    global _provider
    if _provider is None:
        s = get_settings()
        if s.llm_provider == "openai":
            _provider = OpenAIProvider(s.llm_model, s.llm_fast_model, s.openai_api_key)
        elif s.llm_provider == "subapi":
            _provider = ChatCompletionsProvider(
                s.llm_model, s.llm_fast_model, s.openai_base_url or "http://127.0.0.1:8787/v1", s.subapi_api_key
            )
        elif s.llm_provider == "anthropic":
            _provider = AnthropicProvider(s.llm_model, s.llm_fast_model, s.anthropic_api_key)
        else:
            raise ValueError(f"Unsupported LLM_PROVIDER: {s.llm_provider}")
        _provider = RecordedProvider(_provider)
    return _provider
