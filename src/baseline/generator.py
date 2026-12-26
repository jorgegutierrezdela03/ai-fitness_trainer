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
from schemas.training_plan import ModalityType
from schemas.user_profile import SessionGenerationInput

from . import safety_rules
from .prompt import PromptVersion, render_system_prompt


class OpenRouterUnavailableError(RuntimeError):
    """OpenRouter could not be reached or returned an HTTP error."""


@dataclass(frozen=True)
class OpenRouterConfig:
    base_url: str = "https://openrouter.ai/api/v1"
    model: str = ""
    temperature: float = 0.0
    seed: int = 42
    timeout_seconds: float = 300.0
    # Constrained decoding with the response JSON schema. Part of the frozen configuration.
    use_json_schema: bool = True
    # Kept for candidate configuration compatibility; OpenRouter selects context per model.
    num_ctx: int | None = None
    prompt_version: PromptVersion = "v2"
    # Deterministic screen for unambiguous warning signs before calling the model.
    safety_rules: bool = False

    @classmethod
    def from_env(cls) -> "OpenRouterConfig":
        key = os.getenv("OPENROUTER_API_KEY")
        if not key:
            raise RuntimeError("OPENROUTER_API_KEY is required to call OpenRouter")
        return replace(
            cls(),
            model=os.getenv("OPENROUTER_MODEL") or "",
        )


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

    @property
    def is_valid(self) -> bool:
        return self.response is not None


def build_user_message(session_input: SessionGenerationInput) -> str:
    """Serializes the input without internal identifiers or empty optional fields."""
    return session_input.model_dump_json(exclude_none=True, exclude={"user_profile": {"user_id"}})


def build_payload(session_input: SessionGenerationInput, config: OpenRouterConfig) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": config.model,
        "messages": [
            {"role": "system", "content": render_system_prompt(version=config.prompt_version)},
            {"role": "user", "content": build_user_message(session_input)},
        ],
        "stream": False,
        "temperature": config.temperature,
        "seed": config.seed,
    }
    if config.num_ctx is not None:
        pass
    if config.use_json_schema:
        payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "llm_response", "strict": True, "schema": LLM_RESPONSE_ADAPTER.json_schema()}}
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
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is required to call OpenRouter")
    if config.safety_rules:
        started = time.perf_counter()
        screened = safety_rules.screen(session_input)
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
    http = client or httpx.Client(timeout=config.timeout_seconds)
    started = time.perf_counter()
    try:
        response = http.post(
            f"{config.base_url}/chat/completions", json=build_payload(session_input, config),
            headers={"Authorization": f"Bearer {api_key}"}
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise OpenRouterUnavailableError(f"OpenRouter request failed: {error}") from error
    finally:
        if client is None:
            http.close()
    latency = time.perf_counter() - started

    raw_output = response.json().get("choices", [{}])[0].get("message", {}).get("content", "")
    try:
        parsed = LLM_RESPONSE_ADAPTER.validate_json(raw_output)
    except ValidationError as error:
        errors = _validation_errors(error, _response_type(raw_output))
        return GenerationResult(raw_output, config.model, latency, None, errors)
    return GenerationResult(raw_output, config.model, latency, parsed)
