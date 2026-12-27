
import json
from typing import Any

from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_openai import ChatOpenAI

from errors import (
    GuardrailError,
    ApprovalRequiredError,
)
from mcp_client import EcommerceMCPClient
from security.input_guardrail import validate_input
from security.output_guardrail import (
    redact_pii,
    sanitize_output,
)
from workflows.state import SupportState

from security.refund_consent import (
    has_explicit_refund_intent,
)


MAX_ITERATIONS = 5
MAX_TOOL_CALLS = 10


class BaseAgent:
    """Base class for specialized support agents."""

    def __init__(
        self,
        name: str,
        prompt: str,
        llm: ChatOpenAI,
        mcp_client: EcommerceMCPClient,
    ) -> None:
        self.name = name
        self.prompt = prompt
        self.mcp_client = mcp_client

        # Expose only tools allowed for this agent.
        self.tools = mcp_client.get_tools_for_agent(name)

        self.llm = (
            llm.bind_tools(self.tools)
            if self.tools
            else llm
        )

    async def run(
        self,
        state: SupportState,
    ) -> dict[str, Any]:
        """Execute the agent with bounded tool calling."""

        user_input = validate_input(state["user_input"])

        history = list(state.get("messages", []))

        messages = [
            SystemMessage(content=self.prompt),
            *history,
        ]

        if not history:
            messages.append(
                HumanMessage(content=user_input)
            )

        tool_results = []
        tool_call_count = 0
        refund_requested = False
        refund_reason = None
        order_id = state.get("order_id")
        payment_id = state.get("payment_id")

        for _ in range(MAX_ITERATIONS):
            response = await self.llm.ainvoke(messages)

            messages.append(response)

            # No tool calls: the agent has finished.
            if not response.tool_calls:
                return {
                    "response": redact_pii(response.text),
                    "tool_results": tool_results,
                    "refund_requested": refund_requested,
                    "refund_reason": refund_reason,
                    "order_id": order_id,
                    "payment_id": payment_id,
                    "error": None,
                }

            for tool_call in response.tool_calls:
                tool_call_count += 1

                if tool_call_count > MAX_TOOL_CALLS:
                    return {
                        "response": (
                            "Tool execution limit reached."
                        ),
                        "tool_results": tool_results,
                        "refund_requested": False,
                        "error": "MAX_TOOL_CALLS",
                    }

                tool_name = tool_call["name"]
                arguments = tool_call["args"]

                try:
                    result = await self.mcp_client.call_tool(
                        agent=self.name,
                        name=tool_name,
                        arguments=arguments,
                    )

                except ApprovalRequiredError:
                    if not has_explicit_refund_intent(
                        state.get("user_input", "")
                    ):
                        refund_requested = False
                        refund_reason = None

                        result = {
                            "error": "CUSTOMER_CONSENT_REQUIRED",
                            "message": (
                                "Explicit customer consent is required "
                                "before requesting refund approval."
                            ),
                        }

                    else:
                        refund_requested = True
                        refund_reason = arguments.get("reason")
                        order_id = arguments.get("order_id") or order_id

                        result = {
                            "error": "APPROVAL_REQUIRED",
                            "message": (
                                "Refund requires human approval. "
                                "No refund has been executed."
                            ),
                        }

                except GuardrailError as error:
                    result = {
                        "error": type(error).__name__,
                        "message": "Tool execution denied.",
                    }

                result = sanitize_output(result)

                # Preserve verified business context.
                if not result.get("error"):
                    if tool_name in ("check_order_status", "check_payment"):
                        order_id = result.get("order_id") or order_id
                        payment_id = result.get("payment_id") or payment_id

                tool_results.append({
                    "agent": self.name,
                    "tool": tool_name,
                    "arguments": sanitize_output(arguments),
                    "result": result,
                })

                messages.append(
                    ToolMessage(
                        content=json.dumps(
                            result,
                            ensure_ascii=False,
                        ),
                        tool_call_id=tool_call["id"],
                    )
                )

        return {
            "response": "Agent iteration limit reached.",
            "tool_results": tool_results,
            "refund_requested": False,
            "error": "MAX_ITERATIONS",
        }
