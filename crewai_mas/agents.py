
import os

from typing import Any

from crewai import Agent, LLM

from agents.prompts import (
    SUPERVISOR_PROMPT,
    ORDERS_PROMPT,
    BILLING_PROMPT,
    TECH_PROMPT,
)

from mcp_client import EcommerceMCPClient

from crewai_mas.tools import (
    create_tools_for_agent,
)


AGENT_CONFIGS = {
    "triage": {
        "role": "Customer Support Triage Agent",
        "goal": (
            "Classify customer requests and select "
            "the appropriate specialist agent."
        ),
        "backstory": SUPERVISOR_PROMPT,
    },

    "orders": {
        "role": "Order Support Specialist",
        "goal": (
            "Resolve order status and delivery issues "
            "using verified information from MCP tools."
        ),
        "backstory": ORDERS_PROMPT,
    },

    "billing": {
        "role": "Billing Support Specialist",
        "goal": (
            "Resolve payment issues and prepare refund "
            "requests that require human approval."
        ),
        "backstory": BILLING_PROMPT,
    },

    "tech": {
        "role": "Technical Support Specialist",
        "goal": (
            "Resolve technical issues using the "
            "customer support knowledge base."
        ),
        "backstory": TECH_PROMPT,
    },
}


def create_llm() -> LLM:
    """Create a shared LLM configuration."""

    model = os.getenv(
        "OPENAI_MODEL",
        "gpt-4.1-mini",
    )

    if not model.startswith("openai/"):
        model = f"openai/{model}"

    return LLM(
        model=model,
        temperature=0,
        timeout=30,
        max_retries=1,
    )


def create_agent(
    agent_name: str,
    llm: LLM,
    mcp_client: EcommerceMCPClient,
    audit_log: list[dict[str, Any]],
) -> Agent:
    """Create a specialist with restricted tool access."""

    if agent_name not in AGENT_CONFIGS:
        raise ValueError(
            f"Unknown agent: {agent_name}"
        )

    config = AGENT_CONFIGS[agent_name]

    tools = create_tools_for_agent(
        agent_name=agent_name,
        mcp_client=mcp_client,
        audit_log=audit_log,
    )

    return Agent(
        role=config["role"],
        goal=config["goal"],
        backstory=config["backstory"],
        llm=llm,
        tools=tools,

        # Prevent uncontrolled delegation.
        allow_delegation=False,

        # Security and execution limits.
        max_iter=5,
        max_execution_time=120,
        max_retry_limit=1,
        allow_code_execution=False,

        # Disable caching for dynamic data.
        cache=False,

        verbose=False,
    )


def create_agents(
    mcp_client: EcommerceMCPClient,
    audit_log: list[dict[str, Any]],
) -> dict[str, Agent]:
    """Create all customer support agents."""

    llm = create_llm()

    return {
        agent_name: create_agent(
            agent_name=agent_name,
            llm=llm,
            mcp_client=mcp_client,
            audit_log=audit_log,
            
        )
        for agent_name in AGENT_CONFIGS
    }
