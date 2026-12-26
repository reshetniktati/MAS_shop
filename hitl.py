
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class RefundApprovalRequest(BaseModel):
    """Refund request presented to a human operator."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    request_id: str = Field(
        default_factory=lambda: str(uuid4())
    )

    order_id: str = Field(
        pattern=r"^ORD-\d{5}$"
    )

    payment_id: str = Field(
        pattern=r"^PAY-\d{5}$"
    )

    amount: float = Field(gt=0)

    currency: str

    reason: str = Field(
        min_length=5,
        max_length=500,
    )


class HumanDecision(BaseModel):
    """Validated decision received from a human operator."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    request_id: str

    decision: Literal["approve", "reject"]

    operator_id: str = Field(
        min_length=1,
        max_length=100,
    )

    comment: str = Field(
        default="",
        max_length=500,
    )
