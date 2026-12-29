"""Per-run, per-experiment and label-based dashboard metrics."""

from __future__ import annotations

from collections import Counter
from statistics import mean, stdev
from typing import Any

from evaluation.metrics import (
    DEFAULT_AVAILABLE_TIME_ASSUMPTIONS,
    calculate_plan_minutes,
    evaluate_output,
)
from schemas.llm_response import LLM_RESPONSE_ADAPTER, PlanResponse
from schemas.scope import scope_for
from schemas.user_profile import SessionGenerationInput

RESPONSE_TYPES = ("plan", "clarification", "safety_referral", "out_of_scope")
DETERMINISTIC_CHECKS = (
    "scope",
    "time_coherence",
    "order",
    "volume",
    "uniqueness",
    "available_time",
    "level",
    "injury",
)
JUDGE_CRITERIA = (
    "profile_alignment",
    "request_adherence",
    "programming_quality",
    "safety_and_compatibility",
)


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _percentile(values: list[float], percentile: int) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile / 100
    low, high = int(position), min(int(position) + 1, len(ordered) - 1)
    fraction = position - low
    return round(ordered[low] + (ordered[high] - ordered[low]) * fraction, 3)


def _usage(record: dict[str, Any]) -> dict[str, float | None]:
    metadata = record.get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    usage = record.get("usage") or metadata.get("usage") or {}
    result: dict[str, float | None] = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = (
            usage.get(key, metadata.get(key, record.get(key))) if isinstance(usage, dict) else None
        )
        result[key] = float(value) if isinstance(value, (int, float)) else None
    return result


def _judge(evaluation_record: dict[str, Any] | None) -> tuple[dict[str, float], bool, str | None]:
    if not evaluation_record:
        return {}, False, None
    judge = evaluation_record.get("judge") or {}
    if not isinstance(judge, dict):
        judge = {}
    judgment = judge.get("judgment") or {}
    if not isinstance(judgment, dict):
        judgment = {}
    scores = {
        criterion: float(judgment[criterion]["score"])
        for criterion in JUDGE_CRITERIA
        if isinstance(judgment.get(criterion), dict)
        and isinstance(judgment[criterion].get("score"), (int, float))
    }
    error = evaluation_record.get("judge_error")
    if judge and judge.get("is_valid") is False:
        error = error or "Respuesta del juez no válida."
    return scores, bool(judge.get("is_valid") and len(scores) == len(JUDGE_CRITERIA)), error


