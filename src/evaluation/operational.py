"""Operational and exploratory measures, taken from Jorge's dashboard (dashboard/metrics.py).

They sit beside the KPIs of evaluation.kpis without changing them, so baseline comparisons stay
valid. They follow the protocol's reporting rules: a rate keeps its numerator and denominator,
and a measure without applicable cases is None. Exploratory measures are not in
docs/EVALUATION_PROTOCOL.md yet; they are shown so all runs can be compared on them, and they
are not used by the baseline criterion.

Each case is first reduced to a small dict (`case_record`), which is also what experiment
snapshots store, so a run and a snapshot are summarized by the same code.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median
from typing import Any, Literal

Kind = Literal["rate", "median", "p95", "total"]

RESPONSE_TYPES = ("plan", "clarification", "safety_referral", "out_of_scope", "invalid")


@dataclass(frozen=True)
class Measure:
    id: str
    title: str
    kind: Kind
    higher_is_better: bool | None
    exploratory: bool
    value: float | None
    numerator: int | None = None
    denominator: int | None = None


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def case_record(
    *,
    response_type: str | None,
    is_plan: bool,
    error: str | None,
    source: str | None,
    latency_seconds: float | None,
    usage: dict[str, Any] | None,
    judge_status: str | None,
    judge_metadata: dict[str, Any] | None,
    deterministic_failures: int | None,
) -> dict[str, Any]:
    """The per-case values the measures need, JSON-serializable."""
    usage = usage or {}
    judge_metadata = judge_metadata or {}
    judge_usage = judge_metadata.get("usage") or {}
    judge_latency_ms = _number(judge_metadata.get("latency_ms"))
    return {
        "response_type": response_type or "invalid",
        # Cases answered by the safety rules never reach the provider.
        "called_model": source != "rule",
        "http_429": bool(error and "429" in error),
        "transport_error": bool(error and "429" not in error),
        "latency_seconds": _number(latency_seconds),
        "total_tokens": _number(usage.get("total_tokens")),
        "cost": _number(usage.get("cost")),
        "judge_status": judge_status,
        "judge_latency_seconds": judge_latency_ms / 1000 if judge_latency_ms is not None else None,
        "judge_total_tokens": _number(judge_usage.get("total_tokens")),
        "judge_cost": _number(judge_usage.get("cost")),
        "deterministic_failures": deterministic_failures if is_plan else None,
    }


def _rate(
    id_: str,
    title: str,
    hits: Sequence[bool],
    higher_is_better: bool,
    exploratory: bool = False,
) -> Measure:
    numerator, denominator = sum(hits), len(hits)
    return Measure(
        id_,
        title,
        "rate",
        higher_is_better,
        exploratory,
        numerator / denominator if denominator else None,
        numerator,
        denominator,
    )


def _stat(id_: str, title: str, kind: Kind, values: Sequence[float]) -> Measure:
    if not values:
        value = None
    elif kind == "median":
        value = median(values)
    elif kind == "p95":
        ordered = sorted(values)
        position = (len(ordered) - 1) * 0.95
        low = int(position)
        high = min(low + 1, len(ordered) - 1)
        value = ordered[low] + (ordered[high] - ordered[low]) * (position - low)
    else:
        value = sum(values)
    # Lower is better for every statistic here: time, tokens and cost.
    return Measure(id_, title, kind, False, False, value, None, len(values))


def summarize_operational(records: Sequence[dict[str, Any]]) -> list[Measure]:
    """Measures over case records; records of older snapshots may lack some fields."""

    def values(field: str) -> list[float]:
        return [value for record in records if (value := record.get(field)) is not None]

    called = [record for record in records if record.get("called_model", True)]
    judged = [record for record in records if record.get("judge_status")]
    plans = [record for record in records if record.get("deterministic_failures") is not None]
    return [
        _stat("latency_p50", "Latencia del generador, mediana (s)", "median",
              values("latency_seconds")),
        _stat("latency_p95", "Latencia del generador, p95 (s)", "p95", values("latency_seconds")),
        _stat("tokens_median", "Tokens del generador por caso, mediana", "median",
              values("total_tokens")),
        _stat("cost_total", "Coste del generador (USD)", "total", values("cost")),
        _rate("http_429", "Respuestas 429 del proveedor",
              [bool(record.get("http_429")) for record in called], higher_is_better=False),
        _rate("transport_errors", "Otros errores de ejecución",
              [bool(record.get("transport_error")) for record in called], higher_is_better=False),
        _rate("judge_valid", "Juicios válidos",
              [record["judge_status"] == "valid" for record in judged], higher_is_better=True),
        _stat("judge_latency_p50", "Latencia del juez, mediana (s)", "median",
              values("judge_latency_seconds")),
        _stat("judge_tokens_median", "Tokens del juez por plan, mediana", "median",
              values("judge_total_tokens")),
        _stat("judge_cost_total", "Coste del juez (USD)", "total", values("judge_cost")),
        _rate(
            "plans_without_failures",
            "Planes sin ningún fallo determinista",
            [record["deterministic_failures"] == 0 for record in plans],
            higher_is_better=True,
            exploratory=True,
        ),
    ]


def response_type_counts(records: Sequence[dict[str, Any]]) -> dict[str, int]:
    """Distribution of response types, invalid outputs included (protocol, level 2)."""
    return {
        name: sum(record.get("response_type") == name for record in records)
        for name in RESPONSE_TYPES
    }


def measures_as_dicts(measures: Sequence[Measure]) -> list[dict[str, Any]]:
    return [measure.__dict__.copy() for measure in measures]
