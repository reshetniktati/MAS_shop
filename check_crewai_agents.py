
import asyncio

from dotenv import load_dotenv

from mcp_client import EcommerceMCPClient
from crewai_mas.agents import create_agents
from security.tool_guardrail import TOOL_PERMISSIONS


def main() -> None:

    load_dotenv()

    client = EcommerceMCPClient()
    asyncio.run(client.initialize())

    audit_log = []

    agents = create_agents(
        mcp_client=client,
        audit_log=audit_log,
    )

    assert set(agents) == {
        "triage",
        "orders",
        "billing",
        "tech",
    }

    passed = 0

    for name, agent in agents.items():

        print("\n" + "=" * 60)
        print("Agent:", name)
        print("Role:", agent.role)
        print("Goal:", agent.goal)

        actual_tools = {
            tool.name
            for tool in agent.tools
        }

        print("Tools:", sorted(actual_tools))
        print("Delegation:", agent.allow_delegation)
        print("Code execution:", agent.allow_code_execution)
        print("Max iterations:", agent.max_iter)
        print("Cache:", agent.cache)

        assert actual_tools == set(
            TOOL_PERMISSIONS[name]
        )

        assert agent.allow_delegation is False
        assert agent.allow_code_execution is False
        assert agent.max_iter == 5
        assert agent.cache is False

        passed += 1

        print("Result: PASS")

    assert len(audit_log) == 0

    print("\n" + "=" * 60)
    print(f"Total: {passed}/4")
    print("Audit entries:", len(audit_log))


if __name__ == "__main__":
    main()
