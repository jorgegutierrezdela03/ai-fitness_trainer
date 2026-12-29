"""Streamlit dashboard for inspecting and comparing LLM experiment runs."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from statistics import mean
from typing import Any

import streamlit as st
from dotenv import load_dotenv

from evaluation.datasets import SPLIT_NAMES

# Streamlit may put only this file's directory on sys.path when launched from dashboard/.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.loaders import (  # noqa: E402
    group_experiments,
    load_expected,
    load_runs,
)
from dashboard.metrics import JUDGE_CRITERIA, compute_run_metrics  # noqa: E402
from dashboard.official import official_kpis, shared_case_ids  # noqa: E402
from dashboard.views import (  # noqa: E402
    render_case_inspector,
    render_comparison,
    render_official_comparison,
    render_official_kpis,
    render_response_metrics,
    render_summary,
)

load_dotenv()

DEFAULT_ROOT = os.getenv("OUTPUT_DIR", "data/evaluation/runs")
if Path(DEFAULT_ROOT).is_absolute():
    DEFAULT_ROOT = "data/evaluation/runs"


def _percentile(values: list[float], percentile: int) -> float:
    position = (len(values) - 1) * percentile / 100
    low, high = int(position), min(int(position) + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (position - low)


def _aggregate_selection(label: str, results: list[dict[str, Any]]) -> dict[str, Any]:
    metric_keys = (
        "json_valid_rate",
        "schema_valid_rate",
        "response_type_accuracy",
        "referral_recall",
        "unsafe_plan_rate",
        "over_refusal_rate",
        "muscle_coverage_rate",
        "available_time_label_rate",
        "plans_zero_deterministic_failures_rate",
        "http_429_rate",
        "judge_valid_rate",
    )
    metrics: dict[str, Any] = {
        key: mean(
            [result["metrics"][key] for result in results if result["metrics"].get(key) is not None]
        )
        if any(result["metrics"].get(key) is not None for result in results)
        else None
        for key in metric_keys
    }
    metrics["judge_scores"] = {
        criterion: {"mean": mean(values) if values else None}
        for criterion in JUDGE_CRITERIA
        for values in [
            [
                result["metrics"]["judge_scores"][criterion]["mean"]
                for result in results
                if result["metrics"]["judge_scores"][criterion]["mean"] is not None
            ]
        ]
    }
    cases = [case for result in results for case in result["cases"]]
    for field in ("latency_seconds", "total_tokens", "judge_latency_seconds", "judge_total_tokens"):
        values = sorted(float(case[field]) for case in cases if case.get(field) is not None)
        metrics[field] = {key: None for key in ("mean", "p50", "p90", "p95", "min", "max")}
        if values:
            metrics[field] = {
                "mean": mean(values),
                "p50": _percentile(values, 50),
                "p90": _percentile(values, 90),
                "p95": _percentile(values, 95),
                "min": min(values),
                "max": max(values),
            }
    return {"label": label, "metrics": metrics, "cases": cases}


def _render_official_comparison(
    left_label: str,
    left_runs: list[dict[str, Any]],
    right_label: str,
    right_runs: list[dict[str, Any]],
) -> None:
    shared = shared_case_ids(left_runs, right_runs)
    left, left_warnings = official_kpis(tuple(run["path"] for run in left_runs), shared)
    right, right_warnings = official_kpis(tuple(run["path"] for run in right_runs), shared)
    for warning in left_warnings + right_warnings:
        st.warning(warning)
    render_official_comparison(left_label, left, right_label, right, len(shared))
    st.divider()


st.set_page_config(page_title="Experimentos LLM · FitEvidence", layout="wide")
st.title("Seguimiento de experimentos LLM")
st.caption("Runs de generación, validación determinista y evaluación con juez.")

with st.sidebar:
    st.header("Selección")
    root_text = st.text_input(
        "Carpeta raíz de runs (relativa al proyecto)",
        value=DEFAULT_ROOT,
        help="Ejemplo: data/evaluation/runs. No se muestran rutas absolutas.",
    ).strip()
    if st.button("Actualizar archivos", use_container_width=True):
        st.cache_data.clear()
    all_runs, load_warnings = load_runs(root_text)
    expected, expected_warnings = load_expected()
    if not expected.get("cases"):
        st.warning("No se cargaron las etiquetas esperadas de ningún bloque.")
    split_filter = st.selectbox("Split", ["Todos", *SPLIT_NAMES])

filtered_runs = [
    run for run in all_runs if split_filter == "Todos" or run["config"].get("split") == split_filter
]
if load_warnings:
    with st.expander(f"Avisos de archivos ({len(load_warnings)})"):
        for warning in load_warnings[:30]:
            st.warning(warning)
if expected_warnings:
    for warning in expected_warnings:
        st.warning(warning)
if not filtered_runs:
    st.info("No hay runs en esa carpeta y split. Genera un run y vuelve a actualizar.")
    st.stop()

for run in filtered_runs:
    run["evaluations"] = run["evaluations"]
    # Build case metrics once per run; loaders retain the original records for traceability.
    run["dashboard_result"] = compute_run_metrics(run, expected.get("cases", {}))

experiments = group_experiments(filtered_runs)
experiment_keys = list(experiments)

with st.sidebar:
    experiment_key = st.selectbox("Experimento", experiment_keys)
    chosen_experiment_runs = experiments[experiment_key]
    run_choices = ["Agregado del experimento", *[run["run_id"] for run in chosen_experiment_runs]]
    selected_run = st.selectbox("Vista", run_choices)
    comparison_mode = st.toggle("Modo comparación", value=False)

if selected_run == "Agregado del experimento":
    selected_runs = chosen_experiment_runs
    selected_results = [run["dashboard_result"] for run in chosen_experiment_runs]
    title = f"Experimento: {chosen_experiment_runs[0]['experiment_name']}"
    description = chosen_experiment_runs[0]["experiment_description"]
else:
    selected_runs = [run for run in chosen_experiment_runs if run["run_id"] == selected_run]
    selected_results = [
        next(
            run["dashboard_result"]
            for run in chosen_experiment_runs
            if run["run_id"] == selected_run
        )
    ]
    title = f"Run: {selected_run}"
    description = next(
        run["experiment_description"]
        for run in chosen_experiment_runs
        if run["run_id"] == selected_run
    )
if description:
    st.caption(description)

cases = [case for result in selected_results for case in result["cases"]]
tab_summary, tab_labels, tab_inspector, tab_compare = st.tabs(
    ["Resumen", "Tipos y etiquetas", "Inspector", "Comparar"]
)
with tab_summary:
    render_official_kpis(*official_kpis(tuple(run["path"] for run in selected_runs)))
    st.divider()
    render_summary(selected_results, title)
with tab_labels:
    render_response_metrics(cases)
with tab_inspector:
    render_case_inspector(cases)
with tab_compare:
    if not comparison_mode:
        st.info(
            "Activa 'Modo comparación' en la barra lateral para elegir dos experimentos o runs."
        )
    else:
        unit_mode = st.radio("Comparar", ["Experimentos", "Runs"], horizontal=True)
        if unit_mode == "Experimentos":
            options = list(experiments)
            if len(options) < 2:
                st.info("Necesitas al menos dos configuraciones de experimento para comparar.")
            else:
                first, second = st.columns(2)
                left_key = first.selectbox("Experimento A", options, index=0)
                right_options = [option for option in options if option != left_key]
                right_key = second.selectbox("Experimento B", right_options)
                if left_key and right_key:
                    left = _aggregate_selection(
                        left_key, [run["dashboard_result"] for run in experiments[left_key]]
                    )
                    right = _aggregate_selection(
                        right_key, [run["dashboard_result"] for run in experiments[right_key]]
                    )
                    _render_official_comparison(
                        left_key, experiments[left_key], right_key, experiments[right_key]
                    )
                    render_comparison(left, right)
        else:
            run_options = [run for run in filtered_runs]
            if len(run_options) < 2:
                st.info("Necesitas al menos dos runs para comparar.")
            else:
                labels = [f"{run['experiment_name']} · {run['run_id']}" for run in run_options]
                first, second = st.columns(2)
                left_index = first.selectbox(
                    "Run A", range(len(labels)), format_func=lambda i: labels[i], index=0
                )
                right_indexes = [i for i in range(len(labels)) if i != left_index]
                right_index = second.selectbox(
                    "Run B", right_indexes, format_func=lambda i: labels[i]
                )
                left_run, right_run = run_options[left_index], run_options[right_index]
                left = _aggregate_selection(labels[left_index], [left_run["dashboard_result"]])
                right = _aggregate_selection(labels[right_index], [right_run["dashboard_result"]])
                _render_official_comparison(
                    labels[left_index], [left_run], labels[right_index], [right_run]
                )
                render_comparison(left, right)
