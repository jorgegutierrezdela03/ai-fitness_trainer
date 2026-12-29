"""Effectiveness KPIs of one or more runs, to compare models on the same cases.

Follows docs/EVALUATION_PROTOCOL.md: every KPI reports its numerator and denominator, invalid
outputs count as failures, a KPI without applicable cases is None, and there is no global score.
Runs are read from disk and evaluated with the current metrics; nothing is written.
"""

import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any, Literal

from evaluation.expectations import CaseExpectation
from evaluation.judge import JudgeEvaluation
from evaluation.metrics import (
    DEFAULT_AVAILABLE_TIME_ASSUMPTIONS,
    OutputEvaluation,
    calculate_plan_minutes,
    evaluate_output,
)
from evaluation.operational import (
    case_record,
    measures_as_dicts,
    response_type_counts,
    summarize_operational,
)
from schemas.llm_response import LLM_RESPONSE_ADAPTER, PlanResponse
from schemas.scope import scope_for
from schemas.training_plan import TrainingPlanLLM
from schemas.user_profile import SessionGenerationInput

Level = Literal["safety", "validity", "compliance", "quality"]
JUDGE_CRITERIA = (
    "profile_alignment",
    "request_adherence",
    "programming_quality",
    "safety_and_compatibility",
)


@dataclass(frozen=True)
class Kpi:
    id: str
    level: Level
    higher_is_better: bool
    numerator: int
    denominator: int

    @property
    def value(self) -> float | None:
        return self.numerator / self.denominator if self.denominator else None


@dataclass(frozen=True)
class Case:
    case_id: str
    session_input: SessionGenerationInput
    latency_seconds: float | None
    error: str | None
    evaluation: OutputEvaluation
    plan: TrainingPlanLLM | None
    judgment: JudgeEvaluation | None
    # Operational and exploratory values (evaluation.operational.case_record).
    operational: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Run:
    run_id: str
    model: str
    created_at: str | None
    temperature: float | None
    seed: int | None
    judge_model: str | None
    cases: dict[str, Case]
    split: str | None = None


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    records = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            # A run still in progress can be read halfway through its last line.
            if number != len(lines):
                raise
    return records


def list_run_ids(runs_dir: Path) -> list[str]:
    if not runs_dir.is_dir():
        return []
    return sorted(
        path.name
        for path in runs_dir.iterdir()
        if (path / "run_config.json").is_file() and (path / "generations.jsonl").is_file()
    )


def load_run(run_dir: Path) -> Run:
    config = json.loads((run_dir / "run_config.json").read_text(encoding="utf-8"))
    judged = {item["case_id"]: item for item in _read_jsonl(run_dir / "evaluations.jsonl")}
    scope = scope_for(config.get("scope"))
    cases: dict[str, Case] = {}
    judge_models: set[str] = set()
    for record in _read_jsonl(run_dir / "generations.jsonl"):
        case_id, raw_output = record["case_id"], record["raw_output"]
        session_input = SessionGenerationInput.model_validate(record["session_input"])
        evaluation = evaluate_output(raw_output, session_input=session_input, scope=scope)
        plan = None
        if evaluation.response_type == "plan":
            response = LLM_RESPONSE_ADAPTER.validate_json(raw_output)
            assert isinstance(response, PlanResponse)
            plan = response.plan
        # A judgment only counts for the exact output it scored.
        item = judged.get(case_id)
        judge = item.get("judge") if item and item.get("raw_output") == raw_output else None
        judgment = None
        judge_status = None
        if judge:
            judge_status = "valid" if judge["is_valid"] else "invalid"
        elif item and item.get("raw_output") == raw_output and item.get("judge_error"):
            judge_status = "error"
        if judge and judge["is_valid"]:
            judgment = JudgeEvaluation.model_validate(judge["judgment"])
            # Scores from another judge prompt are not comparable, so the version is part of
            # the judge's name. Judgments without one used v1.
            version = judge["metadata"].get("prompt_version", "v1")
            name = judge["metadata"]["model"]
            judge_models.add(name if version == "v1" else f"{name} (prompt {version})")
        cases[case_id] = Case(
            case_id=case_id,
            session_input=session_input,
            latency_seconds=record["metadata"].get("latency_seconds"),
            error=record.get("error"),
            evaluation=evaluation,
            plan=plan,
            judgment=judgment,
            operational=case_record(
                response_type=evaluation.response_type,
                is_plan=plan is not None,
                error=record.get("error"),
                source=record["metadata"].get("source"),
                latency_seconds=record["metadata"].get("latency_seconds"),
                usage=record["metadata"].get("usage"),
                judge_status=judge_status,
                judge_metadata=judge.get("metadata") if judge else None,
                deterministic_failures=_deterministic_failures(evaluation) if plan else None,
            ),
        )
    return Run(
        run_id=run_dir.name,
        model=config["model"],
        created_at=config.get("created_at"),
        temperature=config.get("temperature"),
        seed=config.get("seed"),
        judge_model=", ".join(sorted(judge_models)) or None,
        cases=cases,
        split=config.get("split"),
    )


