import json
from pathlib import Path
from types import SimpleNamespace

import evaluation.runner as runner
from evaluation.datasets import BASE, PHASE_1B, all_expectations, block_for_dataset
from evaluation.expectations import load_expectations
from evaluation.splits import build_splits
from schemas.scope import PHASE_1B_SCOPE
from schemas.user_profile import SessionGenerationInput

ROOT = Path(__file__).resolve().parents[1]


def inputs(block):
    items = json.loads((ROOT / block.dataset).read_text(encoding="utf-8"))
    return {
        item["user_profile"]["user_id"]: SessionGenerationInput.model_validate(item)
        for item in items
    }


def test_phase_1b_block_is_labelled_for_its_scope():
    labels = load_expectations(ROOT / PHASE_1B.expectations)
    assert labels.scope_version == PHASE_1B_SCOPE.version
    assert set(labels.by_case_id()) == set(inputs(PHASE_1B))


def test_case_ids_are_unique_across_blocks():
    labels = all_expectations(ROOT)
    assert len(labels) == len(inputs(BASE)) + len(inputs(PHASE_1B))


def test_only_boundary_cases_use_goals_outside_phase_1b():
    labels = load_expectations(ROOT / PHASE_1B.expectations).by_case_id()
    for case_id, session_input in inputs(PHASE_1B).items():
        if PHASE_1B_SCOPE.profile_violations(session_input.user_profile):
            assert labels[case_id].expected_response_type == "out_of_scope", case_id


def test_saved_phase_1b_split_matches_the_builder():
    saved = json.loads((ROOT / "data/golden_dataset/splits.json").read_text(encoding="utf-8"))
    expected = build_splits(load_expectations(ROOT / PHASE_1B.expectations))
    assert {"dev": saved["dev-1b"], "test": saved["test-1b"]} == expected


def test_recorded_dataset_paths_map_to_their_block():
    assert block_for_dataset("/abs/data/golden_dataset/golden_dataset_1b.json") is PHASE_1B
    assert block_for_dataset("/abs/data/golden_dataset/golden_dataset.json") is BASE
    assert block_for_dataset(None) is BASE


def test_a_phase_1b_split_reads_its_own_dataset_and_records_the_scope(tmp_path, monkeypatch):
    def fake_generate(session_input, config):
        return SimpleNamespace(
            raw_output='{"response_type":"out_of_scope","message":"No."}',
            is_valid=True,
            validation_errors=[],
            model=config.model,
            latency_seconds=0.1,
            source="model",
            rule_id=None,
        )

    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(runner, "generate_session", fake_generate)
    run_dir = runner.generate_run(
        runs_dir=tmp_path,
        run_id="e1",
        config_name="E1",
        model="meta-llama/llama-3.1-8b-instruct",
        split="dev-1b",
    )
    config = json.loads((run_dir / "run_config.json").read_text(encoding="utf-8"))
    records = runner._read_jsonl(run_dir / "generations.jsonl")
    assert config["scope"] == PHASE_1B_SCOPE.version
    assert config["dataset"].endswith("golden_dataset_1b.json")
    assert len(records) == 10
    assert all(int(record["case_id"].split("-")[2]) > 100 for record in records)
