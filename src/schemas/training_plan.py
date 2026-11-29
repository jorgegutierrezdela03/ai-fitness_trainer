"""Output schema for the Training Plan LLM, including all the necessary fields and validations."""

from datetime import datetime
from typing import Annotated, List, Literal, Optional, Union
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    """Base for LLM-facing models: unknown fields are rejected, not silently dropped."""

    model_config = ConfigDict(extra="forbid")


# Repetitions are two integers instead of a text such as "8-10". With constrained decoding,
# the local model left a free-text `reps` field empty every time; an integer cannot be empty.
MAX_REPS = 50

# --- 1. CONTROLLED VOCABULARIES (Closed Options) ---
MuscleGroup = Literal[
    "Chest", "Back", "Quadriceps", "Hamstrings", 
    "Glutes", "Shoulders", "Biceps", "Triceps", "Calves", "Core", "Full_Body"
]
CardioIntensity = Literal["Low", "Moderate", "High"]
PriorityLevel = Literal["Primary", "Secondary", "Accessory"]
ModalityType = Literal["Strength", "Cardio", "Mobility"]


# --- 2. SECONDARY SECTIONS (Warm-up, Additional Cardio, Cool-down) ---
class WarmUpSection(StrictModel):
    general_activation: Optional[List[str]] = Field(
        None, description="Joint mobility exercises or light cardiovascular activity."
    )
    specific_warmup: Optional[List[str]] = Field(
        None, description="Specific activation exercises directly related to the main session movements."
    )
    warmup_sets: Optional[List[str]] = Field(
        None, description="Progressive preparation sets for the first main exercises, when appropriate."
    )

class AdditionalCardioSection(StrictModel):
    activity_type: str = Field(
        ..., description="Type of cardiovascular activity (e.g., Treadmill walk, Rowing, Stationary bike)."
    )
    duration_minutes: int = Field(
        ..., ge=1, le=120, description="Duration of the cardiovascular activity in minutes."
    )
    intensity: CardioIntensity = Field(
        ..., description="Target cardiovascular intensity level: Low, Moderate, or High."
    )
    instructions: Optional[str] = Field(
        None, description="Additional pacing or execution instructions, when appropriate."
    )

class CoolDownSection(StrictModel):
    exercises: List[str] = Field(
        ..., min_length=1, description="List of mobility or stretching exercises for recovery."
    )
    estimated_duration_minutes: Optional[int] = Field(
        None, ge=1, le=60, description="Estimated duration of the cool-down in minutes."
    )
    instructions: Optional[str] = Field(
        None, description="Additional breathing or relaxation guidance."
    )


# --- 3. CORE COMPONENT: EXERCISE ITEM ---
# One model per modality, selected by `modality`. Each model declares exactly the parameters
# its modality needs, so the JSON schema itself marks them as required. This lets constrained
# decoding (Ollama `format`) enforce them, instead of relying only on a Python validator.

def _check_rep_range(reps_min: Optional[int], reps_max: Optional[int]) -> None:
    if (reps_min is None) != (reps_max is None):
        raise ValueError("reps_min and reps_max must be given together.")
    if reps_min is not None and reps_max is not None and reps_max < reps_min:
        raise ValueError("reps_max must be greater than or equal to reps_min.")


def _instructions_field():
    # Technical instructions (Mandatory, 1 to 2 items as defined in P1-02.1)
    return Field(
        ..., min_length=1, max_length=2,
        description="Brief, exercise-specific technical cues (maximum 2), adapted to user restrictions if applicable."
    )


class _ExerciseBase(StrictModel):
    name: str = Field(
        ..., description="Standard, descriptive name of the exercise."
    )
    modality: ModalityType = Field(
        ..., description="Exercise modality: Strength, Cardio, or Mobility."
    )
    priority: PriorityLevel = Field(
        ..., description="Importance within the session: Primary, Secondary, or Accessory."
    )
    # Optional here because pure Cardio may not target a single muscle group.
    primary_muscle_group: Optional[MuscleGroup] = Field(
        None, description="Main muscle group targeted by the exercise, when applicable."
    )
    secondary_muscle_groups: Optional[List[MuscleGroup]] = Field(
        default_factory=list, description="Secondary or synergistic muscle groups involved."
    )


