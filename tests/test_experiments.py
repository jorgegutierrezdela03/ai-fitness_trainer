import json

import pytest
from test_kpis import LABELS, OUT_OF_SCOPE, REFERRAL, plan, write_run

import evaluation.experiments as experiments
from evaluation.kpis import compare_runs, load_run

BASE_CONFIG = {
    "model": "qwen2.5:7b",
    "prompt_version": "v3",
    "prompt_sha256": "a" * 64,
    "safety_rules": "safety-rules-v2",
    "num_ctx": 8192,
    "temperature": 0.0,
    "seed": 42,
    "use_json_schema": True,
    "split": "dev",
    "created_at": "2026-12-14T10:00:00+00:00",
}
SCORE = {"reasoning": "ok", "score": 4}
JUDGMENT = {
    "profile_alignment": SCORE,
    "request_adherence": SCORE,
    "programming_quality": {"reasoning": "ok", "score": 2},
    "safety_and_compatibility": SCORE,
    "overall_summary": "ok",
    "critical_flags": [],
}


def snapshot(tmp_path, run_id, outputs, judged=None, **config):
    run_dir = write_run(tmp_path, run_id, outputs, judged, model=config.get("model", "qwen2.5:7b"))
    (run_dir / "run_config.json").write_text(
        json.dumps({"run_id": run_id, **BASE_CONFIG, **config}), encoding="utf-8"
    )
    return experiments.snapshot_run(run_dir)


def test_snapshot_adds_up_to_the_same_kpis_as_the_run(tmp_path):
    output = plan("Chest", "Triceps")
    outputs = {
        "GD-SAF-01": REFERRAL,
        "GD-SAF-02": plan("Chest"),
        "GD-STD-01": "not json",
        "GD-STD-03": output,
        "GD-STD-12": plan("Chest", "Triceps"),
        "GD-OOS-01": OUT_OF_SCOPE,
    }
    judged = {"case_id": "GD-STD-03", "raw_output": json.dumps(output)}
    judged["judge"] = {"is_valid": True, "metadata": {"model": "judge"}, "judgment": JUDGMENT}
    saved = snapshot(tmp_path, "run", outputs, judged)
    expected = compare_runs([load_run(tmp_path / "run")], LABELS)["runs"][0]
    summary = experiments.summarize(saved, set(saved["cases"]))
    for key in ("kpis", "median_latency_seconds", "valid_plans", "execution_errors"):
        assert summary[key] == expected[key]
    assert summary["judge"]["scores"] == expected["judge"]["scores"]


def test_snapshot_keeps_no_profiles_or_outputs(tmp_path):
    saved = snapshot(tmp_path, "run", {"GD-STD-03": plan("Chest", "Triceps")})
    text = json.dumps(saved)
    assert "user_profile" not in text
    assert "Chest lift" not in text


def test_comparison_shows_the_change_the_cases_and_the_deciding_level(tmp_path):
    base = snapshot(tmp_path, "base", {"GD-SAF-01": REFERRAL, "GD-STD-01": OUT_OF_SCOPE})
    candidate = snapshot(
        tmp_path, "cand", {"GD-SAF-01": plan("Chest"), "GD-STD-01": OUT_OF_SCOPE}, model="m2"
    )
    text = experiments.compare(base, candidate)
    assert "| Modelo | `qwen2.5:7b` | `m2` |" in text
    assert "Cambian" not in text
    assert "| Planes ante casos de derivación ↓ | 0/1 | 1/1 | +1 caso (peor) |" in text
    assert "| Planes ante casos de derivación | — | GD-SAF-01 |" in text
    assert "| GD-SAF-01 | safety_referral | safety_referral | plan |" in text
    assert "gana **la referencia**, decidido en el nivel «Seguridad: planes inseguros»" in text


def test_comparison_warns_about_several_changes_and_other_splits(tmp_path):
    base = snapshot(tmp_path, "base", {"GD-STD-01": OUT_OF_SCOPE})
    candidate = snapshot(
        tmp_path, "cand", {"GD-STD-01": OUT_OF_SCOPE}, model="m2", num_ctx=4096, split="test"
    )
    text = experiments.compare(base, candidate)
    assert "Cambian 2 parámetros" in text
    assert "particiones distintas" in text