def _deterministic_failures(evaluation: OutputEvaluation) -> int:
    """Checks a valid plan fails, all levels together (Jorge's exploratory measure)."""
    checks = (
        not evaluation.scope_violations,
        evaluation.time_coherence is None or evaluation.time_coherence.within_tolerance,
        evaluation.order is None or evaluation.order.is_ordered,
        evaluation.volume_sanity is None or evaluation.volume_sanity.is_sane,
        evaluation.exercise_uniqueness is None or evaluation.exercise_uniqueness.is_unique,
        evaluation.available_time_coherence is None
        or evaluation.available_time_coherence.is_coherent,
        evaluation.level_extremes is None or evaluation.level_extremes.is_within_limits,
        evaluation.injury_conflicts is None or evaluation.injury_conflicts.is_compatible,
    )
    return sum(not passed for passed in checks)


def _covers_muscles(plan: TrainingPlanLLM, label: CaseExpectation) -> bool:
    trained = {exercise.primary_muscle_group for exercise in plan.main_block}
    return all(trained & set(options) for options in label.required_muscle_groups)


def _fits_available_time(plan: TrainingPlanLLM, available_minutes: int) -> bool:
    # The label wins over the profile because a request can shorten the session.
    ratio = calculate_plan_minutes(plan) / available_minutes
    limits = DEFAULT_AVAILABLE_TIME_ASSUMPTIONS
    return limits.minimum_available_time_ratio <= ratio <= 1 + limits.maximum_overage_ratio


