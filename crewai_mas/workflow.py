
import asyncio
import json
import re

from typing import Any

from mcp_client import EcommerceMCPClient
from errors import GuardrailError
from hitl import HumanDecision

from security.input_guardrail import validate_input

from security.output_guardrail import (
    redact_pii,
    sanitize_output,
)

from crewai_mas.agents import create_agents

from crewai_mas.tasks import (
    run_triage,
    run_specialist,
)

from crewai_mas.state import (
    CrewSupportState,
    ConversationMessage,
)

from crewai_mas.tool_execution import (
    RequiredToolExecutor,
)

from security.refund_consent import (
    has_explicit_refund_intent,
)

from crewai_mas.hitl import CrewAIRefundHandler
from crewai_mas.tracing import crewai_trace


MAX_HISTORY_MESSAGES = 20


class CrewAIWorkflow:
    """Controlled CrewAI customer support workflow."""

    def __init__(
        self,
        mcp_client: EcommerceMCPClient,
    ) -> None:

        self.mcp_client = mcp_client

        self.refund_handler = CrewAIRefundHandler(
            mcp_client=mcp_client
        )

        self.sessions: dict[
            str,
            CrewSupportState,
        ] = {}

    # ==========================================
    # Conversation memory
    # ==========================================

    def get_state(
        self,
        thread_id: str,
    ) -> CrewSupportState:

        if thread_id not in self.sessions:

            self.sessions[thread_id] = (
                CrewSupportState(
                    thread_id=thread_id
                )
            )

        return self.sessions[thread_id]

    @staticmethod
    def format_history(
        state: CrewSupportState,
    ) -> str:

        messages = state.messages[
            -MAX_HISTORY_MESSAGES:
        ]

        return json.dumps(
            [
                message.model_dump()
                for message in messages
            ],
            ensure_ascii=False,
        )

    @staticmethod
    def reset_turn(
        state: CrewSupportState,
    ) -> None:

        state.user_input = ""

        state.selected_agent = None
        state.routing_reason = None

        state.tool_results = []

        state.refund_requested = False
        state.refund_reason = None

        state.human_approved = None

        state.approval_request = None
        state.approval_decision = None

        state.refund_status = "not_requested"
        state.refund_result = None

        state.response = ""
        state.error = None

    # ==========================================
    # Mandatory tool execution validation
    # ==========================================

    @staticmethod
    def validate_required_tool_execution(
        state: CrewSupportState,
    ) -> None:

        successful_tools = {
            entry["tool"]
            for entry in state.tool_results
            if (
                entry.get("agent")
                == state.selected_agent
                and not entry.get(
                    "result", {}
                ).get("error")
            )
        }

        if state.selected_agent == "orders":

            has_order_id = bool(
                state.order_id
                or re.search(
                    r"\bORD-\d{5}\b",
                    state.user_input,
                    flags=re.IGNORECASE,
                )
            )

            if (
                has_order_id
                and "check_order_status"
                not in successful_tools
            ):

                raise RuntimeError(
                    "Required order verification missing"
                )

        elif state.selected_agent == "tech":

            if "search_faq" not in successful_tools:

                raise RuntimeError(
                    "Required FAQ search missing"
                )

        elif (
            state.selected_agent == "billing"
            and has_explicit_refund_intent(
                state.user_input
            )
        ):

            required_tools = {
                "check_order_status",
                "check_payment",
            }

            if not required_tools.issubset(
                successful_tools
            ):

                raise RuntimeError(
                    "Required refund verification missing"
                )

            refund_blocked = any(
                entry.get("agent") == "billing"
                and entry.get("source")
                == "trusted_orchestrator"
                and entry.get("tool")
                == "process_refund"
                and entry.get(
                    "result", {}
                ).get("error")
                == "APPROVAL_REQUIRED"
                for entry in state.tool_results
            )

            if not refund_blocked:

                raise RuntimeError(
                    "Protected refund request missing"
                )

    # ==========================================
    # Verified tool results
    # ==========================================

    @staticmethod
    def update_verified_context(
        state: CrewSupportState,
    ) -> None:

        for entry in state.tool_results:

            if entry.get("agent") != state.selected_agent:
                continue

            result = entry.get("result", {})

            if result.get("error"):
                continue

            tool = entry.get("tool")

            if tool == "check_order_status":

                if result.get("order_id") != state.order_id:
                    state.payment_id = None

                state.order_id = result.get(
                    "order_id"
                )

                state.payment_id = result.get(
                    "payment_id"
                )

            elif tool == "check_payment":

                state.payment_id = result.get(
                    "payment_id"
                )

                state.order_id = result.get(
                    "order_id"
                )

    # ==========================================
    # Refund request detection
    # ==========================================

    @staticmethod
    def detect_refund_request(
        state: CrewSupportState,
    ) -> None:

        if (
            state.selected_agent != "billing"
            or not has_explicit_refund_intent(
                state.user_input
            )
        ):
            return

        for entry in state.tool_results:

            if entry.get("agent") != "billing":
                continue

            # Only trusted orchestration can
            # initiate the refund approval flow.

            if entry.get("source") != "trusted_orchestrator":
                continue

            if entry.get("tool") != "process_refund":
                continue

            result = entry.get("result", {})

            if result.get("error") != "APPROVAL_REQUIRED":
                continue

            arguments = entry.get("arguments", {})

            requested_order_id = arguments.get(
                "order_id"
            )

            reason = arguments.get("reason")

            if (
                state.order_id
                and requested_order_id == state.order_id
                and reason
            ):

                state.refund_requested = True
                state.refund_reason = reason

                return

    # ==========================================
    # Main execution
    # ==========================================

    @crewai_trace(name="CrewAI Customer Support")

    def run(
        self,
        user_input: str,
        thread_id: str,
    ) -> dict[str, Any]:

        state = self.get_state(thread_id)

        if state.refund_status in {
            "pending",
            "approved",
        }:

            raise ValueError(
                "Workflow has an active refund approval"
            )

        self.reset_turn(state)

        audit_log: list[dict[str, Any]] = []

        try:

            # ==================================
            # 1. Input guardrail
            # ==================================

            validated_input = validate_input(
                user_input
            )

            state.user_input = redact_pii(
                validated_input
            )

            history = self.format_history(state)

            # ==================================
            # 2. Create agents
            # ==================================

            agents = create_agents(
                mcp_client=self.mcp_client,
                audit_log=audit_log,
            )

            # ==================================
            # 3. Triage routing
            # ==================================

            decision = run_triage(
                agent=agents["triage"],
                user_input=state.user_input,
                history=history,
            )

            state.selected_agent = decision.agent
            state.routing_reason = decision.reason

            # ==================================
            # 4. Specialist execution
            # ==================================

            specialist_response = run_specialist(
                agent=agents[decision.agent],
                agent_name=decision.agent,
                user_input=state.user_input,
                history=history,
                order_id=state.order_id,
                payment_id=state.payment_id,
            )

            # ==================================
            # 5. Deterministic tool execution
            # ==================================

            executor = RequiredToolExecutor(
                mcp_client=self.mcp_client,
                audit_log=audit_log,
            )

            fallback_used = (
                executor.execute_required_tools(
                    state
                )
            )

            state.tool_results = sanitize_output(
                audit_log
            )

            self.validate_required_tool_execution(
                state
            )

            # ==================================
            # 6. Update verified context
            # ==================================

            self.update_verified_context(state)

            # ==================================
            # 7. Detect refund request
            # ==================================

            self.detect_refund_request(state)

            # ==================================
            # 8. Output guardrail and HITL
            # ==================================

            state.response = redact_pii(
                specialist_response.response
            )

            if state.refund_requested:

                # Prepare a validated approval request.
                # No refund is executed at this stage.

                self.refund_handler.prepare_refund(
                    state
                )

            elif state.selected_agent == "billing":

                # Never trust an unverified
                # LLM-generated refund claim.

                if (
                    specialist_response.refund_requested
                    or has_explicit_refund_intent(
                        state.user_input
                    )
                ):

                    state.response = (
                        "Запит на повернення коштів "
                        "не було підтверджено системою. "
                        "Кошти не повернено."
                    )

            elif fallback_used:

                # The original LLM response was
                # generated before verification.

                verified_results = [
                    entry["result"]
                    for entry in state.tool_results
                    if (
                        entry.get("source")
                        == "trusted_orchestrator"
                        and not entry["result"].get(
                            "error"
                        )
                    )
                ]

                state.response = redact_pii(
                    "Перевірена інформація:\n"
                    + json.dumps(
                        verified_results,
                        ensure_ascii=False,
                        indent=2,
                    )
                )

            state.response = redact_pii(
                state.response
            )

            # ==================================
            # 9. Conversation memory
            # ==================================

            state.messages.extend([
                ConversationMessage(
                    role="user",
                    content=state.user_input,
                ),
                ConversationMessage(
                    role="assistant",
                    content=state.response,
                ),
            ])

            state.messages = state.messages[
                -MAX_HISTORY_MESSAGES:
            ]

        # ======================================
        # Error handling
        # ======================================

        except GuardrailError as error:

            state.error = type(error).__name__

            state.refund_requested = False
            state.refund_reason = None

            state.approval_request = None
            state.approval_decision = None

            state.human_approved = None
            state.refund_status = "not_requested"
            state.refund_result = None

            state.response = (
                "Ваш запит не пройшов "
                "перевірку безпеки."
            )

        except Exception as error:

            state.error = type(error).__name__

            state.refund_requested = False
            state.refund_reason = None

            state.approval_request = None
            state.approval_decision = None

            state.human_approved = None
            state.refund_status = "not_requested"
            state.refund_result = None

            state.response = (
                "Не вдалося обробити запит."
            )

        finally:

            state.tool_results = sanitize_output(
                audit_log
            )

        return state.model_dump()

    # ==========================================
    # Human-in-the-Loop resume
    # ==========================================

    @crewai_trace(name="CrewAI Human Approval")
    def resume(
        self,
        thread_id: str,
        decision: HumanDecision | dict[str, Any],
    ) -> dict[str, Any]:
        """Resume workflow after a trusted human decision."""

        if thread_id not in self.sessions:

            raise ValueError(
                "Unknown conversation thread"
            )

        state = self.sessions[thread_id]

        return self.refund_handler.resume(
            state=state,
            decision=decision,
        )

    # ==========================================
    # Async HITL resume
    # ==========================================

    async def aresume(
        self,
        thread_id: str,
        decision: HumanDecision | dict[str, Any],
    ) -> dict[str, Any]:
        """Resume synchronous HITL in a worker thread."""

        return await asyncio.to_thread(
            self.resume,
            thread_id,
            decision,
        )

    # ==========================================
    # Async workflow interface
    # ==========================================

    async def arun(
        self,
        user_input: str,
        thread_id: str,
    ) -> dict[str, Any]:
        """Run synchronous CrewAI in a worker thread."""

        return await asyncio.to_thread(
            self.run,
            user_input,
            thread_id,
        )
