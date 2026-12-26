
import pytest

from hitl import (
    RefundApprovalRequest,
    HumanDecision,
)

from security.refund_authorization import (
    RefundAuthorizationError,
    create_approval_token,
    verify_approval_token,
)


@pytest.fixture(autouse=True)
def configure_secret(monkeypatch):
    monkeypatch.setenv(
        "REFUND_APPROVAL_SECRET",
        "test-secret-" * 5,
    )

    monkeypatch.setenv(
        "REFUND_APPROVAL_TTL_SECONDS",
        "300",
    )


@pytest.fixture
def approval_request():
    return RefundApprovalRequest(
        order_id="ORD-12345",
        payment_id="PAY-12345",
        amount=1500.0,
        currency="UAH",
        reason="Delivery delay",
    )


@pytest.fixture
def approval_decision(approval_request):
    return HumanDecision(
        request_id=approval_request.request_id,
        decision="approve",
        operator_id="operator-001",
    )


def test_valid_approval_token(
    approval_request,
    approval_decision,
):
    token = create_approval_token(
        approval_request,
        approval_decision,
    )

    authorization = verify_approval_token(
        token,
        order_id="ORD-12345",
        reason="Delivery delay",
    )

    assert authorization.amount == 1500.0
    assert authorization.currency == "UAH"
    assert authorization.decision == "approve"


def test_rejected_decision_cannot_create_token(
    approval_request,
):
    decision = HumanDecision(
        request_id=approval_request.request_id,
        decision="reject",
        operator_id="operator-001",
    )

    with pytest.raises(RefundAuthorizationError):
        create_approval_token(
            approval_request,
            decision,
        )


def test_request_id_mismatch(approval_request):
    decision = HumanDecision(
        request_id="another-request",
        decision="approve",
        operator_id="operator-001",
    )

    with pytest.raises(RefundAuthorizationError):
        create_approval_token(
            approval_request,
            decision,
        )


def test_tampered_token(
    approval_request,
    approval_decision,
):
    token = create_approval_token(
        approval_request,
        approval_decision,
    )

    payload, signature = token.split(".")

    replacement = (
        "0" if signature[0] != "0" else "1"
    )

    tampered_token = (
        f"{payload}.{replacement}{signature[1:]}"
    )

    with pytest.raises(RefundAuthorizationError):
        verify_approval_token(
            tampered_token,
            order_id="ORD-12345",
            reason="Delivery delay",
        )


def test_wrong_order_id(
    approval_request,
    approval_decision,
):
    token = create_approval_token(
        approval_request,
        approval_decision,
    )

    with pytest.raises(RefundAuthorizationError):
        verify_approval_token(
            token,
            order_id="ORD-67890",
            reason="Delivery delay",
        )


def test_wrong_refund_reason(
    approval_request,
    approval_decision,
):
    token = create_approval_token(
        approval_request,
        approval_decision,
    )

    with pytest.raises(RefundAuthorizationError):
        verify_approval_token(
            token,
            order_id="ORD-12345",
            reason="Different reason",
        )


def test_expired_token(
    monkeypatch,
    approval_request,
    approval_decision,
):
    monkeypatch.setattr(
        "security.refund_authorization.time.time",
        lambda: 1000,
    )

    token = create_approval_token(
        approval_request,
        approval_decision,
    )

    monkeypatch.setattr(
        "security.refund_authorization.time.time",
        lambda: 1301,
    )

    with pytest.raises(
        RefundAuthorizationError,
        match="expired",
    ):
        verify_approval_token(
            token,
            order_id="ORD-12345",
            reason="Delivery delay",
        )


def test_missing_token():
    with pytest.raises(RefundAuthorizationError):
        verify_approval_token(
            "",
            order_id="ORD-12345",
            reason="Delivery delay",
        )


def test_missing_secret(
    monkeypatch,
    approval_request,
    approval_decision,
):
    monkeypatch.delenv(
        "REFUND_APPROVAL_SECRET",
        raising=False,
    )

    with pytest.raises(RefundAuthorizationError):
        create_approval_token(
            approval_request,
            approval_decision,
        )
