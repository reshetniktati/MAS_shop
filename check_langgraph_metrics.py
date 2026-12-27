
import asyncio
import json
import os
import time

from dotenv import load_dotenv

from langchain_openai import ChatOpenAI

from langchain_core.callbacks import (
    UsageMetadataCallbackHandler,
)

from benchmarks.token_usage import (
    TokenUsageCollector,
)

from benchmarks.langgraph_usage import (
    collect_langgraph_usage,
)

from mcp_client import EcommerceMCPClient

from workflows.langgraph_workflow import (
    EcommerceSupportWorkflow,
)


async def main() -> None:

    load_dotenv()

    callback = UsageMetadataCallbackHandler()

    collector = TokenUsageCollector()

    llm = ChatOpenAI(
        model=os.getenv(
            "OPENAI_MODEL",
            "gpt-4.1-mini",
        ),
        temperature=0,
        callbacks=[callback],
    )

    client = EcommerceMCPClient()

    await client.initialize()

    workflow = EcommerceSupportWorkflow(
        llm=llm,
        mcp_client=client,
    )

    started_at = time.perf_counter()

    result = await workflow.run(
        user_input=(
            "Моє замовлення ORD-12345 "
            "не прийшло вчасно. "
            "Що сталося?"
        ),
        thread_id="langgraph-metrics-test-001",
    )

    execution_time = (
        time.perf_counter() - started_at
    )

    metrics = collect_langgraph_usage(
        callback=callback,
        collector=collector,
    )

    print("\n" + "=" * 60)
    print("LANGGRAPH METRICS TEST")
    print("=" * 60)

    print(
        "Selected agent:",
        result.get("selected_agent"),
    )

    print(
        "Order ID:",
        result.get("order_id"),
    )

    print(
        "Execution time:",
        f"{execution_time:.3f}s",
    )

    print(
        "Tool calls:",
        len(result.get("tool_results", [])),
    )

    print(
        "Error:",
        result.get("error"),
    )

    print("\nTOKEN USAGE")

    print(
        json.dumps(
            metrics,
            ensure_ascii=False,
            indent=2,
        )
    )

    assert result.get("error") is None

    assert (
        result.get("selected_agent")
        == "orders"
    )

    assert (
        result.get("order_id")
        == "ORD-12345"
    )

    assert metrics["available"] is True

    assert metrics["total_tokens"] > 0

    print("\nResult: PASS")


if __name__ == "__main__":
    asyncio.run(main())
