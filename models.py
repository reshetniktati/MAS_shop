
from pydantic import BaseModel, Field, ConfigDict


class ToolInput(BaseModel):
    """Базова модель аргументів MCP tools."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
        strict=True,
    )


class OrderInput(ToolInput):
    order_id: str = Field(
        pattern=r"^ORD-[0-9]{5}$",
        description="ID замовлення у форматі ORD-12345",
    )


class PaymentInput(ToolInput):
    payment_id: str = Field(
        pattern=r"^PAY-[0-9]{5}$",
        description="ID платежу у форматі PAY-12345",
    )


class RefundInput(OrderInput):
    reason: str = Field(
        min_length=5,
        max_length=500,
        description="Причина повернення коштів",
    )


class FAQInput(ToolInput):
    query: str = Field(
        min_length=2,
        max_length=500,
        description="Пошуковий запит до бази знань",
    )
