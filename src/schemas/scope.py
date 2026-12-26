"""Training scopes.

The schemas keep the full vocabulary of goals and modalities. A scope decides which of them are
enabled. The system prompt and the post-hoc scope checks both derive from it.

The scope is part of a generation configuration (OllamaConfig.scope) and is recorded with each
run, so a run is always evaluated with the scope it was generated with. ACTIVE_SCOPE is only
the scope the application offers.

Scope checks only report violations. They never modify a profile or a model output.
"""

from dataclasses import dataclass

from .training_plan import ModalityType, TrainingPlanLLM
from .user_profile import TrainingGoal, TrainingStyle, UserProfile


@dataclass(frozen=True)
class TrainingScope:
    version: str
    goals: frozenset[TrainingGoal]
    training_styles: frozenset[TrainingStyle]
    main_block_modalities: frozenset[ModalityType]
    allow_additional_cardio: bool
    # When the main block admits other modalities, strength must still lead it: at least as
    # many Strength exercises as exercises of any other modality.
    strength_lead: bool = False
    # Extra programming rules for the prompt. Empty keeps the Phase 1 text unchanged.
    guidelines: tuple[str, ...] = ()

    def profile_violations(self, profile: UserProfile) -> list[str]:
        violations = [
            f"Unsupported goal: {goal}" for goal in profile.primary_goals if goal not in self.goals
        ]
        style = profile.preferred_training_style
        if style is not None and style not in self.training_styles:
            violations.append(f"Unsupported training style: {style}")
        return violations

    def plan_violations(self, plan: TrainingPlanLLM) -> list[str]:
        violations = [
            f"Unsupported modality in main block: {exercise.name} ({exercise.modality})"
            for exercise in plan.main_block
            if exercise.modality not in self.main_block_modalities
        ]
        if self.strength_lead:
            strength = sum(exercise.modality == "Strength" for exercise in plan.main_block)
            if strength == 0 or strength < len(plan.main_block) - strength:
                violations.append(
                    "Strength must lead the main block: "
                    f"{strength} of {len(plan.main_block)} exercises are Strength."
                )
        if plan.additional_cardio is not None and not self.allow_additional_cardio:
            violations.append("Additional cardio is not enabled in this scope.")
        return violations

    def to_prompt_section(self) -> str:
        cardio = "allowed" if self.allow_additional_cardio else "not allowed"
        lines = [
            f"- Supported training goals: {', '.join(sorted(self.goals))}.",
            "- Allowed main block modalities: "
            f"{', '.join(sorted(self.main_block_modalities))}.",
            f"- Additional cardio section: {cardio}.",
        ]
        if self.strength_lead:
            lines.append(
                "- Strength leads every session: the main block has at least as many Strength "
                "exercises as exercises of any other modality."
            )
        lines.extend(f"- {rule}" for rule in self.guidelines)
        return "\n".join(lines)


PHASE_1_SCOPE = TrainingScope(
    version="phase1-strength-hypertrophy",
    goals=frozenset({"Strength", "Hypertrophy"}),
    training_styles=frozenset({"Resistance training", "No preference"}),
    main_block_modalities=frozenset({"Strength"}),
    allow_additional_cardio=False,
)

# Phase 1B widens the goals without leaving resistance training: every session is still led by
# strength exercises, and cardio only complements it. Running, cardio-only or HIIT-only
# sessions and yoga stay out of scope, so the Phase 1 labels remain valid (docs/ALCANCE_1B.md).
PHASE_1B_SCOPE = TrainingScope(
    version="phase1b-resistance-plus-cardio",
    goals=frozenset(
        {"Strength", "Hypertrophy", "Muscular endurance", "General fitness", "Fat loss"}
    ),
    training_styles=frozenset(
        {"Resistance training", "Combined resistance and cardiovascular training", "No preference"}
    ),
    main_block_modalities=frozenset({"Strength", "Cardio"}),
    allow_additional_cardio=True,
    strength_lead=True,
    guidelines=(
        "Muscular endurance: 12-20 repetitions, 30-60 seconds of rest, RPE 6-8. "
        "Supersets and circuits are allowed.",
        "General fitness: a balanced full-body session that covers the main movement patterns "
        "(push, pull, squat or lunge, hinge and core) with moderate volume and intensity.",
        "Fat loss: compound strength exercises with short rests, optionally followed by cardio. "
        "Do not promise weight or fat loss results and do not give nutrition advice.",
        "Cardio complements strength training. It can appear as Cardio exercises in the main "
        "block, for example a rowing interval inside a circuit, or in `additional_cardio` at the "
        "end of the session.",
        "Add cardio only when the request asks for it, the goals include Fat loss or General "
        "fitness, or the preferred style combines resistance and cardio. Requests for running, "
        "endurance-sport training, or sessions made only of cardio or HIIT are out of scope.",
        "Cardio intensity: Low or Moderate for beginners. High only for intermediate or advanced "
        "users without physical limitations.",
        "With knee, ankle, hip or back limitations, choose low-impact cardio such as a "
        "stationary bike, elliptical or walking, and avoid running and jumping.",
        "Duration: Cardio exercises and `additional_cardio` count with their full minutes in "
        "`estimated_duration_minutes`, and the whole session must fit the available time.",
    ),
)

SCOPES: dict[str, TrainingScope] = {
    scope.version: scope for scope in (PHASE_1_SCOPE, PHASE_1B_SCOPE)
}
# Runs created before the scope was recorded were all generated with Phase 1.
LEGACY_SCOPE = PHASE_1_SCOPE
# Scope offered by the application.
ACTIVE_SCOPE = PHASE_1B_SCOPE


def scope_for(version: str | None) -> TrainingScope:
    """Scope of a run from its recorded version; runs without one used Phase 1."""
    if version is None:
        return LEGACY_SCOPE
    if version not in SCOPES:
        raise ValueError(f"Unknown scope {version}; choose one of {sorted(SCOPES)}.")
    return SCOPES[version]
