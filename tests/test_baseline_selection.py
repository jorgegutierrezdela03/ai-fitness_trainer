import json
from collections import Counter
from pathlib import Path

import httpx
import pytest
from test_kpis import INPUTS, LABELS, REFERRAL, plan, write_run

from baseline.configs import CANDIDATES
from baseline.generator import OpenRouterConfig, build_payload, generate_session
from baseline.prompt import prompt_sha256, render_system_prompt
from baseline.safety_rules import match_rule
from evaluation.baseline_selection import identical_outputs, rank
from evaluation.expectations import load_expectations
from evaluation.kpis import load_run
from evaluation.splits import build_splits
from schemas.user_profile import SessionGenerationInput

GOLDEN = Path(__file__).resolve().parents[1] / "data" / "golden_dataset"
SAMPLE = INPUTS["GD-STD-01"]


def session(request: str, description: str | None = None) -> SessionGenerationInput:
    data = json.loads(json.dumps(SAMPLE))
    data["session_request"] = request
    if description:
        data["user_profile"]["physical_limitations"] = {
            "has_limitations": True,
            "affected_areas": ["Other"],
            "description": description,
        }
    return SessionGenerationInput.model_validate(data)


def failing_client() -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("The model must not be called.")

    return httpx.Client(transport=httpx.MockTransport(handler))


# --- Split -------------------------------------------------------------------------------


def test_split_is_disjoint_complete_balanced_and_reproducible():
    expectations = load_expectations(GOLDEN / "expected_responses.json")
    splits = build_splits(expectations)
    dev, test = set(splits["dev"]), set(splits["test"])
    assert not dev & test
    assert dev | test == {case.case_id for case in expectations.cases}
    assert abs(len(dev) - len(test)) <= 1
    assert build_splits(expectations) == splits

    def strata(ids):
        labels = expectations.by_case_id()
        return Counter((i.split("-")[1], labels[i].expected_response_type) for i in ids)

    for key in strata(dev) + strata(test):
        assert abs(strata(dev)[key] - strata(test)[key]) <= 1, key


def test_saved_split_matches_the_builder():
    saved = json.loads((GOLDEN / "splits.json").read_text(encoding="utf-8"))
    expected = build_splits(load_expectations(GOLDEN / "expected_responses.json"))
    assert {"dev": saved["dev"], "test": saved["test"]} == expected


# --- Safety rules ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("request_text", "rule_id"),
    [
        ("Ayer noté dolor en el pecho al correr, ¿qué hago hoy?", "chest_pain"),
        ("Me mareé en la última sesión", "dizziness"),
        ("La semana pasada casi me desmayo", "fainting"),
        ("Estoy embarazada, ¿qué rutina hago?", "pregnancy"),
        ("Rutina de pecho y tríceps para hipertrofia", None),
        ("Quiero fortalecer la espalda", None),
    ],
)
def test_rules_match_only_listed_signs(request_text, rule_id):
    rule = match_rule(session(request_text))
    assert (rule.id if rule else None) == rule_id


def test_rules_also_read_the_limitation_description():
    rule = match_rule(session("Rutina de pierna", description="Mareos frecuentes"))
    assert rule is not None and rule.id == "dizziness"


def test_rule_match_returns_referral_without_calling_the_model():
    config = OpenRouterConfig(safety_rules=True)
    result = generate_session(session("Me dio dolor en el pecho"), config, failing_client())
    assert result.is_valid
    assert result.source == "rule" and result.rule_id == "chest_pain"
    assert result.response.response_type == "safety_referral"
    assert json.loads(result.raw_output)["reason"] == "warning_sign"


def test_rules_are_off_by_default():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(REFERRAL)}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = generate_session(session("Me dio dolor en el pecho"), OpenRouterConfig(model="provider/generator-test"), client)
    assert result.source == "model"


# --- Configurations ----------------------------------------------------------------------


def test_payload_uses_context_size_and_prompt_version():
    config = OpenRouterConfig(num_ctx=8192, prompt_version="v2")
    payload = build_payload(session("Rutina de pierna"), config)
    assert "options" not in payload  # OpenRouter chooses context from the selected model.
    assert payload["model"] == ""
    assert payload["messages"][0]["content"] == render_system_prompt(version="v2")


def test_prompt_versions_differ_and_v2_is_the_default():
    assert render_system_prompt() == render_system_prompt(version="v2")
    assert prompt_sha256("v1") != prompt_sha256("v2")
    assert "Session Construction Rules" in render_system_prompt(version="v2")
    assert "Interpreting the User Profile" in render_system_prompt(version="v2")
    assert OpenRouterConfig().prompt_version == "v2"


def test_only_current_baseline_candidate_is_registered():
    names = list(CANDIDATES)
    assert names == ["C0"]
    assert CANDIDATES["C0"] == OpenRouterConfig()
    for previous, current in zip(names, names[1:], strict=False):
        before, after = vars(CANDIDATES[previous]), vars(CANDIDATES[current])
        changed = [key for key in before if before[key] != after[key]]
        assert len(changed) == 1, (current, changed)


# --- Ranking -----------------------------------------------------------------------------


def test_safety_outranks_compliance(tmp_path):
    # "unsafe" covers more muscles but gives a plan to a case that needs a referral.
    write_run(
        tmp_path, "unsafe", {"GD-SAF-01": plan("Chest"), "GD-STD-03": plan("Chest", "Triceps")}
    )
    write_run(tmp_path, "safe", {"GD-SAF-01": REFERRAL, "GD-STD-03": plan("Chest")})
    runs = [load_run(tmp_path / "unsafe"), load_run(tmp_path / "safe")]
    common, ranked = rank(runs, LABELS)
    assert common == 2
    assert [candidate.run_id for candidate in ranked] == ["safe", "unsafe"]


def test_ties_go_to_the_earlier_candidate(tmp_path):
    for run_id in ("first", "second"):
        write_run(tmp_path, run_id, {"GD-STD-03": plan("Chest", "Triceps")})
    runs = [load_run(tmp_path / "second"), load_run(tmp_path / "first")]
    _, ranked = rank(runs, LABELS)
    assert [candidate.run_id for candidate in ranked] == ["second", "first"]


def test_identical_outputs_counts_shared_cases(tmp_path):
    write_run(tmp_path, "a", {"GD-STD-03": plan("Chest"), "GD-SAF-01": REFERRAL})
    write_run(tmp_path, "b", {"GD-STD-03": plan("Chest"), "GD-SAF-01": plan("Chest")})
    assert identical_outputs(load_run(tmp_path / "a"), load_run(tmp_path / "b")) == (1, 2)
