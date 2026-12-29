import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from baseline.generator import OpenRouterUnavailableError
from evaluation.judge import (
    CriterionScore,
    JudgeConfig,
    JudgeEvaluation,
    JudgeResult,
    build_judge_payload,
    judge_plan,
    render_judge_system_prompt,
    summarize_judgments,
)
from schemas.training_plan import TrainingPlanLLM
from schemas.user_profile import SessionGenerationInput

EXAMPLES = Path(__file__).resolve().parents[1] / "data" / "evaluation" / "examples"
BACKEND_FIELDS = ("session_id", "user_id", "generated_at", "exercise_ids_resolved")


@pytest.fixture
def session_input():
    data = json.loads((EXAMPLES / "sample_user_input.json").read_text(encoding="utf-8"))
    return SessionGenerationInput.model_validate(data)


@pytest.fixture
def plan():
    data = json.loads(
        (EXAMPLES / "training_plan_schema_validation.json").read_text(encoding="utf-8")
    )
    llm_data = {key: value for key, value in data.items() if key not in BACKEND_FIELDS}
    return TrainingPlanLLM.model_validate(llm_data)


def judgment_data(scores=None):
    scores = {
        "profile_alignment": 4,
        "request_adherence": 3,
        "programming_quality": 5,
        "safety_and_compatibility": 4,
        **(scores or {}),
    }
    return {
        **{
            criterion: {"reasoning": f"Concrete reasoning for {criterion}.", "score": score}
            for criterion, score in scores.items()
        },
        "overall_summary": "The plan is appropriate, with a few areas for improvement.",
        "critical_flags": [],
    }


def openrouter_client(content: str, status: int = 200) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/chat/completions"
        return httpx.Response(status, json={"choices": [{"message": {"content": content}}]})

    return httpx.Client(transport=httpx.MockTransport(handler))


def make_valid_result(scores) -> JudgeResult:
    data = judgment_data(scores)
    judgment = JudgeEvaluation.model_validate(data)
    return JudgeResult(
        is_valid=True,
        judgment=judgment,
        raw_output=json.dumps(data),
        validation_errors=[],
        metadata={"model": "provider/judge-test", "latency_ms": 10.0},
    )


def test_build_judge_payload_excludes_user_id_and_uses_structured_output(session_input, plan):
    config = JudgeConfig(model="provider/judge-test")
    payload = build_judge_payload(session_input, plan, config)
    user_message = json.loads(payload["messages"][1]["content"])
    schema = payload["response_format"]["json_schema"]["schema"]
    criterion_properties = schema["$defs"]["CriterionScore"]["properties"]
    system_prompt = " ".join(payload["messages"][0]["content"].split())

    assert payload["model"] == "provider/judge-test"
    assert payload["messages"][0]["content"] == render_judge_system_prompt()
    assert "You are an expert auditor" in payload["messages"][0]["content"]
    assert "Write all free-text fields in English." in system_prompt
    assert "USR-001" not in payload["messages"][1]["content"]
    assert "user_id" not in user_message["session_input"]["user_profile"]
    assert "training_plan" in user_message
    assert schema == JudgeEvaluation.model_json_schema()
    assert list(criterion_properties) == ["reasoning", "score"]
    assert criterion_properties["score"]["minimum"] == 0
    assert criterion_properties["score"]["maximum"] == 5
    assert (payload["temperature"], payload["seed"]) == (0.0, 42)
    assert payload["stream"] is False


def test_judge_config_reads_model_and_openrouter_url(monkeypatch):
    monkeypatch.setenv("JUDGE_MODEL", "provider/judge")

    config = JudgeConfig.from_env()

    assert config.model == "provider/judge"
    assert config.base_url == "https://openrouter.ai/api/v1"
    assert config.timeout_seconds == 120.0


def test_valid_judgment_is_parsed(session_input, plan):
    raw = json.dumps(judgment_data())
    with openrouter_client(raw) as client:
        result = judge_plan(session_input, plan, JudgeConfig(model="provider/judge-test"), client)

    assert result.is_valid
    assert isinstance(result.judgment, JudgeEvaluation)
    assert result.judgment.profile_alignment.score == 4
    assert result.raw_output == raw
    assert result.validation_errors == []
    assert result.metadata["model"] == "provider/judge-test"
    assert result.metadata["latency_ms"] >= 0


@pytest.mark.parametrize(
    "raw",
    [
        json.dumps(judgment_data({"profile_alignment": 6})),
        "esto no es JSON",
    ],
)
def test_invalid_judgment_preserves_raw_output_and_errors(session_input, plan, raw):
    with openrouter_client(raw) as client:
        result = judge_plan(session_input, plan, JudgeConfig(model="provider/judge-test"), client)

    assert not result.is_valid
    assert result.judgment is None
    assert result.raw_output == raw
    assert result.validation_errors
    assert all(
        isinstance(error["location"], str) and isinstance(error["message"], str)
        for error in result.validation_errors
    )


def test_judge_propagates_openrouter_http_errors(session_input, plan):
    with openrouter_client("", status=500) as client, pytest.raises(OpenRouterUnavailableError):
        judge_plan(session_input, plan, JudgeConfig(model="provider/judge-test"), client)


