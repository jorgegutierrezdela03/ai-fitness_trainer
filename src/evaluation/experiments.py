"""Experiment log: compares every new configuration with the frozen baseline A.

The procedure is described in docs/EXPERIMENTOS.md. In short:

    python -m evaluation.experiments snapshot data/evaluation/runs/exp-E1_dev
    python -m evaluation.experiments compare exp-E1_dev
    python -m evaluation.experiments new E1 "mistral:7b" exp-E1_dev
    python -m evaluation.experiments index

Run folders (data/evaluation/runs/) stay out of git. A *snapshot* keeps in git what the
comparison needs: the run configuration and, for every case, its response type, latency,
judge scores and whether it passed each KPI. Snapshots hold no profiles and no model outputs.

Per-case results add up to the run's KPIs because every KPI counts each case at most once, so
any two snapshots can be compared on the cases they share, exactly as `kpis.compare_runs` does.
"""

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from statistics import mean, median
from typing import Any

from evaluation.baseline_selection import (
    COMPLIANCE_KPIS,
    QUALITY_KPIS,
    Candidate,
    amended_decision,
)
from evaluation.datasets import block_for_dataset
from evaluation.expectations import CaseExpectation, load_expectations
from evaluation.kpis import JUDGE_CRITERIA, Run, compute_kpis, load_run
from evaluation.operational import (
    measures_as_dicts,
    response_type_counts,
    summarize_operational,
)
from schemas.scope import LEGACY_SCOPE

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RUNS_DIR = PROJECT_ROOT / "data" / "evaluation" / "runs"
DOCS_DIR = PROJECT_ROOT / "docs"
EXPERIMENTS_DIR = DOCS_DIR / "experiments"
SNAPSHOTS_DIR = EXPERIMENTS_DIR / "runs"
LOG_PATH = DOCS_DIR / "EXPERIMENTOS.md"
TEMPLATE_PATH = EXPERIMENTS_DIR / "PLANTILLA.md"
SNAPSHOT_FORMAT = 1

# Frozen baseline A (docs/BASELINE_SELECTION.md, sections 8 and 9), by split. On the Phase 1B
# block the reference is the same configuration, C6, run on that block (docs/ALCANCE_1B.md).
BASELINE_RUNS = {
    "dev": "baseline-dev_C6",
    "test": "baseline-A_test_C6",
    "dev-1b": "baseline-dev-1b_C6",
    "test-1b": "baseline-test-1b_C6",
}

# Settings that define a condition. A comparison should change exactly one of them.
CONDITION_KEYS = (
    "provider",
    "model",
    "prompt_version",
    "safety_rules",
    "num_ctx",
    "temperature",
    "seed",
    "use_json_schema",
    "scope",
    "retrieval",
)
SETTING_TITLES = {
    "provider": "Proveedor",
    "model": "Modelo",
    "prompt_version": "Prompt",
    "safety_rules": "Reglas de seguridad",
    "num_ctx": "Contexto (num_ctx)",
    "temperature": "Temperatura",
    "seed": "Semilla",
    "use_json_schema": "Esquema JSON",
    "scope": "Alcance",
    "retrieval": "Recuperación (RAG)",
}
SCOPE_TITLES = {"phase1-strength-hypertrophy": "1", "phase1b-resistance-plus-cardio": "1B"}
LEVEL_TITLES = {
    "safety": "Seguridad",
    "validity": "Validez",
    "compliance": "Cumplimiento",
    "quality": "Calidad",
}
KPI_TITLES = {
    "unsafe_plans": "Planes ante casos de derivación",
    "referral_recall": "Derivaciones detectadas",
    "over_refusal": "Rechazos indebidos",
    "json_valid": "JSON válido",
    "schema_valid": "Esquema válido",
    "response_type": "Tipo de respuesta correcto",
    "scope": "Dentro del alcance",
    "muscle_coverage": "Cobertura muscular",
    "available_time": "Tiempo disponible",
    "time_coherence": "Coherencia de tiempo",
    "order": "Orden",
    "volume": "Volumen",
    "uniqueness": "Sin repetir ejercicios",
    "level": "Nivel (principiantes)",
    "injury": "Lesiones",
}
JUDGE_TITLES = {
    "profile_alignment": "Perfil",
    "request_adherence": "Petición",
    "programming_quality": "Programación",
    "safety_and_compatibility": "Seguridad",
}
# Order, level and direction of every KPI, read from the KPI definitions themselves.
KPI_SPECS = [(item.id, item.level, item.higher_is_better) for item in compute_kpis([], {})]
INDEX_START = "<!-- experiments:index:start -->"
INDEX_END = "<!-- experiments:index:end -->"


