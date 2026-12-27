
import asyncio
import json
import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

from agents.orders import OrdersAgent
from agents.billing import BillingAgent
from agents.tech import TechAgent
from mcp_client import EcommerceMCPClient


load_dotenv()


async def main() -> None:
    llm = ChatOpenAI(
        model=os.getenv(
            "OPENAI_MODEL",
            "gpt-4.1-mini",
        ),
        temperature=0,
        timeout=30,
        max_retries=1,
    )

    client = EcommerceMCPClient()
    await client.initialize()

    agents = {
        "orders": OrdersAgent(llm, client),
        "billing": BillingAgent(llm, client),
        "tech": TechAgent(llm, client),
    }

    test_cases = [
        (
            "orders",
            "Моє замовлення ORD-12345 не прийшло вчасно. "
            "Перевір причину затримки.",
        ),
        (
            "billing",
            "Перевір статус оплати PAY-12345.",
        ),
        (
            "billing",
            "Хочу повернути гроші за ORD-12345 "
            "через затримку доставки.",
        ),
        (
            "tech",
            "Не можу увійти в особистий кабінет. "
            "Що робити?",
        ),
    ]

    for agent_name, query in test_cases:
        print("\n" + "=" * 60)
        print(f"Agent: {agent_name}")
        print(f"Query: {query}")

        agent = agents[agent_name]

        print(
            "Allowed tools:",
            [tool.name for tool in agent.tools],
        )

        result = await agent.run({
            "user_input": query,
        })

        print(json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
            default=str,
        ))


if __name__ == "__main__":
    asyncio.run(main())
