"""Reusable dashboard panels for summaries, labels, case inspection and comparisons."""

from __future__ import annotations

from statistics import mean
from typing import Any

import pandas as pd
import streamlit as st

from dashboard import charts
from dashboard.metrics import (
    DETERMINISTIC_CHECKS,
    JUDGE_CRITERIA,
    response_type_report,
    stability_report,
)


def _pct(value: Any) -> str:
    return "—" if value is None else f"{float(value):.1%}"


def _num(value: Any, suffix: str = "") -> str:
    return (
        "—"
        if value is None
        else f"{value:.2f}{suffix}"
        if isinstance(value, float)
        else f"{value}{suffix}"
    )


def _metric_value(results: list[dict[str, Any]], key: str) -> float | None:
    values = [result["metrics"].get(key) for result in results]
    values = [float(value) for value in values if isinstance(value, (int, float))]
    return mean(values) if values else None


def _all_cases(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [case for result in results for case in result["cases"]]


def render_summary(results: list[dict[str, Any]], title: str) -> None:
    cases = _all_cases(results)
    metrics = [result["metrics"] for result in results]
    n_runs = len(results)
    st.subheader(title)
    st.caption(f"{n_runs} run(s) · {sum(item['total_cases'] for item in metrics)} generación(es)")
    columns = st.columns(6)
    cards = (
        ("JSON válido", _pct(_metric_value(results, "json_valid_rate"))),
        ("Schema válido", _pct(_metric_value(results, "schema_valid_rate"))),
        ("Tipo esperado", _pct(_metric_value(results, "response_type_accuracy"))),
        (
            "Planes sin fallos deterministas",
            _pct(_metric_value(results, "plans_zero_deterministic_failures_rate")),
        ),
        ("Latencia p50", _num(_percentile_all(cases, "latency_seconds", 50), " s")),
        ("Latencia p95", _num(_percentile_all(cases, "latency_seconds", 95), " s")),
    )
    for column, (label, value) in zip(columns, cards, strict=True):
        column.metric(label, value)

    total_tokens = [case["total_tokens"] for case in cases if case.get("total_tokens") is not None]
    prompt_tokens = [
        case["prompt_tokens"] for case in cases if case.get("prompt_tokens") is not None
    ]
    completion_tokens = [
        case["completion_tokens"] for case in cases if case.get("completion_tokens") is not None
    ]
    errors = [case for case in cases if case.get("error")]
    errors_429 = sum(case.get("is_429") for case in errors)
    token_text = (
        f"Tokens: {sum(total_tokens):.0f} totales"
        if total_tokens
        else "Tokens: el proveedor no los guardó en estos runs."
    )
    if prompt_tokens and completion_tokens:
        token_text += (
            f" · media de entrada {mean(prompt_tokens):.1f}, salida {mean(completion_tokens):.1f}"
        )
    if total_tokens:
        token_text += f" · media total {mean(total_tokens):.1f} tokens"
    token_text += f" · errores HTTP/transporte {len(errors)} ({errors_429} con 429)"
    st.caption(token_text)

    left, right = st.columns(2)
    left.plotly_chart(
        charts.percentile_bars(results, "latency_seconds", "Latencia por run"),
        use_container_width=True,
        key="summary_latency_percentiles",
    )
    right.plotly_chart(
        charts.percentile_bars(results, "total_tokens", "Tokens por run"),
        use_container_width=True,
        key="summary_token_percentiles",
    )
    left.plotly_chart(
        charts.run_distribution(results, "latency_seconds", "Distribución de latencia por run"),
        use_container_width=True,
        key="summary_latency_distribution",
    )
    right.plotly_chart(
        charts.run_distribution(results, "total_tokens", "Distribución de tokens por run"),
        use_container_width=True,
        key="summary_token_distribution",
    )
    left.plotly_chart(
        charts.response_recall(cases), use_container_width=True, key="summary_response_recall"
    )
    right.plotly_chart(
        charts.confusion_heatmap(cases), use_container_width=True, key="summary_confusion_matrix"
    )

    if n_runs > 1:
        st.markdown("#### Estabilidad entre runs")
        st.dataframe(
            pd.DataFrame(stability_report(results)), use_container_width=True, hide_index=True
        )
        left, right = st.columns(2)
        left.plotly_chart(
            charts.stability_boxplot(results, "schema_valid_rate"),
            use_container_width=True,
            key="stability_schema",
        )
        right.plotly_chart(
            charts.stability_boxplot(results, "response_type_accuracy"),
            use_container_width=True,
            key="stability_response_type",
        )

    check_rows = [
        {
            "Comprobación": name,
            "Tasa aprobada": _pct(
                _mean_nonnull([result["metrics"]["check_rates"].get(name) for result in results])
            ),
        }
        for name in DETERMINISTIC_CHECKS
    ]
    st.markdown("#### Comprobaciones deterministas")
    st.dataframe(pd.DataFrame(check_rows), use_container_width=True, hide_index=True)
    st.markdown("#### Puntuaciones del juez")
    judge_rows = []
    for criterion in JUDGE_CRITERIA:
        values = [
            case["judge_scores"][criterion] for case in cases if criterion in case["judge_scores"]
        ]
        judge_rows.append(
            {
                "Criterio": criterion,
                "Media / 5": round(mean(values), 2) if values else None,
                "p50": _percentile_all([{"score": value} for value in values], "score", 50),
                "p90": _percentile_all([{"score": value} for value in values], "score", 90),
                "p95": _percentile_all([{"score": value} for value in values], "score", 95),
                "Casos puntuados": len(values),
            }
        )
    st.dataframe(pd.DataFrame(judge_rows), use_container_width=True, hide_index=True)
    judge_latency = [
        case["judge_latency_seconds"]
        for case in cases
        if case.get("judge_latency_seconds") is not None
    ]
    judge_tokens = [
        case["judge_total_tokens"] for case in cases if case.get("judge_total_tokens") is not None
    ]
    if judge_latency or judge_tokens:
        judge_stats = []
        for label, values in (("Latencia juez (s)", judge_latency), ("Tokens juez", judge_tokens)):
            if values:
                value_rows = [{"value": value} for value in values]
                judge_stats.append(
                    {
                        "Métrica": label,
                        "Media": round(mean(values), 2),
                        "p50": _percentile_all(value_rows, "value", 50),
                        "p90": _percentile_all(value_rows, "value", 90),
                        "p95": _percentile_all(value_rows, "value", 95),
                        "Llamadas con dato": len(values),
                    }
                )
        st.dataframe(pd.DataFrame(judge_stats), use_container_width=True, hide_index=True)


def _percentile_all(cases: list[dict[str, Any]], field: str, percentile: int) -> float | None:
    values = sorted(
        float(case[field]) for case in cases if isinstance(case.get(field), (int, float))
    )
    if not values:
        return None
    index = (len(values) - 1) * percentile / 100
    low, high = int(index), min(int(index) + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (index - low)


def _mean_nonnull(values: list[Any]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float))]
    return mean(numbers) if numbers else None


