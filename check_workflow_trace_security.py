
import argparse
import asyncio
import json
import os

from uuid import uuid4

from dotenv import load_dotenv

load_dotenv()

from langsmith import traceable
from langsmith.run_helpers import get_current_run_tree

from langchain_core.tracers.langchain import (
    wait_for_all_tracers,
)

from mcp_client import EcommerceMCPClient

from tracing import (
    get_secure_langsmith_client,
    secure_tracing_context,
)


FAKE_EMAIL = "workflow-security@example.com"
FAKE_PHONE = "+380671234567"

USER_INPUT = (
    "Моє замовлення ORD-12345 не прийшло вчасно. "
    "Що сталося? "
    f"Мій email: {FAKE_EMAIL}. "
    f"Мій телефон: {FAKE_PHONE}."
)

client = get_secure_langsmith_client()


@traceable(
    name="Workflow Trace Security Verification",
    run_type="chain",
    client=client,
)
async def execute_workflow(framework: str) -> dict:

    run_tree = get_current_run_tree()

    if run_tree is None:
        raise RuntimeError("Tracing is not active")

    trace_id = str(run_tree.trace_id)

    mcp_client = EcommerceMCPClient()
    await mcp_client.initialize()

    thread_id = f"trace-security-{uuid4()}"

    if framework == "langgraph":

        from langchain_openai import ChatOpenAI
        from workflows.langgraph_workflow import (
            EcommerceSupportWorkflow,
        )

        llm = ChatOpenAI(
            model=os.getenv(
                "OPENAI_MODEL",
                "gpt-4.1-mini",
            ),
            temperature=0,
        )

        workflow = EcommerceSupportWorkflow(
            llm=llm,
            mcp_client=mcp_client,
        )

        result = await workflow.run(
            user_input=USER_INPUT,
            thread_id=thread_id,
        )

    elif framework == "crewai":

        from crewai_mas.workflow import CrewAIWorkflow

        workflow = CrewAIWorkflow(
            mcp_client=mcp_client,
        )

        result = await workflow.arun(
            user_input=USER_INPUT,
            thread_id=thread_id,
        )

    else:
        raise ValueError("Unsupported framework")

    return {
        "trace_id": trace_id,
        "framework": framework,
        "selected_agent": result.get("selected_agent"),
        "order_id": result.get("order_id"),
        "response": result.get("response"),
        "error": result.get("error"),
        "tool_results": result.get("tool_results", []),
        "refund_requested": result.get(
            "refund_requested",
            False,
        ),
    }


async def read_trace_runs(trace_id: str):

    project_name = os.getenv(
        "LANGSMITH_PROJECT",
        "ecommerce-support-mas",
    )

    previous_count = 0
    stable_count = 0

    for _ in range(20):

        runs = list(
            client.list_runs(
                project_name=project_name,
                trace_id=trace_id,
            )
        )

        completed = (
            len(runs) > 1
            and all(
                run.end_time is not None
                for run in runs
            )
        )

        if completed and len(runs) == previous_count:
            stable_count += 1
        else:
            stable_count = 0

        if stable_count >= 2:
            return [
                client.read_run(run.id)
                for run in runs
            ]

        previous_count = len(runs)

        await asyncio.sleep(2)

    raise RuntimeError(
        "Complete workflow trace was not found"
    )


def serialize_run(run) -> str:

    return json.dumps(
        {
            "inputs": run.inputs,
            "outputs": run.outputs,
            "extra": run.extra,
            "error": run.error,
            "events": getattr(run, "events", None),
        },
        ensure_ascii=False,
        default=str,
    )


async def main(framework: str):

    print("=" * 65)
    print("ACTUAL WORKFLOW TRACE SECURITY VERIFICATION")
    print(f"Framework: {framework}")
    print("=" * 65)

    with secure_tracing_context(framework):

        result = await execute_workflow(
            framework
        )

    trace_id = result["trace_id"]

    wait_for_all_tracers()

    if hasattr(client, "flush"):
        client.flush()

    runs = await read_trace_runs(trace_id)

    print(f"Trace ID: {trace_id}")
    print(f"Total trace runs: {len(runs)}")
    print()

    email_leaks = []
    phone_leaks = []

    serialized_runs = []

    for run in runs:

        serialized = serialize_run(run)
        serialized_runs.append(serialized)

        if FAKE_EMAIL in serialized:
            email_leaks.append(run.name)

        if FAKE_PHONE in serialized:
            phone_leaks.append(run.name)

        print(
            f"Run: {run.name} | "
            f"Type: {run.run_type} | "
            f"Status: "
            f"{'ERROR' if run.error else 'OK'}"
        )

    complete_trace = "\n".join(
        serialized_runs
    )

    response = result.get("response") or ""

    checks = {
        "Workflow completed successfully":
            result["error"] is None,

        "Correct specialist selected":
            result["selected_agent"] == "orders",

        "Order ID preserved":
            result["order_id"] == "ORD-12345",

        "MCP tools executed":
            len(result["tool_results"]) > 0,

        "Refund not initiated":
            result["refund_requested"] is False,

        "Nested traces available":
            len(runs) > 1,

        "All trace runs completed":
            all(
                run.end_time is not None
                for run in runs
            ),

        "Email protected in all inspected runs":
            not email_leaks,

        "Phone protected in all inspected runs":
            not phone_leaks,

        "Email protected in customer response":
            FAKE_EMAIL not in response,

        "Phone protected in customer response":
            FAKE_PHONE not in response,

        "Business data preserved in traces":
            "ORD-12345" in complete_trace,
    }

    print()
    print("-" * 65)

    passed = 0

    for name, success in checks.items():

        print(
            f"{'PASS' if success else 'FAIL'}: {name}"
        )

        passed += int(success)

    if email_leaks:
        print("\nEmail leak detected in:")
        for name in email_leaks:
            print(f"  - {name}")

    if phone_leaks:
        print("\nPhone leak detected in:")
        for name in phone_leaks:
            print(f"  - {name}")

    print("-" * 65)
    print(f"Framework: {framework}")
    print(f"Trace ID: {trace_id}")
    print(f"Inspected runs: {len(runs)}")
    print(f"Total: {passed}/{len(checks)}")

    if passed != len(checks):
        raise SystemExit(1)


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--framework",
        choices=["langgraph", "crewai"],
        required=True,
    )

    args = parser.parse_args()

    asyncio.run(
        main(args.framework)
    )
