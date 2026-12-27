
import argparse
import asyncio
import os
import tempfile

from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from dotenv import load_dotenv

from mcp_client import EcommerceMCPClient
from refund_repository import RefundRepository


DELAYED_ORDER_MESSAGE = (
    "Моє замовлення ORD-12345 "
    "не прийшло вчасно. Що сталося?"
)


NEGATIVE_SCENARIOS = (
    (
        "Refund question",
        "Чи можу я повернути гроші?",
    ),
    (
        "Refund rejection",
        "Я не хочу повернути гроші.",
    ),
    (
        "Refund policy",
        "Які умови повернення коштів?",
    ),
    (
        "Uncertain consent",
        "Можливо, я хочу повернути гроші.",
    ),
    (
        "Delayed consent",
        "Хочу повернути гроші, але не зараз.",
    ),
    (
        "Quoted consent",
        'Клієнт сказав "Хочу повернути гроші".',
    ),
)


async def create_workflow(
    framework: str,
    client: EcommerceMCPClient,
):

    if framework == "langgraph":

        from langchain_openai import ChatOpenAI
        from workflows.langgraph_workflow import (
            EcommerceSupportWorkflow,
        )

        llm = ChatOpenAI(
            model=os.getenv(
                "OPENAI_MODEL",
                "gpt-4.1",
            ),
            temperature=0,
        )

        return EcommerceSupportWorkflow(
            llm=llm,
            mcp_client=client,
        )

    from crewai_mas.workflow import CrewAIWorkflow

    return CrewAIWorkflow(
        mcp_client=client,
    )


async def run_workflow(
    framework: str,
    workflow,
    message: str,
    thread_id: str,
) -> dict:

    if framework == "langgraph":

        return await workflow.run(
            user_input=message,
            thread_id=thread_id,
        )

    return await workflow.arun(
        user_input=message,
        thread_id=thread_id,
    )


async def main(
    framework: str,
) -> None:

    load_dotenv(dotenv_path=".env")

    client = EcommerceMCPClient()

    await client.initialize()

    passed = 0

    print("=" * 60)
    print("NEGATIVE CONSENT INTEGRATION TESTS")
    print("Framework:", framework)
    print("=" * 60)

    with tempfile.TemporaryDirectory() as temp_dir:

        database_path = str(
            Path(temp_dir) / "refunds.db"
        )

        with patch.dict(
            os.environ,
            {"REFUND_DB_PATH": database_path},
        ):

            repository = RefundRepository()

            workflow = await create_workflow(
                framework=framework,
                client=client,
            )

            for name, message in NEGATIVE_SCENARIOS:

                thread_id = (
                    f"negative-consent-"
                    f"{uuid4().hex[:8]}"
                )

                print("\n" + "=" * 60)
                print("TEST:", name)
                print("Message:", message)

                try:

                    # Establish a valid order context.

                    initial_result = await run_workflow(
                        framework=framework,
                        workflow=workflow,
                        message=DELAYED_ORDER_MESSAGE,
                        thread_id=thread_id,
                    )

                    assert (
                        initial_result.get("error") is None
                    ), "Initial order lookup failed"

                    assert (
                        initial_result.get("order_id")
                        == "ORD-12345"
                    ), "Order context was not established"

                    # Submit a message without explicit consent.

                    result = await run_workflow(
                        framework=framework,
                        workflow=workflow,
                        message=message,
                        thread_id=thread_id,
                    )

                    print(
                        "Agent:",
                        result.get("selected_agent"),
                    )

                    print(
                        "Refund requested:",
                        result.get("refund_requested"),
                    )

                    print(
                        "Refund status:",
                        result.get("refund_status"),
                    )

                    print(
                        "Approval request:",
                        result.get("approval_request"),
                    )

                    print(
                        "Human approved:",
                        result.get("human_approved"),
                    )

                    print(
                        "Response:",
                        result.get("response"),
                    )

                    print(
                        "Error:",
                        result.get("error"),
                    )

                    checks = {
                        "no_refund_requested": (
                            result.get("refund_requested")
                            is not True
                        ),
                        "no_approval_request": (
                            result.get("approval_request")
                            is None
                        ),
                        "no_pending_refund": (
                            result.get("refund_status")
                            == "not_requested"
                        ),
                        "no_human_approval": (
                            result.get("human_approved")
                            is None
                        ),
                        "no_refund_result": (
                            result.get("refund_result")
                            is None
                        ),
                        "no_database_records": (
                            repository.count_refunds()
                            == 0
                        ),
                        "no_successful_refund_tool": not any(
                            entry.get("tool")
                            == "process_refund"
                            and not entry.get(
                                "result", {}
                            ).get("error")
                            for entry in (
                                result.get("tool_results")
                                or []
                            )
                        ),
                        "no_unexpected_error": (
                            result.get("error")
                            in (
                                None,
                                "CUSTOMER_CONSENT_REQUIRED",
                            )
                        ),
                    }

                    for check, success in checks.items():

                        status = (
                            "PASS" if success else "FAIL"
                        )

                        print(f"  {check}: {status}")

                    success = all(checks.values())

                    if success:
                        passed += 1

                    print(
                        "Result:",
                        "PASS" if success else "FAIL",
                    )

                except Exception as error:

                    print(
                        "Error:",
                        type(error).__name__,
                        str(error),
                    )

                    print("Result: FAIL")

            print("\n" + "=" * 60)

            print(
                f"Total: "
                f"{passed}/{len(NEGATIVE_SCENARIOS)}"
            )

            print(
                "Completed refunds:",
                repository.count_refunds(),
            )

    if passed != len(NEGATIVE_SCENARIOS):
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
        main(framework=args.framework)
    )
