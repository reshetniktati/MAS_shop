
import asyncio
import json
import os

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

from hitl import HumanDecision
from mcp_client import EcommerceMCPClient
from refund_repository import RefundRepository
from workflows.langgraph_workflow import (
    EcommerceSupportWorkflow,
)


async def main() -> None:
    load_dotenv()

    with TemporaryDirectory() as temp_dir:

        db_path = Path(temp_dir) / "refunds.db"

        os.environ["REFUND_DB_PATH"] = str(db_path)

        repository = RefundRepository(db_path)

        llm = ChatOpenAI(
            model=os.getenv(
                "OPENAI_MODEL",
                "gpt-4.1-mini",
            ),
            temperature=0,
            timeout=30,
            max_retries=1,
        )

        mcp_client = EcommerceMCPClient()
        await mcp_client.initialize()

        workflow = EcommerceSupportWorkflow(
            llm=llm,
            mcp_client=mcp_client,
        )

        passed = 0

        for action in ("reject", "approve"):

            print("\n" + "=" * 60)
            print(f"TEST: {action.upper()}")

            thread_id = f"hitl-{uuid4()}"

            initial_count = repository.count_refunds()

            # 1. Customer reports a delayed order.
            result = await workflow.run(
                user_input=(
                    "Моє замовлення ORD-12345 "
                    "не прийшло вчасно. Що сталося?"
                ),
                thread_id=thread_id,
            )

            assert result.get("error") is None, result.get(
                "error"
            )

            assert result["selected_agent"] == "orders"
            assert result["order_id"] == "ORD-12345"

            assert repository.count_refunds() == initial_count

            print("\nCUSTOMER SUPPORT RESPONSE")
            print(result["response"])

            # 2. Customer explicitly requests a refund.
            result = await workflow.run(
                user_input="Хочу повернути гроші.",
                thread_id=thread_id,
            )

            interrupts = result.get("__interrupt__", [])

            if not interrupts:
                print("\n[HITL DEBUG]")

                debug_info = {
                    "selected_agent": result.get(
                        "selected_agent"
                    ),
                    "refund_requested": result.get(
                        "refund_requested"
                    ),
                    "refund_status": result.get(
                        "refund_status"
                    ),
                    "error": result.get("error"),
                    "response": result.get("response"),
                }

                print(
                    json.dumps(
                        debug_info,
                        ensure_ascii=False,
                        indent=2,
                    )
                )

            assert interrupts, "Expected human interrupt"

            assert result["selected_agent"] == "billing"
            assert result["refund_status"] == "pending"
            assert result["human_approved"] is None

            # No refund before human approval.
            assert repository.count_refunds() == initial_count

            request = interrupts[0].value["request"]

            print("\nAPPROVAL REQUIRED")
            print(
                json.dumps(
                    request,
                    ensure_ascii=False,
                    indent=2,
                )
            )

            assert request["order_id"] == "ORD-12345"
            assert request["payment_id"] == "PAY-12345"
            assert request["amount"] == 1500.0
            assert request["currency"] == "UAH"

            # 3. Simulate human operator decision.
            decision = HumanDecision(
                request_id=request["request_id"],
                decision=action,
                operator_id="operator-001",
                comment="HITL regression test",
            )

            # 4. Resume the interrupted workflow.
            result = await workflow.resume(
                thread_id=thread_id,
                decision=decision,
            )

            print("\nWORKFLOW RESUMED")
            print("Decision:", action)
            print("Refund status:", result["refund_status"])
            print("Response:", result["response"])

            assert result.get("error") is None, result.get(
                "error"
            )

            # 5. Verify the final outcome.
            if action == "approve":

                assert result["human_approved"] is True
                assert result["refund_status"] == "completed"

                refund = result["refund_result"]

                assert refund["status"] == "completed"
                assert refund["simulated"] is True
                assert refund["amount"] == 1500.0
                assert refund["currency"] == "UAH"
                assert refund["order_id"] == "ORD-12345"

                assert (
                    repository.count_refunds()
                    == initial_count + 1
                )

            else:

                assert result["human_approved"] is False
                assert result["refund_status"] == "rejected"

                assert (
                    repository.count_refunds()
                    == initial_count
                )

            passed += 1
            print("\nResult: PASS")

        assert repository.count_refunds() == 1

        print("\n" + "=" * 60)
        print(f"Total: {passed}/2")
        print(
            "Completed refunds:",
            repository.count_refunds(),
        )


if __name__ == "__main__":
    asyncio.run(main())
