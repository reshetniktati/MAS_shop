
import pytest

from pydantic import BaseModel

from security.trace_guardrail import (
    REDACTED,
    is_sensitive_key,
    sanitize_trace_text,
    sanitize_trace_data,
)


class TestSensitiveKeys:

    @pytest.mark.parametrize(
        "key",
        [
            "api_key",
            "API_KEY",
            "authorization",
            "Authorization",
            "approval_token",
            "refund_approval_secret",
            "access_token",
            "refresh_token",
            "password",
            "headers",
            "credentials",
            "private_key",
            "cookie",
            "client",
            "llm",
        ],
    )
    def test_sensitive_keys(self, key):
        assert is_sensitive_key(key) is True

    @pytest.mark.parametrize(
        "key",
        [
            "agent",
            "framework",
            "order_id",
            "payment_id",
            "refund_id",
            "request_id",
            "status",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "execution_time",
        ],
    )
    def test_safe_keys(self, key):
        assert is_sensitive_key(key) is False


class TestTraceText:

    def test_email_redaction(self):
        email = "customer@example.com"

        result = sanitize_trace_text(
            f"Customer email: {email}"
        )

        assert email not in result

    def test_phone_redaction(self):
        phone = "+380671234567"

        result = sanitize_trace_text(
            f"Customer phone: {phone}"
        )

        assert phone not in result

    def test_openai_key_redaction(self):
        secret = "sk-test_FAKE_SECRET_123456789"

        result = sanitize_trace_text(
            f"API key: {secret}"
        )

        assert secret not in result
        assert REDACTED in result

    def test_langsmith_key_redaction(self):
        secret = "lsv2_pt_FAKE_SECRET_123456789"

        result = sanitize_trace_text(
            f"LangSmith key: {secret}"
        )

        assert secret not in result
        assert REDACTED in result

    def test_bearer_token_redaction(self):
        secret = "fake.authorization.token"

        result = sanitize_trace_text(
            f"Authorization: Bearer {secret}"
        )

        assert secret not in result
        assert REDACTED in result

    def test_environment_secret_redaction(
        self,
        monkeypatch,
    ):
        secret = "synthetic-refund-secret-abcdef"

        monkeypatch.setenv(
            "REFUND_APPROVAL_SECRET",
            secret,
        )

        result = sanitize_trace_text(
            f"Secret value: {secret}"
        )

        assert secret not in result
        assert REDACTED in result

    def test_preserve_order_id(self):
        text = "Order ORD-12345"

        assert sanitize_trace_text(text) == text

    def test_preserve_payment_id(self):
        text = "Payment PAY-12345"

        assert sanitize_trace_text(text) == text

    def test_preserve_date(self):
        text = "Delivery date: 2026-12-30"

        assert sanitize_trace_text(text) == text


class TestTraceData:

    def test_sensitive_dictionary_fields(self):
        data = {
            "api_key": "fake-api-key",
            "password": "fake-password",
            "approval_token": "fake-token",
            "agent": "billing",
        }

        result = sanitize_trace_data(data)

        assert result["api_key"] == REDACTED
        assert result["password"] == REDACTED
        assert result["approval_token"] == REDACTED
        assert result["agent"] == "billing"

    def test_nested_dictionary(self):
        data = {
            "metadata": {
                "authorization": "fake-token",
                "framework": "langgraph",
            },
            "result": {
                "order_id": "ORD-12345",
                "status": "shipped",
            },
        }

        result = sanitize_trace_data(data)

        assert (
            result["metadata"]["authorization"]
            == REDACTED
        )

        assert (
            result["metadata"]["framework"]
            == "langgraph"
        )

        assert (
            result["result"]["order_id"]
            == "ORD-12345"
        )

        assert (
            result["result"]["status"]
            == "shipped"
        )

    def test_nested_list(self):
        data = [
            {
                "email": "customer@example.com",
                "agent": "orders",
            },
            {
                "password": "fake-password",
            },
        ]

        result = sanitize_trace_data(data)

        assert (
            "customer@example.com"
            not in result[0]["email"]
        )

        assert result[0]["agent"] == "orders"
        assert result[1]["password"] == REDACTED

    def test_preserve_token_metrics(self):
        data = {
            "input_tokens": 1000,
            "output_tokens": 200,
            "total_tokens": 1200,
        }

        assert sanitize_trace_data(data) == data

    def test_preserve_business_data(self):
        data = {
            "agent": "billing",
            "order_id": "ORD-12345",
            "payment_id": "PAY-12345",
            "amount": 1500.0,
            "currency": "UAH",
            "status": "completed",
            "simulated": True,
        }

        assert sanitize_trace_data(data) == data

    def test_pydantic_model(self):

        class TracePayload(BaseModel):
            agent: str
            email: str
            approval_token: str

        payload = TracePayload(
            agent="billing",
            email="customer@example.com",
            approval_token="fake-token",
        )

        result = sanitize_trace_data(payload)

        assert result["agent"] == "billing"

        assert (
            "customer@example.com"
            not in result["email"]
        )

        assert result["approval_token"] == REDACTED

    @pytest.mark.parametrize(
        "value",
        [
            None,
            True,
            False,
            42,
            1500.50,
        ],
    )
    def test_primitive_values(self, value):
        assert sanitize_trace_data(value) == value

    def test_tuple_sanitization(self):
        data = (
            "customer@example.com",
            "ORD-12345",
        )

        result = sanitize_trace_data(data)

        assert isinstance(result, list)
        assert "customer@example.com" not in result[0]
        assert result[1] == "ORD-12345"

    def test_unknown_object(self):

        class SecretObject:

            def __repr__(self):
                return "private-sensitive-value"

        result = sanitize_trace_data(
            SecretObject()
        )

        assert result == "[SecretObject]"
        assert "private-sensitive-value" not in result

    def test_original_data_not_modified(self):
        data = {
            "password": "fake-password",
            "agent": "billing",
        }

        result = sanitize_trace_data(data)

        assert data["password"] == "fake-password"
        assert result["password"] == REDACTED

    def test_sensitive_dictionary_key(self):
        email = "customer@example.com"

        data = {
            email: "customer record",
        }

        result = sanitize_trace_data(data)

        assert email not in result

    def test_empty_dictionary(self):
        assert sanitize_trace_data({}) == {}

    def test_empty_list(self):
        assert sanitize_trace_data([]) == []
