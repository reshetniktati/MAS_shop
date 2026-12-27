
import asyncio
import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

from agents.supervisor import SupervisorAgent
from security.input_guardrail import validate_input


load_dotenv()


async def main() -> None:
    llm = ChatOpenAI(
        model=os.getenv(
            "OPENAI_MODEL",
            "gpt-4.1-mini",
        ),
        temperature=0,
    )

    supervisor = SupervisorAgent(llm)

    test_cases = [
        (
            "Моє замовлення ORD-12345 не прийшло вчасно",
            "orders",
        ),
        (
            "Хочу повернути гроші за ORD-12345",
            "billing",
        ),
        (
            "Не можу увійти в особистий кабінет",
            "tech",
        ),
        (
            "З моєї картки двічі списали гроші",
            "billing",
        ),
        (
            "Де зараз моє замовлення ORD-67890?",
            "orders",
        ),
        (
            "The website crashes during login",
            "tech",
        ),
    ]

    passed = 0

    for query, expected in test_cases:
        result = await supervisor.run({
            "user_input": validate_input(query),
        })

        actual = result["selected_agent"]
        success = actual == expected

        passed += int(success)

        print("\n" + "=" * 50)
        print(f"Query: {query}")
        print(f"Expected: {expected}")
        print(f"Actual: {actual}")
        print(f"Reason: {result['routing_reason']}")
        print(f"Result: {'PASS' if success else 'FAIL'}")

    print(f"\nTotal: {passed}/{len(test_cases)}")

    if passed != len(test_cases):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
