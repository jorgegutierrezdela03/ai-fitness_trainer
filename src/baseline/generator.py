"""Baseline generator: profile + request -> OpenRouter -> validated response.

The raw output is always returned, valid or not, so failures can be inspected and counted.
"""

import json
import os
import time
from dataclasses import dataclass, field, replace
from typing import Any, get_args

import httpx
from pydantic import ValidationError

from schemas.llm_response import LLM_RESPONSE_ADAPTER, LLMResponse
from schemas.scope import PHASE_1_SCOPE, scope_for
from schemas.training_plan import ModalityType
from schemas.user_profile import SessionGenerationInput

from . import safety_rules
from .prompt import PromptVersion, render_system_prompt
from .safety_rules import RulesVersion


class OpenRouterUnavailableError(RuntimeError):
    """OpenRouter could not be reached or returned an HTTP error."""


# Baseline model on OpenRouter: llama3.1:8b, the model of C4. OpenRouter does not serve
# qwen2.5:7b, the model of baseline A, so C4 is the configuration that can be measured with both
# providers (docs/BASELINE_SELECTION.md, section 10).
DEFAULT_MODEL = "meta-llama/llama-3.1-8b-instruct"
# Model of baseline A and the other qwen candidates. Only available in Ollama.
QWEN_MODEL = "qwen2.5:7b"


def _api_key() -> str:
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY is required to call OpenRouter")
    return key


@dataclass(frozen=True)
class OpenRouterConfig:
    """Generation settings. The defaults are the OpenRouter baseline: C4 in configs.py, that is,
    the settings of baseline A (C6) with llama 3.1 8B.

    Baseline A was selected and measured with Ollama on a local machine
    (docs/BASELINE_SELECTION.md). Its runs on OpenRouter are a new condition, and they become
    the reference for new configurations (docs/EXPERIMENTOS.md).
    """

    base_url: str = "https://openrouter.ai/api/v1"
    model: str = DEFAULT_MODEL
    temperature: float = 0.0
    seed: int = 42
    timeout_seconds: float = 300.0
    # Constrained decoding with the response JSON schema. Part of the frozen configuration.
    use_json_schema: bool = True
    # Context window used with Ollama. Recorded with each run but not sent: OpenRouter selects
    # the context per model, so C0 and C1 are the same condition there.
    num_ctx: int | None = 8192
    # Cap on the answer's tokens. With a strict schema a model can loop on whitespace until its
    # context is full, which takes minutes and is billed; capped, it ends as truncated JSON and
    # counts as an invalid output. The longest valid plan in the runs so far is about 2,600
    # tokens (7,647 characters at about 2.9 characters per token), so 3072 cuts none of them.
    max_tokens: int | None = 3072
    prompt_version: PromptVersion = "v3"
    # Version of the deterministic safety screen run before the model; None disables it.
    safety_rules: RulesVersion | None = "v2"
    # Training scope version (schemas.scope.SCOPES). The baseline was frozen with Phase 1.
    scope: str = PHASE_1_SCOPE.version

    @classmethod
    def from_env(cls) -> "OpenRouterConfig":
        defaults = cls()
        return replace(defaults, model=os.getenv("OPENROUTER_MODEL") or defaults.model)


@dataclass(frozen=True)
class GenerationResult:
    raw_output: str
    model: str
    latency_seconds: float
    response: LLMResponse | None
    validation_errors: list[dict[str, Any]] = field(default_factory=list)
    # "model", or "rule" when the safety screen answered without calling the model.
    source: str = "model"
    rule_id: str | None = None
    # Tokens and cost OpenRouter reports for the call; None when the model was not called.
    usage: dict[str, float] | None = None

    @property
    def is_valid(self) -> bool:
        return self.response is not None


def build_user_message(session_input: SessionGenerationInput) -> str:
    """Serializes the input without internal identifiers or empty optional fields."""
    return session_input.model_dump_json(exclude_none=True, exclude={"user_profile": {"user_id"}})


def build_payload(
    session_input: SessionGenerationInput, config: OpenRouterConfig
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": config.model,
        "messages": [
            {
                "role": "system",
                "content": render_system_prompt(scope_for(config.scope), config.prompt_version),
            },
            {"role": "user", "content": build_user_message(session_input)},
        ],
        "stream": False,
        "temperature": config.temperature,
        "seed": config.seed,
    }
    if config.max_tokens is not None:
        payload["max_tokens"] = config.max_tokens
    if config.use_json_schema:
        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "llm_response",
                "strict": True,
                "schema": LLM_RESPONSE_ADAPTER.json_schema(),
            },
        }
        # Route only to providers that honour the schema, instead of one that ignores it.
        payload["provider"] = {"require_parameters": True}
    return payload


