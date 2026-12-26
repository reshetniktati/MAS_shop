
import asyncio
import re

from typing import Any

from errors import ApprovalRequiredError

from mcp_client import EcommerceMCPClient

from crewai_mas.state import CrewSupportState

from security.output_guardrail import sanitize_output


def has_explicit_refund_intent(
    user_input: str,
) -> bool:
    """Recognize explicit refund commands for the demo."""

    normalized = user_input.casefold().strip()
    normalized = normalized.rstrip(".!")

    return normalized in {
        "хочу повернути гроші",
        "хочу повернути кошти",
        "поверніть мені гроші",
        "поверніть кошти",
        "i want a refund",
        "please refund my order",
    } or bool(
        re.fullmatch(
            r"хочу повернути (гроші|кошти) "
            r"за замовлення ord-\d{5}",
            normalized,
        )
    )


class RequiredToolExecutor:

    def __init__(
        self,
        mcp_client: EcommerceMCPClient,
        audit_log: list[dict[str, Any]],
    ) -> None:

        self.mcp_client = mcp_client
        self.audit_log = audit_log

    def call_tool(
        self,
        agent: str,
        name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:

        try:

            result = asyncio.run(
                self.mcp_client.call_tool(
                    agent=agent,
                    name=name,
                    arguments=arguments,
                )
            )

        except ApprovalRequiredError:

            result = {
                "error": "APPROVAL_REQUIRED",
                "message": (
                    "Human approval is required. "
                    "No refund has been executed."
                ),
            }

        result = sanitize_output(result)

        self.audit_log.append({
            "framework": "crewai",
            "source": "trusted_orchestrator",
            "agent": agent,
            "tool": name,
            "arguments": sanitize_output(arguments),
            "result": result,
        })

        return result

    def ensure_tool(
        self,
        agent: str,
        name: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:

        # Reuse an existing verified result
        # from the current turn only.

        for entry in reversed(self.audit_log):

            if (
                entry.get("agent") == agent
                and entry.get("tool") == name
                and entry.get("arguments") == arguments
            ):

                result = entry.get("result", {})

                if not result.get("error"):
                    return result

        return self.call_tool(
            agent=agent,
            name=name,
            arguments=arguments,
        )

    def execute_required_tools(
        self,
        state: CrewSupportState,
    ) -> bool:
        """Return True if fallback execution was needed."""

        initial_count = len(self.audit_log)

        agent = state.selected_agent

        order_ids = re.findall(
            r"\bORD-\d{5}\b",
            state.user_input,
            flags=re.IGNORECASE,
        )

        if len(set(x.upper() for x in order_ids)) > 1:
            raise ValueError(
                "Multiple order IDs are ambiguous"
            )

        order_id = (
            order_ids[0].upper()
            if order_ids
            else state.order_id
        )

        if agent == "orders" and order_id:

            result = self.ensure_tool(
                agent="orders",
                name="check_order_status",
                arguments={"order_id": order_id},
            )

            if result.get("error"):
                raise RuntimeError(
                    "Order verification failed"
                )

        elif agent == "tech":

            successful_search = any(
                entry.get("agent") == "tech"
                and entry.get("tool") == "search_faq"
                and not entry.get("result", {}).get("error")
                for entry in self.audit_log
            )

            if not successful_search:

                result = self.call_tool(
                    agent="tech",
                    name="search_faq",
                    arguments={
                        "query": state.user_input,
                    },
                )

                if result.get("error"):
                    raise RuntimeError(
                        "FAQ search failed"
                    )

        elif (
            agent == "billing"
            and has_explicit_refund_intent(
                state.user_input
            )
        ):

            if not order_id:
                raise ValueError(
                    "Order ID is required for a refund"
                )

            order = self.ensure_tool(
                agent="billing",
                name="check_order_status",
                arguments={"order_id": order_id},
            )

            if (
                order.get("error")
                or order.get("order_id") != order_id
                or order.get("refund_eligible") is not True
            ):
                raise RuntimeError(
                    "Order is not eligible for refund"
                )

            payment_id = order.get("payment_id")

            if not payment_id:
                raise RuntimeError(
                    "Payment ID is missing"
                )

            payment = self.ensure_tool(
                agent="billing",
                name="check_payment",
                arguments={"payment_id": payment_id},
            )

            if (
                payment.get("error")
                or payment.get("status") != "paid"
                or payment.get("payment_id") != payment_id
                or payment.get("order_id") != order_id
                or payment.get("amount") != order.get("total")
                or payment.get("currency") != order.get("currency")
            ):
                raise RuntimeError(
                    "Payment verification failed"
                )

            reason = (
                "Customer requested refund "
                "for delayed delivery"
                if order.get("is_delayed")
                else "Customer explicitly requested refund"
            )

            # This call must remain blocked
            # until human approval.

            result = self.call_tool(
                agent="billing",
                name="process_refund",
                arguments={
                    "order_id": order_id,
                    "reason": reason,
                },
            )

            if result.get("error") != "APPROVAL_REQUIRED":
                raise RuntimeError(
                    "Unexpected refund tool response"
                )

        return len(self.audit_log) > initial_count
