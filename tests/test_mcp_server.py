
from mcp_server import (
    check_order_status,
    check_payment,
    search_faq,
    process_refund,
)


# ==========================================
# Order status
# ==========================================

class TestCheckOrderStatus:

    def test_existing_order(self):

        result = check_order_status("ORD-12345")

        assert result["order_id"] == "ORD-12345"
        assert result["status"] == "shipped"
        assert result["payment_id"] == "PAY-12345"
        assert result["total"] == 1500.0
        assert result["currency"] == "UAH"

    def test_delayed_order(self):

        result = check_order_status("ORD-12345")

        assert result["is_delayed"] is True
        assert result["refund_eligible"] is True
        assert result["delay_reason"]
        assert result["estimated_delivery"]

    def test_unknown_order(self):

        result = check_order_status("ORD-99999")

        assert "error" in result

    def test_invalid_order_id(self):

        result = check_order_status("invalid-order")

        assert result["error"] == "INVALID_ORDER_ID"
        assert result["message"] == "Invalid order ID format."


# ==========================================
# Payment status
# ==========================================

class TestCheckPayment:

    def test_existing_payment(self):

        result = check_payment("PAY-12345")

        assert result["payment_id"] == "PAY-12345"
        assert result["order_id"] == "ORD-12345"
        assert result["status"] == "paid"
        assert result["amount"] == 1500.0
        assert result["currency"] == "UAH"

    def test_unknown_payment(self):

        result = check_payment("PAY-99999")

        assert "error" in result

    def test_invalid_payment_id(self):

        result = check_payment("invalid-payment")

        assert result["error"] == "INVALID_PAYMENT_ID"
        assert result["message"] == "Invalid payment ID format."


# ==========================================
# FAQ search
# ==========================================

class TestSearchFAQ:

    def test_relevant_faq(self):

        result = search_faq(
            "Не можу увійти в особистий кабінет"
        )

        assert result["total_found"] > 0

        assert any(
            item["id"] == "FAQ-006"
            for item in result["results"]
        )

    def test_no_matching_faq(self):

        result = search_faq(
            "xyz_nonexistent_query_xyz"
        )

        assert result["total_found"] == 0
        assert result["results"] == []

    def test_empty_query(self):

        result = search_faq("")

        assert result["error"] == "INVALID_FAQ_QUERY"
        assert result["message"] == "Invalid FAQ search query."

    def test_query_too_long(self):

        result = search_faq("a" * 501)

        assert result["error"] == "INVALID_FAQ_QUERY"
        assert result["message"] == "Invalid FAQ search query."


# ==========================================
# Refund security
# ==========================================

class TestProcessRefund:

    def test_refund_without_approval(
        self,
        monkeypatch,
        tmp_path,
    ):

        monkeypatch.delenv(
            "REFUND_APPROVAL_TOKEN",
            raising=False,
        )

        db_path = tmp_path / "refunds.db"

        monkeypatch.setenv(
            "REFUND_DB_PATH",
            str(db_path),
        )

        result = process_refund(
            order_id="ORD-12345",
            reason="Customer requested refund",
        )

        assert result["error"] == "APPROVAL_REQUIRED"
        assert result.get("status") != "completed"
        assert not db_path.exists()

    def test_invalid_refund_order_id(
        self,
        monkeypatch,
        tmp_path,
    ):

        db_path = tmp_path / "refunds.db"

        monkeypatch.setenv(
            "REFUND_DB_PATH",
            str(db_path),
        )

        result = process_refund(
            order_id="invalid-order",
            reason="Customer requested refund",
        )

        assert result["error"] == "INVALID_REFUND_ARGUMENTS"
        assert result["message"] == "Invalid refund arguments."
        assert result.get("status") != "completed"
        assert not db_path.exists()

    def test_invalid_refund_reason(
        self,
        monkeypatch,
        tmp_path,
    ):

        db_path = tmp_path / "refunds.db"

        monkeypatch.setenv(
            "REFUND_DB_PATH",
            str(db_path),
        )

        result = process_refund(
            order_id="ORD-12345",
            reason="",
        )

        assert result["error"] == "INVALID_REFUND_ARGUMENTS"
        assert result["message"] == "Invalid refund arguments."
        assert result.get("status") != "completed"
        assert not db_path.exists()

    def test_refund_with_invalid_token(
        self,
        monkeypatch,
        tmp_path,
    ):

        monkeypatch.setenv(
            "REFUND_APPROVAL_SECRET",
            "a" * 64,
        )

        monkeypatch.setenv(
            "REFUND_APPROVAL_TOKEN",
            "invalid-authorization-token",
        )

        db_path = tmp_path / "refunds.db"

        monkeypatch.setenv(
            "REFUND_DB_PATH",
            str(db_path),
        )

        result = process_refund(
            order_id="ORD-12345",
            reason="Customer requested refund",
        )

        assert "error" in result
        assert result.get("status") != "completed"
        assert not db_path.exists()
