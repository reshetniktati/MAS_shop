
import asyncio
import json
import time

from dotenv import load_dotenv

from benchmarks.token_usage import (
    ACTIVE_COLLECTOR,
    TokenUsageCollector,
)

from mcp_client import EcommerceMCPClient
from crewai_mas.workflow import CrewAIWorkflow


def main() -> None:

    load_dotenv()

    client = EcommerceMCPClient()

    asyncio.run(client.initialize())

    workflow = CrewAIWorkflow(
        mcp_client=client
    )

    collector = TokenUsageCollector()

    context_token = ACTIVE_COLLECTOR.set(
        collector
    )

    try:

        started_at = time.perf_counter()

        result = workflow.run(
            user_input=(
                "Моє замовлення ORD-12345 "
                "не прийшло вчасно. "
                "Що сталося?"
            ),
            thread_id="metrics-test-001",
        )

        execution_time = (
            time.perf_counter() - started_at
        )

    finally:

        ACTIVE_COLLECTOR.reset(
            context_token
        )

    metrics = collector.to_dict()

    print("\n" + "=" * 60)
    print("CREWAI METRICS TEST")
    print("=" * 60)

    print(
        "Selected agent:",
        result["selected_agent"],
    )

    print(
        "Order ID:",
        result["order_id"],
    )

    print(
        "Execution time:",
        f"{execution_time:.3f}s",
    )

    print(
        "Tool calls:",
        len(result["tool_results"]),
    )

    print(
        "Error:",
        result["error"],
    )

    print("\nTOKEN USAGE")

    print(
        json.dumps(
            metrics,
            ensure_ascii=False,
            indent=2,
        )
    )

    assert result["error"] is None

    assert (
        result["selected_agent"] == "orders"
    )

    assert (
        result["order_id"] == "ORD-12345"
    )

    assert metrics["available"] is True
    assert metrics["complete"] is True

    assert metrics["usage_records"] == 2

    assert metrics["total_tokens"] > 0

    print("\nResult: PASS")


if __name__ == "__main__":
    main()
