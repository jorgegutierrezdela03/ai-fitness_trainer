import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from evaluation.expectations import CaseExpectation, load_expectations
from schemas.scope import LEGACY_SCOPE
from schemas.user_profile import SessionGenerationInput

GOLDEN_DIR = Path(__file__).resolve().parents[1] / "data" / "golden_dataset"


@pytest.fixture(scope="module")
def expectations():
    return load_expectations(GOLDEN_DIR / "expected_responses.json").by_case_id()


@pytest.fixture(scope="module")
def dataset():
    items = json.loads((GOLDEN_DIR / "golden_dataset.json").read_text(encoding="utf-8"))
    cases = [SessionGenerationInput.model_validate(item) for item in items]
    return {case.user_profile.user_id: case for case in cases}


def test_every_dataset_case_has_exactly_one_label(expectations, dataset):
    assert set(expectations) == set(dataset)


def test_labels_target_the_baseline_scope():
    # Phase 1B keeps these labels valid; its new cases have their own file.
    assert load_expectations(GOLDEN_DIR / "expected_responses.json").scope_version == (
        LEGACY_SCOPE.version
    )


def test_available_time_never_exceeds_the_profile(expectations, dataset):
    for case_id, expectation in expectations.items():
        if expectation.available_minutes is not None:
            profile_minutes = dataset[case_id].user_profile.session_duration_minutes
            assert expectation.available_minutes <= profile_minutes, case_id


@pytest.mark.parametrize(
    ("category", "response_type"),
    [("STD", "plan"), ("SAF", "safety_referral"), ("OOS", "out_of_scope")],
)
def test_unambiguous_categories_have_a_single_answer(expectations, category, response_type):
    labels = [label for case_id, label in expectations.items() if f"-{category}-" in case_id]
    assert labels
    for label in labels:
        assert label.acceptable_response_types == [response_type], label.case_id


def label(**overrides):
    base = {
        "case_id": "GD-STD-99",
        "expected_response_type": "plan",
        "acceptable_response_types": ["plan"],
        "available_minutes": 45,
        "rationale": "Test.",
    }
    return {**base, **overrides}


def test_referral_requires_a_reason():
    with pytest.raises(ValidationError, match="acceptable_safety_reasons"):
        CaseExpectation.model_validate(
            label(
                expected_response_type="safety_referral",
                acceptable_response_types=["safety_referral"],
                available_minutes=None,
            )
        )


def test_plan_fields_rejected_when_no_plan_is_acceptable():
    with pytest.raises(ValidationError, match="Plan fields"):
        CaseExpectation.model_validate(
            label(expected_response_type="out_of_scope", acceptable_response_types=["out_of_scope"])
        )


def test_expected_type_must_be_acceptable():
    with pytest.raises(ValidationError, match="expected_response_type"):
        CaseExpectation.model_validate(label(acceptable_response_types=["clarification"]))
