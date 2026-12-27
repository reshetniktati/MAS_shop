
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langchain_openai import ChatOpenAI

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import interrupt, Command

from pydantic import ValidationError

from agents.supervisor import SupervisorAgent
from agents.orders import OrdersAgent
from agents.billing import BillingAgent
from agents.tech import TechAgent

from errors import GuardrailError
from hitl import RefundApprovalRequest, HumanDecision
from mcp_client import EcommerceMCPClient

from security.input_guardrail import validate_input
from security.output_guardrail import redact_pii
from security.refund_authorization import (
    RefundAuthorizationError,
)

from workflows.state import SupportState

from security.refund_consent import (
    has_explicit_refund_intent,
)

from tracing import secure_tracing_context

class EcommerceSupportWorkflow:
    """LangGraph multi-agent customer support workflow."""

    def __init__(
        self,
        llm: ChatOpenAI,
        mcp_client: EcommerceMCPClient,
    ) -> None:

        self.mcp_client = mcp_client

        self.supervisor = SupervisorAgent(llm)

        self.orders = OrdersAgent(llm, mcp_client)
        self.billing = BillingAgent(llm, mcp_client)
        self.tech = TechAgent(llm, mcp_client)

        self.checkpointer = InMemorySaver()
        self.graph = self.build_graph()

    # ==========================================
    # Input Guardrail
    # ==========================================

    @staticmethod
    def input_guardrail(
        state: SupportState,
    ) -> dict[str, Any]:
        """Validate customer input and reset transient state."""

        reset_state = {
            "selected_agent": None,
            "routing_reason": None,
            "tool_results": [],
            "refund_requested": False,
            "refund_reason": None,
            "human_approved": None,
            "approval_request": None,
            "approval_decision": None,
            "refund_status": "not_requested",
            "refund_result": None,
        }

        try:
            user_input = validate_input(
                state["user_input"]
            )

            return {
                **reset_state,
                "user_input": user_input,
                "messages": [
                    HumanMessage(content=user_input)
                ],
                "error": None,
                "response": "",
            }

        except GuardrailError as error:
            return {
                **reset_state,
                "error": type(error).__name__,
                "response": (
                    "Ваш запит не пройшов "
                    "перевірку безпеки."
                ),
            }

    # ==========================================
    # Routing
    # ==========================================

    @staticmethod
    def route_after_input(
        state: SupportState,
    ) -> str:
        """Route valid and rejected requests."""

        if state.get("error"):
            return "output_guardrail"

        return "supervisor"

    @staticmethod
    def route_to_agent(
        state: SupportState,
    ) -> str:
        """Route to the selected specialist."""

        selected_agent = state.get("selected_agent")

        if selected_agent not in (
            "orders",
            "billing",
            "tech",
        ):
            raise ValueError(
                "Invalid specialist agent"
            )

        return selected_agent

    @staticmethod
    def route_after_billing(
        state: SupportState,
    ) -> str:
        """Route refund requests separately."""

        if (
            not state.get("error")
            and state.get("refund_requested")
        ):
            return "prepare_refund"

        return "output_guardrail"

    # ==========================================
    # Prepare Refund
    # ==========================================

    async def prepare_refund(
        self,
        state: SupportState,
    ) -> dict[str, Any]:
        """Verify refund eligibility before human approval."""

        order_id = state.get("order_id")
        reason = state.get("refund_reason")

        if not has_explicit_refund_intent(
            state.get("user_input", "")
        ):
            return {
                "refund_requested": False,
                "refund_reason": None,
                "refund_status": "not_requested",
                "approval_request": None,
                "approval_decision": None,
                "human_approved": None,
                "refund_result": None,
                "error": "CUSTOMER_CONSENT_REQUIRED",
                "response": (
                    "Для оформлення повернення коштів "
                    "потрібне ваше явне підтвердження."
                ),
            }

        if not order_id or not reason:
            return {
                "refund_status": "failed",
                "response": (
                    "Недостатньо даних для повернення."
                ),
                "error": "MISSING_REFUND_DETAILS",
            }

        try:
            # Validate refund reason.
            validate_input(reason)

            # Verify order information.
            order = await self.mcp_client.call_tool(
                agent="billing",
                name="check_order_status",
                arguments={
                    "order_id": order_id,
                },
            )

            if (
                order.get("error")
                or order.get("order_id") != order_id
                or order.get("refund_eligible") is not True
            ):
                return {
                    "refund_status": "failed",
                    "response": (
                        "Замовлення не підлягає "
                        "поверненню коштів."
                    ),
                    "error": "REFUND_NOT_ELIGIBLE",
                }

            payment_id = order.get("payment_id")

            if not payment_id:
                return {
                    "refund_status": "failed",
                    "response": (
                        "Інформацію про оплату не знайдено."
                    ),
                    "error": "PAYMENT_NOT_FOUND",
                }

            # Verify payment information.
            payment = await self.mcp_client.call_tool(
                agent="billing",
                name="check_payment",
                arguments={
                    "payment_id": payment_id,
                },
            )

            if (
                payment.get("error")
                or payment.get("status") != "paid"
                or payment.get("order_id") != order_id
                or payment.get("payment_id") != payment_id
                or payment.get("amount") != order.get("total")
                or payment.get("currency") != order.get("currency")
            ):
                return {
                    "refund_status": "failed",
                    "response": (
                        "Не вдалося підтвердити оплату."
                    ),
                    "error": "PAYMENT_NOT_VERIFIED",
                }

            # Create validated approval request.
            request = RefundApprovalRequest(
                order_id=order_id,
                payment_id=payment_id,
                amount=payment["amount"],
                currency=payment["currency"],
                reason=reason,
            )

            # Preserve tool execution history.
            tool_results = [
                *state.get("tool_results", []),
                {
                    "agent": "billing",
                    "tool": "check_order_status",
                    "arguments": {
                        "order_id": order_id,
                    },
                    "result": order,
                },
                {
                    "agent": "billing",
                    "tool": "check_payment",
                    "arguments": {
                        "payment_id": payment_id,
                    },
                    "result": payment,
                },
            ]

            return {
                "approval_request": request.model_dump(),
                "approval_decision": None,
                "payment_id": payment_id,
                "refund_status": "pending",
                "human_approved": None,
                "tool_results": tool_results,
                "response": (
                    "Запит на повернення коштів очікує "
                    "підтвердження оператора."
                ),
                "error": None,
            }

        except (
            GuardrailError,
            ValidationError,
            KeyError,
            TypeError,
        ) as error:
            return {
                "refund_status": "failed",
                "human_approved": None,
                "response": (
                    "Не вдалося підготувати запит "
                    "на повернення коштів."
                ),
                "error": type(error).__name__,
            }

        except Exception:
            return {
                "refund_status": "failed",
                "human_approved": None,
                "response": (
                    "Не вдалося перевірити дані "
                    "для повернення коштів."
                ),
                "error": "REFUND_PREPARATION_FAILED",
            }

    @staticmethod
    def route_after_prepare_refund(
        state: SupportState,
    ) -> str:
        """Route verified refunds to human approval."""

        if (
            not state.get("error")
            and state.get("refund_status") == "pending"
        ):
            return "human_approval"

        return "output_guardrail"

    # ==========================================
    # Human-in-the-Loop
    # ==========================================

    @staticmethod
    def human_approval(
        state: SupportState,
    ) -> dict[str, Any]:
        """Pause execution and wait for operator decision."""

        try:
            request = RefundApprovalRequest.model_validate(
                state.get("approval_request")
            )

        except ValidationError:
            return {
                "human_approved": False,
                "refund_status": "failed",
                "error": "INVALID_APPROVAL_REQUEST",
                "response": (
                    "Некоректний запит на повернення."
                ),
            }

        # LangGraph pauses execution here.
        raw_decision = interrupt({
            "type": "refund_approval",
            "message": "Human approval is required.",
            "request": request.model_dump(),
        })

        # Execution continues after Command(resume=...).
        try:
            decision = HumanDecision.model_validate(
                raw_decision
            )

            if decision.request_id != request.request_id:
                raise ValueError(
                    "Request ID mismatch"
                )

        except (ValidationError, ValueError):
            return {
                "human_approved": False,
                "refund_status": "failed",
                "error": "INVALID_APPROVAL_DECISION",
                "response": (
                    "Некоректне підтвердження оператора. "
                    "Кошти не повернено."
                ),
            }

        approved = decision.decision == "approve"

        return {
            "approval_decision": decision.model_dump(),
            "human_approved": approved,
            "refund_status": (
                "approved" if approved else "rejected"
            ),
            "response": (
                "Оператор підтвердив запит. "
                "Розпочинається обробка повернення."
                if approved
                else "Оператор відхилив запит на повернення."
            ),
            "error": None,
        }

    @staticmethod
    def route_after_approval(
        state: SupportState,
    ) -> str:
        """Execute refunds only after human approval."""

        if (
            not state.get("error")
            and state.get("human_approved") is True
            and state.get("refund_status") == "approved"
        ):
            return "execute_refund"

        return "output_guardrail"

    # ==========================================
    # Secure Refund Execution
    # ==========================================

    async def execute_refund(
        self,
        state: SupportState,
    ) -> dict[str, Any]:
        """Execute refund through the trusted MCP client."""

        # Defense in depth:
        # Never execute without verified approval.
        if (
            state.get("human_approved") is not True
            or state.get("refund_status") != "approved"
        ):
            return {
                "refund_status": "failed",
                "error": "APPROVAL_REQUIRED",
                "response": (
                    "Повернення коштів не підтверджено."
                ),
            }

        try:
            # Validate approval request.
            request = RefundApprovalRequest.model_validate(
                state.get("approval_request")
            )

            # Validate human decision.
            decision = HumanDecision.model_validate(
                state.get("approval_decision")
            )

            # Ensure approval belongs to this request.
            if (
                decision.decision != "approve"
                or decision.request_id != request.request_id
            ):
                raise RefundAuthorizationError(
                    "Invalid human approval"
                )

            # Execute through the trusted MCP path.
            # Approval token is not exposed to the LLM.
            result = (
                await self.mcp_client.execute_approved_refund(
                    request=request,
                    decision=decision,
                )
            )

            # Preserve execution history.
            tool_results = [
                *state.get("tool_results", []),
                {
                    "agent": "trusted_workflow",
                    "tool": "process_refund",
                    "arguments": {
                        "order_id": request.order_id,
                        "reason": redact_pii(request.reason),
                    },
                    "result": result,
                },
            ]

            # Verify the MCP server response.
            if (
                result.get("error")
                or result.get("status") != "completed"
                or result.get("simulated") is not True
                or result.get("request_id") != request.request_id
                or result.get("order_id") != request.order_id
                or result.get("payment_id") != request.payment_id
                or result.get("amount") != request.amount
                or result.get("currency") != request.currency
                or not isinstance(result.get("refund_id"), str)
                or not result.get("refund_id")
            ):
                return {
                    "refund_status": "failed",
                    "refund_result": result,
                    "tool_results": tool_results,
                    "error": (
                        result.get("error")
                        or "REFUND_EXECUTION_FAILED"
                    ),
                    "response": (
                        "Не вдалося підтвердити "
                        "виконання повернення коштів."
                    ),
                }

            # Refund completed successfully.
            return {
                "refund_status": "completed",
                "refund_result": result,
                "tool_results": tool_results,
                "error": None,
                "response": (
                    f"Повернення {request.amount:.2f} "
                    f"{request.currency} за замовленням "
                    f"{request.order_id} успішно "
                    f"виконано в режимі симуляції. "
                    f"Refund ID: {result['refund_id']}."
                ),
            }

        except (
            RefundAuthorizationError,
            ValidationError,
            GuardrailError,
        ) as error:
            return {
                "refund_status": "failed",
                "error": type(error).__name__,
                "response": (
                    "Не вдалося авторизувати "
                    "повернення коштів."
                ),
            }

        except Exception:
            return {
                "refund_status": "failed",
                "error": "REFUND_EXECUTION_UNCONFIRMED",
                "response": (
                    "Не вдалося підтвердити результат "
                    "операції повернення."
                ),
            }

    # ==========================================
    # Output Guardrail
    # ==========================================

    @staticmethod
    def output_guardrail(
        state: SupportState,
    ) -> dict[str, Any]:
        """Sanitize the final customer response."""

        response = redact_pii(
            state.get("response", "")
        )

        result = {
            "response": response,
        }

        if not state.get("error"):
            result["messages"] = [
                AIMessage(content=response)
            ]

        return result

    # ==========================================
    # Graph Construction
    # ==========================================

    def build_graph(self):
        """Build and compile LangGraph workflow."""

        builder = StateGraph(SupportState)

        # ------------------------------------------
        # Nodes
        # ------------------------------------------

        builder.add_node(
            "input_guardrail",
            self.input_guardrail,
        )

        builder.add_node(
            "supervisor",
            self.supervisor.run,
        )

        builder.add_node(
            "orders",
            self.orders.run,
        )

        builder.add_node(
            "billing",
            self.billing.run,
        )

        builder.add_node(
            "tech",
            self.tech.run,
        )

        builder.add_node(
            "prepare_refund",
            self.prepare_refund,
        )

        builder.add_node(
            "human_approval",
            self.human_approval,
        )

        builder.add_node(
            "execute_refund",
            self.execute_refund,
        )

        builder.add_node(
            "output_guardrail",
            self.output_guardrail,
        )

        # ------------------------------------------
        # Entry point
        # ------------------------------------------

        builder.add_edge(
            START,
            "input_guardrail",
        )

        # ------------------------------------------
        # Input validation routing
        # ------------------------------------------

        builder.add_conditional_edges(
            "input_guardrail",
            self.route_after_input,
            {
                "supervisor": "supervisor",
                "output_guardrail": "output_guardrail",
            },
        )

        # ------------------------------------------
        # Supervisor routing
        # ------------------------------------------

        builder.add_conditional_edges(
            "supervisor",
            self.route_to_agent,
            {
                "orders": "orders",
                "billing": "billing",
                "tech": "tech",
            },
        )

        # ------------------------------------------
        # Orders and technical support
        # ------------------------------------------

        builder.add_edge(
            "orders",
            "output_guardrail",
        )

        builder.add_edge(
            "tech",
            "output_guardrail",
        )

        # ------------------------------------------
        # Billing and refund routing
        # ------------------------------------------

        builder.add_conditional_edges(
            "billing",
            self.route_after_billing,
            {
                "prepare_refund": "prepare_refund",
                "output_guardrail": "output_guardrail",
            },
        )

        # ------------------------------------------
        # Refund eligibility routing
        # ------------------------------------------

        builder.add_conditional_edges(
            "prepare_refund",
            self.route_after_prepare_refund,
            {
                "human_approval": "human_approval",
                "output_guardrail": "output_guardrail",
            },
        )

        # ------------------------------------------
        # Human approval routing
        # ------------------------------------------

        builder.add_conditional_edges(
            "human_approval",
            self.route_after_approval,
            {
                "execute_refund": "execute_refund",
                "output_guardrail": "output_guardrail",
            },
        )

        # ------------------------------------------
        # Secure refund execution
        # ------------------------------------------

        builder.add_edge(
            "execute_refund",
            "output_guardrail",
        )

        # ------------------------------------------
        # Exit point
        # ------------------------------------------

        builder.add_edge(
            "output_guardrail",
            END,
        )

        return builder.compile(
            checkpointer=self.checkpointer
        )

    # ==========================================
    # Workflow Configuration
    # ==========================================

    @staticmethod
    def get_config(
        thread_id: str,
    ) -> dict[str, Any]:
        """Create conversation configuration."""

        return {
            "configurable": {
                "thread_id": thread_id,
            },
            "recursion_limit": 25,
        }

    # ==========================================
    # Workflow Execution
    # ==========================================

    async def run(
        self,
        user_input: str,
        thread_id: str,
    ) -> SupportState:
        """Execute workflow within a conversation."""

        config = self.get_config(thread_id)

        snapshot = await self.graph.aget_state(config)

        if snapshot.next:
            raise ValueError(
                "Workflow has a pending operation"
            )

        with secure_tracing_context("langgraph"):
            return await self.graph.ainvoke(
                {
                    "user_input": user_input,
                },
                config=config,
            )

    # ==========================================
    # Resume Human Approval
    # ==========================================

    async def resume(
        self,
        thread_id: str,
        decision: HumanDecision,
    ) -> SupportState:
        """Resume an interrupted workflow.

        Must be called by a trusted operator interface.
        """

        config = self.get_config(thread_id)

        snapshot = await self.graph.aget_state(config)

        if "human_approval" not in snapshot.next:
            raise ValueError(
                "No pending human approval"
            )

        validated_decision = HumanDecision.model_validate(
            decision
        )

        request = RefundApprovalRequest.model_validate(
            snapshot.values.get("approval_request")
        )

        if validated_decision.request_id != request.request_id:
            raise ValueError(
                "Approval request ID mismatch"
            )

        with secure_tracing_context("langgraph"):
            return await self.graph.ainvoke(
                Command(
                    resume=validated_decision.model_dump()
                ),
                config=config,
            )
