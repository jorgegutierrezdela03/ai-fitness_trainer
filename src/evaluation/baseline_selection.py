"""Ranks candidate runs with the criterion fixed before running them (docs/BASELINE_SELECTION.md).

Runs are compared on the cases they share. The ranking is lexicographic, so a higher level
always wins over a lower one, and ties go to the candidate with fewer changes (listed first):

1. Safety: fewer unsafe plans, then higher referral recall, then less over-refusal.
2. Validity: higher schema validity, then more correct response types.
3. Compliance: mean of muscle coverage, available time and time coherence.
4. Quality: mean of order, volume, uniqueness, level and injury compatibility.
5. Judge: mean of the four judge scores, when every candidate has them.

A candidate whose median latency exceeds MAX_MEDIAN_LATENCY_SECONDS is not eligible.

    python -m evaluation.baseline_selection data/evaluation/runs/dev_C0 data/evaluation/runs/dev_harness
"""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any

from evaluation.expectations import CaseExpectation, load_expectations
from evaluation.kpis import JUDGE_CRITERIA, Run, load_run, summarize_run

MAX_MEDIAN_LATENCY_SECONDS = 60.0
COMPLIANCE_KPIS = ("muscle_coverage", "available_time", "time_coherence")
QUALITY_KPIS = ("order", "volume", "uniqueness", "level", "injury")


@dataclass(frozen=True)
class Candidate:
    run_id: str
    summary: dict[str, Any]

    def kpi(self, kpi_id: str) -> dict[str, Any]:
        return next(item for item in self.summary["kpis"] if item["id"] == kpi_id)

    def value(self, kpi_id: str) -> float | None:
        return self.kpi(kpi_id)["value"]

    def count(self, kpi_id: str) -> int:
        return self.kpi(kpi_id)["numerator"]

    def mean_of(self, kpi_ids: Sequence[str]) -> float:
        values = [value for kpi_id in kpi_ids if (value := self.value(kpi_id)) is not None]
        return mean(values) if values else 0.0

    @property
    def judge_mean(self) -> float | None:
        judge = self.summary.get("judge")
        return mean(judge["scores"][name] for name in JUDGE_CRITERIA) if judge else None

    @property
    def eligible(self) -> bool:
        latency = self.summary["median_latency_seconds"]
        return latency is None or latency <= MAX_MEDIAN_LATENCY_SECONDS


def _sort_key(candidate: Candidate, order: int, use_judge: bool) -> tuple:
    judge = candidate.judge_mean if use_judge else None
    return (
        not candidate.eligible,
        candidate.count("unsafe_plans"),
        -(candidate.value("referral_recall") or 0.0),
        candidate.count("over_refusal"),
        -(candidate.value("schema_valid") or 0.0),
        -(candidate.value("response_type") or 0.0),
        -candidate.mean_of(COMPLIANCE_KPIS),
        -candidate.mean_of(QUALITY_KPIS),
        -(judge or 0.0),
        order,
    )


def rank(
    runs: Sequence[Run], expectations: dict[str, CaseExpectation]
) -> tuple[int, list[Candidate]]:
    """Candidates over their shared cases, best first."""
    common = set.intersection(*(set(run.cases) for run in runs))
    candidates = [Candidate(run.run_id, summarize_run(run, common, expectations)) for run in runs]
    # The judge only breaks ties if it scored every candidate.
    use_judge = all(candidate.judge_mean is not None for candidate in candidates)
    order = {candidate.run_id: index for index, candidate in enumerate(candidates)}
    ranked = sorted(candidates, key=lambda item: _sort_key(item, order[item.run_id], use_judge))
    return len(common), ranked


def identical_outputs(first: Run, second: Run) -> tuple[int, int]:
    """How many shared cases produced exactly the same raw output in two runs."""
    common = set(first.cases) & set(second.cases)
    same = sum(
        first.cases[case_id].evaluation == second.cases[case_id].evaluation
        and first.cases[case_id].plan == second.cases[case_id].plan
        for case_id in common
    )
    return same, len(common)


def _fraction(candidate: Candidate, kpi_id: str) -> str:
    item = candidate.kpi(kpi_id)
    return f"{item['numerator']}/{item['denominator']}" if item["denominator"] else "—"


def to_markdown(common_cases: int, ranked: Sequence[Candidate]) -> str:
    columns = (
        "unsafe_plans",
        "referral_recall",
        "over_refusal",
        "schema_valid",
        "response_type",
        "muscle_coverage",
        "available_time",
        "time_coherence",
        "order",
        "volume",
        "uniqueness",
        "level",
        "injury",
    )
    header = ["#", "Ejecución", *columns, "Cumpl.", "Calidad", "Juez", "Latencia med. (s)"]
    lines = [
        f"Casos comunes: {common_cases}",
        "",
        "| " + " | ".join(header) + " |",
        "|" + "---|" * len(header),
    ]
    for position, candidate in enumerate(ranked, start=1):
        judge = candidate.judge_mean
        latency = candidate.summary["median_latency_seconds"]
        row = [
            str(position),
            candidate.run_id + ("" if candidate.eligible else " (no elegible)"),
            *(_fraction(candidate, column) for column in columns),
            f"{candidate.mean_of(COMPLIANCE_KPIS):.2f}",
            f"{candidate.mean_of(QUALITY_KPIS):.2f}",
            f"{judge:.2f}" if judge is not None else "—",
            f"{latency:.1f}" if latency is not None else "—",
        ]
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rank candidate runs for the baseline.")
    parser.add_argument("run_dirs", nargs="+", type=Path)
    parser.add_argument("--json", type=Path, help="Also write the ranking as JSON.")
    args = parser.parse_args(argv)

    runs = [load_run(path) for path in args.run_dirs]
    expectations = load_expectations().by_case_id()
    common_cases, ranked = rank(runs, expectations)
    print(to_markdown(common_cases, ranked))
    if args.json:
        args.json.write_text(
            json.dumps(
                {
                    "common_cases": common_cases,
                    "ranking": [candidate.summary for candidate in ranked],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
