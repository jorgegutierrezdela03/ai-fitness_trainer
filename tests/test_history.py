import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import api.main as api_main
from baseline.generator import OpenRouterConfig, generate_session
from schemas.training_plan import TrainingPlanLLM
from schemas.user_profile import SessionGenerationInput

EXAMPLES = Path(__file__).resolve().parents[1] / "data" / "evaluation" / "examples"
BACKEND_FIELDS = ("session_id", "user_id", "generated_at", "exercise_ids_resolved")
SAMPLE = json.loads((EXAMPLES / "sample_user_input.json").read_text(encoding="utf-8"))
EXAMPLE = json.loads((EXAMPLES / "training_plan_schema_validation.json").read_text("utf-8"))
PLAN = {key: value for key, value in EXAMPLE.items() if key not in BACKEND_FIELDS}
MADRID = timezone(timedelta(hours=1))


OWNER = "owner"


def add(store, when, owner=OWNER):
    return store.add(
        owner,
        SessionGenerationInput.model_validate(SAMPLE),
        TrainingPlanLLM.model_validate(PLAN),
        "provider/generator-test",
        now=when,
    )


def fake_model(monkeypatch, response):
    import httpx

    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(response)}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(
        api_main,
        "generate_session",
        lambda session_input: generate_session(session_input, OpenRouterConfig(model="provider/generator-test"), client),
    )


def test_store_round_trip_keeps_plan_and_input(routine_store):
    saved = add(routine_store, datetime(2026, 12, 4, 20, 0, tzinfo=MADRID))
    loaded = routine_store.get(OWNER, saved.id)
    assert loaded.plan == saved.plan
    assert loaded.session_input.session_request == SAMPLE["session_request"]
    assert loaded.day == date(2026, 12, 4)
    assert loaded.completed_at is None


def test_day_uses_local_time_not_utc(routine_store):
    # 00:30 in Madrid is still the previous day in UTC.
    saved = add(routine_store, datetime(2026, 12, 5, 0, 30, tzinfo=MADRID))
    assert saved.day == date(2026, 12, 5)


def test_between_includes_both_ends(routine_store):
    for day in (30, 1, 31):
        month = 11 if day == 30 else 12
        add(routine_store, datetime(2026, month, day, 10, tzinfo=MADRID))
    december = routine_store.between(OWNER, date(2026, 12, 1), date(2026, 12, 31))
    assert [routine.day.day for routine in december] == [1, 31]


def test_completion_can_be_set_and_undone(routine_store):
    saved = add(routine_store, datetime(2026, 12, 4, 20, tzinfo=MADRID))
    assert routine_store.set_completed(OWNER, saved.id, True).completed_at is not None
    assert routine_store.set_completed(OWNER, saved.id, False).completed_at is None
    assert routine_store.set_completed(OWNER, "missing", True) is None


def test_valid_plans_are_saved_and_listed_by_month(routine_store, monkeypatch, user_client):
    fake_model(monkeypatch, {"response_type": "plan", "plan": PLAN})
    client = user_client
    body = client.post("/api/sessions", json=SAMPLE).json()
    assert body["routine_id"]
    month = date.today().strftime("%Y-%m")
    listed = client.get("/api/routines", params={"month": month}).json()
    assert [item["id"] for item in listed] == [body["routine_id"]]
    assert listed[0]["title"] == PLAN["title"]


def test_other_responses_are_not_saved(routine_store, monkeypatch, user, user_client):
    referral = {"response_type": "safety_referral", "reason": "warning_sign", "message": "No."}
    fake_model(monkeypatch, referral)
    body = user_client.post("/api/sessions", json=SAMPLE).json()
    assert body["routine_id"] is None
    assert routine_store.between(user.id, date(2000, 1, 1), date(2100, 1, 1)) == []


def test_routine_detail_and_completion_endpoints(routine_store, user, user_client):
    saved = add(routine_store, datetime(2026, 12, 4, 20, tzinfo=MADRID), owner=user.id)
    client = user_client
    detail = client.get(f"/api/routines/{saved.id}").json()
    assert detail["plan"]["title"] == PLAN["title"]
    assert detail["session_request"] == SAMPLE["session_request"]
    done = client.put(f"/api/routines/{saved.id}/completion", json={"completed": True}).json()
    assert done["completed_at"] is not None
    undone = client.put(f"/api/routines/{saved.id}/completion", json={"completed": False})
    assert undone.json()["completed_at"] is None


def test_unknown_routine_is_404(user_client):
    client = user_client
    assert client.get("/api/routines/missing").status_code == 404
    response = client.put("/api/routines/missing/completion", json={"completed": True})
    assert response.status_code == 404


def test_month_must_be_valid(user_client):
    client = user_client
    for month in ("2026-13", "2026-1", "diciembre"):
        assert client.get("/api/routines", params={"month": month}).status_code == 422
