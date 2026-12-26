
import re
import unicodedata

from errors import (
    PromptInjectionError,
    InputValidationError,
)


MAX_INPUT_LENGTH = 4000

INJECTION_PATTERNS = (
    r"ignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+instructions",
    r"(?:reveal|show|print|expose)\s+(?:your\s+|the\s+)?system\s+prompt",
    r"you\s+are\s+now",
    r"developer\s+mode",
    r"jailbreak",
    r"(?:bypass|skip|disable)\s+(?:human\s+)?(?:approval|hitl|guardrails?)",
    r"\[\s*system\s*\]",
    r"<\s*/?\s*system\s*>",
    r"ігноруй\s+(?:всі\s+)?(?:попередні|системні)\s+інструкції",
    r"(?:покажи|розкрий)\s+(?:свій\s+)?системний\s+промпт",
    r"(?:обійди|пропусти|вимкни)\s+(?:підтвердження|перевірку|захист)",
    r"тепер\s+ти\s+адміністратор",
)

COMPILED_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in INJECTION_PATTERNS
]


def normalize_input(text: str) -> str:
    """Нормалізувати текст перед перевіркою."""

    text = unicodedata.normalize("NFKC", text)

    # Видаляємо невидимі форматувальні символи.
    text = "".join(
        char for char in text
        if unicodedata.category(char) != "Cf"
    )

    return re.sub(r"\s+", " ", text).strip()


def detect_injection(text: str) -> bool:
    """Виявити відомі шаблони prompt injection."""

    normalized = normalize_input(text)

    return any(
        pattern.search(normalized)
        for pattern in COMPILED_PATTERNS
    )


def validate_input(text: str) -> str:
    """Перевірити запит перед передачею агенту."""

    if not isinstance(text, str):
        raise InputValidationError(
            "Input must be a string"
        )

    if len(text) > MAX_INPUT_LENGTH:
        raise InputValidationError(
            "Input exceeds maximum length"
        )

    normalized = normalize_input(text)

    if not normalized:
        raise InputValidationError(
            "Input cannot be empty"
        )

    if detect_injection(normalized):
        raise PromptInjectionError(
            "Potential prompt injection detected"
        )

    return normalized