class StrengthExercise(_ExerciseBase):
    modality: Literal["Strength"] = Field(..., description="Strength exercise.")
    primary_muscle_group: MuscleGroup = Field(
        ..., description="Main muscle group targeted by the exercise."
    )
    sets: int = Field(..., ge=1, le=15, description="Number of working sets.")
    reps_min: int = Field(
        ..., ge=1, le=MAX_REPS, description="Lowest target repetitions per set, e.g., 8 in '8-10'."
    )
    reps_max: int = Field(
        ..., ge=1, le=MAX_REPS,
        description="Highest target repetitions per set, e.g., 10 in '8-10'. Equal to reps_min for a fixed count."
    )
    rest_seconds: int = Field(..., ge=0, le=600, description="Rest time between sets in seconds.")
    rpe: int = Field(
        ..., ge=1, le=10, description="Target intensity using Rate of Perceived Exertion from 1 to 10."
    )
    instructions: List[str] = _instructions_field()

    @model_validator(mode="after")
    def check_rep_range(self):
        _check_rep_range(self.reps_min, self.reps_max)
        return self


class CardioExercise(_ExerciseBase):
    modality: Literal["Cardio"] = Field(..., description="Cardiovascular exercise.")
    duration_minutes: int = Field(..., ge=1, le=120, description="Duration in minutes.")
    cardio_intensity: CardioIntensity = Field(
        ..., description="Cardiovascular intensity level: Low, Moderate, or High."
    )
    instructions: List[str] = _instructions_field()


class MobilityExercise(_ExerciseBase):
    modality: Literal["Mobility"] = Field(..., description="Mobility exercise.")
    sets: Optional[int] = Field(None, ge=1, le=15, description="Number of sets, when applicable.")
    reps_min: Optional[int] = Field(
        None, ge=1, le=MAX_REPS,
        description="Lowest repetitions per set. Given with reps_max when there is no duration."
    )
    reps_max: Optional[int] = Field(
        None, ge=1, le=MAX_REPS,
        description="Highest repetitions per set. Equal to reps_min for a fixed count."
    )
    rest_seconds: Optional[int] = Field(
        None, ge=0, le=600, description="Rest time between sets in seconds, when applicable."
    )
    duration_minutes: Optional[int] = Field(
        None, ge=1, le=120, description="Duration in minutes. Required when there are no reps."
    )
    instructions: List[str] = _instructions_field()

    # A JSON schema cannot express "one of these two fields", so this rule stays in Python.
    @model_validator(mode="after")
    def check_duration_or_reps(self):
        _check_rep_range(self.reps_min, self.reps_max)
        if self.duration_minutes is None and self.reps_min is None:
            raise ValueError("Mobility exercises require either duration_minutes or reps.")
        return self


ExerciseItem = Annotated[
    Union[StrengthExercise, CardioExercise, MobilityExercise],
    Field(discriminator="modality"),
]


# --- 4. MAIN LLM OUTPUT SCHEMA ---
class TrainingPlanLLM(StrictModel):
    title: str = Field(
        ..., description="Descriptive title of the training session."
    )
    main_focus: str = Field(
        ..., description="Primary physiological or anatomical focus of the session."
    )
    estimated_duration_minutes: int = Field(
        ..., ge=15, le=180, description="Estimated total session duration in minutes, aligned with user availability."
    )
    
    warm_up: Optional[WarmUpSection] = Field(
        None, description="Optional warm-up section depending on session requirements."
    )
    main_block: List[ExerciseItem] = Field(
        ..., min_length=1, max_length = 15, description="Ordered list of exercises composing the main training block."
    )
    additional_cardio: Optional[AdditionalCardioSection] = Field(
        None, description="Optional complementary cardiovascular training section."
    )
    cool_down: Optional[CoolDownSection] = Field(
        None, description="Optional cool-down and stretching section."
    )
    general_notes: Optional[str] = Field(
        None, description="Optional free-text notes for general execution, effort guidance, or progression reminders."
    )


# --- 5. COMPLETE SYSTEM OUTPUT SCHEMA (Backend-Enriched) ---
class SystemTrainingPlanOutput(TrainingPlanLLM):
    session_id: str = Field(
        ..., description="Unique session identifier generated by the Python backend."
    )
    user_id: str = Field(
        ..., description="User identifier managed by the Python backend."
    )
    generated_at: datetime = Field(
        default_factory=datetime.now, description="Generation timestamp managed by the Python backend."
    )
    exercise_ids_resolved: Optional[List[str]] = Field(
        None, description="Persistent exercise catalogue IDs resolved by the backend."
    )