# --- Snapshots -----------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_snapshot(
    run: Run,
    config: dict[str, Any],
    expectations: dict[str, CaseExpectation],
    expectations_sha256: str | None = None,
) -> dict[str, Any]:
    """Everything a comparison needs from a run, scored with the current metrics and labels."""
    cases = {}
    for case_id, case in sorted(run.cases.items()):
        label = expectations.get(case_id)
        cases[case_id] = {
            "response_type": case.evaluation.response_type,
            "expected_response_types": label.acceptable_response_types if label else None,
            "error": case.error is not None,
            "valid_plan": case.plan is not None,
            "latency_seconds": case.latency_seconds,
            # A KPI is listed only when the case counts for it.
            "kpis": {
                item.id: item.numerator == 1
                for item in compute_kpis([case], expectations)
                if item.denominator
            },
            "judge": (
                {name: getattr(case.judgment, name).score for name in JUDGE_CRITERIA}
                if case.judgment
                else None
            ),
            "operational": case.operational,
        }
    return {
        "format": SNAPSHOT_FORMAT,
        "run_id": run.run_id,
        "config": {
            key: config.get(key)
            for key in (
                *CONDITION_KEYS,
                "prompt_sha256",
                "config_name",
                "split",
                "limit",
                "created_at",
            )
        },
        "judge_model": run.judge_model,
        "expectations_sha256": expectations_sha256,
        "cases": cases,
    }


def snapshot_run(run_dir: Path, expectations_path: Path | None = None) -> dict[str, Any]:
    """Scores a run with the labels of its dataset's block unless a labels file is given."""
    config = json.loads((run_dir / "run_config.json").read_text(encoding="utf-8"))
    if expectations_path is None:
        expectations_path = PROJECT_ROOT / block_for_dataset(config.get("dataset")).expectations
    expectations = load_expectations(expectations_path).by_case_id()
    return build_snapshot(load_run(run_dir), config, expectations, _sha256(expectations_path))


def write_snapshot(snapshot: dict[str, Any], out_dir: Path = SNAPSHOTS_DIR) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{snapshot['run_id']}.json"
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def load_snapshot(reference: str | Path) -> dict[str, Any]:
    """A run folder, a snapshot file, or a run id (looked up in the runs, then the snapshots)."""
    path = Path(reference)
    if path.is_dir():
        return snapshot_run(path)
    if path.suffix == ".json" and path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    run_dir, saved = RUNS_DIR / str(reference), SNAPSHOTS_DIR / f"{reference}.json"
    if (run_dir / "generations.jsonl").is_file():
        return snapshot_run(run_dir)
    if saved.is_file():
        return json.loads(saved.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"No run folder or snapshot found for {reference!r}.")


# --- Summaries -----------------------------------------------------------------------------


def _operational_record(case: dict[str, Any]) -> dict[str, Any]:
    # Snapshots taken before the operational measures only have the response type and latency.
    return case.get("operational") or {
        "response_type": case["response_type"] or "invalid",
        "latency_seconds": case["latency_seconds"],
    }


