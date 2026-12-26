
import re
from typing import Any


EMAIL_PATTERN = re.compile(
    r"\b[A-Za-z0-9._%+-]+"
    r"@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
    re.IGNORECASE,
)

PHONE_PATTERN = re.compile(
    r"(?<![\w-])"
    r"(?:\+?\d[\d\s().-]{8,20}\d)"
    r"(?![\w-])"
)

DATE_PATTERN = re.compile(
    r"\d{4}-\d{2}-\d{2}"
)


def redact_phone(match: re.Match) -> str:
    """Маскувати телефон, не змінюючи дати."""

    value = match.group()

    if DATE_PATTERN.fullmatch(value):
        return value

    digits = re.sub(r"\D", "", value)

    if 10 <= len(digits) <= 15:
        return "[REDACTED_PHONE]"

    return value


def redact_pii(text: str) -> str:
    """Видалити email та телефони з тексту."""

    text = EMAIL_PATTERN.sub(
        "[REDACTED_EMAIL]",
        text,
    )

    return PHONE_PATTERN.sub(
        redact_phone,
        text,
    )


def sanitize_output(data: Any) -> Any:
    """Рекурсивно очистити структуровані дані від PII."""

    if isinstance(data, str):
        return redact_pii(data)

    if isinstance(data, dict):
        return {
            redact_pii(key) if isinstance(key, str) else key:
            sanitize_output(value)
            for key, value in data.items()
        }

    if isinstance(data, list):
        return [
            sanitize_output(item)
            for item in data
        ]

    return data