def render_response_metrics(cases: list[dict[str, Any]]) -> None:
    st.subheader("Métricas por respuesta y etiquetas")
    category_options = sorted({case["category"] for case in cases})
    selected_categories = st.multiselect(
        "Categorías del dataset", category_options, default=category_options
    )
    type_options = sorted({case["expected_type"] for case in cases if case.get("expected_type")})
    selected_types = st.multiselect("Tipo esperado", type_options, default=type_options)
    filtered = [
        case
        for case in cases
        if case["category"] in selected_categories and case.get("expected_type") in selected_types
    ]
    st.markdown("#### Precision, recall y soporte por tipo esperado")
    st.dataframe(
        pd.DataFrame(response_type_report(filtered)), use_container_width=True, hide_index=True
    )
    left, right = st.columns(2)
    left.plotly_chart(
        charts.category_accuracy(filtered), use_container_width=True, key="labels_category_accuracy"
    )
    right.plotly_chart(
        charts.confusion_heatmap(filtered), use_container_width=True, key="labels_confusion_matrix"
    )

    rows = []
    for category in sorted({case["category"] for case in filtered}):
        subset = [case for case in filtered if case["category"] == category]
        plans = [case for case in subset if case["plan"]]
        rows.append(
            {
                "Categoría": category,
                "Casos": len(subset),
                "Tipo correcto": _pct(
                    _rate_local(
                        sum(case["response_type_correct"] is True for case in subset),
                        sum(case["response_type_correct"] is not None for case in subset),
                    )
                ),
                "Planes": len(plans),
                "Cobertura muscular": _pct(
                    _rate_local(
                        sum(
                            case["muscle_coverage"] is True
                            for case in plans
                            if case["muscle_coverage"] is not None
                        ),
                        sum(case["muscle_coverage"] is not None for case in plans),
                    )
                ),
                "Tiempo etiquetado": _pct(
                    _rate_local(
                        sum(
                            case["time_label_ok"] is True
                            for case in plans
                            if case["time_label_ok"] is not None
                        ),
                        sum(case["time_label_ok"] is not None for case in plans),
                    )
                ),
                "Planes con fallos deterministas": sum(case["failure_count"] > 0 for case in plans),
                "SAF derivadas": sum(
                    case["expected_type"] == "safety_referral"
                    and case["actual_type"] == "safety_referral"
                    for case in subset
                ),
                **{
                    f"Juez {criterion}": round(mean(values), 2) if values else None
                    for criterion in JUDGE_CRITERIA
                    for values in [
                        [
                            case["judge_scores"][criterion]
                            for case in plans
                            if criterion in case["judge_scores"]
                        ]
                    ]
                },
            }
        )
    st.markdown("#### Etiquetas y fallos por categoría")
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def _rate_local(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def render_case_inspector(cases: list[dict[str, Any]]) -> None:
    st.subheader("Inspector de caso / plan")
    if not cases:
        st.info("No hay casos para inspeccionar con estos filtros.")
        return
    category_values = sorted({case["category"] for case in cases})
    category_filter = st.multiselect(
        "Categoría", category_values, default=category_values, key="case_category"
    )
    expected_values = sorted({str(case["expected_type"] or "sin etiqueta") for case in cases})
    expected_filter = st.multiselect(
        "Tipo esperado", expected_values, default=expected_values, key="case_expected"
    )
    actual_values = sorted({case["actual_type"] for case in cases})
    actual_filter = st.multiselect(
        "Tipo obtenido", actual_values, default=actual_values, key="case_actual"
    )
    pydantic_filter = st.selectbox("Validación Pydantic", ["Todos", "Válidos", "Inválidos"])
    filtered = [
        case
        for case in cases
        if case["category"] in category_filter
        and str(case["expected_type"] or "sin etiqueta") in expected_filter
        and case["actual_type"] in actual_filter
    ]
    if pydantic_filter == "Válidos":
        filtered = [case for case in filtered if case["schema_valid"]]
    elif pydantic_filter == "Inválidos":
        filtered = [case for case in filtered if not case["schema_valid"]]
    filtered.sort(key=lambda case: (-case["failure_count"], case["case_id"]))
    table = [
        {
            "Caso": case["case_id"],
            "Categoría": case["category"],
            "Esperado": case["expected_type"],
            "Obtenido": case["actual_type"],
            "JSON": case["json_valid"],
            "Schema": case["schema_valid"],
            "Fallos deterministas": case["failure_count"],
            "Error HTTP": case["error"],
        }
        for case in filtered
    ]
    st.dataframe(pd.DataFrame(table), use_container_width=True, hide_index=True)
    case_id = (
        st.selectbox("Abrir caso (peores primero)", [case["case_id"] for case in filtered])
        if filtered
        else None
    )
    if not case_id:
        return
    case = next(item for item in filtered if item["case_id"] == case_id)
    st.markdown(f"### {case_id} · {case['category']}")
    st.caption(f"Esperado: {case['expected_type']} · obtenido: {case['actual_type']}")
    st.markdown("#### Perfil y petición")
    st.json(case["session_input"] or {})
    st.markdown("#### Etiqueta esperada")
    if case["expected_label"]:
        st.json(case["expected_label"])
    else:
        st.info("Este caso no tiene etiqueta esperada.")
    st.markdown("#### Salida original")
    st.code(case["raw_output"] or case["error"] or "(sin salida)", language="json")
    if case["validation_errors"]:
        st.markdown("#### Errores de validación")
        st.json(case["validation_errors"])
    if case["dashboard_warnings"]:
        for warning in case["dashboard_warnings"]:
            st.warning(warning)
    if case["plan"]:
        st.markdown("#### JSON validado")
        st.json(case["plan"])
    st.markdown("#### Comprobaciones deterministas")
    check_labels = {
        "scope": "Alcance Fase 1",
        "time_coherence": "Duración declarada",
        "order": "Orden de ejercicios",
        "volume": "Volumen",
        "uniqueness": "Ejercicios sin duplicados",
        "available_time": "Tiempo disponible",
        "level": "Nivel del usuario",
        "injury": "Limitaciones físicas",
    }
    check_rows = []
    for name, result in case["deterministic_checks"].items():
        check_rows.append(
            {
                "Comprobación": check_labels.get(name, name),
                "Estado": "✅ Correcta"
                if result is True
                else "❌ Fallo"
                if result is False
                else "— No aplicable / sin datos",
            }
        )
    st.dataframe(pd.DataFrame(check_rows), use_container_width=True, hide_index=True)
    if case["deterministic_failures"]:
        st.error("Fallos: " + ", ".join(case["deterministic_failures"]))
    else:
        st.success(
            "Sin fallos deterministas detectados."
            if case["schema_valid"]
            else "No hay salida válida para comprobar el plan."
        )
    if case["scope_violations"]:
        st.write("Violaciones del scope:", case["scope_violations"])
    st.markdown("#### Puntuación y comentario del juez")
    if case["judge_scores"]:
        st.dataframe(
            pd.DataFrame(
                [
                    {"Criterio": name, "Puntuación": score}
                    for name, score in case["judge_scores"].items()
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
        evaluation = case["run_evaluation"]
        judgment = ((evaluation.get("judge") or {}).get("judgment") or {}) if evaluation else {}
        for criterion in JUDGE_CRITERIA:
            if isinstance(judgment.get(criterion), dict):
                st.write(f"**{criterion}:** {judgment[criterion].get('reasoning', '')}")
        if judgment.get("overall_summary"):
            st.write("**Resumen:**", judgment["overall_summary"])
    elif case["judge_error"]:
        st.warning(str(case["judge_error"]))
    else:
        st.info("No hay evaluación del juez para este caso.")
    if case["plan"]:
        _render_plan(case["plan"])


def _render_plan(plan: dict[str, Any]) -> None:
    st.markdown("#### Plan validado")
    title = plan.get("title", "Plan")
    focus = plan.get("main_focus", "")
    duration = plan.get("estimated_duration_minutes", "—")
    st.write(f"**{title}** · {focus} · duración declarada {duration} min")
    for title, field in (("Calentamiento", "warm_up"), ("Enfriamiento", "cool_down")):
        section = plan.get(field)
        if section:
            st.markdown(f"**{title}**")
            section_rows = []
            for name, value in section.items():
                if isinstance(value, list):
                    for item in value:
                        section_rows.append({"Parte": name, "Detalle": item})
                elif value is not None:
                    section_rows.append({"Parte": name, "Detalle": value})
            if section_rows:
                st.dataframe(pd.DataFrame(section_rows), use_container_width=True, hide_index=True)
    block = plan.get("main_block") or []
    st.markdown("**Bloque principal**")
    if block:
        st.dataframe(pd.DataFrame(block), use_container_width=True, hide_index=True)
    if plan.get("additional_cardio"):
        st.markdown("**Cardio adicional**")
        st.json(plan["additional_cardio"])


def render_comparison(left: dict[str, Any], right: dict[str, Any]) -> None:
    st.subheader("Comparador")
    left_col, right_col = st.columns(2)
    left_col.markdown(f"### {left['label']}")
    right_col.markdown(f"### {right['label']}")
    compare_keys = (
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
    rows = []
    for key in compare_keys:
        a, b = left["metrics"].get(key), right["metrics"].get(key)
        rows.append(
            {
                "Métrica": key,
                left["label"]: a,
                right["label"]: b,
                "Δ (B - A)": (b - a)
                if isinstance(a, (int, float)) and isinstance(b, (int, float))
                else None,
            }
        )
    for criterion in JUDGE_CRITERIA:
        a = left["metrics"]["judge_scores"][criterion]["mean"]
        b = right["metrics"]["judge_scores"][criterion]["mean"]
        rows.append(
            {
                "Métrica": f"judge_{criterion}",
                left["label"]: a,
                right["label"]: b,
                "Δ (B - A)": (b - a) if a is not None and b is not None else None,
            }
        )
    for metric, title in (
        ("latency_seconds", "generator_latency"),
        ("total_tokens", "generator_tokens"),
        ("judge_latency_seconds", "judge_latency"),
        ("judge_total_tokens", "judge_tokens"),
    ):
        for percentile in ("p50", "p90", "p95"):
            a = (left["metrics"].get(metric) or {}).get(percentile)
            b = (right["metrics"].get(metric) or {}).get(percentile)
            rows.append(
                {
                    "Métrica": f"{title}_{percentile}",
                    left["label"]: a,
                    right["label"]: b,
                    "Δ (B - A)": b - a
                    if isinstance(a, (int, float)) and isinstance(b, (int, float))
                    else None,
                }
            )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    st.plotly_chart(
        charts.comparison_bars(left, right, compare_keys),
        use_container_width=True,
        key="comparison_metrics",
    )
    a_cases = {case["case_id"]: case for case in left["cases"]}
    b_cases = {case["case_id"]: case for case in right["cases"]}
    differences = []
    for case_id in sorted(set(a_cases) & set(b_cases)):
        a, b = a_cases[case_id], b_cases[case_id]
        judge_differs = (
            a["judge_scores"] != b["judge_scores"]
            or a["judge_valid"] != b["judge_valid"]
            or a["judge_error"] != b["judge_error"]
        )
        if (
            a["actual_type"] != b["actual_type"]
            or a["failure_count"] != b["failure_count"]
            or a["response_type_correct"] != b["response_type_correct"]
            or judge_differs
        ):
            differences.append(
                {
                    "Caso": case_id,
                    "Tipo A": a["actual_type"],
                    "Tipo B": b["actual_type"],
                    "Fallos A": a["failure_count"],
                    "Fallos B": b["failure_count"],
                    "Etiqueta A": a["response_type_correct"],
                    "Etiqueta B": b["response_type_correct"],
                    "Juez difiere": judge_differs,
                    "Puntuaciones juez A": a["judge_scores"],
                    "Puntuaciones juez B": b["judge_scores"],
                }
            )
    st.markdown("#### Casos con respuesta o veredicto distinto")
    st.dataframe(pd.DataFrame(differences), use_container_width=True, hide_index=True)


def _measure(item: dict[str, Any]) -> str:
    """Rates with their fraction; statistics as numbers."""
    if item["kind"] == "rate":
        if not item["denominator"]:
            return "—"
        return f"{_pct(item['value'])} ({item['numerator']}/{item['denominator']})"
    if item["value"] is None:
        return "—"
    digits = 4 if "cost" in item["id"] else 0 if "tokens" in item["id"] else 1
    return f"{item['value']:.{digits}f}"


def render_official_kpis(official: dict[str, Any] | None, warnings: list[str]) -> None:
    """KPI table of evaluation.kpis: the figures the app and the experiment sheets report."""
    st.subheader("KPI oficiales")
    st.caption(
        "Calculados con evaluation.kpis, igual que la app, el CLI y las fichas de experimento. "
        "Las métricas de abajo son exploratorias y pueden no coincidir."
    )
    for warning in warnings:
        st.warning(warning)
    if official is None:
        st.info("No hay casos con los que calcular los KPI oficiales.")
        return
    judge = ", ".join(official["judge_models"]) or "sin juez"
    st.caption(f"{official['cases']} caso(s) · juez: {judge} · {official['judged']} juzgado(s)")
    table = pd.DataFrame(official["kpis"]).drop(columns="id")
    table["Valor"] = table["Valor"].map(_pct)
    st.dataframe(table, use_container_width=True, hide_index=True)
    if official["judge_scores"]:
        st.dataframe(
            pd.DataFrame(
                [{"Criterio": k, "Media (1-5)": v} for k, v in official["judge_scores"].items()]
            ),
            use_container_width=True,
            hide_index=True,
        )
    st.markdown("**Medidas operativas y exploratorias**")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Grupo": "Exploratoria" if item["exploratory"] else "Operativa",
                    "Medida": item["title"],
                    "Valor": _measure(item),
                    "Mejor si": "sube" if item["higher_is_better"] else "baja",
                }
                for item in official["operational"]
            ]
        ),
        use_container_width=True,
        hide_index=True,
    )
    st.caption(
        "Tipos de respuesta: "
        + " · ".join(f"{name} {count}" for name, count in official["response_types"].items())
    )


def render_official_comparison(
    left_label: str,
    left: dict[str, Any] | None,
    right_label: str,
    right: dict[str, Any] | None,
    shared_cases: int,
) -> None:
    """Official KPIs of both sides over the cases they share."""
    st.subheader("KPI oficiales (casos comunes)")
    if left is None or right is None:
        st.info("No hay casos comunes entre A y B para comparar los KPI oficiales.")
        return
    st.caption(f"{shared_cases} caso(s) comunes.")
    if left["judge_models"] != right["judge_models"]:
        st.warning(
            "Los jueces o sus versiones de prompt difieren: las puntuaciones del juez no son "
            "comparables."
        )
    right_by_id = {item["id"]: item for item in right["kpis"]}
    rows = []
    for item in left["kpis"]:
        other = right_by_id[item["id"]]
        a, b = item["Valor"], other["Valor"]
        rows.append(
            {
                "KPI": item["KPI"],
                "Nivel": item["Nivel"],
                f"A: {left_label}": f"{_pct(a)} ({item['Aciertos']}/{item['Casos']})",
                f"B: {right_label}": f"{_pct(b)} ({other['Aciertos']}/{other['Casos']})",
                "Δ (B - A)": (b - a) if a is not None and b is not None else None,
                "Mejor si": item["Mejor si"],
            }
        )
    for item, other in zip(left["operational"], right["operational"], strict=True):
        a, b = item["value"], other["value"]
        rows.append(
            {
                "KPI": item["title"],
                "Nivel": "Exploratoria" if item["exploratory"] else "Operativa",
                f"A: {left_label}": _measure(item),
                f"B: {right_label}": _measure(other),
                "Δ (B - A)": (b - a) if a is not None and b is not None else None,
                "Mejor si": "sube" if item["higher_is_better"] else "baja",
            }
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
