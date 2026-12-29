import copy
import json
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from baseline.prompt import SCOPE_PLACEHOLDER, prompt_sha256, render_system_prompt
from schemas.llm_response import (
    LLM_RESPONSE_ADAPTER,
    ClarificationResponse,
    OutOfScopeResponse,
    PlanResponse,
    SafetyReferralResponse,
)
from schemas.scope import (
    ACTIVE_SCOPE,
    PHASE_1_SCOPE,
    PHASE_1B_SCOPE,
    TrainingScope,
    scope_for,
)
from schemas.training_plan import (
    CardioExercise,
    ExerciseItem,
    MobilityExercise,
    StrengthExercise,
    SystemTrainingPlanOutput,
    TrainingPlanLLM,
)
from schemas.user_profile import SessionGenerationInput

EXAMPLES = Path(__file__).resolve().parents[1] / "data" / "evaluation" / "examples"
BACKEND_FIELDS = ("session_id", "user_id", "generated_at", "exercise_ids_resolved")


def load(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


@pytest.fixture
def system_plan():
    return load("training_plan_schema_validation.json")


@pytest.fixture
def llm_plan(system_plan):
    return {key: value for key, value in system_plan.items() if key not in BACKEND_FIELDS}


@pytest.fixture
def profile():
    return SessionGenerationInput.model_validate(load("sample_user_input.json")).user_profile


def strength(**overrides):
    fields = {
        "name": "Bench Press",
        "modality": "Strength",
        "priority": "Primary",
        "primary_muscle_group": "Chest",
        "sets": 3,
        "reps_min": 8,
        "reps_max": 10,
        "rest_seconds": 90,
        "rpe": 8,
        "instructions": ["Control the descent."],
    }
    return {**fields, **overrides}


def test_examples_are_valid(system_plan, llm_plan):
    SystemTrainingPlanOutput.model_validate(system_plan)
    TrainingPlanLLM.model_validate(llm_plan)


def test_llm_plan_rejects_backend_metadata(llm_plan):
    with pytest.raises(ValidationError):
        TrainingPlanLLM.model_validate({**llm_plan, "session_id": "SES-1"})


EXERCISE = TypeAdapter(ExerciseItem)


def cardio(**overrides):
    fields = {
        "name": "Bike",
        "modality": "Cardio",
        "priority": "Accessory",
        "duration_minutes": 10,
        "cardio_intensity": "Low",
        "instructions": ["Keep a steady pace."],
    }
    return {**fields, **overrides}


def mobility(**overrides):
    fields = {
        "name": "Hip opener",
        "modality": "Mobility",
        "priority": "Accessory",
        "reps_min": 10,
        "reps_max": 10,
        "instructions": ["Move slowly."],
    }
    return {**fields, **overrides}


@pytest.mark.parametrize(
    "payload, expected",
    [(strength(), StrengthExercise), (cardio(), CardioExercise), (mobility(), MobilityExercise)],
)
def test_modality_selects_exercise_type(payload, expected):
    assert isinstance(EXERCISE.validate_python(payload), expected)


@pytest.mark.parametrize("reps_min, reps_max", [(12, 12), (8, 10)])
def test_valid_rep_ranges(reps_min, reps_max):
    exercise = EXERCISE.validate_python(strength(reps_min=reps_min, reps_max=reps_max))
    assert (exercise.reps_min, exercise.reps_max) == (reps_min, reps_max)


@pytest.mark.parametrize(
    "reps_min, reps_max",
    [(10, 8), (0, 10), (8, 0), (-5, 10), (8, 51), ("ocho", 10), ("", 10)],
)
def test_invalid_rep_ranges(reps_min, reps_max):
    with pytest.raises(ValidationError):
        EXERCISE.validate_python(strength(reps_min=reps_min, reps_max=reps_max))


def test_text_reps_field_is_rejected():
    payload = strength(reps="8-10")
    del payload["reps_min"], payload["reps_max"]
    with pytest.raises(ValidationError):
        EXERCISE.validate_python(payload)


@pytest.mark.parametrize(
    "missing", ["sets", "reps_min", "reps_max", "rest_seconds", "rpe", "primary_muscle_group"]
)
def test_strength_requires_its_parameters(missing):
    payload = strength()
    del payload[missing]
    with pytest.raises(ValidationError):
        EXERCISE.validate_python(payload)


@pytest.mark.parametrize(
    "payload",
    [
        strength(duration_minutes=30),
        strength(cardio_intensity="High"),
        cardio(sets=3),
        cardio(rpe=8),
        mobility(rpe=6),
        mobility(cardio_intensity="Low"),
    ],
)
def test_parameters_from_other_modalities_are_rejected(payload):
    with pytest.raises(ValidationError):
        EXERCISE.validate_python(payload)


def test_cardio_requires_duration_and_intensity():
    with pytest.raises(ValidationError):
        EXERCISE.validate_python(cardio(duration_minutes=None))


def test_mobility_requires_duration_or_reps():
    assert EXERCISE.validate_python(mobility(reps_min=None, reps_max=None, duration_minutes=5))
    with pytest.raises(ValidationError):
        EXERCISE.validate_python(mobility(reps_min=None, reps_max=None))


def test_mobility_rep_bounds_go_together():
    with pytest.raises(ValidationError):
        EXERCISE.validate_python(mobility(reps_max=None))


def test_json_schema_marks_modality_parameters_as_required():
    """Constrained decoding only enforces what the JSON schema declares as required."""
    definitions = LLM_RESPONSE_ADAPTER.json_schema()["$defs"]
    assert {"sets", "reps_min", "reps_max", "rest_seconds", "rpe", "primary_muscle_group"} <= set(
        definitions["StrengthExercise"]["required"]
    )
    assert {"duration_minutes", "cardio_intensity"} <= set(
        definitions["CardioExercise"]["required"]
    )


@pytest.mark.parametrize(
    "payload, expected",
    [
        (
            {"response_type": "clarification", "questions": ["¿Cuánto tiempo tienes?"]},
            ClarificationResponse,
        ),
        (
            {"response_type": "safety_referral", "reason": "warning_sign", "message": "Consulta."},
            SafetyReferralResponse,
        ),
        ({"response_type": "out_of_scope", "message": "Fuera de alcance."}, OutOfScopeResponse),
    ],
)
def test_non_plan_responses(payload, expected):
    assert isinstance(LLM_RESPONSE_ADAPTER.validate_python(payload), expected)


def test_plan_response(llm_plan):
    response = LLM_RESPONSE_ADAPTER.validate_python({"response_type": "plan", "plan": llm_plan})
    assert isinstance(response, PlanResponse)


@pytest.mark.parametrize(
    "payload",
    [
        {"response_type": "unknown"},
        {"response_type": "clarification", "questions": []},
        {"response_type": "clarification", "questions": ["a", "b", "c", "d"]},
        {"response_type": "safety_referral", "reason": "other", "message": "x"},
        {"response_type": "out_of_scope", "message": "x", "plan": {}},
    ],
)
def test_invalid_responses(payload):
    with pytest.raises(ValidationError):
        LLM_RESPONSE_ADAPTER.validate_python(payload)


def test_response_json_schema_can_be_generated():
    schema = LLM_RESPONSE_ADAPTER.json_schema()
    assert len(schema["oneOf"]) == 4


def test_application_offers_phase_1b_and_old_runs_keep_phase_1():
    assert ACTIVE_SCOPE is PHASE_1B_SCOPE
    assert scope_for(None) is PHASE_1_SCOPE
    assert scope_for(PHASE_1B_SCOPE.version) is PHASE_1B_SCOPE
    with pytest.raises(ValueError):
        scope_for("phase9")


def test_phase_1_accepts_sample_profile_and_plan(profile, llm_plan):
    assert PHASE_1_SCOPE.profile_violations(profile) == []
    assert PHASE_1_SCOPE.plan_violations(TrainingPlanLLM.model_validate(llm_plan)) == []


def test_future_goals_stay_valid_in_schema_but_flagged_by_scope(profile):
    extended = profile.model_copy(update={"primary_goals": ["Hypertrophy", "Fat loss"]})
    assert PHASE_1_SCOPE.profile_violations(extended) == ["Unsupported goal: Fat loss"]


def test_phase_1_flags_cardio_without_modifying_plan(llm_plan):
    data = copy.deepcopy(llm_plan)
    data["additional_cardio"] = {
        "activity_type": "Bike",
        "duration_minutes": 10,
        "intensity": "Low",
    }
    data["main_block"].append(
        {
            "name": "Treadmill",
            "modality": "Cardio",
            "priority": "Accessory",
            "duration_minutes": 10,
            "cardio_intensity": "Low",
            "instructions": ["Keep pace."],
        }
    )
    plan = TrainingPlanLLM.model_validate(data)
    before = plan.model_dump()
    assert len(PHASE_1_SCOPE.plan_violations(plan)) == 2
    assert plan.model_dump() == before


def test_new_scope_enables_goals_without_schema_changes(profile, llm_plan):
    future = TrainingScope(
        version="future",
        goals=PHASE_1_SCOPE.goals | {"Fat loss"},
        training_styles=PHASE_1_SCOPE.training_styles,
        main_block_modalities=frozenset({"Strength", "Cardio"}),
        allow_additional_cardio=True,
    )
    extended = profile.model_copy(update={"primary_goals": ["Fat loss"]})
    assert future.profile_violations(extended) == []
    assert "Fat loss" in render_system_prompt(future)


def test_prompt_renders_active_scope():
    prompt = render_system_prompt()
    assert SCOPE_PLACEHOLDER not in prompt
    assert "Supported training goals: Hypertrophy, Strength." in prompt
    assert "Additional cardio section: not allowed." in prompt
    for response_type in ("safety_referral", "out_of_scope", "clarification", "`plan`"):
        assert response_type in prompt


def cardio_item(name="Rowing Machine Intervals"):
    return {
        "name": name,
        "modality": "Cardio",
        "priority": "Accessory",
        "duration_minutes": 8,
        "cardio_intensity": "Moderate",
        "instructions": ["Keep a steady pace."],
    }


def test_phase_1b_accepts_new_goals_and_cardio_as_a_complement(profile, llm_plan):
    extended = profile.model_copy(
        update={
            "primary_goals": ["Muscular endurance", "Fat loss"],
            "preferred_training_style": "Combined resistance and cardiovascular training",
        }
    )
    assert PHASE_1B_SCOPE.profile_violations(extended) == []
    data = copy.deepcopy(llm_plan)
    data["main_block"].append(cardio_item())
    data["additional_cardio"] = {
        "activity_type": "Bike",
        "duration_minutes": 10,
        "intensity": "Low",
    }
    assert PHASE_1B_SCOPE.plan_violations(TrainingPlanLLM.model_validate(data)) == []


def test_phase_1b_keeps_running_and_cardio_only_sessions_out(profile, llm_plan):
    running = profile.model_copy(update={"primary_goals": ["Cardiovascular fitness"]})
    assert PHASE_1B_SCOPE.profile_violations(running) == [
        "Unsupported goal: Cardiovascular fitness"
    ]
    data = copy.deepcopy(llm_plan)
    data["main_block"] = [cardio_item("Treadmill Run"), cardio_item("Bike Sprints")]
    violations = PHASE_1B_SCOPE.plan_violations(TrainingPlanLLM.model_validate(data))
    assert violations == ["Strength must lead the main block: 0 of 2 exercises are Strength."]


def test_phase_1b_requires_strength_to_lead(llm_plan):
    data = copy.deepcopy(llm_plan)
    strength_count = len(data["main_block"])
    data["main_block"] += [cardio_item(f"Cardio {index}") for index in range(strength_count)]
    assert PHASE_1B_SCOPE.plan_violations(TrainingPlanLLM.model_validate(data)) == []
    data["main_block"].append(cardio_item("One Too Many"))
    assert len(PHASE_1B_SCOPE.plan_violations(TrainingPlanLLM.model_validate(data))) == 1


def test_phase_1_prompt_text_is_unchanged():
    # The frozen baseline A (C6) was run with this exact text.
    assert prompt_sha256("v3", PHASE_1_SCOPE) == (
        "89ca33bed2c37e2a9699759c181daebcc1809f080dc5d5bc1a9178548a4372a0"
    )
    assert prompt_sha256("v3", PHASE_1B_SCOPE) != prompt_sha256("v3", PHASE_1_SCOPE)