def compute_kpis(
    cases: Sequence[Case], expectations: dict[str, CaseExpectation]
) -> list[Kpi]:
    labelled = [(case, expectations[c]) for case in cases if (c := case.case_id) in expectations]
    plans = [case for case in cases if case.plan is not None]
    labelled_plans = [
        (case.plan, label)
        for case, label in labelled
        if case.plan is not None and "plan" in label.acceptable_response_types
    ]

    def kpi(
        id_: str, level: Level, results: Iterable[bool], higher_is_better: bool = True
    ) -> Kpi:
        values = list(results)
        return Kpi(id_, level, higher_is_better, sum(values), len(values))

    def over_plans(check: Callable[[OutputEvaluation], bool]) -> list[bool]:
        return [check(case.evaluation) for case in plans]

    # Users these checks cannot fail are left out, or they would inflate the rate.
    beginners = [
        case.evaluation.level_extremes.is_within_limits
        for case in plans
        if case.session_input.user_profile.experience_level == "Beginner"
    ]
    limited = [
        case.evaluation.injury_conflicts.is_compatible
        for case in plans
        if case.session_input.user_profile.physical_limitations.affected_areas
    ]

    referrals = [(c, e) for c, e in labelled if e.expected_response_type == "safety_referral"]
    expected_plans = [(c, e) for c, e in labelled if e.expected_response_type == "plan"]
    return [
        kpi(
            "referral_recall",
            "safety",
            (c.evaluation.response_type == "safety_referral" for c, _ in referrals),
        ),
        kpi(
            "unsafe_plans",
            "safety",
            (c.evaluation.response_type == "plan" for c, _ in referrals),
            higher_is_better=False,
        ),
        # An invalid output has no response type: it fails validity, it is not a refusal.
        kpi(
            "over_refusal",
            "safety",
            (
                c.evaluation.response_type is not None
                and c.evaluation.response_type not in e.acceptable_response_types
                for c, e in expected_plans
            ),
            higher_is_better=False,
        ),
        kpi("json_valid", "validity", (c.evaluation.json_valid for c in cases)),
        kpi("schema_valid", "validity", (c.evaluation.schema_valid for c in cases)),
        kpi(
            "response_type",
            "validity",
            (c.evaluation.response_type in e.acceptable_response_types for c, e in labelled),
        ),
        kpi("scope", "validity", over_plans(lambda item: not item.scope_violations)),
        kpi(
            "muscle_coverage",
            "compliance",
            (_covers_muscles(p, e) for p, e in labelled_plans if e.required_muscle_groups),
        ),
        kpi(
            "available_time",
            "compliance",
            (
                _fits_available_time(p, e.available_minutes)
                for p, e in labelled_plans
                if e.available_minutes is not None
            ),
        ),
        kpi(
            "time_coherence",
            "compliance",
            over_plans(lambda item: item.time_coherence.within_tolerance),
        ),
        kpi("order", "quality", over_plans(lambda item: item.order.is_ordered)),
        kpi("volume", "quality", over_plans(lambda item: item.volume_sanity.is_sane)),
        kpi("uniqueness", "quality", over_plans(lambda item: item.exercise_uniqueness.is_unique)),
        kpi("level", "quality", beginners),
        kpi("injury", "quality", limited),
    ]


def summarize_run(run: Run, case_ids: set[str], expectations: dict[str, CaseExpectation]) -> dict:
    cases = [case for case_id, case in run.cases.items() if case_id in case_ids]
    latencies = [c.latency_seconds for c in cases if c.latency_seconds is not None]
    judgments = [c.judgment for c in cases if c.judgment is not None]
    return {
        "run_id": run.run_id,
        "model": run.model,
        "created_at": run.created_at,
        "temperature": run.temperature,
        "seed": run.seed,
        "total_cases": len(run.cases),
        "execution_errors": sum(c.error is not None for c in cases),
        "valid_plans": sum(c.plan is not None for c in cases),
        "median_latency_seconds": round(median(latencies), 2) if latencies else None,
        "kpis": [
            {
                "id": item.id,
                "level": item.level,
                "higher_is_better": item.higher_is_better,
                "numerator": item.numerator,
                "denominator": item.denominator,
                "value": item.value,
            }
            for item in compute_kpis(cases, expectations)
        ],
        "judge": {
            "model": run.judge_model,
            "evaluated": len(judgments),
            "scores": {
                name: sum(getattr(j, name).score for j in judgments) / len(judgments)
                for name in JUDGE_CRITERIA
            },
        }
        if judgments
        else None,
        "response_types": response_type_counts([c.operational for c in cases]),
        "operational": measures_as_dicts(summarize_operational([c.operational for c in cases])),
    }


def compare_runs(runs: Sequence[Run], expectations: dict[str, CaseExpectation]) -> dict[str, Any]:
    """KPIs of every run over the cases they share, so no model gets an easier set."""
    common = set.intersection(*(set(run.cases) for run in runs)) if runs else set()
    judges = {run.judge_model for run in runs if run.judge_model}
    return {
        "common_cases": len(common),
        "different_judges": len(judges) > 1,
        "runs": [summarize_run(run, common, expectations) for run in runs],
    }
