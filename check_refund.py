
import asyncio
import os
import json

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


load_dotenv()


async def main() -> None:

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

        client = EcommerceMCPClient()
        await client.initialize()

        workflow = EcommerceSupportWorkflow(
            llm,
            client,
        )

        passed = 0

        for action in ("reject", "approve"):

            thread_id = str(uuid4())

            print("\n" + "=" * 60)
            print(f"TEST: {action.upper()}")

            initial_count = repository.count_refunds()

            # Step 1: Customer reports delivery delay.
            result = await workflow.run(
                user_input=(
                    "Моє замовлення ORD-12345 "
                    "не прийшло вчасно. "
                    "Перевір причину затримки."
                ),
                thread_id=thread_id,
            )

            assert result["selected_agent"] == "orders"
            assert result["order_id"] == "ORD-12345"
            assert not result.get("refund_requested")

            print("\nCUSTOMER SUPPORT RESPONSE")
            print(result["response"])

            # Step 2: Customer chooses a refund.
            result = await workflow.run(
                user_input="Хочу повернути гроші.",
                thread_id=thread_id,
            )

            interrupts = result.get("__interrupt__", [])

            assert interrupts, "Expected human interrupt"
            assert result["refund_status"] == "pending"
            assert result.get("human_approved") is None

            assert (
                repository.count_refunds()
                == initial_count
            )

            request = interrupts[0].value["request"]

            print("\nAPPROVAL REQUIRED")
            print(json.dumps(
                request,
                indent=2,
                ensure_ascii=False,
            ))

            # Step 3: Simulated human decision.
            decision = HumanDecision(
                request_id=request["request_id"],
                decision=action,
                operator_id="operator-001",
                comment="Integration test",
            )

            # Step 4: Resume workflow.
            result = await workflow.resume(
                thread_id=thread_id,
                decision=decision,
            )

            print("\nWORKFLOW RESUMED")
            print("Decision:", action)
            print("Refund status:", result["refund_status"])
            print("Response:", result["response"])

            if action == "approve":

                assert result["refund_status"] == "completed"
                assert result["human_approved"] is True

                refund = result["refund_result"]

                assert refund["amount"] == 1500.0
                assert refund["currency"] == "UAH"
                assert refund["simulated"] is True

                assert (
                    repository.count_refunds()
                    == initial_count + 1
                )

                print("\nREFUND RESULT")
                print(json.dumps(
                    refund,
                    indent=2,
                    ensure_ascii=False,
                ))

            else:

                assert result["refund_status"] == "rejected"
                assert result["human_approved"] is False

                assert (
                    repository.count_refunds()
                    == initial_count
                )

            assert not result.get("error")

            passed += 1

            print("\nResult: PASS")

        assert repository.count_refunds() == 1

        print(f"\nTotal: {passed}/2")
        print(
            "Completed refunds:",
            repository.count_refunds(),
        )


if __name__ == "__main__":
    asyncio.run(main())
