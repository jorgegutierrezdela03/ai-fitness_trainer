"""Candidate configurations compared to choose the Phase 1 baseline.

Each candidate changes one thing from the previous one, so the effect of every change can be
read from the results. See docs/BASELINE_SELECTION.md for the procedure and the decision.
"""

from .generator import OpenRouterConfig

C0 = OpenRouterConfig()  # Current baseline, using prompt v2.

CANDIDATES: dict[str, OpenRouterConfig] = {"C0": C0}