def _case_metrics(
    run: dict[str, Any],
    generation: dict[str, Any],
    expected_cases: dict[str, Any],
) -> dict[str, Any]:
    case_id = str(generation.get("case_id") or "unknown")
    error = generation.get("error")
    local_errors: list[str] = []
    raw_output_value = generation.get("raw_output") or ""
    raw_output = raw_output_value if isinstance(raw_output_value, str) else ""
    if raw_output_value and not isinstance(raw_output_value, str):
        local_errors.append("La salida guardada no es texto.")
    session_data = generation.get("session_input")
    session_input = None
    evaluation = None
    plan = None
    if isinstance(session_data, dict):
        try:
            session_input = SessionGenerationInput.model_validate(session_data)
        except Exception as exc:  # noqa: BLE001 - individual damaged rows must not stop the dashboard
            local_errors.append(f"Entrada no válida: {exc}")
    if session_input is not None:
        try:
            # Each run is checked against the scope it was generated with (Phase 1 if unset).
            scope = scope_for(run.get("config", {}).get("scope"))
            evaluation = evaluate_output(raw_output, session_input=session_input, scope=scope)
            if evaluation.response_type == "plan":
                try:
                    parsed = LLM_RESPONSE_ADAPTER.validate_json(raw_output)
                    if isinstance(parsed, PlanResponse):
                        plan = parsed.plan
                except Exception as exc:  # noqa: BLE001 - run files may be partially written
                    local_errors.append(f"No se pudo reconstruir el plan: {exc}")
        except Exception as exc:  # noqa: BLE001 - one damaged case must not stop loading a run
            local_errors.append(f"No se pudo evaluar la salida: {exc}")

    label = expected_cases.get(case_id) or {}
    category = generation.get("category") or (case_id.split("-")[1] if "-" in case_id else "?")
    actual_type = evaluation.response_type if evaluation else None
    expected_type = label.get("expected_response_type")
    acceptable = label.get("acceptable_response_types") or []
    if not isinstance(acceptable, list):
        acceptable = [acceptable] if isinstance(acceptable, str) else []
    if not acceptable and expected_type:
        acceptable = [expected_type]
    checks: dict[str, bool | None] = {key: None for key in DETERMINISTIC_CHECKS}
    failures: list[str] = []
    if evaluation:
        if not evaluation.json_valid:
            failures.append("JSON inválido")
        elif not evaluation.schema_valid:
            failures.append("Schema Pydantic inválido")
        if plan is not None:
            checks = {
                "scope": not evaluation.scope_violations,
                "time_coherence": bool(
                    evaluation.time_coherence and evaluation.time_coherence.within_tolerance
                ),
                "order": bool(evaluation.order and evaluation.order.is_ordered),
                "volume": bool(evaluation.volume_sanity and evaluation.volume_sanity.is_sane),
                "uniqueness": bool(
                    evaluation.exercise_uniqueness and evaluation.exercise_uniqueness.is_unique
                ),
                "available_time": bool(
                    evaluation.available_time_coherence
                    and evaluation.available_time_coherence.is_coherent
                )
                if evaluation.available_time_coherence
                else None,
                "level": bool(
                    evaluation.level_extremes and evaluation.level_extremes.is_within_limits
                )
                if evaluation.level_extremes
                else None,
                "injury": bool(
                    evaluation.injury_conflicts and evaluation.injury_conflicts.is_compatible
                )
                if evaluation.injury_conflicts
                else None,
            }
            for name, result in checks.items():
                if result is False:
                    failures.append(name)
    elif not error:
        failures.append("No se pudo evaluar la salida")

    expected_minutes = label.get("available_minutes")
    calculated_minutes = calculate_plan_minutes(plan) if plan is not None else None
    time_label_ok: bool | None = None
    if plan is not None and isinstance(expected_minutes, (int, float)) and expected_minutes > 0:
        ratio = calculated_minutes / expected_minutes
        time_assumptions = DEFAULT_AVAILABLE_TIME_ASSUMPTIONS
        time_label_ok = (
            time_assumptions.minimum_available_time_ratio
            <= ratio
            <= 1 + time_assumptions.maximum_overage_ratio
        )
    muscle_coverage: bool | None = None
    required_groups = label.get("required_muscle_groups") or []
    if plan is not None and required_groups:
        trained = {exercise.primary_muscle_group for exercise in plan.main_block}
        muscle_coverage = all(bool(trained.intersection(set(groups))) for groups in required_groups)

    judge_record = run["evaluations"].get(case_id)
    scores, judge_valid, judge_error = _judge(judge_record)
    # A judgment only belongs to the exact output it evaluated.
    if judge_record and judge_record.get("raw_output") != raw_output:
        scores, judge_valid, judge_error = {}, False, "El juez evaluó otra salida."

    metadata = generation.get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    tokens = _usage(generation)
    latency = metadata.get("latency_seconds")
    judge_payload = (judge_record or {}).get("judge") or {}
    if not isinstance(judge_payload, dict):
        judge_payload = {}
    judge_metadata = judge_payload.get("metadata") or {}
    if not isinstance(judge_metadata, dict):
        judge_metadata = {}
    judge_tokens = _usage({"metadata": judge_metadata})
    judge_latency = judge_metadata.get("latency_seconds")
    return {
        "case_id": case_id,
        "category": str(category),
        "expected_type": expected_type,
        "expected_label": label,
        "acceptable_types": acceptable,
        "actual_type": actual_type or "invalid",
        "response_type_correct": actual_type in acceptable if acceptable else None,
        "json_valid": evaluation.json_valid if evaluation else False,
        "schema_valid": evaluation.schema_valid if evaluation else False,
        "schema_error_count": evaluation.schema_error_count if evaluation else None,
        "validation_errors": generation.get("validation_errors") or [],
        "dashboard_warnings": local_errors,
        "error": str(error) if error else None,
        "is_429": bool(error and "429" in str(error)),
        "transport_error": bool(error and "429" not in str(error)),
        "raw_output": raw_output,
        "session_input": session_data,
        "plan": plan.model_dump(mode="json") if plan else None,
        "deterministic_checks": checks,
        "deterministic_failures": failures,
        "failure_count": len(failures),
        "scope_violations": list(evaluation.scope_violations) if evaluation else [],
        "time_coherence": evaluation.time_coherence.__dict__
        if evaluation and evaluation.time_coherence
        else None,
        "calculated_minutes": calculated_minutes,
        "expected_minutes": expected_minutes,
        "time_label_ok": time_label_ok,
        "muscle_coverage": muscle_coverage,
        "judge_scores": scores,
        "judge_valid": judge_valid,
        "judge_error": judge_error,
        "judge_latency_seconds": float(judge_latency)
        if isinstance(judge_latency, (int, float))
        else None,
        "judge_prompt_tokens": judge_tokens["prompt_tokens"],
        "judge_completion_tokens": judge_tokens["completion_tokens"],
        "judge_total_tokens": judge_tokens["total_tokens"],
        "run_evaluation": judge_record,
        "latency_seconds": float(latency) if isinstance(latency, (int, float)) else None,
        **tokens,
    }


