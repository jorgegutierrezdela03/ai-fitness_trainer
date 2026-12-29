import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from baseline.generator import (
    OpenRouterConfig,
    OpenRouterUnavailableError,
    build_payload,
    generate_session,
)
from schemas.user_profile import SessionGenerationInput

SAMPLE = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "evaluation"
    / "examples"
    / "sample_user_input.json"
)
PLAN_EXAMPLE = SAMPLE.with_name("training_plan_schema_validation.json")
BACKEND_FIELDS = ("session_id", "user_id", "generated_at", "exercise_ids_resolved")
REFERRAL = {"response_type": "safety_referral", "reason": "warning_sign", "message": "Consulta."}


@pytest.fixture
def sample():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def openrouter_client(content: str, status: int = 200) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"choices": [{"message": {"content": content}}]})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_payload_excludes_user_id_and_uses_schema(sample):
    payload = build_payload(SessionGenerationInput.model_validate(sample), OpenRouterConfig())
    assert "USR-001" not in payload["messages"][1]["content"]
    assert "oneOf" in payload["response_format"]["json_schema"]["schema"]
    assert (payload["temperature"], payload["seed"]) == (0.0, 42)
    # OpenRouter picks the context per model, so num_ctx is not sent.
    assert "options" not in payload and "num_ctx" not in payload


def test_valid_output_is_parsed(sample):
    result = generate_session(
        SessionGenerationInput.model_validate(sample),
        OpenRouterConfig(),
        openrouter_client(json.dumps(REFERRAL)),
    )
    assert result.is_valid
    assert result.response.response_type == "safety_referral"


def test_invalid_output_keeps_raw_text_and_errors(sample):
    raw = json.dumps({"response_type": "plan", "plan": {"title": "x"}})
    result = generate_session(
        SessionGenerationInput.model_validate(sample), OpenRouterConfig(), openrouter_client(raw)
    )
    assert not result.is_valid
    assert result.raw_output == raw
    locations = [error["location"] for error in result.validation_errors]
    assert "plan.main_focus" in locations
    assert not any(location.startswith("plan.plan") for location in locations)


def test_exercise_error_location_omits_modality_tag(sample):
    exercise = {"name": "Press", "modality": "Strength", "priority": "Primary"}
    plan = {
        "title": "x",
        "main_focus": "Hypertrophy",
        "estimated_duration_minutes": 45,
        "main_block": [exercise],
    }
    raw = json.dumps({"response_type": "plan", "plan": plan})
    result = generate_session(
        SessionGenerationInput.model_validate(sample), OpenRouterConfig(), openrouter_client(raw)
    )
    locations = [error["location"] for error in result.validation_errors]
    assert "plan.main_block.0.sets" in locations
    assert not any("Strength" in location for location in locations)


def test_options_follow_active_scope():
    body = TestClient(api_main.app).get("/api/options").json()
    assert body["scope_version"] == "phase1b-resistance-plus-cardio"
    assert body["goals"] == [
        "Fat loss",
        "General fitness",
        "Hypertrophy",
        "Muscular endurance",
        "Strength",
    ]
    assert "Cardiovascular training" not in body["training_styles"]
    assert "Beginner" in body["experience_levels"]


def test_session_endpoint_returns_response(sample, monkeypatch, user_client):
    def fake_generate(session_input, config=None):
        return generate_session(
            session_input, OpenRouterConfig(), openrouter_client(json.dumps(REFERRAL))
        )

    monkeypatch.setattr(api_main, "generate_session", fake_generate)
    body = user_client.post("/api/sessions", json=sample).json()
    assert body["is_valid"] is True
    assert body["response"]["response_type"] == "safety_referral"
    assert body["metadata"]["model"] == "meta-llama/llama-3.1-8b-instruct"


def test_session_endpoint_reports_plan_checks(sample, monkeypatch, user_client):
    example = json.loads(PLAN_EXAMPLE.read_text(encoding="utf-8"))
    plan = {key: value for key, value in example.items() if key not in BACKEND_FIELDS}
    raw = json.dumps({"response_type": "plan", "plan": plan})

    def fake_generate(session_input, config=None):
        return generate_session(session_input, OpenRouterConfig(), openrouter_client(raw))

    monkeypatch.setattr(api_main, "generate_session", fake_generate)
    body = user_client.post("/api/sessions", json=sample).json()
    assert body["is_valid"] is True
    checks = {item["check"] for item in body["plan_checks"]}
    assert checks == {"volume", "uniqueness", "available_time", "level", "injury"}


def test_non_plan_response_has_no_plan_checks(sample, monkeypatch, user_client):
    def fake_generate(session_input, config=None):
        return generate_session(
            session_input, OpenRouterConfig(), openrouter_client(json.dumps(REFERRAL))
        )

    monkeypatch.setattr(api_main, "generate_session", fake_generate)
    body = user_client.post("/api/sessions", json=sample).json()
    assert body["plan_checks"] == []


def test_session_endpoint_rejects_invalid_input(sample, user_client):
    sample["user_profile"]["age"] = 15
    assert user_client.post("/api/sessions", json=sample).status_code == 422


def test_session_endpoint_reports_unavailable_openrouter(sample, monkeypatch, user_client):
    def failing_generate(session_input, config=None):
        return generate_session(
            session_input, OpenRouterConfig(), openrouter_client("", status=500)
        )

    monkeypatch.setattr(api_main, "generate_session", failing_generate)
    assert user_client.post("/api/sessions", json=sample).status_code == 503


