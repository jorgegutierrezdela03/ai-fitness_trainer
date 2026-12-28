"""Official KPIs (evaluation.kpis), the same figures as the app, the CLI and the experiment sheets.

The dashboard's own metrics (dashboard.metrics) are for exploration. These follow
docs/EVALUATION_PROTOCOL.md: each KPI keeps its numerator and denominator, and runs are compared
only on the cases they share.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import streamlit as st

from evaluation.datasets import all_expectations
from evaluation.experiments import KPI_TITLES, LEVEL_TITLES
from evaluation.kpis import JUDGE_CRITERIA, compute_kpis, load_run
from evaluation.operational import measures_as_dicts, response_type_counts, summarize_operational

REPO_ROOT = Path(__file__).resolve().parents[1]


@st.cache_data(show_spinner=False)
def official_kpis(
    run_paths: tuple[str, ...], case_ids: tuple[str, ...] | None = None
) -> tuple[dict[str, Any] | None, list[str]]:
    """KPIs of the cases of every run pooled; with case_ids, only those cases."""
    expectations = all_expectations(REPO_ROOT)
    cases = []
    judge_models: set[str] = set()
    warnings: list[str] = []
    for run_path in run_paths:
        try:
            run = load_run(REPO_ROOT / run_path)
        except Exception as exc:  # noqa: BLE001 - one damaged run must not stop the dashboard
            warnings.append(f"{Path(run_path).name}: no se pudieron calcular los KPI ({exc}).")
            continue
        if run.judge_model:
            judge_models.add(run.judge_model)
        cases.extend(
            case for case_id, case in run.cases.items() if case_ids is None or case_id in case_ids
        )
    if not cases:
        return None, warnings
    kpis = [
        {
            "KPI": KPI_TITLES.get(item.id, item.id),
            "Nivel": LEVEL_TITLES.get(item.level, item.level),
            "Valor": item.value,
            "Aciertos": item.numerator,
            "Casos": item.denominator,
            "Mejor si": "sube" if item.higher_is_better else "baja",
            "id": item.id,
        }
        for item in compute_kpis(cases, expectations)
    ]
    judgments = [case.judgment for case in cases if case.judgment is not None]
    scores = (
        {
            name: sum(getattr(j, name).score for j in judgments) / len(judgments)
            for name in JUDGE_CRITERIA
        }
        if judgments
        else {}
    )
    records = [case.operational for case in cases]
    return {
        "cases": len(cases),
        "operational": measures_as_dicts(summarize_operational(records)),
        "response_types": response_type_counts(records),
        "kpis": kpis,
        "judge_models": sorted(judge_models),
        "judged": len(judgments),
        "judge_scores": scores,
    }, warnings


def shared_case_ids(
    left: Iterable[dict[str, Any]], right: Iterable[dict[str, Any]]
) -> tuple[str, ...]:
    """Case ids generated on both sides, so neither side is scored on an easier set."""

    def ids(runs: Iterable[dict[str, Any]]) -> set[str]:
        return {
            str(row["case_id"]) for run in runs for row in run["generations"] if row.get("case_id")
        }

    return tuple(sorted(ids(left) & ids(right)))
