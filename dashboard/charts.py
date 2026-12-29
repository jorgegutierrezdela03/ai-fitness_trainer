"""Plotly figures used by the dashboard views."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from dashboard.metrics import response_type_report


def percentile_bars(run_results: list[dict[str, Any]], metric: str, title: str) -> go.Figure:
    rows = []
    for result in run_results:
        series = result["metrics"].get(metric) or {}
        if not isinstance(series, dict):
            continue
        for percentile in ("p50", "p90", "p95"):
            if series.get(percentile) is not None:
                rows.append(
                    {
                        "run": result["run"]["run_id"],
                        "percentile": percentile,
                        "value": series[percentile],
                    }
                )
    if not rows:
        return go.Figure().update_layout(title=f"{title}: sin datos disponibles")
    figure = px.bar(
        pd.DataFrame(rows), x="run", y="value", color="percentile", barmode="group", title=title
    )
    figure.update_layout(
        xaxis_title="Run", yaxis_title="Segundos" if "latency" in metric else "Tokens"
    )
    return figure


def run_distribution(run_results: list[dict[str, Any]], metric: str, title: str) -> go.Figure:
    rows = [
        {"run": result["run"]["run_id"], "value": case.get(metric)}
        for result in run_results
        for case in result["cases"]
        if isinstance(case.get(metric), (int, float))
    ]
    if not rows:
        return go.Figure().update_layout(title=f"{title}: sin datos disponibles")
    figure = px.box(pd.DataFrame(rows), x="run", y="value", points="all", title=title)
    figure.update_layout(yaxis_title="Segundos" if "latency" in metric else "Tokens")
    return figure


def category_accuracy(cases: list[dict[str, Any]]) -> go.Figure:
    rows = []
    for category in sorted({case["category"] for case in cases}):
        subset = [
            case
            for case in cases
            if case["category"] == category and case.get("response_type_correct") is not None
        ]
        if subset:
            rows.append(
                {
                    "category": category,
                    "accuracy": sum(case["response_type_correct"] is True for case in subset)
                    / len(subset),
                    "cases": len(subset),
                }
            )
    figure = (
        px.bar(
            pd.DataFrame(rows),
            x="category",
            y="accuracy",
            text="cases",
            title="Acierto de tipo de respuesta por categoría",
        )
        if rows
        else go.Figure()
    )
    figure.update_yaxes(range=[0, 1], tickformat=".0%")
    return figure


def response_recall(cases: list[dict[str, Any]]) -> go.Figure:
    rows = response_type_report(cases)
    rows = [row for row in rows if row["recall"] is not None]
    figure = (
        px.bar(
            pd.DataFrame(rows),
            x="response_type",
            y="recall",
            text="support",
            title="Recall por tipo esperado",
        )
        if rows
        else go.Figure()
    )
    figure.update_yaxes(range=[0, 1], tickformat=".0%")
    return figure


def confusion_heatmap(cases: list[dict[str, Any]]) -> go.Figure:
    from dashboard.metrics import RESPONSE_TYPES, confusion_rows

    rows = confusion_rows(cases)
    z = [[row[actual] for actual in (*RESPONSE_TYPES, "invalid")] for row in rows]
    figure = go.Figure(
        data=go.Heatmap(
            z=z,
            x=[*RESPONSE_TYPES, "invalid"],
            y=RESPONSE_TYPES,
            colorscale="Blues",
            text=z,
            texttemplate="%{text}",
            hovertemplate="Esperado: %{y}<br>Obtenido: %{x}<br>Casos: %{z}<extra></extra>",
        )
    )
    figure.update_layout(
        title="Matriz de confusión", xaxis_title="Obtenido", yaxis_title="Esperado"
    )
    return figure


def stability_boxplot(run_results: list[dict[str, Any]], metric: str) -> go.Figure:
    rows = []
    for result in run_results:
        value = result["metrics"].get(metric)
        if isinstance(value, (int, float)):
            rows.append({"run": result["run"]["run_id"], "value": value})
    if len(rows) < 2:
        return go.Figure().update_layout(
            title="Se necesitan al menos dos runs para mostrar estabilidad"
        )
    figure = px.box(
        pd.DataFrame(rows), y="value", points="all", title=f"Estabilidad entre runs: {metric}"
    )
    figure.update_layout(yaxis_title=metric)
    return figure


def comparison_bars(
    left: dict[str, Any], right: dict[str, Any], metrics: tuple[str, ...]
) -> go.Figure:
    rows = []
    for label, result in ((left["label"], left), (right["label"], right)):
        for metric in metrics:
            value = result["metrics"].get(metric)
            if isinstance(value, (int, float)):
                rows.append({"selection": label, "metric": metric, "value": value})
    return (
        px.bar(
            pd.DataFrame(rows),
            x="metric",
            y="value",
            color="selection",
            barmode="group",
            title="Comparación lado a lado",
        )
        if rows
        else go.Figure()
    )