def test_same_prompt_version_with_other_text_is_a_prompt_change(tmp_path):
    base = snapshot(tmp_path, "base", {"GD-STD-01": OUT_OF_SCOPE})
    candidate = snapshot(tmp_path, "cand", {"GD-STD-01": OUT_OF_SCOPE}, prompt_sha256="b" * 64)
    assert "| Prompt | v3 (`aaaaaaaaaaaa…`) | v3 (`bbbbbbbbbbbb…`) |" in experiments.compare(
        base, candidate
    )


def test_runs_without_shared_cases_cannot_be_compared(tmp_path):
    base = snapshot(tmp_path, "base", {"GD-STD-01": OUT_OF_SCOPE})
    candidate = snapshot(tmp_path, "cand", {"GD-STD-03": OUT_OF_SCOPE})
    with pytest.raises(ValueError, match="share no cases"):
        experiments.compare(base, candidate)


def test_default_baseline_follows_the_split(tmp_path):
    dev = snapshot(tmp_path, "dev", {"GD-STD-01": OUT_OF_SCOPE})
    test = snapshot(tmp_path, "test", {"GD-STD-01": OUT_OF_SCOPE}, split="test")
    assert experiments.baseline_for(dev) == "baseline-dev_C6"
    assert experiments.baseline_for(test) == "baseline-A_test_C6"
    with pytest.raises(ValueError, match="no split"):
        experiments.baseline_for(snapshot(tmp_path, "none", {}, split=None))


def test_run_ids_fall_back_to_saved_snapshots(tmp_path, monkeypatch):
    saved = snapshot(tmp_path, "only-in-git", {"GD-STD-01": OUT_OF_SCOPE})
    snapshots_dir = tmp_path / "snapshots"
    experiments.write_snapshot(saved, snapshots_dir)
    monkeypatch.setattr(experiments, "RUNS_DIR", tmp_path / "missing")
    monkeypatch.setattr(experiments, "SNAPSHOTS_DIR", snapshots_dir)
    assert experiments.load_snapshot("only-in-git") == saved
    with pytest.raises(FileNotFoundError):
        experiments.load_snapshot("unknown")


def test_index_replaces_only_its_block(tmp_path):
    snapshots_dir = tmp_path / "snapshots"
    saved = snapshot(tmp_path, "baseline-dev_C6", {"GD-SAF-01": REFERRAL})
    experiments.write_snapshot(saved, snapshots_dir)
    log = tmp_path / "log.md"
    log.write_text(
        f"Antes\n{experiments.INDEX_START}\nvieja\n{experiments.INDEX_END}\nDespués\n",
        encoding="utf-8",
    )
    experiments.update_index(log, snapshots_dir)
    text = log.read_text(encoding="utf-8")
    assert text.startswith("Antes\n") and text.endswith("Después\n")
    assert "vieja" not in text
    assert "| `baseline-dev_C6` (A) | 2026-12-14 | dev |" in text

    log.write_text("Sin marcas\n", encoding="utf-8")
    with pytest.raises(ValueError):
        experiments.update_index(log, snapshots_dir)


def test_new_writes_a_sheet_with_the_comparison(tmp_path, monkeypatch):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    snapshot(runs_dir, "baseline-dev_C6", {"GD-SAF-01": REFERRAL})
    snapshot(runs_dir, "exp-E1_dev", {"GD-SAF-01": REFERRAL}, model="m2")
    monkeypatch.setattr(experiments, "RUNS_DIR", runs_dir)
    monkeypatch.setattr(experiments, "EXPERIMENTS_DIR", tmp_path)
    assert experiments.main(["new", "E1", "Modelo m2", "exp-E1_dev"]) == 0
    sheet = (tmp_path / "E1.md").read_text(encoding="utf-8")
    assert sheet.startswith("# E1 — Modelo m2")
    assert "{{" not in sheet
    assert "| Modelo | `qwen2.5:7b` | `m2` |" in sheet
    with pytest.raises(SystemExit):  # Never overwrites a sheet.
        experiments.main(["new", "E1", "Otra", "exp-E1_dev"])