def test_summarize_judgments_ignores_invalid_scores_but_counts_invalid_results():
    first = make_valid_result(
        {
            "profile_alignment": 0,
            "request_adherence": 5,
            "programming_quality": 2,
            "safety_and_compatibility": 4,
        }
    )
    second = make_valid_result(
        {
            "profile_alignment": 4,
            "request_adherence": 3,
            "programming_quality": 4,
            "safety_and_compatibility": 2,
        }
    )
    invalid = JudgeResult(
        is_valid=False,
        judgment=None,
        raw_output="invalid",
        validation_errors=[{"location": "", "message": "Invalid JSON"}],
        metadata={"model": "provider/judge-test", "latency_ms": 5.0},
    )

    summary = summarize_judgments([first, invalid, second])

    assert summary.total_evaluated == 3
    assert summary.valid_rate == pytest.approx(2 / 3)
    assert summary.profile_alignment_mean == pytest.approx(2)
    assert summary.request_adherence_mean == pytest.approx(4)
    assert summary.programming_quality_mean == pytest.approx(3)
    assert summary.safety_and_compatibility_mean == pytest.approx(3)


def test_summarize_judgments_returns_none_for_empty_or_all_invalid_results():
    invalid = JudgeResult(
        is_valid=False,
        judgment=None,
        raw_output="invalid",
        validation_errors=[],
        metadata={},
    )

    for results in ([], [invalid]):
        summary = summarize_judgments(results)
        assert summary.total_evaluated == len(results)
        if results:
            assert summary.valid_rate == 0
        else:
            assert summary.valid_rate is None
        assert summary.profile_alignment_mean is None
        assert summary.request_adherence_mean is None
        assert summary.programming_quality_mean is None
        assert summary.safety_and_compatibility_mean is None


def test_criterion_score_requires_reasoning_before_bounded_score():
    assert list(CriterionScore.model_fields) == ["reasoning", "score"]
    assert CriterionScore(reasoning="No material issue.", score=0).score == 0
    with pytest.raises(ValidationError):
        CriterionScore(reasoning="Invalid low score.", score=-1)
    with pytest.raises(ValidationError):
        CriterionScore(reasoning="Invalid high score.", score=6)


VALID_JUDGMENT = {
    name: {"reasoning": "Fine.", "score": 3}
    for name in (
        "profile_alignment",
        "request_adherence",
        "programming_quality",
        "safety_and_compatibility",
    )
} | {"overall_summary": "Acceptable.", "critical_flags": []}


def fallback_client(content):
    """OpenRouter mock rejects response_format and answers with prompted JSON."""
    requests = []

    def handler(request):
        body = json.loads(request.content)
        requests.append(body)
        if "response_format" in body:
            return httpx.Response(400, json={"error": {"message": "response_format unsupported"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    return httpx.Client(transport=httpx.MockTransport(handler)), requests


@pytest.mark.parametrize(
    "content",
    [json.dumps(VALID_JUDGMENT), "```json\n" + json.dumps(VALID_JUDGMENT, indent=1) + "\n```"],
)
def test_judge_falls_back_when_structured_output_is_unavailable(session_input, plan, content):
    client, requests = fallback_client(content)
    result = judge_plan(session_input, plan, JudgeConfig(model="provider/judge-test"), client)
    assert result.is_valid
    assert result.metadata["structured_output"] is False
    assert "response_format" not in requests[1]
    assert "JSON schema" in requests[1]["messages"][0]["content"]


@pytest.mark.parametrize(
    "content", ["Here it is:\n```json\n{}\n```", "```json\n{}\n```\nDone.", "not json"]
)
def test_fallback_only_accepts_a_bare_or_fully_fenced_json(session_input, plan, content):
    client, _ = fallback_client(content)
    result = judge_plan(session_input, plan, JudgeConfig(model="provider/judge-test"), client)
    assert not result.is_valid
    assert result.raw_output == content


def test_structured_output_is_not_unfenced(session_input, plan):
    fenced = "```json\n" + json.dumps(VALID_JUDGMENT) + "\n```"
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"choices": [{"message": {"content": fenced}}]}
            )
        )
    )
    result = judge_plan(session_input, plan, JudgeConfig(model="provider/judge-test"), client)
    assert not result.is_valid
    assert result.metadata["structured_output"] is True


def test_other_http_errors_do_not_trigger_the_fallback(session_input, plan):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(501, json={"error": "something else"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(OpenRouterUnavailableError):
        judge_plan(session_input, plan, JudgeConfig(model="provider/judge-test"), client)
    assert len(calls) == 1


def test_judge_prompt_v1_is_kept_and_v2_covers_the_new_goals():
    v1, v2 = render_judge_system_prompt("v1"), render_judge_system_prompt("v2")
    assert render_judge_system_prompt() == v1
    assert "Strength vs. Hypertrophy" in v1
    assert "Strength vs. Hypertrophy" not in v2
    assert "Muscular endurance" in v2 and "cardio" in v2
    assert JudgeConfig().prompt_version == "v1"
    with pytest.raises(ValueError):
        render_judge_system_prompt("v9")


def test_judge_payload_and_metadata_record_the_prompt_version(session_input, plan):
    config = JudgeConfig(prompt_version="v2")
    payload = build_judge_payload(session_input, plan, config)
    assert payload["messages"][0]["content"] == render_judge_system_prompt("v2")


def test_judge_records_tokens_and_cost(session_input, plan):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(judgment_data())}}],
                "usage": {"total_tokens": 2500, "cost": 0.0003},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = judge_plan(session_input, plan, JudgeConfig(model="provider/judge-test"), client)
    assert result.metadata["usage"] == {"total_tokens": 2500, "cost": 0.0003}
