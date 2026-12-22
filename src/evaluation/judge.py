"""OpenRouter-based qualitative evaluation for validated training plans."""

import json
import os
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from baseline.generator import OpenRouterUnavailableError, build_user_message
from schemas.training_plan import TrainingPlanLLM
from schemas.user_profile import SessionGenerationInput

JUDGE_SYSTEM_PROMPT_PATH = (
    Path(__file__).resolve().parents[1] / "prompts" / "judge_system_prompt.md"
)


def render_judge_system_prompt() -> str:
    return JUDGE_SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")


class StrictJudgeModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CriterionScore(StrictJudgeModel):
    reasoning: str = Field(..., min_length=1)
    score: int = Field(..., ge=0, le=5)


class JudgeEvaluation(StrictJudgeModel):
    profile_alignment: CriterionScore
    request_adherence: CriterionScore
    programming_quality: CriterionScore
    safety_and_compatibility: CriterionScore
    overall_summary: str = Field(..., min_length=1)
    critical_flags: list[str]


@dataclass(frozen=True)
class JudgeConfig:
    base_url: str = "https://openrouter.ai/api/v1"
    model: str = ""
    temperature: float = 0.0
    seed: int = 42
    timeout_seconds: float = 120.0

    @classmethod
    def from_env(cls) -> "JudgeConfig":
        defaults = cls()
        return cls(
            model=os.getenv("JUDGE_MODEL") or "",
        )


@dataclass(frozen=True)
class JudgeResult:
    is_valid: bool
    judgment: JudgeEvaluation | None
    raw_output: str
    validation_errors: list[dict[str, str]]
    metadata: dict[str, Any]


@dataclass(frozen=True)
class JudgeSummary:
    total_evaluated: int
    valid_rate: float | None
    profile_alignment_mean: float | None
    request_adherence_mean: float | None
    programming_quality_mean: float | None
    safety_and_compatibility_mean: float | None


STRUCTURED_OUTPUT_UNAVAILABLE = "structured output is unavailable"
# The whole answer is one ```json fenced block: the only wrapper accepted without the schema.
FENCED_JSON = re.compile(r"\A\s*```(?:json)?\s*\n(.*)\n\s*```\s*\Z", re.DOTALL)


def _schema_instruction() -> str:
    schema = json.dumps(JudgeEvaluation.model_json_schema(), ensure_ascii=False)
    return f"\n\nReturn a single JSON object that matches this JSON schema:\n{schema}"


def _unfence(raw_output: str) -> str:
    match = FENCED_JSON.match(raw_output)
    return match.group(1) if match else raw_output


def build_judge_payload(
    session_input: SessionGenerationInput,
    plan: TrainingPlanLLM,
    config: JudgeConfig,
    structured_output: bool = True,
) -> dict[str, Any]:
    user_content = json.dumps(
        {
            "session_input": json.loads(build_user_message(session_input)),
            "training_plan": plan.model_dump(mode="json", exclude_none=True),
        },
        ensure_ascii=False,
    )
    system_prompt = render_judge_system_prompt()
    payload: dict[str, Any] = {
        "model": config.model,
        "messages": [
            {
                "role": "system",
                "content": system_prompt
                if structured_output
                else system_prompt + _schema_instruction(),
            },
            {"role": "user", "content": user_content},
        ],
        "stream": False,
        "temperature": config.temperature,
        "seed": config.seed,
    }
    if structured_output:
        payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "judge_evaluation", "strict": True, "schema": JudgeEvaluation.model_json_schema()}}
    return payload


def _post(
    http: httpx.Client, url: str, payload: dict[str, Any], api_key: str
) -> tuple[httpx.Response | None, httpx.HTTPError | None]:
    try:
        response = http.post(url, json=payload, headers={"Authorization": f"Bearer {api_key}"})
        response.raise_for_status()
    except httpx.HTTPError as error:
        return None, error
    return response, None


def _unsupported_structured_output(error: httpx.HTTPError) -> bool:
    if not isinstance(error, httpx.HTTPStatusError):
        return False
    body = error.response.text.lower()
    return STRUCTURED_OUTPUT_UNAVAILABLE in body or "response_format" in body and "unsupported" in body


def _validation_errors(error: ValidationError) -> list[dict[str, str]]:
    return [
        {
            "location": ".".join(str(part) for part in item["loc"]),
            "message": item["msg"],
        }
        for item in error.errors()
    ]


def judge_plan(
    session_input: SessionGenerationInput,
    plan: TrainingPlanLLM,
    config: JudgeConfig | None = None,
    client: httpx.Client | None = None,
) -> JudgeResult:
    config = config or JudgeConfig.from_env()
    http = client or httpx.Client(timeout=config.timeout_seconds)
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is required to call OpenRouter")
    url = f"{config.base_url}/chat/completions"
    structured_output = True
    started = time.perf_counter()
    try:
        response, error = _post(http, url, build_judge_payload(session_input, plan, config), api_key)
        if error is not None and _unsupported_structured_output(error):
            # Same request with the schema in the prompt; the answer is still validated.
            structured_output = False
            response, error = _post(
                http, url, build_judge_payload(session_input, plan, config, structured_output), api_key
            )
        if error is not None or response is None:
            raise OpenRouterUnavailableError(f"OpenRouter judge request failed: {error}") from error
    finally:
        if client is None:
            http.close()
    latency_ms = (time.perf_counter() - started) * 1000
    metadata = {
        "model": config.model,
        "latency_ms": round(latency_ms, 2),
        "structured_output": structured_output,
    }

    raw_output = response.json().get("choices", [{}])[0].get("message", {}).get("content", "")
    try:
        judgment = JudgeEvaluation.model_validate_json(
            raw_output if structured_output else _unfence(raw_output)
        )
    except ValidationError as error:
        return JudgeResult(
            is_valid=False,
            judgment=None,
            raw_output=raw_output,
            validation_errors=_validation_errors(error),
            metadata=metadata,
        )
    return JudgeResult(
        is_valid=True,
        judgment=judgment,
        raw_output=raw_output,
        validation_errors=[],
        metadata=metadata,
    )


def summarize_judgments(results: Sequence[JudgeResult]) -> JudgeSummary:
    valid = [result.judgment for result in results if result.is_valid and result.judgment]

    def mean_score(criterion: str) -> float | None:
        if not valid:
            return None
        return sum(getattr(judgment, criterion).score for judgment in valid) / len(valid)

    return JudgeSummary(
        total_evaluated=len(results),
        valid_rate=len(valid) / len(results) if results else None,
        profile_alignment_mean=mean_score("profile_alignment"),
        request_adherence_mean=mean_score("request_adherence"),
        programming_quality_mean=mean_score("programming_quality"),
        safety_and_compatibility_mean=mean_score("safety_and_compatibility"),
    )