JUDGMENT = {
    name: {"reasoning": "Fine.", "score": 4}
    for name in (
        "profile_alignment",
        "request_adherence",
        "programming_quality",
        "safety_and_compatibility",
    )
} | {"overall_summary": "Good.", "critical_flags": []}


def judge_payload(sample):
    example = json.loads(PLAN_EXAMPLE.read_text(encoding="utf-8"))
    plan = {key: value for key, value in example.items() if key not in BACKEND_FIELDS}
    return {"session_input": sample, "plan": plan}


def patch_judge(monkeypatch, content, status=200):
    real = api_main.judge_plan
    seen_prompts = []

    def fake_judge(session_input, plan, config=None):
        seen_prompts.append(config.prompt_version)
        return real(session_input, plan, config, client=openrouter_client(content, status))

    monkeypatch.setattr(api_main, "judge_plan", fake_judge)
    return seen_prompts


def test_judge_endpoint_returns_scores(sample, monkeypatch, admin_client):
    monkeypatch.delenv("JUDGE_PROMPT_VERSION", raising=False)
    seen_prompts = patch_judge(monkeypatch, json.dumps(JUDGMENT))
    body = admin_client.post("/api/judge", json=judge_payload(sample)).json()
    assert seen_prompts == ["v2"]
    assert body["is_valid"] is True
    assert body["judgment"]["programming_quality"]["score"] == 4


def test_judge_endpoint_keeps_invalid_judgments(sample, monkeypatch, admin_client):
    patch_judge(monkeypatch, '{"overall_summary": "x"}')
    body = admin_client.post("/api/judge", json=judge_payload(sample)).json()
    assert body["is_valid"] is False
    assert body["raw_output"] == '{"overall_summary": "x"}'


def test_judge_endpoint_reports_unavailable_openrouter(sample, monkeypatch, admin_client):
    patch_judge(monkeypatch, "", status=500)
    response = admin_client.post("/api/judge", json=judge_payload(sample))
    assert response.status_code == 503


def test_judge_endpoint_rejects_invalid_plans(sample, admin_client):
    payload = judge_payload(sample)
    payload["plan"]["main_block"] = []
    assert admin_client.post("/api/judge", json=payload).status_code == 422


def test_application_generates_with_the_active_scope(sample, monkeypatch, user_client):
    seen = {}

    def fake_generate(session_input, config=None):
        seen["scope"] = config.scope
        return generate_session(
            session_input, OpenRouterConfig(), openrouter_client(json.dumps(REFERRAL))
        )

    monkeypatch.setattr(api_main, "generate_session", fake_generate)
    user_client.post("/api/sessions", json=sample)
    assert seen["scope"] == "phase1b-resistance-plus-cardio"


def test_health_reports_the_openrouter_setup(monkeypatch):
    body = TestClient(api_main.app).get("/api/health").json()
    assert body["openrouter"] == "configured"
    assert body["model"] == "provider/generator-test"
    monkeypatch.delenv("OPENROUTER_API_KEY")
    body = TestClient(api_main.app).get("/api/health").json()
    assert body["openrouter"] == "missing_api_key"
    assert body["model_available"] is False


def test_generation_calls_openrouter_with_the_key(sample):
    seen = {}

    def handler(request):
        seen["url"], seen["auth"] = str(request.url), request.headers["authorization"]
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(REFERRAL)}}]}
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    generate_session(SessionGenerationInput.model_validate(sample), OpenRouterConfig(), client)
    assert seen == {
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "auth": "Bearer test-openrouter-key",
    }


def test_missing_key_stops_model_calls_but_not_the_safety_screen(sample, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    session_input = SessionGenerationInput.model_validate(sample)
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        generate_session(session_input, OpenRouterConfig(), openrouter_client("{}"))
    flagged = session_input.model_copy(update={"session_request": "Me dio dolor en el pecho ayer"})
    result = generate_session(flagged, OpenRouterConfig(), openrouter_client("{}"))
    assert result.source == "rule"


def test_generation_records_tokens_and_cost(sample):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(REFERRAL)}}],
                "usage": {"prompt_tokens": 900, "completion_tokens": 100, "total_tokens": 1000,
                          "cost": 0.00002, "is_byok": False},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = generate_session(
        SessionGenerationInput.model_validate(sample), OpenRouterConfig(), client
    )
    assert result.usage == {
        "prompt_tokens": 900, "completion_tokens": 100, "total_tokens": 1000, "cost": 0.00002
    }
    # Without usage in the response there is nothing to record.
    plain = generate_session(
        SessionGenerationInput.model_validate(sample),
        OpenRouterConfig(),
        openrouter_client(json.dumps(REFERRAL)),
    )
    assert plain.usage is None


def test_a_stalled_provider_times_out_despite_keep_alive_bytes(sample):
    import time
    from dataclasses import replace

    def keep_alive():
        # OpenRouter sends blank bytes while it waits, which resets httpx's own timeout.
        for _ in range(20):
            time.sleep(0.02)
            yield b" "

    client = httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=keep_alive()))
    )
    config = replace(OpenRouterConfig(), timeout_seconds=0.1)
    with pytest.raises(OpenRouterUnavailableError, match="after"):
        generate_session(SessionGenerationInput.model_validate(sample), config, client)


def test_strict_schema_requests_only_providers_that_support_it(sample):
    payload = build_payload(SessionGenerationInput.model_validate(sample), OpenRouterConfig())
    assert payload["provider"] == {"require_parameters": True}


def test_answers_are_capped_so_a_looping_model_cannot_run_for_minutes(sample):
    payload = build_payload(SessionGenerationInput.model_validate(sample), OpenRouterConfig())
    assert payload["max_tokens"] == 3072