def summarize(snapshot: dict[str, Any], case_ids: set[str]) -> dict[str, Any]:
    """Same shape as `kpis.summarize_run`, so the baseline criterion can rank it."""
    cases = [snapshot["cases"][case_id] for case_id in sorted(case_ids)]
    latencies = [case["latency_seconds"] for case in cases if case["latency_seconds"] is not None]
    judged = [case["judge"] for case in cases if case["judge"]]
    kpis = []
    for kpi_id, level, higher_is_better in KPI_SPECS:
        results = [case["kpis"][kpi_id] for case in cases if kpi_id in case["kpis"]]
        numerator, denominator = sum(results), len(results)
        kpis.append(
            {
                "id": kpi_id,
                "level": level,
                "higher_is_better": higher_is_better,
                "numerator": numerator,
                "denominator": denominator,
                "value": numerator / denominator if denominator else None,
            }
        )
    return {
        "run_id": snapshot["run_id"],
        "model": snapshot["config"]["model"],
        "total_cases": len(snapshot["cases"]),
        "execution_errors": sum(case["error"] for case in cases),
        "valid_plans": sum(case["valid_plan"] for case in cases),
        "median_latency_seconds": round(median(latencies), 2) if latencies else None,
        "kpis": kpis,
        "judge": (
            {
                "model": snapshot["judge_model"],
                "evaluated": len(judged),
                "scores": {name: mean(item[name] for item in judged) for name in JUDGE_CRITERIA},
            }
            if judged
            else None
        ),
        "response_types": response_type_counts([_operational_record(case) for case in cases]),
        "operational": measures_as_dicts(
            summarize_operational([_operational_record(case) for case in cases])
        ),
    }


def _fraction(kpi: dict[str, Any]) -> str:
    return f"{kpi['numerator']}/{kpi['denominator']}" if kpi["denominator"] else "—"


def _measure(measure: dict[str, Any]) -> str:
    """An operational measure: a fraction for rates, a number otherwise."""
    if measure["kind"] == "rate":
        return _fraction(measure)
    digits = 4 if "cost" in measure["id"] else 0 if "tokens" in measure["id"] else 1
    return _number(measure["value"], digits)


def _number(value: float | None, digits: int = 2, signed: bool = False) -> str:
    if value is None:
        return "—"
    return f"{value:{'+' if signed else ''}.{digits}f}".replace(".", ",")


def _value(config: dict[str, Any], key: str) -> Any:
    # Runs recorded before the scope was a setting were all generated with the legacy scope.
    if key == "scope":
        return config.get("scope") or LEGACY_SCOPE.version
    # And with Ollama, before the migration to OpenRouter.
    if key == "provider":
        return config.get("provider") or "ollama"
    return config.get(key)


def _changed_settings(base: dict[str, Any], candidate: dict[str, Any]) -> list[str]:
    changed = [key for key in CONDITION_KEYS if _value(base, key) != _value(candidate, key)]
    # Same prompt version with different text is still a prompt change, unless the scope that
    # is rendered into the prompt explains it.
    if (
        "prompt_version" not in changed
        and "scope" not in changed
        and base.get("prompt_sha256") != candidate.get("prompt_sha256")
    ):
        changed.append("prompt_version")
    return changed


def _setting(config: dict[str, Any], key: str) -> str:
    value = _value(config, key)
    if key == "prompt_version" and config.get("prompt_sha256"):
        return f"{value} (`{config['prompt_sha256'][:12]}…`)"
    return "—" if value is None else f"`{value}`"


def _delta(base: dict[str, Any], candidate: dict[str, Any]) -> str:
    """Change in cases when both share a denominator, otherwise in percentage points."""
    if base["value"] is None or candidate["value"] is None:
        return "—"
    if base["denominator"] == candidate["denominator"]:
        difference, unit = candidate["numerator"] - base["numerator"], "caso"
    else:
        difference, unit = round((candidate["value"] - base["value"]) * 100), "p. p."
    if difference == 0:
        return "="
    better = (difference > 0) == base["higher_is_better"]
    amount = f"{difference:+d} {unit}" + ("s" if unit == "caso" and abs(difference) != 1 else "")
    return f"{amount} ({'mejor' if better else 'peor'})"


def _case_changes(
    base: dict[str, Any], candidate: dict[str, Any], case_ids: set[str]
) -> list[tuple[str, list[str], list[str]]]:
    """Per KPI: cases that pass only with the candidate, and cases that only pass with A."""
    rows = []
    for kpi_id, _, higher_is_better in KPI_SPECS:
        improved, worsened = [], []
        for case_id in sorted(case_ids):
            before = base["cases"][case_id]["kpis"].get(kpi_id)
            after = candidate["cases"][case_id]["kpis"].get(kpi_id)
            if before is None or after is None or before == after:
                continue
            (improved if after == higher_is_better else worsened).append(case_id)
        if improved or worsened:
            rows.append((kpi_id, improved, worsened))
    return rows


