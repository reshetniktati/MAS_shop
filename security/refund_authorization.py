
import base64
import binascii
import hashlib
import hmac
import json
import os
import time

from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
)

from hitl import RefundApprovalRequest, HumanDecision


class RefundAuthorizationError(Exception):
    """Raised when refund authorization is invalid."""


class RefundAuthorization(BaseModel):
    """Signed authorization claims."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    request_id: str
    order_id: str
    payment_id: str

    amount: float = Field(gt=0)
    currency: str
    reason: str

    operator_id: str
    decision: Literal["approve"]

    issued_at: int
    expires_at: int


def get_secret() -> bytes:
    secret = os.getenv("REFUND_APPROVAL_SECRET")

    if not secret or len(secret) < 32:
        raise RefundAuthorizationError(
            "Refund authorization secret is not configured"
        )

    return secret.encode("utf-8")


def encode_payload(payload: bytes) -> str:
    return base64.urlsafe_b64encode(
        payload
    ).decode("ascii")


def decode_payload(payload: str) -> bytes:
    return base64.b64decode(
        payload,
        altchars=b"-_",
        validate=True,
    )


def create_approval_token(
    request: RefundApprovalRequest,
    decision: HumanDecision,
) -> str:
    """Create authorization after trusted human approval."""

    if decision.decision != "approve":
        raise RefundAuthorizationError(
            "Refund was not approved"
        )

    if decision.request_id != request.request_id:
        raise RefundAuthorizationError(
            "Approval request ID mismatch"
        )

    now = int(time.time())

    ttl = int(
        os.getenv(
            "REFUND_APPROVAL_TTL_SECONDS",
            "300",
        )
    )

    if not 0 < ttl <= 900:
        raise RefundAuthorizationError(
            "Invalid approval token TTL"
        )

    authorization = RefundAuthorization(
        request_id=request.request_id,
        order_id=request.order_id,
        payment_id=request.payment_id,
        amount=request.amount,
        currency=request.currency,
        reason=request.reason,
        operator_id=decision.operator_id,
        decision="approve",
        issued_at=now,
        expires_at=now + ttl,
    )

    payload = json.dumps(
        authorization.model_dump(),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    encoded_payload = encode_payload(payload)

    signature = hmac.new(
        get_secret(),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()

    return f"{encoded_payload}.{signature}"


def verify_approval_token(
    token: str,
    order_id: str,
    reason: str,
) -> RefundAuthorization:
    """Verify signed authorization before refund execution."""

    if not token or len(token) > 8192:
        raise RefundAuthorizationError(
            "Invalid approval token"
        )

    try:
        encoded_payload, signature = token.split(".")

        expected_signature = hmac.new(
            get_secret(),
            encoded_payload.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()

        if not hmac.compare_digest(
            signature,
            expected_signature,
        ):
            raise RefundAuthorizationError(
                "Invalid approval signature"
            )

        payload = json.loads(
            decode_payload(encoded_payload)
        )

        authorization = (
            RefundAuthorization.model_validate(payload)
        )

    except (
        ValueError,
        TypeError,
        ValidationError,
        binascii.Error,
    ) as error:
        raise RefundAuthorizationError(
            "Invalid approval token"
        ) from error

    now = int(time.time())

    if authorization.expires_at <= now:
        raise RefundAuthorizationError(
            "Approval token expired"
        )

    if (
        authorization.issued_at > now
        or authorization.expires_at
        <= authorization.issued_at
        or authorization.expires_at
        - authorization.issued_at > 900
    ):
        raise RefundAuthorizationError(
            "Invalid approval token timestamps"
        )

    if authorization.order_id != order_id:
        raise RefundAuthorizationError(
            "Order ID mismatch"
        )

    if authorization.reason != reason:
        raise RefundAuthorizationError(
            "Refund reason mismatch"
        )

    return authorization
