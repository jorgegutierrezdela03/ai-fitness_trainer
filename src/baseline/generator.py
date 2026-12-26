"""Baseline generator: profile + request -> local LLM (Ollama) -> validated response.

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


class OllamaUnavailableError(RuntimeError):
    """Ollama could not be reached or returned an HTTP error."""


@dataclass(frozen=True)
class OllamaConfig:
    """Generation settings. The defaults are the frozen Phase 1 baseline (C6 in configs.py)."""

    base_url: str = "http://localhost:11434"
    model: str = "qwen2.5:7b"
    temperature: float = 0.0
    seed: int = 42
    timeout_seconds: float = 300.0
    # Constrained decoding with the response JSON schema. Part of the frozen configuration.
    use_json_schema: bool = True
    # Context window in tokens. None keeps Ollama's default (4096 on the reference machine).
    num_ctx: int | None = 8192
    prompt_version: PromptVersion = "v3"
    # Version of the deterministic safety screen run before the model; None disables it.
    safety_rules: RulesVersion | None = "v2"
    # Training scope version (schemas.scope.SCOPES). The baseline was frozen with Phase 1.
    scope: str = PHASE_1_SCOPE.version

    @classmethod
    def from_env(cls) -> "OllamaConfig":
        defaults = cls()
        return replace(
            defaults,
            base_url=os.getenv("OLLAMA_BASE_URL") or defaults.base_url,
            model=os.getenv("OLLAMA_MODEL") or defaults.model,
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


def build_payload(session_input: SessionGenerationInput, config: OllamaConfig) -> dict[str, Any]:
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
        "options": {"temperature": config.temperature, "seed": config.seed},
    }
    if config.num_ctx is not None:
        payload["options"]["num_ctx"] = config.num_ctx
    if config.use_json_schema:
        payload["format"] = LLM_RESPONSE_ADAPTER.json_schema()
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
    config: OllamaConfig | None = None,
    client: httpx.Client | None = None,
) -> GenerationResult:
    config = config or OllamaConfig.from_env()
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
    http = client or httpx.Client(timeout=config.timeout_seconds)
    started = time.perf_counter()
    try:
        response = http.post(
            f"{config.base_url}/api/chat", json=build_payload(session_input, config)
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise OllamaUnavailableError(f"Ollama request failed: {error}") from error
    finally:
        if client is None:
            http.close()
    latency = time.perf_counter() - started

    raw_output = response.json().get("message", {}).get("content", "")
    try:
        parsed = LLM_RESPONSE_ADAPTER.validate_json(raw_output)
    except ValidationError as error:
        errors = _validation_errors(error, _response_type(raw_output))
        return GenerationResult(raw_output, config.model, latency, None, errors)
    return GenerationResult(raw_output, config.model, latency, parsed)
