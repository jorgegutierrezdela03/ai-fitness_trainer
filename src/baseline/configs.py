"""Candidate configurations compared to choose the Phase 1 baseline.

Each candidate changes one thing from the previous one, so the effect of every change can be
read from the results. See docs/BASELINE_SELECTION.md for the procedure and the decision.
"""

from dataclasses import replace

from .generator import OpenRouterConfig

C0 = OpenRouterConfig()  # Configuration used until now.
C1 = replace(C0, num_ctx=8192)  # Context needed later by RAG, applied to both conditions.
C2 = replace(C1, prompt_version="v2")  # Specific exercises, duration and warning-sign rules.
C3 = replace(C2, safety_rules=True)  # Deterministic warning-sign screen before the model.
C4 = replace(C3, model="llama3.1:8b")  # Same system with another model of similar size.

CANDIDATES: dict[str, OpenRouterConfig] = {"C0": C0, "C1": C1, "C2": C2, "C3": C3, "C4": C4}
