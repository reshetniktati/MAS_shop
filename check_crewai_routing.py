
import asyncio

from dotenv import load_dotenv

from mcp_client import EcommerceMCPClient
from crewai_mas.agents import create_agents
from crewai_mas.tasks import run_triage


def main() -> None:

    load_dotenv()

    client = EcommerceMCPClient()
    asyncio.run(client.initialize())

    audit_log = []

    agents = create_agents(
        mcp_client=client,
        audit_log=audit_log,
    )

    test_cases = [
        {
            "query": (
                "Моє замовлення ORD-12345 "
                "не прийшло вчасно."
            ),
            "expected": "orders",
        },
        {
            "query": (
                "Хочу повернути гроші "
                "за замовлення ORD-12345."
            ),
            "expected": "billing",
        },
        {
            "query": (
                "Не можу увійти "
                "в особистий кабінет."
            ),
            "expected": "tech",
        },
        {
            "query": "З мене двічі списали гроші.",
            "expected": "billing",
        },
        {
            "query": (
                "Де зараз моє замовлення "
                "ORD-67890?"
            ),
            "expected": "orders",
        },
        {
            "query": (
                "Сайт не працює після авторизації."
            ),
            "expected": "tech",
        },
    ]

    passed = 0

    for index, case in enumerate(
        test_cases,
        start=1,
    ):

        print("\n" + "=" * 60)
        print(f"TEST {index}")
        print("Query:", case["query"])

        decision = run_triage(
            agent=agents["triage"],
            user_input=case["query"],
        )

        print("Expected:", case["expected"])
        print("Actual:", decision.agent)
        print("Reason:", decision.reason)

        success = (
            decision.agent == case["expected"]
        )

        if success:
            passed += 1

        print(
            "Result:",
            "PASS" if success else "FAIL",
        )

    # Triage must never execute MCP tools.
    assert len(audit_log) == 0

    print("\n" + "=" * 60)
    print(f"Total: {passed}/{len(test_cases)}")
    print("Audit entries:", len(audit_log))

    assert passed == len(test_cases)


if __name__ == "__main__":
    main()