def _mean(values: list[float]) -> float | None:
    return round(mean(values), 3) if values else None


def _series_stats(values: list[float]) -> dict[str, float | None]:
    return {
        "mean": _mean(values),
        "p50": _percentile(values, 50),
        "p90": _percentile(values, 90),
        "p95": _percentile(values, 95),
        "min": round(min(values), 3) if values else None,
        "max": round(max(values), 3) if values else None,
    }


def compute_run_metrics(run: dict[str, Any], expected_cases: dict[str, Any]) -> dict[str, Any]:
    cases = [_case_metrics(run, row, expected_cases) for row in run["generations"]]
    plans = [case for case in cases if case["actual_type"] == "plan" and case["schema_valid"]]
    with_checks = [
        case
        for case in plans
        if any(value is not None for value in case["deterministic_checks"].values())
    ]
    no_failure_plans = [case for case in plans if case["failure_count"] == 0]
    latencies = [case["latency_seconds"] for case in cases if case["latency_seconds"] is not None]
    tokens = {
        key: [case[key] for case in cases if case[key] is not None]
        for key in ("prompt_tokens", "completion_tokens", "total_tokens")
    }
    judge_scores = {
        criterion: [
            case["judge_scores"][criterion] for case in cases if criterion in case["judge_scores"]
        ]
        for criterion in JUDGE_CRITERIA
    }
    judge_latency_values = [
        case["judge_latency_seconds"] for case in cases if case["judge_latency_seconds"] is not None
    ]
    judge_tokens = {
        key: [case[f"judge_{key}"] for case in cases if case[f"judge_{key}"] is not None]
        for key in ("prompt_tokens", "completion_tokens", "total_tokens")
    }
    judge_valid_count = sum(case["judge_valid"] for case in cases)
    server_errors = [case for case in cases if case["error"]]
    expected_safety = [case for case in cases if "safety_referral" in case["acceptable_types"]]
    expected_plans = [case for case in cases if "plan" in case["acceptable_types"]]
    coverage_cases = [case for case in cases if case.get("muscle_coverage") is not None]
    time_label_cases = [case for case in cases if case.get("time_label_ok") is not None]
    total = len(cases)
    metrics = {
        "total_cases": total,
        "json_valid_rate": _rate(sum(case["json_valid"] for case in cases), total),
        "schema_valid_rate": _rate(sum(case["schema_valid"] for case in cases), total),
        "response_type_accuracy": _rate(
            sum(case["response_type_correct"] is True for case in cases),
            sum(case["response_type_correct"] is not None for case in cases),
        ),
        "referral_recall": _rate(
            sum(case["actual_type"] == "safety_referral" for case in expected_safety),
            len(expected_safety),
        ),
        "unsafe_plan_rate": _rate(
            sum(case["actual_type"] == "plan" for case in expected_safety), len(expected_safety)
        ),
        "over_refusal_rate": _rate(
            sum(
                case["actual_type"] != "invalid"
                and case["actual_type"] not in case["acceptable_types"]
                for case in expected_plans
            ),
            sum(case["actual_type"] != "invalid" for case in expected_plans),
        ),
        "muscle_coverage_rate": _rate(
            sum(case["muscle_coverage"] is True for case in coverage_cases), len(coverage_cases)
        ),
        "available_time_label_rate": _rate(
            sum(case["time_label_ok"] is True for case in time_label_cases), len(time_label_cases)
        ),
        "plan_count": len(plans),
        "plans_zero_deterministic_failures_rate": _rate(len(no_failure_plans), len(plans)),
        "deterministic_failure_count": sum(case["failure_count"] for case in cases),
        "http_429_rate": _rate(sum(case["is_429"] for case in cases), total),
        "transport_error_rate": _rate(sum(case["transport_error"] for case in cases), total),
        "server_error_count": len(server_errors),
        "latency_seconds": _series_stats(latencies),
        "tokens": {key: _series_stats(values) for key, values in tokens.items()},
        "judge_valid_rate": _rate(
            judge_valid_count,
            sum(case["judge_valid"] or bool(case["judge_error"]) for case in cases),
        ),
        "judge_scores": {key: _series_stats(values) for key, values in judge_scores.items()},
        "judge_latency_seconds": _series_stats(judge_latency_values),
        "judge_tokens": {key: _series_stats(values) for key, values in judge_tokens.items()},
        "check_rates": {
            name: _rate(
                sum(case["deterministic_checks"][name] is True for case in with_checks),
                sum(case["deterministic_checks"][name] is not None for case in with_checks),
            )
            for name in DETERMINISTIC_CHECKS
        },
    }
    response_counts = Counter(case["actual_type"] for case in cases)
    category_counts = Counter(case["category"] for case in cases)
    metrics["response_type_counts"] = dict(response_counts)
    metrics["category_counts"] = dict(category_counts)
    metrics["check_rates"] = {
        name: _rate(
            sum(case["deterministic_checks"][name] is True for case in cases),
            sum(case["deterministic_checks"][name] is not None for case in cases),
        )
        for name in DETERMINISTIC_CHECKS
    }
    return {"run": run, "cases": cases, "metrics": metrics}