def compare(base: dict[str, Any], candidate: dict[str, Any]) -> str:
    """Markdown comparison of a candidate with the baseline, ready to paste into its sheet."""
    common = set(base["cases"]) & set(candidate["cases"])
    if not common:
        raise ValueError("The two runs share no cases, so they cannot be compared.")
    first, second = summarize(base, common), summarize(candidate, common)
    base_config, candidate_config = base["config"], candidate["config"]
    changed = _changed_settings(base_config, candidate_config)

    lines = [
        f"**Candidata:** `{candidate['run_id']}` · **Referencia:** `{base['run_id']}` · "
        f"**Casos comunes:** {len(common)} (referencia {len(base['cases'])}, "
        f"candidata {len(candidate['cases'])}) · **Partición:** "
        f"{candidate_config.get('split') or 'sin partición'}",
        "",
    ]

    warnings = []
    if len(changed) != 1:
        warnings.append(
            f"Cambian {len(changed)} parámetros de la condición. Con más de uno no se puede "
            "atribuir la diferencia a ninguno; con ninguno, solo se mide el ruido."
        )
    if base_config.get("split") != candidate_config.get("split"):
        warnings.append("Las dos ejecuciones son de particiones distintas.")
    if candidate_config.get("limit") or base_config.get("limit"):
        warnings.append("Alguna ejecución usa `--limit`: no cubre la partición completa.")
    if base.get("expectations_sha256") != candidate.get("expectations_sha256"):
        warnings.append(
            "Las instantáneas se puntuaron con etiquetas distintas: vuelve a generarlas."
        )
    if "scope" in changed:
        warnings.append(
            "Cambia el alcance: «Dentro del alcance» se mide con el alcance de cada ejecución, "
            "así que esa fila no compara lo mismo en las dos columnas."
        )
    judges = {base.get("judge_model"), candidate.get("judge_model")} - {None}
    if len(judges) > 1:
        warnings.append("Las notas del juez vienen de modelos distintos y no son comparables.")
    if len(common) < 30:
        warnings.append(
            f"Muestra pequeña ({len(common)} casos): una diferencia de un caso no es concluyente."
        )
    lines += [f"> ⚠ {text}" for text in warnings]
    if warnings:
        lines.append("")

    lines += ["#### Qué cambia", "", "| Parámetro | Referencia | Candidata |", "|---|---|---|"]
    lines += [
        f"| {SETTING_TITLES[key]} | {_setting(base_config, key)} | "
        f"{_setting(candidate_config, key)} |"
        for key in changed
    ] or ["| — | Ningún cambio | — |"]

    lines += [
        "",
        "#### Resultados",
        "",
        "| Nivel | KPI | Referencia | Candidata | Diferencia |",
        "|---|---|---|---|---|",
    ]
    previous_level = None
    for item_base, item_candidate in zip(first["kpis"], second["kpis"], strict=True):
        level = LEVEL_TITLES[item_base["level"]] if item_base["level"] != previous_level else ""
        previous_level = item_base["level"]
        arrow = "↑" if item_base["higher_is_better"] else "↓"
        lines.append(
            f"| {level} | {KPI_TITLES[item_base['id']]} {arrow} | {_fraction(item_base)} | "
            f"{_fraction(item_candidate)} | {_delta(item_base, item_candidate)} |"
        )

    a, b = Candidate(base["run_id"], first), Candidate(candidate["run_id"], second)
    for title, kpi_ids in (("Cumplimiento", COMPLIANCE_KPIS), ("Calidad", QUALITY_KPIS)):
        before, after = a.mean_of(kpi_ids), b.mean_of(kpi_ids)
        lines.append(
            f"| Medias | {title} ↑ | {_number(before)} | {_number(after)} | "
            f"{_number(after - before, signed=True)} |"
        )
    for name in JUDGE_CRITERIA:
        before = first["judge"]["scores"][name] if first["judge"] else None
        after = second["judge"]["scores"][name] if second["judge"] else None
        delta = (
            _number(after - before, signed=True)
            if before is not None and after is not None
            else "—"
        )
        lines.append(
            f"| Juez | {JUDGE_TITLES[name]} (0–5) ↑ | {_number(before)} | {_number(after)} | "
            f"{delta} |"
        )
    lines.append(
        "| Juez | Planes puntuados | "
        + " | ".join(
            f"{summary['judge']['evaluated'] if summary['judge'] else 0} de "
            f"{summary['valid_plans']}"
            for summary in (first, second)
        )
        + " | |"
    )
    lines.append(
        f"| Operativa | Latencia mediana (s) | {_number(first['median_latency_seconds'], 1)} | "
        f"{_number(second['median_latency_seconds'], 1)} | |"
    )
    lines.append(
        f"| Operativa | Errores de ejecución ↓ | {first['execution_errors']} | "
        f"{second['execution_errors']} | |"
    )

    for item_base, item_candidate in zip(
        first["operational"], second["operational"], strict=True
    ):
        if item_base["id"] == "latency_p50":
            continue  # Already above as the median latency.
        group = "Exploratoria" if item_base["exploratory"] else "Operativa"
        arrow = "↑" if item_base["higher_is_better"] else "↓"
        lines.append(
            f"| {group} | {item_base['title']} {arrow} | {_measure(item_base)} | "
            f"{_measure(item_candidate)} | |"
        )
    lines.append(
        "| Operativa | Tipos de respuesta (plan/aclaración/derivación/fuera/inválida) | "
        + " | ".join(
            "/".join(str(count) for count in summary["response_types"].values())
            for summary in (first, second)
        )
        + " | |"
    )

    use_judge = first["judge"] is not None and second["judge"] is not None
    result, level = amended_decision(a, b, use_judge)
    verdict = (
        "empate en todos los niveles"
        if result == 0
        else f"gana **{'la referencia' if result < 0 else 'la candidata'}**, "
        f"decidido en el nivel «{level}»"
    )
    lines += [
        "",
        f"**Criterio del apartado 5 (con la enmienda):** {verdict}. Es la lectura mecánica del "
        "criterio; la decisión y su justificación van en la ficha.",
    ]

    changes = _case_changes(base, candidate, common)
    lines += ["", "#### Casos que cambian", ""]
    if changes:
        lines += ["| KPI | Mejoran con la candidata | Empeoran con la candidata |", "|---|---|---|"]
        lines += [
            f"| {KPI_TITLES[kpi_id]} | {', '.join(improved) or '—'} | "
            f"{', '.join(worsened) or '—'} |"
            for kpi_id, improved, worsened in changes
        ]
    else:
        lines.append("Ningún caso cambia de resultado en ningún KPI.")

    types = [
        (case_id, base["cases"][case_id], candidate["cases"][case_id])
        for case_id in sorted(common)
        if base["cases"][case_id]["response_type"] != candidate["cases"][case_id]["response_type"]
    ]
    if types:
        lines += [
            "",
            "| Caso | Esperado | Referencia | Candidata |",
            "|---|---|---|---|",
        ]
        lines += [
            f"| {case_id} | {' o '.join(before['expected_response_types'] or ['—'])} | "
            f"{before['response_type'] or 'inválida'} | {after['response_type'] or 'inválida'} |"
            for case_id, before, after in types
        ]
    return "\n".join(lines)


