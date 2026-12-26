
import json
import os
import sys

from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from errors import ApprovalRequiredError

from hitl import (
    RefundApprovalRequest,
    HumanDecision,
)

from security.input_guardrail import validate_input

from security.tool_guardrail import (
    TOOL_PERMISSIONS,
    validate_tool_call,
)

from security.output_guardrail import sanitize_output

from security.refund_authorization import (
    create_approval_token,
)


BASE_DIR = Path(__file__).resolve().parent
SERVER_PATH = BASE_DIR / "mcp_server.py"


class EcommerceMCPClient:
    """Secure MCP client for customer support agents."""

    def __init__(self) -> None:

        self.client = MultiServerMCPClient({
            "ecommerce_support": {
                "command": sys.executable,
                "args": [str(SERVER_PATH)],
                "transport": "stdio",
            },
        })

        self._tools: dict[str, BaseTool] = {}

    # ==========================================
    # Initialization
    # ==========================================

    async def initialize(self) -> None:
        """Discover available MCP tools."""

        tools = await self.client.get_tools()

        self._tools = {
            tool.name: tool
            for tool in tools
        }

    # ==========================================
    # Tool Discovery
    # ==========================================

    def get_tools(self) -> list[BaseTool]:
        """Return all discovered MCP tools."""

        return list(self._tools.values())

    def get_tool(self, name: str) -> BaseTool:
        """Return a specific MCP tool."""

        if name not in self._tools:
            raise ValueError(
                f"Unknown MCP tool: {name}"
            )

        return self._tools[name]

    def get_tools_for_agent(
        self,
        agent: str,
    ) -> list[BaseTool]:
        """Return only tools permitted for an agent."""

        allowed_tools = TOOL_PERMISSIONS.get(
            agent,
            frozenset(),
        )

        return [
            tool
            for name, tool in self._tools.items()
            if name in allowed_tools
        ]

    # ==========================================
    # Response Normalization
    # ==========================================

    @staticmethod
    def normalize_response(
        response: Any,
    ) -> dict[str, Any]:
        """Normalize MCP responses into a dictionary."""

        if isinstance(response, list):

            if len(response) != 1:
                return {
                    "error": "INVALID_MCP_RESPONSE",
                    "message": (
                        "Unexpected MCP response structure."
                    ),
                }

            item = response[0]

            if not isinstance(item, dict):
                return {
                    "error": "INVALID_MCP_RESPONSE",
                    "message": "Unexpected MCP content type.",
                }

            if item.get("type") != "text":
                return {
                    "error": "INVALID_MCP_RESPONSE",
                    "message": "Unsupported MCP content type.",
                }

            response = item.get("text")

        if isinstance(response, str):

            try:
                response = json.loads(response)

            except json.JSONDecodeError:
                return {
                    "error": "INVALID_MCP_JSON",
                    "message": (
                        "MCP server returned invalid JSON."
                    ),
                }

        if not isinstance(response, dict):
            return {
                "error": "INVALID_MCP_RESPONSE",
                "message": (
                    "MCP response must be a dictionary."
                ),
            }

        return response

    # ==========================================
    # Standard Agent Tool Execution
    # ==========================================

    async def call_tool(
        self,
        agent: str,
        name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        """Execute an MCP tool with security guardrails."""

        # Validate agent permissions and arguments.
        validate_tool_call(
            agent,
            name,
            arguments,
        )

        # Detect injection attempts in tool arguments.
        for value in arguments.values():

            if isinstance(value, str):
                validate_input(value)

        # Agents cannot execute refunds directly.
        if name == "process_refund":
            raise ApprovalRequiredError(
                "Refund requires human approval."
            )

        tool = self.get_tool(name)

        response = await tool.ainvoke(arguments)

        normalized = self.normalize_response(
            response
        )

        return sanitize_output(normalized)

    # ==========================================
    # Secure Refund Execution
    # ==========================================

    async def execute_approved_refund(
        self,
        request: RefundApprovalRequest,
        decision: HumanDecision,
    ) -> dict[str, Any]:
        """Execute a refund through a trusted MCP session.

        This method is not exposed as an LLM tool.
        It requires a validated human approval decision.
        """

        # ------------------------------------------
        # 1. Validate approval models
        # ------------------------------------------

        request = RefundApprovalRequest.model_validate(
            request
        )

        decision = HumanDecision.model_validate(
            decision
        )

        if decision.decision != "approve":
            raise ApprovalRequiredError(
                "Refund was not approved."
            )

        if decision.request_id != request.request_id:
            raise ApprovalRequiredError(
                "Approval request ID mismatch."
            )

        # ------------------------------------------
        # 2. Validate tool arguments
        # ------------------------------------------

        arguments = {
            "order_id": request.order_id,
            "reason": request.reason,
        }

        validate_tool_call(
            "billing",
            "process_refund",
            arguments,
        )

        validate_input(request.reason)

        # ------------------------------------------
        # 3. Generate signed authorization
        # ------------------------------------------

        token = create_approval_token(
            request=request,
            decision=decision,
        )

        # ------------------------------------------
        # 4. Configure isolated MCP subprocess
        # ------------------------------------------

        server_env = {
            "REFUND_APPROVAL_TOKEN": token,
            "REFUND_APPROVAL_SECRET": os.environ[
                "REFUND_APPROVAL_SECRET"
            ],
            "REFUND_DB_PATH": os.getenv(
                "REFUND_DB_PATH",
                "data/refunds.db",
            ),
        }

        server_parameters = StdioServerParameters(
            command=sys.executable,
            args=[str(SERVER_PATH)],
            env=server_env,
        )

        # ------------------------------------------
        # 5. Open trusted MCP session
        # ------------------------------------------

        async with stdio_client(
            server_parameters
        ) as (read_stream, write_stream):

            async with ClientSession(
                read_stream,
                write_stream,
            ) as session:

                await session.initialize()

                # ----------------------------------
                # 6. Execute authorized refund
                # ----------------------------------

                response = await session.call_tool(
                    "process_refund",
                    arguments=arguments,
                )

                if response.isError:
                    return {
                        "error": "MCP_REFUND_ERROR",
                        "message": (
                            "Unable to confirm refund execution."
                        ),
                    }

                # ----------------------------------
                # 7. Normalize MCP response
                # ----------------------------------

                structured = getattr(
                    response,
                    "structuredContent",
                    None,
                )

                if isinstance(structured, dict):
                    result = structured

                else:
                    raw_result = [
                        item.model_dump()
                        for item in response.content
                    ]

                    result = self.normalize_response(
                        raw_result
                    )

                # ----------------------------------
                # 8. Sanitize response
                # ----------------------------------

                return sanitize_output(result)
