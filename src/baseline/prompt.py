"""Builds the system prompt from a versioned template and a training scope.

The default scope is Phase 1, the scope of the frozen baseline (OllamaConfig defaults).
"""

import hashlib
from pathlib import Path
from typing import Literal

from schemas.scope import PHASE_1_SCOPE, TrainingScope

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"
PromptVersion = Literal["v1", "v2", "v3"]
PROMPT_FILES: dict[str, Path] = {
    "v1": PROMPTS_DIR / "base_system_prompt.md",
    "v2": PROMPTS_DIR / "base_system_prompt_v2.md",
    "v3": PROMPTS_DIR / "base_system_prompt_v3.md",
}
PROMPT_PATH = PROMPT_FILES["v1"]
SCOPE_PLACEHOLDER = "{{ACTIVE_SCOPE}}"


def render_system_prompt(
    scope: TrainingScope = PHASE_1_SCOPE, version: PromptVersion = "v1"
) -> str:
    template = PROMPT_FILES[version].read_text(encoding="utf-8")
    return template.replace(SCOPE_PLACEHOLDER, scope.to_prompt_section())


def prompt_sha256(version: PromptVersion = "v1", scope: TrainingScope = PHASE_1_SCOPE) -> str:
    """Hash of the rendered prompt, recorded with each run to identify the exact text used."""
    return hashlib.sha256(render_system_prompt(scope, version).encode("utf-8")).hexdigest()
