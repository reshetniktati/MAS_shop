
from typing import Any

from pydantic import BaseModel, ValidationError

from errors import (
    ToolAccessDeniedError,
    ToolArgumentValidationError,
)

from models import (
    OrderInput,
    PaymentInput,
    RefundInput,
    FAQInput,
)


# Дозволи відповідно до principle of least privilege.
TOOL_PERMISSIONS = {
    "triage": frozenset({
        "search_faq",
    }),
    "orders": frozenset({
        "check_order_status",
        "search_faq",
    }),
    "billing": frozenset({
        "check_order_status",
        "check_payment",
        "process_refund",
        "search_faq",
    }),
    "tech": frozenset({
        "search_faq",
    }),
}


# Схеми аргументів для кожного інструмента.
TOOL_SCHEMAS: dict[str, type[BaseModel]] = {
    "check_order_status": OrderInput,
    "check_payment": PaymentInput,
    "process_refund": RefundInput,
    "search_faq": FAQInput,
}


def tool_guardrail(agent: str, tool: str) -> bool:
    """Перевірити право агента викликати інструмент."""

    return tool in TOOL_PERMISSIONS.get(
        agent,
        frozenset(),
    )


def validate_tool_access(
    agent: str,
    tool: str,
) -> None:
    """Заблокувати неавторизований виклик."""

    if not tool_guardrail(agent, tool):
        raise ToolAccessDeniedError(
            f"Agent '{agent}' cannot access '{tool}'"
        )


def validate_tool_arguments(
    tool: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Перевірити аргументи через Pydantic."""

    schema = TOOL_SCHEMAS.get(tool)

    if schema is None:
        raise ToolAccessDeniedError(
            f"Unknown tool: {tool}"
        )

    try:
        validated = schema.model_validate(arguments)
    except ValidationError:
        raise ToolArgumentValidationError(
            f"Invalid arguments for '{tool}'"
        ) from None

    return validated.model_dump()


def validate_tool_call(
    agent: str,
    tool: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Виконати повну перевірку виклику."""

    validate_tool_access(agent, tool)

    return validate_tool_arguments(
        tool,
        arguments,
    )
