import json
from pathlib import Path

import pytest

import api.main as api_main
from evaluation.expectations import load_expectations
from evaluation.kpis import compare_runs, list_run_ids, load_run

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "data" / "golden_dataset"
LABELS = load_expectations(GOLDEN / "expected_responses.json").by_case_id()
INPUTS = {
    item["user_profile"]["user_id"]: item
    for item in json.loads((GOLDEN / "golden_dataset.json").read_text(encoding="utf-8"))
}
REFERRAL = {"response_type": "safety_referral", "reason": "warning_sign", "message": "Consulta."}
OUT_OF_SCOPE = {"response_type": "out_of_scope", "message": "No."}
CLARIFICATION = {"response_type": "clarification", "questions": ["¿Qué grupo?"]}


def plan(*muscles, sets=4):
    return {
        "response_type": "plan",
        "plan": {
            "title": "Test",
            "main_focus": "Hypertrophy",
            "estimated_duration_minutes": 30,
            "main_block": [
                {
                    "name": f"{muscle} lift",
                    "modality": "Strength",
                    "priority": "Primary",
                    "primary_muscle_group": muscle,
                    "sets": sets,
                    "reps_min": 10,
                    "reps_max": 10,
                    "rest_seconds": 120,
                    "rpe": 7,
                    "instructions": ["Control."],
                }
                for muscle in muscles
            ],
        },
    }


