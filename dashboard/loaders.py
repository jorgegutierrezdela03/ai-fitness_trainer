"""Tolerant readers for experiment runs and expected response labels."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import streamlit as st

from evaluation.datasets import BLOCKS
from schemas.scope import LEGACY_SCOPE

REPO_ROOT = Path(__file__).resolve().parents[1]
# Labels of every block of golden cases (base and Phase 1B); case ids are unique across blocks.
EXPECTATION_FILES = tuple(REPO_ROOT / block.expectations for block in BLOCKS)


def _read_json(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.exists():
        return None, f"Falta {path.name}."
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return None, f"No se pudo leer {path.name}: {error}"
    if not isinstance(value, dict):
        return None, f"{path.name} no contiene un objeto JSON."
    return value, None


def _read_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    if not path.exists():
        return [], [f"Falta {path.name}."]
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as error:
        return [], [f"No se pudo leer {path.name}: {error}"]
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as error:
            errors.append(f"{path.name}, línea {line_number}: JSON inválido ({error.msg}).")
            continue
        if isinstance(value, dict):
            rows.append(value)
        else:
            errors.append(f"{path.name}, línea {line_number}: se esperaba un objeto JSON.")
    return rows, errors


def _judge_name(metadata: dict[str, Any]) -> str:
    version = metadata.get("prompt_version") or "v1"
    name = str(metadata["model"])
    return name if version == "v1" else f"{name} (prompt {version})"


def _experiment_key(config: dict[str, Any], run_id: str) -> str:
    name = str(config.get("experiment_name") or run_id)
    signature = (
        config.get("provider") or "ollama",
        config.get("scope") or LEGACY_SCOPE.version,
        config.get("model"),
        config.get("judge_signature"),
        config.get("prompt_version"),
        config.get("prompt_sha256"),
        config.get("config_name"),
        config.get("temperature"),
        config.get("seed"),
        config.get("timeout_seconds"),
        config.get("num_ctx"),
        config.get("use_json_schema"),
        config.get("safety_rules"),
        config.get("limit"),
        Path(str(config.get("dataset") or "")).name,
    )
    signature_hash = hashlib.sha256(
        json.dumps(signature, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:8]
    prompt_label = str(config.get("prompt_sha256") or config.get("prompt_version") or "sin prompt")
    prompt_label = prompt_label[:10]
    judge_label = str(
        config.get("judge_label") or config.get("judge_model") or "sin juez configurado"
    )
    provider = config.get("provider") or "ollama"
    scope = config.get("scope") or LEGACY_SCOPE.version
    return (
        f"{name} · {provider} · gen {str(config.get('model') or 'modelo desconocido')} · "
        f"juez {judge_label} · prompt {prompt_label} · alcance {scope} · config {signature_hash}"
    )


@st.cache_data(show_spinner=False)
def load_expected() -> tuple[dict[str, Any], list[str]]:
    """Expected labels of every block, by case id."""
    by_id: dict[str, Any] = {}
    warnings: list[str] = []
    for path in EXPECTATION_FILES:
        value, error = _read_json(path)
        if error or value is None:
            warnings.append(error or f"No se pudieron cargar las etiquetas de {path.name}.")
            continue
        cases = value.get("cases", [])
        if not isinstance(cases, list):
            warnings.append(f"{path.name} no contiene una lista 'cases'.")
            continue
        by_id.update(
            (str(item["case_id"]), item)
            for item in cases
            if isinstance(item, dict) and item.get("case_id")
        )
    return {"cases": by_id}, warnings


@st.cache_data(show_spinner=False)
def load_runs(root_text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Load run folders under a relative project path; never return absolute paths for display."""
    root_arg = Path(root_text)
    if root_arg.is_absolute():
        return [], ["La carpeta de runs debe indicarse como ruta relativa al proyecto."]
    root = (REPO_ROOT / root_arg).resolve()
    if REPO_ROOT not in root.parents and root != REPO_ROOT:
        return [], ["La ruta seleccionada debe permanecer dentro del proyecto."]
    if not root.is_dir():
        return [], [f"No existe la carpeta relativa '{root_arg.as_posix()}'."]

    runs: list[dict[str, Any]] = []
    warnings: list[str] = []
    for run_dir in sorted((path for path in root.iterdir() if path.is_dir()), key=lambda p: p.name):
        config, config_error = _read_json(run_dir / "run_config.json")
        generations, generation_errors = _read_jsonl(run_dir / "generations.jsonl")
        evaluation_path = run_dir / "evaluations.jsonl"
        evaluation_file_exists = evaluation_path.is_file()
        evaluations, evaluation_errors = (
            _read_jsonl(evaluation_path) if evaluation_file_exists else ([], [])
        )
        summary_path = run_dir / "summary.json"
        summary, summary_error = _read_json(summary_path) if summary_path.exists() else (None, None)
        if config is None and not generations:
            if config_error:
                warnings.append(f"{run_dir.name}: {config_error}")
            continue
        if config_error:
            warnings.append(f"{run_dir.name}: {config_error}")
        warnings.extend(
            f"{run_dir.name}: {error}" for error in generation_errors + evaluation_errors
        )
        if summary_error:
            warnings.append(f"{run_dir.name}: {summary_error}")
        evaluation_by_id = {
            str(item["case_id"]): item for item in evaluations if item.get("case_id") is not None
        }
        config = config or {}
        # Same naming as evaluation.kpis: scores from another judge prompt are not comparable.
        observed_judge_models = sorted(
            {
                _judge_name(metadata)
                for item in evaluations
                if isinstance(item.get("judge"), dict)
                and isinstance((metadata := item["judge"].get("metadata")), dict)
                and metadata.get("model")
            }
        )
        if observed_judge_models:
            config["observed_judge_models"] = observed_judge_models
            config["judge_model"] = (
                observed_judge_models[0]
                if len(observed_judge_models) == 1
                else ", ".join(observed_judge_models)
            )
            config["judge_signature"] = tuple(observed_judge_models)
            config["judge_label"] = ", ".join(observed_judge_models)
        elif evaluation_file_exists and config.get("judge_enabled") is False:
            config["judge_signature"] = ("skipped",)
            config["judge_label"] = "sin juez (omitido)"
        elif evaluation_file_exists and config.get("judge_enabled") is True:
            config["judge_signature"] = (config.get("judge_model") or "sin planes válidos",)
            config["judge_label"] = str(config.get("judge_model") or "sin planes válidos")
        elif evaluation_file_exists and not any(item.get("judge_error") for item in evaluations):
            config["judge_signature"] = ("no judge records",)
            config["judge_label"] = "sin registros del juez"
        else:
            config["judge_signature"] = (config.get("judge_model") or "no configurado",)
            config["judge_label"] = str(config.get("judge_model") or "sin juez configurado")
        name = str(config.get("experiment_name") or run_dir.name)
        run = {
            "run_id": str(config.get("run_id") or run_dir.name),
            "folder_name": run_dir.name,
            # Relative to the project, so official KPIs can reread the run with kpis.load_run.
            "path": run_dir.relative_to(REPO_ROOT).as_posix(),
            "experiment_name": name,
            "experiment_description": str(config.get("experiment_description") or ""),
            "experiment_key": _experiment_key(config, run_dir.name),
            "config": config,
            "generations": generations,
            "evaluations": evaluation_by_id,
            "summary": summary,
            "case_count": len(generations),
        }
        runs.append(run)
    return runs, warnings


def group_experiments(runs: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for run in runs:
        grouped.setdefault(run["experiment_key"], []).append(run)
    for items in grouped.values():
        items.sort(
            key=lambda item: (
                item["config"].get("run_number") is None,
                item["config"].get("run_number") or 0,
                str(item["config"].get("created_at") or ""),
            )
        )
    return grouped
