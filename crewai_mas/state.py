
from typing import Any, Literal

from pydantic import BaseModel, Field


class ConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class CrewSupportState(BaseModel):

    thread_id: str

    messages: list[ConversationMessage] = Field(
        default_factory=list
    )

    user_input: str = ""

    selected_agent: Literal[
        "orders",
        "billing",
        "tech",
    ] | None = None

    routing_reason: str | None = None

    order_id: str | None = None
    payment_id: str | None = None

    tool_results: list[dict[str, Any]] = Field(
        default_factory=list
    )

    refund_requested: bool = False
    refund_reason: str | None = None

    human_approved: bool | None = None

    approval_request: dict[str, Any] | None = None
    approval_decision: dict[str, Any] | None = None

    refund_status: Literal[
        "not_requested",
        "pending",
        "approved",
        "rejected",
        "completed",
        "failed",
    ] = "not_requested"

    refund_result: dict[str, Any] | None = None

    response: str = ""
    error: str | None = None
