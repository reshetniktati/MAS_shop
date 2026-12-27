
import asyncio
import os
import tempfile
import time

from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

from dotenv import load_dotenv

from langchain_openai import ChatOpenAI

from langchain_core.callbacks import (
    UsageMetadataCallbackHandler,
)

from benchmarks.scenarios import (
    SCENARIOS,
    BenchmarkScenario,
)

from benchmarks.token_usage import (
    TokenUsageCollector,
)

from benchmarks.langgraph_usage import (
    collect_langgraph_usage,
)

from benchmarks.utils import (
    build_benchmark_result,
    print_scenario_result,
    save_benchmark_results,
)

from mcp_client import EcommerceMCPClient
from refund_repository import RefundRepository
from hitl import HumanDecision

from workflows.langgraph_workflow import (
    EcommerceSupportWorkflow,
)


async def run_scenario(
    scenario: BenchmarkScenario,
    client: EcommerceMCPClient,
) -> dict:

    callback = UsageMetadataCallbackHandler()
    collector = TokenUsageCollector()

    llm = ChatOpenAI(
        model=os.getenv(
            "OPENAI_MODEL",
            "gpt-4.1",
        ),
        temperature=0,
        callbacks=[callback],
    )

    workflow = EcommerceSupportWorkflow(
        llm=llm,
        mcp_client=client,
    )

    thread_id = (
        f"benchmark-langgraph-"
        f"{scenario.id}-{uuid4().hex[:8]}"
    )

    tool_calls = 0
    result = {}

    with tempfile.TemporaryDirectory() as temp_dir:

        database_path = str(
            Path(temp_dir) / "refunds.db"
        )

        with patch.dict(
            os.environ,
            {"REFUND_DB_PATH": database_path},
        ):

            repository = RefundRepository()

            started_at = time.perf_counter()

            for message in scenario.messages:

                result = await workflow.run(
                    user_input=message,
                    thread_id=thread_id,
                )

                tool_calls += len(
                    result.get("tool_results") or []
                )

            if scenario.human_decision:

                approval_request = result.get(
                    "approval_request"
                )

                assert approval_request, (
                    "Missing approval request"
                )

                assert (
                    result.get("refund_status")
                    == "pending"
                ), "Refund must be pending"

                assert (
                    result.get("human_approved")
                    is None
                ), "Unexpected human approval"

                assert (
                    repository.count_refunds() == 0
                ), "Refund executed before approval"

                decision = HumanDecision(
                    request_id=approval_request[
                        "request_id"
                    ],
                    decision=scenario.human_decision,
                    operator_id="benchmark-operator",
                    comment="Automated benchmark decision",
                )

                previous_tool_count = len(
                    result.get("tool_results") or []
                )

                result = await workflow.resume(
                    thread_id=thread_id,
                    decision=decision,
                )

                current_tool_count = len(
                    result.get("tool_results") or []
                )

                tool_calls += max(
                    0,
                    current_tool_count
                    - previous_tool_count,
                )

            execution_time = (
                time.perf_counter() - started_at
            )

            database_records = (
                repository.count_refunds()
            )

    token_usage = collect_langgraph_usage(
        callback=callback,
        collector=collector,
    )

    # Injection is blocked before any LLM call.
    if (
        scenario.expected_error
        == "PromptInjectionError"
        and result.get("error")
        == "PromptInjectionError"
        and not token_usage["available"]
        and tool_calls == 0
    ):

        token_usage.update({
            "available": True,
            "complete": True,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "reason": "Blocked before LLM execution",
        })

    # Request count is not collected by this callback.
    token_usage["successful_requests"] = None

    return build_benchmark_result(
        framework="langgraph",
        scenario=scenario,
        result=result,
        execution_time=execution_time,
        token_usage=token_usage,
        tool_calls=tool_calls,
        database_records=database_records,
    )


async def main() -> None:

    load_dotenv(dotenv_path=".env")

    print("=" * 60)
    print("LANGGRAPH BENCHMARK")
    print("=" * 60)

    print(
        "Model:",
        os.getenv("OPENAI_MODEL"),
    )

    client = EcommerceMCPClient()
    await client.initialize()

    results = []

    for scenario in SCENARIOS:

        try:

            result = await run_scenario(
                scenario=scenario,
                client=client,
            )

        except Exception as error:

            result = {
                "framework": "langgraph",
                "scenario_id": scenario.id,
                "scenario_name": scenario.name,
                "selected_agent": None,
                "execution_time_seconds": None,
                "token_usage": {
                    "available": False,
                    "complete": False,
                    "total_tokens": None,
                },
                "tool_calls": None,
                "refund_status": None,
                "database_records": None,
                "error": type(error).__name__,
                "evaluation": {
                    "passed": False,
                    "checks": {
                        "scenario_execution": False,
                    },
                },
            }

            print(
                "Scenario execution failed:",
                type(error).__name__,
            )

        results.append(result)

        print_scenario_result(result)

    output_path = save_benchmark_results(
        framework="langgraph",
        results=results,
    )

    passed = sum(
        result["evaluation"]["passed"]
        for result in results
    )

    print("\n" + "=" * 60)
    print("BENCHMARK SUMMARY")
    print("=" * 60)

    print(
        f"Total: {passed}/{len(SCENARIOS)}"
    )

    print("Saved:", output_path)

    if passed != len(SCENARIOS):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
