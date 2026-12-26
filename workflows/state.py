
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


AgentName = Literal["orders", "billing", "tech"]


class SupportState(TypedDict, total=False):
    """Shared state of the customer support workflow."""

    # Conversation history
    messages: Annotated[list[BaseMessage], add_messages]

    # Customer request
    user_input: str

    # Supervisor routing
    selected_agent: AgentName
    routing_reason: str

    # Business context
    order_id: str | None
    payment_id: str | None

    # Tool execution
    tool_results: list[dict[str, Any]]

    # Human-in-the-loop
    refund_requested: bool
    refund_reason: str | None
    human_approved: bool | None
    approval_request: dict[str, Any] | None
    approval_decision: dict[str, Any] | None

    refund_status: Literal[
        "not_requested",
        "pending",
        "approved",
        "rejected",
        "completed",
        "failed",
    ]

    refund_result: dict[str, Any] | None

    # Final result
    response: str
    error: str | None
