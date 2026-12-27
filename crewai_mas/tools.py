
import asyncio
import json

from typing import Any, Type

from crewai.tools import BaseTool
from crewai_mas.tracing import crewai_trace
from pydantic import BaseModel, PrivateAttr

from errors import (
    ApprovalRequiredError,
    GuardrailError,
)

from mcp_client import EcommerceMCPClient

from models import (
    OrderInput,
    PaymentInput,
    RefundInput,
    FAQInput,
)

from security.tool_guardrail import (
    TOOL_PERMISSIONS,
)

from security.output_guardrail import (
    sanitize_output,
)


class SecureMCPTool(BaseTool):
    """CrewAI wrapper for a protected MCP tool."""

    _agent_name: str = PrivateAttr()
    _mcp_client: EcommerceMCPClient = PrivateAttr()
    _audit_log: list[dict[str, Any]] = PrivateAttr()

    def __init__(
        self,
        agent_name: str,
        mcp_client: EcommerceMCPClient,
        audit_log: list[dict[str, Any]],
        **kwargs: Any,
    ) -> None:

        super().__init__(**kwargs)

        self._agent_name = agent_name
        self._mcp_client = mcp_client
        self._audit_log = audit_log


    @crewai_trace(
    name="CrewAI MCP Tool",
    run_type="tool",
    )
    async def execute(
        self,
        arguments: dict[str, Any],
    ) -> str:
        """Execute MCP tool through shared guardrails."""

        try:
            result = await self._mcp_client.call_tool(
                agent=self._agent_name,
                name=self.name,
                arguments=arguments,
            )

        except ApprovalRequiredError:

            result = {
                "error": "APPROVAL_REQUIRED",
                "message": (
                    "Human approval is required. "
                    "No refund has been executed."
                ),
            }

        except GuardrailError as error:

            result = {
                "error": type(error).__name__,
                "message": "Tool execution denied.",
            }

        except Exception:

            result = {
                "error": "MCP_EXECUTION_FAILED",
                "message": "Unable to execute MCP tool.",
            }

        result = sanitize_output(result)

        self._audit_log.append({
            "framework": "crewai",
            "agent": self._agent_name,
            "tool": self.name,
            "arguments": sanitize_output(arguments),
            "result": result,
        })

        return json.dumps(
            result,
            ensure_ascii=False,
        )

    def _run(self, **kwargs: Any) -> str:
        """Synchronous CrewAI tool execution."""

        return asyncio.run(
            self.execute(kwargs)
        )


# ==========================================
# Tool definitions
# ==========================================

TOOL_DEFINITIONS: dict[
    str,
    tuple[str, Type[BaseModel]],
] = {
    "check_order_status": (
        (
            "Check order status, delivery information "
            "and refund eligibility. "
            "Requires an order ID such as ORD-12345."
        ),
        OrderInput,
    ),

    "check_payment": (
        (
            "Check payment status, amount and currency. "
            "Requires a payment ID such as PAY-12345."
        ),
        PaymentInput,
    ),

    "search_faq": (
        (
            "Search the customer support knowledge base "
            "for relevant information."
        ),
        FAQInput,
    ),

    "process_refund": (
        (
            "Request a refund for an order. "
            "Requires explicit customer intent and "
            "human operator approval. "
            "This tool cannot execute a refund directly."
        ),
        RefundInput,
    ),
}


# ==========================================
# Tool factory
# ==========================================

def disable_tool_cache(
    arguments: dict[str, Any],
    result: Any,
) -> bool:
    """Disable caching for dynamic MCP tool results."""
    return False

def create_tools_for_agent(
    agent_name: str,
    mcp_client: EcommerceMCPClient,
    audit_log: list[dict[str, Any]],
) -> list[SecureMCPTool]:
    """Create only tools permitted for this agent."""

    allowed_tools = TOOL_PERMISSIONS.get(
        agent_name,
        frozenset(),
    )

    tools = []

    for tool_name in sorted(allowed_tools):

        description, schema = TOOL_DEFINITIONS[
            tool_name
        ]

        tools.append(
            SecureMCPTool(
                name=tool_name,
                description=description,
                args_schema=schema,
                agent_name=agent_name,
                mcp_client=mcp_client,
                audit_log=audit_log,
                cache_function=disable_tool_cache,
            )
        )

    return tools
