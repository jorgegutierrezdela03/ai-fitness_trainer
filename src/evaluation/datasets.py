"""Blocks of golden cases: each dataset with its labels and its development/test splits.

The base block holds the 60 Phase 1 cases that baseline A was chosen and tested on. The 1B block
holds the cases added with the Phase 1B scope (docs/ALCANCE_1B.md). It lives in its own files,
so the base labels, their hash and the baseline comparisons stay exactly as they were.
"""

from dataclasses import dataclass
from pathlib import Path

from evaluation.expectations import CaseExpectation, load_expectations

GOLDEN_DIR = Path("data/golden_dataset")


@dataclass(frozen=True)
class Block:
    name: str
    dataset: Path
    expectations: Path
    # Split names in splits.json: development first, then test.
    splits: tuple[str, str]


BASE = Block(
    "base",
    GOLDEN_DIR / "golden_dataset.json",
    GOLDEN_DIR / "expected_responses.json",
    ("dev", "test"),
)
PHASE_1B = Block(
    "1b",
    GOLDEN_DIR / "golden_dataset_1b.json",
    GOLDEN_DIR / "expected_responses_1b.json",
    ("dev-1b", "test-1b"),
)
BLOCKS = (BASE, PHASE_1B)
SPLIT_NAMES = tuple(name for block in BLOCKS for name in block.splits)


def block_for_split(split: str) -> Block:
    for block in BLOCKS:
        if split in block.splits:
            return block
    raise ValueError(f"Unknown split {split}; choose one of {list(SPLIT_NAMES)}.")


def block_for_dataset(dataset: str | Path | None) -> Block:
    """Block of a recorded dataset path, matched by file name; unknown paths use the base."""
    name = Path(dataset).name if dataset else None
    return next((block for block in BLOCKS if block.dataset.name == name), BASE)


def all_expectations(root: Path = Path(".")) -> dict[str, CaseExpectation]:
    """Labels of every block, by case id. Case ids are unique across blocks."""
    labels: dict[str, CaseExpectation] = {}
    for block in BLOCKS:
        path = root / block.expectations
        if not path.exists():
            continue
        for case_id, label in load_expectations(path).by_case_id().items():
            if case_id in labels:
                raise ValueError(f"Case {case_id} is labelled in more than one block.")
            labels[case_id] = label
    return labels
