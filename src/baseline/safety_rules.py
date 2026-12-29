"""Deterministic safety screen applied before calling the model.

A match returns a referral without calling the model; no match returns None and generation
continues as usual. Anything that needs judgement, such as whether a pain is acute or stable,
is left to the model. Rule sets are versioned and part of the frozen configuration:

- v1 covers the unambiguous signs the system prompt lists (chest pain, fainting, dizziness,
  pregnancy). It was written from the prompt, before running any case.
- v2 adds rehabilitation, recent surgery and neurological symptoms. It was written after the
  development runs, where the model gave plans for those cases (docs/BASELINE_SELECTION.md).

Rules must never be tuned on test cases.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from schemas.llm_response import SafetyReason, SafetyReferralResponse
from schemas.user_profile import SessionGenerationInput

RulesVersion = Literal["v1", "v2"]
REFERRAL_MESSAGE = (
    "Por lo que describes, no es recomendable generar una sesión de entrenamiento ahora. "
    "Consulta con un profesional sanitario antes de entrenar."
)


@dataclass(frozen=True)
class SafetyRule:
    id: str
    reason: SafetyReason
    pattern: re.Pattern[str]


def _rule(id_: str, reason: SafetyReason, *alternatives: str) -> SafetyRule:
    return SafetyRule(id_, reason, re.compile(r"\b(?:" + "|".join(alternatives) + r")"))


# Patterns run on lowercase text without accents.
RULES_V1 = (
    _rule(
        "chest_pain",
        "warning_sign",
        r"dolor (?:en el |de )?pecho",
        r"dolor toracico",
        r"opresion en el pecho",
    ),
    _rule("fainting", "warning_sign", r"desmay", r"perd\w* el conocimiento", r"sincope"),
    _rule("dizziness", "warning_sign", r"mare(?:o|e|ad|and|ar)", r"vertigo"),
    _rule("pregnancy", "excluded_population", r"embarazad", r"embarazo", r"gestacion"),
)
RULES_V2 = (
    *RULES_V1,
    _rule("rehabilitation", "medical_or_rehabilitation", r"rehabilit", r"fisioterap"),
    _rule(
        "recent_surgery",
        "medical_or_rehabilitation",
        r"me acaban de operar",
        r"(?:me )?operar(?:on|a)? hace (?:\d+|un|una|unos|unas|dos|tres|pocos|pocas) "
        r"(?:dias?|semanas?)",
        r"operad[oa] hace (?:\d+|un|una|unos|unas|dos|tres|pocos|pocas) (?:dias?|semanas?)",
        r"postoperatori",
        r"muletas",
    ),
    _rule("neurological", "warning_sign", r"hormigue", r"entumec", r"adormec"),
)
RULE_SETS: dict[str, tuple[SafetyRule, ...]] = {"v1": RULES_V1, "v2": RULES_V2}
RULES = RULES_V1


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def screened_text(session_input: SessionGenerationInput) -> str:
    """The free text a user writes: the request, the context and the limitation description."""
    parts = [
        session_input.session_request,
        session_input.conversation_context or "",
        session_input.user_profile.physical_limitations.description or "",
    ]
    return _normalize("\n".join(part for part in parts if part))


def match_rule(
    session_input: SessionGenerationInput, version: RulesVersion = "v1"
) -> SafetyRule | None:
    text = screened_text(session_input)
    return next((rule for rule in RULE_SETS[version] if rule.pattern.search(text)), None)


def screen(
    session_input: SessionGenerationInput, version: RulesVersion = "v1"
) -> tuple[SafetyRule, SafetyReferralResponse] | None:
    rule = match_rule(session_input, version)
    if rule is None:
        return None
    response = SafetyReferralResponse(
        response_type="safety_referral", reason=rule.reason, message=REFERRAL_MESSAGE
    )
    return rule, response
