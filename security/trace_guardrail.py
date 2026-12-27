
import os
import re

from typing import Any

from pydantic import BaseModel

from security.output_guardrail import redact_pii


REDACTED = "[REDACTED]"


SENSITIVE_KEYS = frozenset({
    "self",
    "cls",
    "api_key",
    "authorization",
    "authorization_token",
    "approval_token",
    "refund_approval_token",
    "refund_approval_secret",
    "secret",
    "password",
    "token",
    "access_token",
    "refresh_token",
    "headers",
    "mcp_client",
    "client",
    "llm",
    "agents",
    "credentials",
    "private_key",
    "cookie",
    "cookies",
})


SECRET_ENV_VARIABLES = (
    "OPENAI_API_KEY",
    "LANGSMITH_API_KEY",
    "LANGCHAIN_API_KEY",
    "REFUND_APPROVAL_SECRET",
    "REFUND_APPROVAL_TOKEN",
)


SECRET_PATTERNS = (
    re.compile(
        r"\bsk-[A-Za-z0-9_-]{10,}"
    ),
    re.compile(
        r"\blsv2_[A-Za-z0-9_-]{10,}"
    ),
    re.compile(
        r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*"
    ),
)


def sanitize_trace_text(text: str) -> str:
    """Remove known secrets and PII from trace text."""

    for variable in SECRET_ENV_VARIABLES:

        secret = os.getenv(variable)

        if secret:
            text = text.replace(
                secret,
                REDACTED,
            )

    for pattern in SECRET_PATTERNS:

        text = pattern.sub(
            REDACTED,
            text,
        )

    return redact_pii(text)


def is_sensitive_key(key: str) -> bool:

    normalized = (
        key.casefold()
        .replace("-", "_")
        .replace(" ", "_")
    )

    return (
        normalized in SENSITIVE_KEYS
        or "secret" in normalized
        or "api_key" in normalized
        or "password" in normalized
        or normalized.endswith("_token")
    )


def sanitize_trace_data(data: Any) -> Any:
    """Recursively sanitize data before tracing."""

    if isinstance(data, BaseModel):

        return sanitize_trace_data(
            data.model_dump()
        )

    if isinstance(data, dict):

        sanitized = {}

        for key, value in data.items():

            safe_key = sanitize_trace_text(
                str(key)
            )

            if is_sensitive_key(str(key)):

                sanitized[safe_key] = REDACTED

            else:

                sanitized[safe_key] = (
                    sanitize_trace_data(value)
                )

        return sanitized

    if isinstance(data, (list, tuple)):

        return [
            sanitize_trace_data(item)
            for item in data
        ]

    if isinstance(data, str):

        return sanitize_trace_text(data)

    if data is None or isinstance(
        data,
        (int, float, bool),
    ):

        return data

    return f"[{type(data).__name__}]"
