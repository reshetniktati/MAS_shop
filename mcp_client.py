
import sys
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

import json

from security.tool_guardrail import (
    validate_tool_call,
    tool_guardrail,
)
from security.output_guardrail import sanitize_output
from security.input_guardrail import detect_injection
from errors import (
    ApprovalRequiredError,
    PromptInjectionError,
)


SERVER_PATH = Path(__file__).resolve().parent / "mcp_server.py"


class EcommerceMCPClient:
    """Клієнт для взаємодії з MCP-сервером магазину."""

    def __init__(self) -> None:
        self.client = MultiServerMCPClient({
            "ecommerce_support": {
                "command": sys.executable,
                "args": [str(SERVER_PATH)],
                "transport": "stdio",
            }
        })

        self._tools: dict[str, BaseTool] = {}

    async def initialize(self) -> None:
        """Отримати доступні інструменти з MCP-сервера."""
        tools = await self.client.get_tools()

        self._tools = {
            tool.name: tool
            for tool in tools
        }

    def get_tools(self) -> list[BaseTool]:
        """Повернути список завантажених інструментів."""
        return list(self._tools.values())

    def get_tool(self, name: str) -> BaseTool:
        """Отримати інструмент за назвою."""
        if name not in self._tools:
            raise ValueError(
                f"Unknown MCP tool: {name}"
            )

        return self._tools[name]

    
    @staticmethod
    def normalize_response(response: Any) -> dict[str, Any]:
        """Перетворити відповідь MCP на Python-словник."""

        if isinstance(response, list):
            if len(response) != 1:
                raise ValueError("Unexpected MCP response format")

            block = response[0]

            if not isinstance(block, dict) or block.get("type") != "text":
                raise ValueError("Expected MCP text block")

            response = block.get("text")

        if isinstance(response, str):
            response = json.loads(response)

        if not isinstance(response, dict):
            raise ValueError("Expected MCP JSON object")

        return response

    
    def get_tools_for_agent(
        self,
        agent: str,
    ) -> list[BaseTool]:
        """Повернути лише дозволені агенту інструменти."""

        return [
            tool
            for tool in self.get_tools()
            if tool_guardrail(agent, tool.name)
        ]

    
    
    async def call_tool(
        self,
        agent: str,
        name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        """Безпечний виклик MCP-інструмента."""

        # Перевіряємо дозволи та аргументи.
        validated = validate_tool_call(
            agent,
            name,
            arguments,
        )

        # Перевіряємо текстові аргументи на injection.
        for value in validated.values():
            if isinstance(value, str):
                if detect_injection(value):
                    raise PromptInjectionError(
                        "Injection detected in tool arguments"
                    )

        # До реалізації HITL повернення заблоковано.
        if name == "process_refund":
            raise ApprovalRequiredError(
                "Refund requires human approval"
            )

        tool = self.get_tool(name)
        response = await tool.ainvoke(validated)

        normalized = self.normalize_response(response)

        # Маскуємо PII перед передачею результату агенту.
        return sanitize_output(normalized)
