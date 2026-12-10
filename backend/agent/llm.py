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


TRANSIENT = {"APIConnectionError", "APITimeoutError", "InternalServerError", "ServiceUnavailableError",
             "OverloadedError", "ConnectError", "ReadTimeout"}


def is_transient(exc: Exception) -> bool:
    """A network blip or a 5xx: worth one more try. A 429 is not: SubAPI pauses a provider on usage limits, and
    retrying only burns allowance."""
    status = getattr(exc, "status_code", None)
    return type(exc).__name__ in TRANSIENT or (isinstance(status, int) and status >= 500)


class RecordedProvider:
    """Wraps a provider with the reliability harness. Every attempt is timed and logged to LLM_CALLS.

      1. transient failure (network, timeout, 5xx)  -> wait, then one retry on the same model
      2. unusable output (refusal, no output, output that fails the schema), or the retry failed too
                                                      -> one call on the fallback model
      3. still failing                                -> raise; the node's own fallback takes over (every LLM
                                                         node has a rules-only path, so the run still finishes)

    The fallback model: LLM_FALLBACK_MODEL if set; otherwise a fast (Haiku) call falls back to the main model,
    and a main-model call has no fallback."""

    def __init__(self, inner, fallback_model: str | None = None, backoff_s: float = 2.0):
        self.inner = inner
        self.name = inner.name
        self.fallback_model = fallback_model
        self.backoff_s = backoff_s

    def _fallback_for(self, model: str, fast: bool) -> str | None:
        fb = self.fallback_model or (getattr(self.inner, "model", None) if fast else None)
        return fb if fb and fb != model else None

    def _attempt(self, model, note, *, system, user, schema, usage):
        own = LLMUsage()
        start = time.perf_counter()
        error = None
        try:
            return self.inner.structured(system=system, user=user, schema=schema, model=model, usage=own)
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
                log.append({"model": model, "input_tokens": own.input_tokens, "output_tokens": own.output_tokens,
                            "latency_ms": int((time.perf_counter() - start) * 1000),
                            **({"note": note} if note else {}), **({"error": error} if error else {})})

    def structured(self, *, system, user, schema, fast=False, usage=None):
        model = self.inner.fast_model if fast else self.inner.model
        kw = {"system": system, "user": user, "schema": schema, "usage": usage}
        try:
            return self._attempt(model, None, **kw)
        except Exception as exc:  # noqa: BLE001
            first = exc
        last = first
        if is_transient(first):
            time.sleep(self.backoff_s)
            try:
                return self._attempt(model, f"retry after {type(first).__name__}", **kw)
            except Exception as exc:  # noqa: BLE001
                last = exc
        fallback = self._fallback_for(model, fast)
        if fallback and (isinstance(last, LLMRefusal) or is_transient(last)):
            return self._attempt(fallback, f"fallback from {model} after {type(last).__name__}", **kw)
        raise last


class LLMProvider(Protocol):
    name: str

    def structured(
        self, *, system: str, user: str, schema: type[T], fast: bool = False, usage: LLMUsage | None = None
    ) -> T: ...  # providers also take model=..., which the harness uses for retries and fallbacks


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model: str, fast_model: str, api_key: str | None = None):
        import anthropic

        self._client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        self.model = model
        self.fast_model = fast_model

    def structured(self, *, system, user, schema, fast=False, usage=None, model=None):
        model = model or (self.fast_model if fast else self.model)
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

    def structured(self, *, system, user, schema, fast=False, usage=None, model=None):
        model = model or (self.fast_model if fast else self.model)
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

    def structured(self, *, system, user, schema, fast=False, usage=None, model=None):
        model = model or (self.fast_model if fast else self.model)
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
        _provider = RecordedProvider(_provider, s.llm_fallback_model, s.llm_retry_backoff_s)
    return _provider
