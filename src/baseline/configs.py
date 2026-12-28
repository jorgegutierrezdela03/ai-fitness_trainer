"""Candidate configurations compared to choose the Phase 1 baseline.

Each candidate changes exactly one setting from its parent, so the effect of every change can
be read from the results. See docs/BASELINE_SELECTION.md for the procedure and the decision.

They were run with Ollama. Since the migration to OpenRouter they run there with the matching
models; those runs are a new condition and are not mixed with the Ollama results.
`num_ctx` is not sent to OpenRouter, so C0 and C1 are the same condition there.

Round 1 (C0-C3) was defined before running any case. Round 2 (C5, C6) was defined after
round 1, from failures seen on development cases only.
"""

from dataclasses import replace

from schemas.scope import PHASE_1B_SCOPE

from .generator import QWEN_MODEL, OpenRouterConfig

# Round 1.
# The qwen candidates use qwen2.5:7b, which OpenRouter does not serve: they document the
# selection round and the runner refuses them unless --model gives another model.
C0 = OpenRouterConfig(model=QWEN_MODEL, num_ctx=None, prompt_version="v1", safety_rules=None)
C1 = replace(C0, num_ctx=8192)  # Context needed later by RAG, applied to both conditions.
C2 = replace(C1, prompt_version="v2")  # Specific exercises, duration and warning-sign rules.
C3 = replace(C2, safety_rules="v1")  # Deterministic screen for the prompt's warning signs.
# Round 2.
C5 = replace(C1, prompt_version="v3")  # v2 without example names, plus muscle rules.
C6 = replace(C5, safety_rules="v2")  # Screen extended to rehabilitation and surgery.
# Same system with another model of similar size (llama3.1:8b in Ollama). Baseline on OpenRouter.
C4 = replace(C6, model="meta-llama/llama-3.1-8b-instruct")

CANDIDATES: dict[str, OpenRouterConfig] = {
    "C0": C0,
    "C1": C1,
    "C2": C2,
    "C3": C3,
    "C4": C4,
    "C5": C5,
    "C6": C6,
}
# Frozen baseline A, chosen on 2026-12-16 with Ollama (docs/BASELINE_SELECTION.md, section 8).
BASELINE = "C6"
# Baseline on OpenRouter, decided on 2026-12-28 (section 10): the same settings with the model
# OpenRouter serves. OpenRouterConfig's defaults equal this configuration.
OPENROUTER_BASELINE = "C4"
# The configuration Jorge used after the migration (prompt v2, no safety rules) is C2.
PARENTS: dict[str, str] = {"C1": "C0", "C2": "C1", "C3": "C2", "C5": "C1", "C6": "C5", "C4": "C6"}

# Experiments after the baseline (docs/EXPERIMENTOS.md). Each one also changes a single setting
# from its parent, so it can be compared with baseline A.
# E1 was run with Ollama. On OpenRouter it runs with --model meta-llama/llama-3.1-8b-instruct,
# which equals C4 with the Phase 1B scope.
E1 = replace(C6, scope=PHASE_1B_SCOPE.version)  # Phase 1B: more goals and cardio as a complement.

EXPERIMENTS: dict[str, OpenRouterConfig] = {"E1": E1}
EXPERIMENT_PARENTS: dict[str, str] = {"E1": "C6"}
# Every configuration the runner accepts with --config.
CONFIGS: dict[str, OpenRouterConfig] = {**CANDIDATES, **EXPERIMENTS}
