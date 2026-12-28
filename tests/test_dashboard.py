"""Dashboard after the Phase 1B and OpenRouter merge: scope, label blocks, official KPIs."""

import pytest

pytest.importorskip("streamlit")

from dashboard.loaders import _experiment_key, load_expected, load_runs  # noqa: E402
from dashboard.official import official_kpis, shared_case_ids  # noqa: E402


def test_experiment_key_separates_provider_and_scope():
    base = {"experiment_name": "E", "model": "m"}
    keys = {
        _experiment_key(base, "r"),
        _experiment_key({**base, "provider": "openrouter"}, "r"),
        _experiment_key({**base, "scope": "phase1b-resistance-plus-cardio"}, "r"),
    }
    assert len(keys) == 3
    # Runs without provider or scope are the legacy Ollama, Phase 1 runs.
    assert _experiment_key(base, "r") == _experiment_key(
        {**base, "provider": "ollama", "scope": "phase1-strength-hypertrophy"}, "r"
    )


def test_expected_labels_cover_every_block():
    expected, warnings = load_expected()
    assert not warnings
    assert any(case_id.endswith("-01") for case_id in expected["cases"])
    assert any(int(case_id.rsplit("-", 1)[1]) >= 100 for case_id in expected["cases"])


def test_official_kpis_match_the_shared_cases():
    runs, _ = load_runs("data/evaluation/runs")
    by_name = {run["folder_name"]: run for run in runs}
    if not {"baseline-dev-1b_C6", "exp-E1_dev-1b"} <= set(by_name):
        pytest.skip("local runs not available")
    left, right = by_name["baseline-dev-1b_C6"], by_name["exp-E1_dev-1b"]
    shared = shared_case_ids([left], [right])
    official, warnings = official_kpis((left["path"],), shared)
    assert not warnings
    assert official is not None and official["cases"] == len(shared)
    assert {item["id"] for item in official["kpis"]} >= {"referral_recall", "scope"}


def test_judge_prompt_version_is_part_of_the_judge_name():
    from dashboard.loaders import _judge_name

    assert _judge_name({"model": "j"}) == "j"
    assert _judge_name({"model": "j", "prompt_version": "v2"}) == "j (prompt v2)"
