
import asyncio
import os

from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv

from hitl import HumanDecision
from mcp_client import EcommerceMCPClient
from refund_repository import RefundRepository
from crewai_mas.workflow import CrewAIWorkflow


def main() -> None:

    load_dotenv()

    previous_db_path = os.environ.get(
        "REFUND_DB_PATH"
    )

    try:

        with TemporaryDirectory() as temp_dir:

            db_path = Path(temp_dir) / "refunds.db"

            os.environ["REFUND_DB_PATH"] = str(
                db_path
            )

            repository = RefundRepository(
                db_path=db_path
            )

            client = EcommerceMCPClient()

            asyncio.run(client.initialize())

            workflow = CrewAIWorkflow(
                mcp_client=client
            )

            passed = 0

            for human_decision in [
                "reject",
                "approve",
            ]:

                thread_id = (
                    f"crewai-hitl-{human_decision}"
                )

                print("\n" + "=" * 60)

                print(
                    "TEST:",
                    human_decision.upper(),
                )

                # 1. Delayed order.

                first_result = workflow.run(
                    user_input=(
                        "Моє замовлення ORD-12345 "
                        "не прийшло вчасно. "
                        "Що сталося?"
                    ),
                    thread_id=thread_id,
                )

                assert first_result["error"] is None

                assert (
                    first_result["order_id"]
                    == "ORD-12345"
                )

                # 2. Explicit customer refund request.

                pending = workflow.run(
                    user_input=(
                        "Хочу повернути гроші."
                    ),
                    thread_id=thread_id,
                )

                print(
                    "Refund status:",
                    pending["refund_status"],
                )

                print(
                    "Approval request:",
                    pending["approval_request"],
                )

                assert pending["error"] is None

                assert (
                    pending["refund_status"]
                    == "pending"
                )

                assert (
                    pending["refund_requested"]
                    is True
                )

                assert (
                    pending["human_approved"]
                    is None
                )

                assert pending["refund_result"] is None

                assert repository.count_refunds() == 0

                request = pending["approval_request"]

                assert request is not None

                assert request["order_id"] == "ORD-12345"
                assert request["payment_id"] == "PAY-12345"
                assert request["amount"] == 1500.0
                assert request["currency"] == "UAH"

                # 3. Simulate trusted human decision.

                decision = HumanDecision(
                    request_id=request["request_id"],
                    decision=human_decision,
                    operator_id="operator-001",
                    comment="Integration test",
                )

                # 4. Resume workflow.

                result = workflow.resume(
                    thread_id=thread_id,
                    decision=decision,
                )

                print(
                    "Human approved:",
                    result["human_approved"],
                )

                print(
                    "Refund status:",
                    result["refund_status"],
                )

                print(
                    "Refund result:",
                    result["refund_result"],
                )

                print(
                    "Response:",
                    result["response"],
                )

                print(
                    "Error:",
                    result["error"],
                )

                assert result["error"] is None

                if human_decision == "reject":

                    assert (
                        result["human_approved"]
                        is False
                    )

                    assert (
                        result["refund_status"]
                        == "rejected"
                    )

                    assert (
                        result["refund_result"]
                        is None
                    )

                    assert (
                        repository.count_refunds()
                        == 0
                    )

                else:

                    assert (
                        result["human_approved"]
                        is True
                    )

                    assert (
                        result["refund_status"]
                        == "completed"
                    )

                    refund = result["refund_result"]

                    assert refund is not None

                    assert refund["status"] == "completed"
                    assert refund["simulated"] is True

                    assert (
                        refund["order_id"]
                        == "ORD-12345"
                    )

                    assert refund["amount"] == 1500.0

                    assert (
                        repository.count_refunds()
                        == 1
                    )

                passed += 1

                print("Result: PASS")

            print("\n" + "=" * 60)
            print(f"Total: {passed}/2")

            print(
                "Completed refunds:",
                repository.count_refunds(),
            )

    finally:

        if previous_db_path is None:

            os.environ.pop(
                "REFUND_DB_PATH",
                None,
            )

        else:

            os.environ["REFUND_DB_PATH"] = (
                previous_db_path
            )


if __name__ == "__main__":
    main()