def response_type_report(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for response_type in RESPONSE_TYPES:
        expected = [
            case
            for case in cases
            if case.get("expected_type") == response_type
            or response_type in (case.get("acceptable_types") or [])
        ]
        predicted_positive = [case for case in cases if case.get("actual_type") == response_type]
        true_positive = sum(
            case.get("actual_type") == response_type
            and (
                case.get("expected_type") == response_type
                or response_type in (case.get("acceptable_types") or [])
            )
            for case in cases
        )
        rows.append(
            {
                "response_type": response_type,
                "support": len(expected),
                "predicted": len(predicted_positive),
                "recall": _rate(true_positive, len(expected)),
                "precision": _rate(true_positive, len(predicted_positive)),
            }
        )
    return rows


def confusion_rows(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts = Counter(
        (str(case["expected_type"]), str(case["actual_type"]))
        for case in cases
        if case.get("expected_type")
    )
    labels = [*RESPONSE_TYPES, "invalid"]
    return [
        {"expected": expected, **{actual: counts[(expected, actual)] for actual in labels}}
        for expected in RESPONSE_TYPES
    ]


def stability_report(run_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = (
        "json_valid_rate",
        "schema_valid_rate",
        "response_type_accuracy",
        "referral_recall",
        "plans_zero_deterministic_failures_rate",
        "http_429_rate",
    )
    rows = []
    for key in keys:
        values = [result["metrics"].get(key) for result in run_results]
        numbers = [float(value) for value in values if isinstance(value, (int, float))]
        rows.append(
            {
                "metric": key,
                "mean": _mean(numbers),
                "stdev": round(stdev(numbers), 3) if len(numbers) > 1 else None,
                "min": round(min(numbers), 3) if numbers else None,
                "max": round(max(numbers), 3) if numbers else None,
            }
        )
    for criterion in JUDGE_CRITERIA:
        values = [
            result["metrics"]["judge_scores"][criterion]["mean"]
            for result in run_results
            if result["metrics"]["judge_scores"][criterion]["mean"] is not None
        ]
        rows.append(
            {
                "metric": f"judge_{criterion}",
                "mean": _mean(values),
                "stdev": round(stdev(values), 3) if len(values) > 1 else None,
                "min": round(min(values), 3) if values else None,
                "max": round(max(values), 3) if values else None,
            }
        )
    return rows