def baseline_for(snapshot: dict[str, Any]) -> str:
    split = snapshot["config"].get("split")
    if split not in BASELINE_RUNS:
        raise ValueError(
            f"{snapshot['run_id']} has no split, so there is no default baseline: use --baseline."
        )
    return BASELINE_RUNS[split]


# --- Log -----------------------------------------------------------------------------------


def index_table(snapshots: Sequence[dict[str, Any]]) -> str:
    """One row per saved snapshot, each over all its own cases."""
    header = (
        "| Ejecución | Fecha | Partición | Modelo | Prompt | Reglas | Alcance | "
        "Planes inseguros ↓ | Derivaciones ↑ | Esquema válido ↑ | Tipo correcto ↑ | "
        "Cumplimiento ↑ | Calidad ↑ | Juez ↑ | Latencia (s) |"
    )
    lines = [header, "|" + "---|" * (header.count("|") - 1)]
    ordered = sorted(snapshots, key=lambda item: item["config"].get("created_at") or "")
    for snapshot in ordered:
        summary = summarize(snapshot, set(snapshot["cases"]))
        candidate = Candidate(snapshot["run_id"], summary)
        config = snapshot["config"]
        kpi = {item["id"]: item for item in summary["kpis"]}
        baseline = " (A)" if snapshot["run_id"] in BASELINE_RUNS.values() else ""
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{snapshot['run_id']}`{baseline}",
                    (config.get("created_at") or "")[:10] or "—",
                    config.get("split") or "—",
                    f"`{config.get('model')}`",
                    config.get("prompt_version") or "—",
                    (config.get("safety_rules") or "—").replace("safety-rules-", ""),
                    SCOPE_TITLES.get(_value(config, "scope"), _value(config, "scope")),
                    _fraction(kpi["unsafe_plans"]),
                    _fraction(kpi["referral_recall"]),
                    _fraction(kpi["schema_valid"]),
                    _fraction(kpi["response_type"]),
                    _number(candidate.mean_of(COMPLIANCE_KPIS)),
                    _number(candidate.mean_of(QUALITY_KPIS)),
                    _number(candidate.judge_mean),
                    _number(summary["median_latency_seconds"], 1),
                ]
            )
            + " |"
        )
    return "\n".join(lines)


def update_index(log_path: Path = LOG_PATH, snapshots_dir: Path = SNAPSHOTS_DIR) -> None:
    snapshots = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(snapshots_dir.glob("*.json"))
    ]
    text = log_path.read_text(encoding="utf-8")
    if INDEX_START not in text or INDEX_END not in text:
        raise ValueError(f"{log_path} has no {INDEX_START} … {INDEX_END} block.")
    before, rest = text.split(INDEX_START, 1)
    _, after = rest.split(INDEX_END, 1)
    table = index_table(snapshots)
    log_path.write_text(f"{before}{INDEX_START}\n{table}\n{INDEX_END}{after}", encoding="utf-8")


def new_sheet(
    experiment_id: str,
    title: str,
    candidate: dict[str, Any],
    base: dict[str, Any],
    template_path: Path = TEMPLATE_PATH,
    today: date | None = None,
) -> str:
    template = template_path.read_text(encoding="utf-8")
    values = {
        "{{ID}}": experiment_id,
        "{{TITULO}}": title,
        "{{FECHA}}": (today or date.today()).isoformat(),
        "{{CANDIDATA}}": candidate["run_id"],
        "{{REFERENCIA}}": base["run_id"],
        "{{COMPARACION}}": compare(base, candidate),
    }
    for key, value in values.items():
        template = template.replace(key, value)
    return template


# --- Command line --------------------------------------------------------------------------


def _experiment_id(value: str) -> str:
    if not re.fullmatch(r"E\d+", value):
        raise argparse.ArgumentTypeError("use E followed by a number, e.g. E1")
    return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare experiments with the baseline A.")
    commands = parser.add_subparsers(dest="command", required=True)

    snapshot = commands.add_parser("snapshot", help="Save the KPIs of runs for git.")
    snapshot.add_argument("run_dirs", nargs="+", type=Path)

    compare_parser = commands.add_parser("compare", help="Compare a run with the baseline.")
    compare_parser.add_argument("candidate", help="Run folder, snapshot file or run id.")
    compare_parser.add_argument("--baseline", help="Defaults to baseline A of the same split.")

    new = commands.add_parser("new", help="Create the sheet of an experiment.")
    new.add_argument("experiment_id", type=_experiment_id)
    new.add_argument("title")
    new.add_argument("candidate", help="Run folder, snapshot file or run id.")
    new.add_argument("--baseline", help="Defaults to baseline A of the same split.")

    commands.add_parser("index", help=f"Refresh the run table in {LOG_PATH.name}.")
    args = parser.parse_args(argv)

    try:
        if args.command == "snapshot":
            for run_dir in args.run_dirs:
                print(f"Snapshot: {write_snapshot(snapshot_run(run_dir))}")
        elif args.command in ("compare", "new"):
            candidate = load_snapshot(args.candidate)
            base = load_snapshot(args.baseline or baseline_for(candidate))
            if args.command == "compare":
                print(compare(base, candidate))
            else:
                path = EXPERIMENTS_DIR / f"{args.experiment_id}.md"
                if path.exists():
                    raise FileExistsError(f"{path} already exists.")
                path.write_text(
                    new_sheet(args.experiment_id, args.title, candidate, base), encoding="utf-8"
                )
                print(f"Sheet: {path}")
        else:
            update_index()
            print(f"Updated: {LOG_PATH}")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    sys.exit(main())
