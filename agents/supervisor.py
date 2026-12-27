
from typing import Literal

from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
)
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from agents.prompts import SUPERVISOR_PROMPT
from workflows.state import SupportState


class RoutingDecision(BaseModel):
    """Structured supervisor routing decision."""

    agent: Literal["orders", "billing", "tech"] = Field(
        description="Selected specialist agent"
    )

    reason: str = Field(
        description="Short explanation of the routing decision"
    )


class SupervisorAgent:

    def __init__(self, llm: ChatOpenAI) -> None:
        self.router = llm.with_structured_output(
            RoutingDecision
        )

    async def run(self, state: SupportState) -> dict:
        """Classify and route a customer request."""

        history = state.get("messages", [])

        messages = [
            SystemMessage(content=SUPERVISOR_PROMPT),
            *history,
        ]

        if not history:
            messages.append(
                HumanMessage(content=state["user_input"])
            )

        decision = await self.router.ainvoke(messages)

        if not isinstance(decision, RoutingDecision):
            raise ValueError("Invalid routing decision")

        return {
            "selected_agent": decision.agent,
            "routing_reason": decision.reason,
        }