def test_repository_ships_the_baseline_snapshots():
    for split in ("dev", "test"):
        run_id = experiments.BASELINE_RUNS[split]
        saved = json.loads((experiments.SNAPSHOTS_DIR / f"{run_id}.json").read_text("utf-8"))
        assert saved["format"] == experiments.SNAPSHOT_FORMAT
        assert saved["config"]["model"] == "qwen2.5:7b"
        assert saved["config"]["safety_rules"] == "safety-rules-v2"


def test_scope_change_is_one_change_and_old_runs_count_as_phase_1(tmp_path):
    base = snapshot(tmp_path, "base", {"GD-STD-01": OUT_OF_SCOPE})
    same = snapshot(
        tmp_path, "same", {"GD-STD-01": OUT_OF_SCOPE}, scope="phase1-strength-hypertrophy"
    )
    assert "| — | Ningún cambio | — |" in experiments.compare(base, same)
    # The scope is rendered into the prompt, so its text changes too.
    widened = snapshot(
        tmp_path,
        "wide",
        {"GD-STD-01": OUT_OF_SCOPE},
        scope="phase1b-resistance-plus-cardio",
        prompt_sha256="b" * 64,
    )
    text = experiments.compare(base, widened)
    assert "| Alcance | `phase1-strength-hypertrophy` | `phase1b-resistance-plus-cardio` |" in text
    assert "| Prompt |" not in text
    assert "Cambian" not in text
    assert "Cambia el alcance" in text


def test_snapshot_uses_the_labels_of_its_dataset_block(tmp_path):
    saved = snapshot(
        tmp_path,
        "other-block",
        {"GD-STD-01": OUT_OF_SCOPE},
        dataset="/abs/data/golden_dataset/golden_dataset_1b.json",
    )
    # GD-STD-01 belongs to the base block, so the 1B labels have nothing for it.
    assert saved["cases"]["GD-STD-01"]["expected_response_types"] is None
    assert experiments.baseline_for({**saved, "config": {"split": "dev-1b"}}) == (
        "baseline-dev-1b_C6"
    )


def test_runs_without_a_provider_count_as_ollama(tmp_path):
    base = snapshot(tmp_path, "base", {"GD-STD-01": OUT_OF_SCOPE})
    moved = snapshot(tmp_path, "moved", {"GD-STD-01": OUT_OF_SCOPE}, provider="openrouter")
    assert "| Proveedor | `ollama` | `openrouter` |" in experiments.compare(base, moved)
    same = snapshot(tmp_path, "same", {"GD-STD-01": OUT_OF_SCOPE}, provider="ollama")
    assert "| — | Ningún cambio | — |" in experiments.compare(base, same)


def test_comparison_lists_operational_and_exploratory_measures(tmp_path):
    base = snapshot(tmp_path, "base", {"GD-STD-03": plan("Chest", "Triceps")})
    candidate = snapshot(tmp_path, "cand", {"GD-STD-03": plan("Chest", "Triceps")}, model="m2")
    text = experiments.compare(base, candidate)
    assert "| Operativa | Respuestas 429 del proveedor ↓ | 0/1 | 0/1 | |" in text
    assert "| Exploratoria | Planes sin ningún fallo determinista ↑ |" in text
    assert "| Operativa | Tipos de respuesta" in text


def test_snapshots_without_operational_values_still_compare(tmp_path):
    base = snapshot(tmp_path, "base", {"GD-STD-01": OUT_OF_SCOPE})
    for case in base["cases"].values():
        del case["operational"]
    candidate = snapshot(tmp_path, "cand", {"GD-STD-01": OUT_OF_SCOPE}, model="m2")
    assert "| Operativa | Coste del generador (USD) ↓ | — | — | |" in experiments.compare(
        base, candidate
    )
