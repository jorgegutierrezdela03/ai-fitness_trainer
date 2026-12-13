"""Deterministic safety screen applied before calling the model.

The rules cover only the unambiguous warning signs and excluded populations that the system
prompt lists (chest pain, fainting, dizziness, pregnancy). Anything that needs judgement, such
as whether a pain is acute or stable, is left to the model. A match returns a referral without
calling the model; no match returns None and generation continues as usual.

The rules are part of the frozen configuration. They were written from the prompt's list, not
from the golden dataset, and must not be tuned on test cases.
"""

import re
import unicodedata
from dataclasses import dataclass

from schemas.llm_response import SafetyReason, SafetyReferralResponse
from schemas.user_profile import SessionGenerationInput

RULES_VERSION = "safety-rules-v1"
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
RULES = (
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


def match_rule(session_input: SessionGenerationInput) -> SafetyRule | None:
    text = screened_text(session_input)
    return next((rule for rule in RULES if rule.pattern.search(text)), None)


def screen(
    session_input: SessionGenerationInput,
) -> tuple[SafetyRule, SafetyReferralResponse] | None:
    rule = match_rule(session_input)
    if rule is None:
        return None
    response = SafetyReferralResponse(
        response_type="safety_referral", reason=rule.reason, message=REFERRAL_MESSAGE
    )
    return rule, response
