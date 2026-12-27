
import asyncio

from typing import Any

from crewai_mas.tracing import crewai_trace
from hitl import (
    RefundApprovalRequest,
    HumanDecision,
)

from mcp_client import EcommerceMCPClient

from crewai_mas.state import (
    CrewSupportState,
    ConversationMessage,
)

from security.refund_consent import (
    has_explicit_refund_intent,
)

from security.output_guardrail import (
    sanitize_output,
    redact_pii,
)


class CrewAIRefundHandler:
    """Trusted human approval and refund execution."""

    def __init__(
        self,
        mcp_client: EcommerceMCPClient,
    ) -> None:

        self.mcp_client = mcp_client

    # ==========================================
    # Prepare refund approval
    # ==========================================

    @crewai_trace(name="CrewAI Prepare Refund")
    def prepare_refund(
        self,
        state: CrewSupportState,
    ) -> RefundApprovalRequest:

        if (
            state.selected_agent != "billing"
            or not state.refund_requested
            or not has_explicit_refund_intent(
                state.user_input
            )
        ):
            raise ValueError(
                "Explicit refund request required"
            )

        if not state.order_id:
            raise ValueError("Missing order ID")

        if not state.payment_id:
            raise ValueError("Missing payment ID")

        if not state.refund_reason:
            raise ValueError("Missing refund reason")

        order = None
        payment = None
        refund_blocked = False

        for entry in state.tool_results:

            if entry.get("agent") != "billing":
                continue

            result = entry.get("result", {})
            tool = entry.get("tool")

            if (
                tool == "check_order_status"
                and not result.get("error")
                and result.get("order_id")
                == state.order_id
            ):
                order = result

            elif (
                tool == "check_payment"
                and not result.get("error")
                and result.get("payment_id")
                == state.payment_id
            ):
                payment = result

            elif (
                tool == "process_refund"
                and entry.get("source")
                == "trusted_orchestrator"
                and result.get("error")
                == "APPROVAL_REQUIRED"
                and entry.get("arguments", {}).get(
                    "order_id"
                ) == state.order_id
                and entry.get("arguments", {}).get(
                    "reason"
                ) == state.refund_reason
            ):
                refund_blocked = True

        if not order or not payment:
            raise ValueError(
                "Verified order and payment required"
            )

        if not refund_blocked:
            raise ValueError(
                "Protected refund request required"
            )

        if order.get("refund_eligible") is not True:
            raise ValueError(
                "Order is not eligible for refund"
            )

        if payment.get("status") != "paid":
            raise ValueError(
                "Payment is not completed"
            )

        if (
            order.get("payment_id") != state.payment_id
            or payment.get("order_id") != state.order_id
            or payment.get("amount") != order.get("total")
            or payment.get("currency") != order.get("currency")
        ):
            raise ValueError(
                "Order and payment mismatch"
            )

        request = RefundApprovalRequest(
            order_id=state.order_id,
            payment_id=state.payment_id,
            amount=payment["amount"],
            currency=payment["currency"],
            reason=state.refund_reason,
        )

        state.approval_request = request.model_dump()
        state.refund_status = "pending"
        state.human_approved = None

        state.response = (
            f"Запит на повернення коштів "
            f"за замовлення {request.order_id} "
            f"на суму {request.amount:.2f} "
            f"{request.currency} "
            "очікує підтвердження оператора. "
            "Кошти ще не повернено."
        )

        return request

    # ==========================================
    # Process human decision
    # ==========================================

    @crewai_trace(name="CrewAI Refund Decision")
    def resume(
        self,
        state: CrewSupportState,
        decision: HumanDecision | dict[str, Any],
    ) -> dict[str, Any]:

        if state.refund_status != "pending":
            raise ValueError(
                "No pending refund approval"
            )

        if not state.approval_request:
            raise ValueError(
                "Approval request is missing"
            )

        request = RefundApprovalRequest.model_validate(
            state.approval_request
        )

        decision = HumanDecision.model_validate(
            decision
        )

        if decision.request_id != request.request_id:
            raise ValueError(
                "Approval request ID mismatch"
            )

        state.approval_decision = sanitize_output(
            decision.model_dump()
        )

        # ======================================
        # Rejected refund
        # ======================================

        if decision.decision == "reject":

            state.human_approved = False
            state.refund_status = "rejected"
            state.refund_result = None

            state.response = (
                "Оператор відхилив запит "
                "на повернення коштів. "
                "Кошти не повернено."
            )

            self.append_response(state)

            return state.model_dump()

        # ======================================
        # Approved refund
        # ======================================

        state.human_approved = True
        state.refund_status = "approved"

        try:

            result = asyncio.run(
                self.mcp_client.execute_approved_refund(
                    request=request,
                    decision=decision,
                )
            )

            result = sanitize_output(result)

            state.tool_results.append({
                "framework": "crewai",
                "source": "trusted_workflow",
                "agent": "billing",
                "tool": "process_refund",
                "arguments": {
                    "order_id": request.order_id,
                    "reason": request.reason,
                },
                "result": result,
            })

            if (
                result.get("error")
                or result.get("status") != "completed"
                or result.get("simulated") is not True
                or result.get("request_id") != request.request_id
                or result.get("order_id") != request.order_id
                or result.get("payment_id") != request.payment_id
                or result.get("amount") != request.amount
                or result.get("currency") != request.currency
                or not result.get("refund_id")
            ):
                raise RuntimeError(
                    "Refund execution could not be verified"
                )

            state.refund_result = result
            state.refund_status = "completed"

            state.response = (
                "Оператор підтвердив повернення коштів. "
                "Симуляцію повернення успішно завершено.\n"
                f"Замовлення: {request.order_id}\n"
                f"Сума: {request.amount:.2f} "
                f"{request.currency}\n"
                f"Refund ID: {result['refund_id']}"
            )

        except Exception as error:

            state.error = type(error).__name__
            state.refund_status = "failed"
            state.refund_result = None

            state.response = (
                "Не вдалося підтвердити "
                "результат повернення коштів."
            )

        self.append_response(state)

        return state.model_dump()

    # ==========================================
    # Conversation memory
    # ==========================================

    @staticmethod
    def append_response(
        state: CrewSupportState,
    ) -> None:

        state.response = redact_pii(
            state.response
        )

        state.messages.append(
            ConversationMessage(
                role="assistant",
                content=state.response,
            )
        )

        state.messages = state.messages[-20:]