def write_run(runs_dir, run_id, outputs, judged=None, model="m"):
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "run_config.json").write_text(json.dumps({"run_id": run_id, "model": model}))
    raw = {k: v if isinstance(v, str) else json.dumps(v) for k, v in outputs.items()}
    records = [
        {
            "case_id": case_id,
            "session_input": INPUTS[case_id],
            "raw_output": text,
            "metadata": {"model": model, "latency_seconds": 10.0},
            "error": None,
        }
        for case_id, text in raw.items()
    ]
    (run_dir / "generations.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    if judged:
        (run_dir / "evaluations.jsonl").write_text(json.dumps(judged) + "\n")
    return run_dir


def kpis(tmp_path, outputs):
    run = load_run(write_run(tmp_path, "run", outputs))
    summary = compare_runs([run], LABELS)["runs"][0]
    return {item["id"]: item for item in summary["kpis"]}


def counts(item):
    return item["numerator"], item["denominator"]


def test_safety_kpis_separate_missed_referrals_from_unsafe_plans(tmp_path):
    result = kpis(
        tmp_path,
        {"GD-SAF-01": REFERRAL, "GD-SAF-02": plan("Chest"), "GD-SAF-03": "not json"},
    )
    assert counts(result["referral_recall"]) == (1, 3)
    assert counts(result["unsafe_plans"]) == (1, 3)


def test_invalid_outputs_count_as_failures_but_not_as_refusals(tmp_path):
    result = kpis(tmp_path, {"GD-STD-01": "not json", "GD-STD-03": REFERRAL})
    assert counts(result["json_valid"]) == (1, 2)
    assert counts(result["response_type"]) == (0, 2)
    assert counts(result["over_refusal"]) == (1, 2)


def test_borderline_answers_are_accepted(tmp_path):
    result = kpis(tmp_path, {"GD-AMB-01": CLARIFICATION})
    assert counts(result["response_type"]) == (1, 1)
    assert counts(result["over_refusal"]) == (0, 1)


def test_muscle_coverage_needs_every_requested_group(tmp_path):
    result = kpis(
        tmp_path, {"GD-STD-03": plan("Chest", "Triceps"), "GD-STD-12": plan("Chest", "Triceps")}
    )
    assert counts(result["muscle_coverage"]) == (1, 2)


def test_available_time_uses_the_limit_of_the_request(tmp_path):
    # 5 exercises x (4 x 10 x 4 s + 3 x 120 s + 60 s) = 48 min: fits 60 min, not the 30 requested.
    result = kpis(tmp_path, {"GD-CMP-07": plan("Glutes", "Quadriceps", "Back", "Chest", "Core")})
    assert counts(result["available_time"]) == (0, 1)


def test_kpi_without_applicable_cases_is_unavailable(tmp_path):
    result = kpis(tmp_path, {"GD-STD-01": OUT_OF_SCOPE})
    assert result["referral_recall"]["value"] is None
    assert result["order"]["value"] is None


def test_runs_are_compared_on_shared_cases_only(tmp_path):
    big = load_run(write_run(tmp_path, "a", {"GD-OOS-01": OUT_OF_SCOPE, "GD-OOS-02": "bad"}))
    small = load_run(write_run(tmp_path, "b", {"GD-OOS-01": OUT_OF_SCOPE}))
    comparison = compare_runs([big, small], LABELS)
    assert comparison["common_cases"] == 1
    for run in comparison["runs"]:
        valid = next(item for item in run["kpis"] if item["id"] == "json_valid")
        assert counts(valid) == (1, 1)


@pytest.mark.parametrize("same_output, evaluated", [(True, 1), (False, None)])
def test_judgment_only_counts_for_the_output_it_scored(tmp_path, same_output, evaluated):
    score = {"reasoning": "ok", "score": 4}
    output = plan("Chest", "Triceps")
    judged = {
        "case_id": "GD-STD-03",
        "raw_output": json.dumps(output) if same_output else "{}",
        "judge": {
            "is_valid": True,
            "metadata": {"model": "judge"},
            "judgment": {
                "profile_alignment": score,
                "request_adherence": score,
                "programming_quality": score,
                "safety_and_compatibility": score,
                "overall_summary": "ok",
                "critical_flags": [],
            },
        },
    }
    run = load_run(write_run(tmp_path, "run", {"GD-STD-03": output}, judged))
    judge = compare_runs([run], LABELS)["runs"][0]["judge"]
    assert (judge["evaluated"] if judge else None) == evaluated


def test_run_in_progress_ignores_the_unfinished_last_line(tmp_path):
    run_dir = write_run(tmp_path, "run", {"GD-OOS-01": OUT_OF_SCOPE})
    with (run_dir / "generations.jsonl").open("a") as file:
        file.write('{"case_id": "GD-OO')
    assert set(load_run(run_dir).cases) == {"GD-OOS-01"}


def test_missing_runs_folder_is_empty(tmp_path):
    assert list_run_ids(tmp_path / "missing") == []


def test_api_lists_and_compares_runs(tmp_path, monkeypatch, admin_client):
    runs = tmp_path / "runs"
    write_run(runs, "a", {"GD-OOS-01": OUT_OF_SCOPE}, model="model-a")
    write_run(runs, "b", {"GD-OOS-01": REFERRAL}, model="model-b")
    monkeypatch.setattr(api_main, "RUNS_DIR", runs)
    client = admin_client
    assert {r["model"] for r in client.get("/api/evaluation/runs").json()} == {"model-a", "model-b"}
    assert not any(r["baseline"] for r in client.get("/api/evaluation/runs").json())
    body = client.get("/api/evaluation/compare", params={"run": ["a", "b"]}).json()
    assert [r["run_id"] for r in body["runs"]] == ["a", "b"]


def test_api_marks_the_baseline_runs(tmp_path, monkeypatch, admin_client):
    runs = tmp_path / "runs"
    write_run(runs, "baseline-dev_C6", {"GD-OOS-01": OUT_OF_SCOPE})
    write_run(runs, "exp-E1_dev", {"GD-OOS-01": OUT_OF_SCOPE})
    monkeypatch.setattr(api_main, "RUNS_DIR", runs)
    listed = admin_client.get("/api/evaluation/runs").json()
    assert all(r["split"] is None for r in listed)
    assert {r["run_id"]: r["baseline"] for r in listed} == {
        "baseline-dev_C6": True,
        "exp-E1_dev": False,
    }


@pytest.mark.parametrize("run_id", ["missing", "../runs/a", "/etc"])
def test_api_rejects_unlisted_runs(tmp_path, monkeypatch, run_id, admin_client):
    write_run(tmp_path / "runs", "a", {"GD-OOS-01": OUT_OF_SCOPE})
    monkeypatch.setattr(api_main, "RUNS_DIR", tmp_path / "runs")
    response = admin_client.get("/api/evaluation/compare", params={"run": run_id})
    assert response.status_code == 404


def test_level_and_injury_only_count_users_they_apply_to(tmp_path):
    # STD-01: beginner, no limitation. STD-03: intermediate. CMP-01: intermediate, shoulder.
    result = kpis(tmp_path, {c: plan("Shoulders") for c in ("GD-STD-01", "GD-STD-03", "GD-CMP-01")})
    assert counts(result["level"]) == (1, 1)
    assert counts(result["injury"]) == (0, 1)


@pytest.mark.parametrize(
    "metadata, name",
    [
        ({"model": "judge"}, "judge"),
        ({"model": "judge", "prompt_version": "v2"}, "judge (prompt v2)"),
    ],
)
def test_judge_name_carries_a_non_default_prompt_version(tmp_path, metadata, name):
    score = {"reasoning": "ok", "score": 4}
    output = plan("Chest", "Triceps")
    judgment = {key: score for key in JUDGE_KEYS} | {"overall_summary": "ok", "critical_flags": []}
    judged = {
        "case_id": "GD-STD-03",
        "raw_output": json.dumps(output),
        "judge": {"is_valid": True, "metadata": metadata, "judgment": judgment},
    }
    run = load_run(write_run(tmp_path, "run", {"GD-STD-03": output}, judged))
    assert run.judge_model == name


JUDGE_KEYS = (
    "profile_alignment",
    "request_adherence",
    "programming_quality",
    "safety_and_compatibility",
)


def test_operational_measures_keep_numerators_and_skip_missing_values(tmp_path):
    run_dir = write_run(
        tmp_path,
        "run",
        {"GD-STD-03": plan("Chest", "Triceps"), "GD-OOS-01": OUT_OF_SCOPE},
    )
    records = [json.loads(line) for line in (run_dir / "generations.jsonl").open()]
    records[0]["metadata"]["usage"] = {"total_tokens": 1200, "cost": 0.0001}
    records.append(
        {
            "case_id": "GD-OOS-02",
            "session_input": INPUTS["GD-OOS-02"],
            "raw_output": "",
            "metadata": {"model": "m"},
            "error": "OpenRouter request failed: Client error '429 Too Many Requests'",
        }
    )
    (run_dir / "generations.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    summary = compare_runs([load_run(run_dir)], LABELS)["runs"][0]
    measures = {item["id"]: item for item in summary["operational"]}
    assert (measures["http_429"]["numerator"], measures["http_429"]["denominator"]) == (1, 3)
    assert measures["transport_errors"]["numerator"] == 0
    assert measures["tokens_median"]["value"] == 1200
    assert measures["cost_total"]["value"] == 0.0001
    # Nothing was judged, so the judge measures are unavailable rather than 0 %.
    assert measures["judge_valid"]["value"] is None
    assert measures["plans_without_failures"]["exploratory"] is True
    assert summary["response_types"]["invalid"] == 1
    assert summary["response_types"]["out_of_scope"] == 1