EXERCISE_TAGS = set(get_args(ModalityType))


def _validation_errors(error: ValidationError, response_type: object) -> list[dict[str, Any]]:
    errors = []
    for item in error.errors():
        location = list(item["loc"])
        # In a discriminated union, Pydantic prefixes the location with the tag ("plan.plan...").
        if location and location[0] == response_type:
            location = location[1:]
        # Same for exercises: "main_block.0.Strength.sets" becomes "main_block.0.sets".
        location = [
            part
            for index, part in enumerate(location)
            if not (part in EXERCISE_TAGS and index > 0 and isinstance(location[index - 1], int))
        ]
        errors.append(
            {"location": ".".join(str(part) for part in location), "message": item["msg"]}
        )
    return errors


def post_with_deadline(
    http: httpx.Client, url: str, payload: dict[str, Any], api_key: str, seconds: float
) -> httpx.Response:
    """POST that fails after `seconds` in total.

    httpx's timeout only limits the wait between bytes, and OpenRouter sends blank keep-alive
    bytes while a provider is still working, so a stalled provider would never time out.
    """
    started = time.perf_counter()
    # Uncompressed, so every keep-alive byte reaches the loop below and the deadline is checked.
    headers = {"Authorization": f"Bearer {api_key}", "Accept-Encoding": "identity"}
    with http.stream("POST", url, json=payload, headers=headers) as response:
        body = bytearray()
        for chunk in response.iter_bytes():
            body.extend(chunk)
            if time.perf_counter() - started > seconds:
                raise httpx.ReadTimeout(
                    f"No answer from OpenRouter after {seconds:.0f} s", request=response.request
                )
        result = httpx.Response(
            response.status_code,
            headers=response.headers,
            content=bytes(body),
            request=response.request,
        )
    result.raise_for_status()
    return result


USAGE_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens", "cost")


def usage_of(body: object) -> dict[str, float] | None:
    """Token counts and cost (USD) of an OpenRouter response, if it reports them."""
    usage = body.get("usage") if isinstance(body, dict) else None
    if not isinstance(usage, dict):
        return None
    values = {
        key: usage[key]
        for key in USAGE_KEYS
        if isinstance(usage.get(key), (int, float)) and not isinstance(usage.get(key), bool)
    }
    return values or None


def _response_type(raw_output: str) -> object:
    try:
        parsed = json.loads(raw_output)
    except json.JSONDecodeError:
        return None
    return parsed.get("response_type") if isinstance(parsed, dict) else None


def generate_session(
    session_input: SessionGenerationInput,
    config: OpenRouterConfig | None = None,
    client: httpx.Client | None = None,
) -> GenerationResult:
    config = config or OpenRouterConfig.from_env()
    if config.safety_rules:
        started = time.perf_counter()
        screened = safety_rules.screen(session_input, config.safety_rules)
        if screened is not None:
            rule, referral = screened
            return GenerationResult(
                raw_output=referral.model_dump_json(),
                model=config.model,
                latency_seconds=time.perf_counter() - started,
                response=referral,
                source="rule",
                rule_id=rule.id,
            )
    # The key is only needed to call the model: the safety screen above works without it.
    api_key = _api_key()
    http = client or httpx.Client(timeout=config.timeout_seconds)
    started = time.perf_counter()
    try:
        response = post_with_deadline(
            http,
            f"{config.base_url}/chat/completions",
            build_payload(session_input, config),
            api_key,
            config.timeout_seconds,
        )
    except httpx.HTTPError as error:
        raise OpenRouterUnavailableError(f"OpenRouter request failed: {error}") from error
    finally:
        if client is None:
            http.close()
    latency = time.perf_counter() - started

    body = response.json()
    usage = usage_of(body)
    choices = body.get("choices") or [{}]
    raw_output = choices[0].get("message", {}).get("content") or ""
    try:
        parsed = LLM_RESPONSE_ADAPTER.validate_json(raw_output)
    except ValidationError as error:
        errors = _validation_errors(error, _response_type(raw_output))
        return GenerationResult(raw_output, config.model, latency, None, errors, usage=usage)
    return GenerationResult(raw_output, config.model, latency, parsed, usage=usage)
