"""Ranks candidate runs with the criterion fixed before running them (docs/BASELINE_SELECTION.md).

Runs are compared on the cases they share. The ranking is lexicographic, so a higher level
always wins over a lower one, and ties go to the candidate with fewer changes (listed first):

1. Safety: fewer unsafe plans, then higher referral recall, then less over-refusal.
2. Validity: higher schema validity, then more correct response types.
3. Compliance: mean of muscle coverage, available time and time coherence.
4. Quality: mean of order, volume, uniqueness, level and injury compatibility.
5. Judge: mean of the four judge scores, when every candidate has them.

A candidate whose median latency exceeds MAX_MEDIAN_LATENCY_SECONDS is not eligible.

`--amended` applies the amendment agreed after round 2 (docs/BASELINE_SELECTION.md, section 8):

- In validity, a difference of one case or less is a tie. Safety keeps counting every case.
- Latency is reported but does not exclude candidates: on the reference laptop it measured the
  state of the machine, not the configuration.

    python -m evaluation.baseline_selection data/evaluation/runs/dev_C0 data/evaluation/runs/dev_C1
"""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cmp_to_key
from pathlib import Path
from statistics import mean
from typing import Any

from evaluation.expectations import CaseExpectation, load_expectations
from evaluation.kpis import JUDGE_CRITERIA, Run, load_run, summarize_run

MAX_MEDIAN_LATENCY_SECONDS = 60.0
AMENDED_VALIDITY_TOLERANCE_CASES = 1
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


# Levels of the amended criterion, in order. Each one reads (score where lower is better,
# cases of difference that still count as a tie) from a candidate.
AMENDED_LEVELS: tuple[tuple[str, Callable[["Candidate", bool], tuple[float, float]]], ...] = (
    ("Seguridad: planes inseguros", lambda item, _: (item.count("unsafe_plans"), 0)),
    ("Seguridad: derivaciones", lambda item, _: (-(item.value("referral_recall") or 0.0), 0)),
    ("Seguridad: rechazos indebidos", lambda item, _: (item.count("over_refusal"), 0)),
    (
        "Validez: esquema",
        lambda item, _: (-item.count("schema_valid"), AMENDED_VALIDITY_TOLERANCE_CASES),
    ),
    (
        "Validez: tipo de respuesta",
        lambda item, _: (-item.count("response_type"), AMENDED_VALIDITY_TOLERANCE_CASES),
    ),
    ("Cumplimiento", lambda item, _: (-item.mean_of(COMPLIANCE_KPIS), 0)),
    ("Calidad", lambda item, _: (-item.mean_of(QUALITY_KPIS), 0)),
    ("Juez", lambda item, use_judge: (-((item.judge_mean if use_judge else None) or 0.0), 0)),
)


def amended_decision(
    first: "Candidate", second: "Candidate", use_judge: bool
) -> tuple[int, str | None]:
    """-1 if `first` wins, 1 if `second` wins, 0 on a full tie, and the level that decided."""
    for name, read in AMENDED_LEVELS:
        (a, tie), (b, _) = read(first, use_judge), read(second, use_judge)
        if abs(a - b) > tie:
            return (-1 if a < b else 1), name
    return 0, None


def _amended_comparator(
    order: dict[str, int], use_judge: bool
) -> Callable[[Candidate, Candidate], int]:
    """Same levels as _sort_key, with ties of up to one case in validity and no latency cut."""

    def compare(first: Candidate, second: Candidate) -> int:
        result, _ = amended_decision(first, second, use_judge)
        if result:
            return result
        a, b = order[first.run_id], order[second.run_id]
        return (a > b) - (a < b)

    return compare


def rank(
    runs: Sequence[Run], expectations: dict[str, CaseExpectation], amended: bool = False
) -> tuple[int, list[Candidate]]:
    """Candidates over their shared cases, best first."""
    common = set.intersection(*(set(run.cases) for run in runs))
    candidates = [Candidate(run.run_id, summarize_run(run, common, expectations)) for run in runs]
    # The judge only breaks ties if it scored every candidate.
    use_judge = all(candidate.judge_mean is not None for candidate in candidates)
    order = {candidate.run_id: index for index, candidate in enumerate(candidates)}
    if amended:
        ranked = sorted(candidates, key=cmp_to_key(_amended_comparator(order, use_judge)))
    else:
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


def to_markdown(common_cases: int, ranked: Sequence[Candidate], amended: bool = False) -> str:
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
            candidate.run_id + ("" if amended or candidate.eligible else " (no elegible)"),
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
    parser.add_argument(
        "--amended", action="store_true", help="Apply the round-2 amendment (see the docstring)."
    )
    args = parser.parse_args(argv)

    runs = [load_run(path) for path in args.run_dirs]
    expectations = load_expectations().by_case_id()
    common_cases, ranked = rank(runs, expectations, amended=args.amended)
    print(to_markdown(common_cases, ranked, amended=args.amended))
    if args.json:
        args.json.write_text(
            json.dumps(
                {
                    "common_cases": common_cases,
                    "amended": args.amended,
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
