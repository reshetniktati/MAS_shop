
import os
import sqlite3

from typing import Any

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError

from data_loader import load_json

from models import (
    OrderInput,
    PaymentInput,
    RefundInput,
    FAQInput,
)

from refund_repository import (
    RefundRepository,
    DuplicateRefundError,
    RefundConflictError,
)

from security.refund_authorization import (
    RefundAuthorizationError,
    verify_approval_token,
)


load_dotenv()

mcp = FastMCP("ecommerce_support")

orders = load_json("orders.json")
payments = load_json("payments.json")
faq = load_json("faq.json")


# ==========================================
# Order Status
# ==========================================


@mcp.tool()
def check_order_status(
    order_id: str,
) -> dict[str, Any]:
    """Check order status, delivery and refund eligibility.

    Use this tool for order tracking, delivery delays
    and refund eligibility verification.

    Example:
        order_id="ORD-12345"
    """

    try:
        validated = OrderInput(
            order_id=order_id,
        )

    except ValidationError:
        return {
            "error": "INVALID_ORDER_ID",
            "message": "Invalid order ID format.",
        }

    order = orders.get(validated.order_id)

    if order is None:
        return {
            "error": "ORDER_NOT_FOUND",
            "message": "Order was not found.",
        }

    return {
        **order,
        "order_id": validated.order_id,
    }


# ==========================================
# Payment Status
# ==========================================


@mcp.tool()
def check_payment(
    payment_id: str,
) -> dict[str, Any]:
    """Check payment status, amount and payment method.

    Use this tool for payment-related questions
    and payment verification before refunds.

    Example:
        payment_id="PAY-12345"
    """

    try:
        validated = PaymentInput(
            payment_id=payment_id,
        )

    except ValidationError:
        return {
            "error": "INVALID_PAYMENT_ID",
            "message": "Invalid payment ID format.",
        }

    payment = payments.get(validated.payment_id)

    if payment is None:
        return {
            "error": "PAYMENT_NOT_FOUND",
            "message": "Payment was not found.",
        }

    return {
        **payment,
        "payment_id": validated.payment_id,
    }


# ==========================================
# FAQ Search
# ==========================================


@mcp.tool()
def search_faq(
    query: str,
) -> dict[str, Any]:
    """Search the customer support knowledge base.

    Supports English and Ukrainian queries about
    orders, delivery, refunds, payments and technical issues.

    Example:
        query="Не можу увійти в особистий кабінет"
    """

    try:
        validated = FAQInput(
            query=query,
        )

    except ValidationError:
        return {
            "error": "INVALID_FAQ_QUERY",
            "message": "Invalid FAQ search query.",
        }

    normalized_query = validated.query.casefold()

    results = []

    for item in faq:

        keywords = item.get("keywords", [])

        score = sum(
            1
            for keyword in keywords
            if keyword.casefold() in normalized_query
        )

        if score > 0:
            results.append({
                "id": item["id"],
                "category": item["category"],
                "question": item["question"],
                "answer": item["answer"],
                "score": score,
            })

    results.sort(
        key=lambda item: item["score"],
        reverse=True,
    )

    return {
        "query": validated.query,
        "results": results[:3],
        "total_found": len(results),
    }


# ==========================================
# Secure Refund Processing
# ==========================================


@mcp.tool()
def process_refund(
    order_id: str,
    reason: str,
) -> dict[str, Any]:
    """Process an authorized simulated refund.

    Requires human operator approval.

    The authorization token is supplied through
    a trusted execution environment and is never
    exposed as an LLM tool argument.

    This tool does not transfer real money.

    Example:
        order_id="ORD-12345"
        reason="Delivery delay"
    """

    # ------------------------------------------
    # 1. Validate tool arguments
    # ------------------------------------------

    try:
        validated = RefundInput(
            order_id=order_id,
            reason=reason,
        )

    except ValidationError:
        return {
            "error": "INVALID_REFUND_ARGUMENTS",
            "message": "Invalid refund arguments.",
        }

    order_id = validated.order_id
    reason = validated.reason

    # ------------------------------------------
    # 2. Require human approval token
    # ------------------------------------------

    token = os.getenv("REFUND_APPROVAL_TOKEN")

    if not token:
        return {
            "error": "APPROVAL_REQUIRED",
            "message": (
                "Human approval is required. "
                "No refund has been executed."
            ),
        }

    # ------------------------------------------
    # 3. Verify signed authorization
    # ------------------------------------------

    try:
        authorization = verify_approval_token(
            token=token,
            order_id=order_id,
            reason=reason,
        )

    except RefundAuthorizationError:
        return {
            "error": "INVALID_REFUND_AUTHORIZATION",
            "message": "Refund authorization is invalid.",
        }

    # ------------------------------------------
    # 4. Verify order
    # ------------------------------------------

    order = check_order_status(
        order_id=order_id,
    )

    if order.get("error"):
        return order

    if order.get("refund_eligible") is not True:
        return {
            "error": "REFUND_NOT_ELIGIBLE",
            "message": (
                "Order is not eligible for a refund."
            ),
        }

    # ------------------------------------------
    # 5. Verify payment
    # ------------------------------------------

    payment_id = order.get("payment_id")

    if not payment_id:
        return {
            "error": "PAYMENT_NOT_FOUND",
            "message": "Order payment was not found.",
        }

    payment = check_payment(
        payment_id=payment_id,
    )

    if payment.get("error"):
        return payment

    if payment.get("status") != "paid":
        return {
            "error": "PAYMENT_NOT_PAID",
            "message": (
                "Only completed payments can be refunded."
            ),
        }

    # ------------------------------------------
    # 6. Verify authorization against
    #    trusted business data
    # ------------------------------------------

    if (
        authorization.order_id != order.get("order_id")
        or authorization.payment_id != order.get("payment_id")
        or authorization.payment_id != payment.get("payment_id")
        or authorization.amount != order.get("total")
        or authorization.amount != payment.get("amount")
        or authorization.currency != order.get("currency")
        or authorization.currency != payment.get("currency")
        or payment.get("order_id") != order_id
    ):
        return {
            "error": "AUTHORIZATION_DATA_MISMATCH",
            "message": (
                "Approval does not match "
                "order or payment information."
            ),
        }

    # ------------------------------------------
    # 7. Execute simulated refund atomically
    # ------------------------------------------

    try:
        repository = RefundRepository()

        refund = repository.create_refund(
            authorization
        )

        return refund

    except DuplicateRefundError:
        return {
            "error": "DUPLICATE_REFUND",
            "message": (
                "Order or payment has already "
                "been refunded."
            ),
        }

    except RefundConflictError:
        return {
            "error": "REFUND_CONFLICT",
            "message": "Refund request details conflict.",
        }

    except sqlite3.Error:
        return {
            "error": "REFUND_STORAGE_ERROR",
            "message": (
                "Unable to confirm refund execution."
            ),
        }


# ==========================================
# Server Entry Point
# ==========================================


if __name__ == "__main__":
    mcp.run(transport="stdio")
