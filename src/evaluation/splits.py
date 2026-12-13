"""Development/test split of the golden dataset.

The split is stratified by case category and expected response type, so both halves contain
every kind of case, and it is reproducible from a fixed seed. Development cases may be used to
choose and tune configurations; test cases are only run once a configuration is frozen.

    python -m evaluation.splits            # writes data/golden_dataset/splits.json
"""

import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Literal

from evaluation.expectations import DEFAULT_EXPECTATIONS, GoldenExpectations, load_expectations

DEFAULT_SPLITS = Path("data/golden_dataset/splits.json")
SPLIT_SEED = 20261213
Split = Literal["dev", "test"]


def build_splits(expectations: GoldenExpectations, seed: int = SPLIT_SEED) -> dict[str, list[str]]:
    strata: dict[tuple[str, str], list[str]] = defaultdict(list)
    for case in expectations.cases:
        category = case.case_id.split("-")[1]
        strata[(category, case.expected_response_type)].append(case.case_id)

    rng = random.Random(seed)
    dev: list[str] = []
    test: list[str] = []
    # Odd-sized strata alternate which half gets the extra case, so the halves stay balanced.
    give_extra_to_dev = True
    for key in sorted(strata):
        case_ids = sorted(strata[key])
        rng.shuffle(case_ids)
        half, extra = divmod(len(case_ids), 2)
        dev_size = half + (extra if give_extra_to_dev else 0)
        if extra:
            give_extra_to_dev = not give_extra_to_dev
        dev.extend(case_ids[:dev_size])
        test.extend(case_ids[dev_size:])
    return {"dev": sorted(dev), "test": sorted(test)}


def load_split(split: Split, path: Path = DEFAULT_SPLITS) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data[split]


def main() -> int:
    splits = build_splits(load_expectations(DEFAULT_EXPECTATIONS))
    document = {
        "seed": SPLIT_SEED,
        "stratified_by": ["category", "expected_response_type"],
        "rule": "Development cases select and tune configurations. Test cases are run once, "
        "after the configuration is frozen.",
        **splits,
    }
    DEFAULT_SPLITS.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    print(f"dev: {len(splits['dev'])} cases, test: {len(splits['test'])} cases -> {DEFAULT_SPLITS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
