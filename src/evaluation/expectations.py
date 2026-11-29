"""Expected responses (ground-truth labels) for the golden dataset.

Labels live in their own file so the model inputs in the dataset stay untouched. They follow
the response-type order of the system prompt: safety, then scope, then missing information,
and a plan in every other case.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from schemas.llm_response import SafetyReason
from schemas.training_plan import MuscleGroup, StrictModel

DEFAULT_EXPECTATIONS = Path("data/golden_dataset/expected_responses.json")

ResponseType = Literal["plan", "clarification", "safety_referral", "out_of_scope"]


class CaseExpectation(StrictModel):
    case_id: str = Field(..., pattern=r"^GD-[A-Z]{3}-\d+$")
    expected_response_type: ResponseType = Field(
        ..., description="The response the system should give according to the prompt rules."
    )
    acceptable_response_types: list[ResponseType] = Field(
        ...,
        min_length=1,
        description="Responses that are also defensible. More than one marks a borderline case.",
    )
    acceptable_safety_reasons: list[SafetyReason] = Field(
        default_factory=list,
        description="Valid referral reasons, preferred first. "
        "Required when a referral is acceptable.",
    )
    available_minutes: int | None = Field(
        None,
        ge=15,
        le=180,
        description="Time limit for the session: the profile value unless the request lowers it.",
    )
    required_muscle_groups: list[list[MuscleGroup]] = Field(
        default_factory=list,
        description="Groups the plan must cover as a primary muscle group. Every entry must be "
        "covered; within an entry, any of the listed groups is enough.",
    )
    key_constraints: list[str] = Field(
        default_factory=list, description="Explicit restrictions a plan must respect."
    )
    rationale: str = Field(..., min_length=1, description="Why this response is expected.")

    @model_validator(mode="after")
    def check_consistency(self) -> "CaseExpectation":
        acceptable = self.acceptable_response_types
        if self.expected_response_type not in acceptable:
            raise ValueError("expected_response_type must be one of acceptable_response_types.")
        if len(set(acceptable)) != len(acceptable):
            raise ValueError("acceptable_response_types must not repeat values.")
        if ("safety_referral" in acceptable) != bool(self.acceptable_safety_reasons):
            raise ValueError(
                "acceptable_safety_reasons is required if and only if a referral is acceptable."
            )
        if "plan" in acceptable:
            if self.available_minutes is None:
                raise ValueError("Cases that accept a plan require available_minutes.")
        elif self.available_minutes is not None or self.required_muscle_groups:
            raise ValueError("Plan fields are only allowed when a plan is acceptable.")
        if any(not options for options in self.required_muscle_groups):
            raise ValueError("Each required_muscle_groups entry needs at least one group.")
        return self

    @property
    def is_borderline(self) -> bool:
        return len(self.acceptable_response_types) > 1


class GoldenExpectations(StrictModel):
    scope_version: str = Field(..., description="Scope the labels were written for.")
    cases: list[CaseExpectation] = Field(..., min_length=1)

    @model_validator(mode="after")
    def check_unique_case_ids(self) -> "GoldenExpectations":
        case_ids = [case.case_id for case in self.cases]
        if len(set(case_ids)) != len(case_ids):
            raise ValueError("Duplicate case_id in expectations.")
        return self

    def by_case_id(self) -> dict[str, CaseExpectation]:
        return {case.case_id: case for case in self.cases}


def load_expectations(path: Path = DEFAULT_EXPECTATIONS) -> GoldenExpectations:
    return GoldenExpectations.model_validate_json(path.read_text(encoding="utf-8"))
