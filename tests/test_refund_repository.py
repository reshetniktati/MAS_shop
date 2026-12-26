
from concurrent.futures import ThreadPoolExecutor

import pytest

from refund_repository import (
    RefundRepository,
    DuplicateRefundError,
    RefundConflictError,
)

from security.refund_authorization import (
    RefundAuthorization,
)


@pytest.fixture
def repository(tmp_path):
    return RefundRepository(
        tmp_path / "test_refunds.db"
    )


@pytest.fixture
def authorization():
    return RefundAuthorization(
        request_id="request-001",
        order_id="ORD-12345",
        payment_id="PAY-12345",
        amount=1500.0,
        currency="UAH",
        reason="Delivery delay",
        operator_id="operator-001",
        decision="approve",
        issued_at=1000,
        expires_at=1300,
    )


def test_create_refund(
    repository,
    authorization,
):
    result = repository.create_refund(
        authorization
    )

    assert result["status"] == "completed"
    assert result["amount"] == 1500.0
    assert result["order_id"] == "ORD-12345"
    assert result["idempotent_replay"] is False
    assert result["simulated"] is True
    assert repository.count_refunds() == 1


def test_idempotent_replay(
    repository,
    authorization,
):
    first = repository.create_refund(
        authorization
    )

    second = repository.create_refund(
        authorization
    )

    assert first["refund_id"] == second["refund_id"]
    assert second["idempotent_replay"] is True
    assert repository.count_refunds() == 1


def test_duplicate_order(
    repository,
    authorization,
):
    repository.create_refund(authorization)

    duplicate = authorization.model_copy(
        update={
            "request_id": "request-002",
        }
    )

    with pytest.raises(DuplicateRefundError):
        repository.create_refund(duplicate)

    assert repository.count_refunds() == 1


def test_duplicate_payment(
    repository,
    authorization,
):
    repository.create_refund(authorization)

    duplicate = authorization.model_copy(
        update={
            "request_id": "request-002",
            "order_id": "ORD-67890",
        }
    )

    with pytest.raises(DuplicateRefundError):
        repository.create_refund(duplicate)

    assert repository.count_refunds() == 1


def test_request_id_conflict(
    repository,
    authorization,
):
    repository.create_refund(authorization)

    conflicting = authorization.model_copy(
        update={
            "amount": 2500.0,
        }
    )

    with pytest.raises(RefundConflictError):
        repository.create_refund(conflicting)

    assert repository.count_refunds() == 1


def test_get_by_request_id(
    repository,
    authorization,
):
    created = repository.create_refund(
        authorization
    )

    found = repository.get_by_request_id(
        authorization.request_id
    )

    assert found is not None
    assert found["refund_id"] == created["refund_id"]


def test_get_by_order_id(
    repository,
    authorization,
):
    created = repository.create_refund(
        authorization
    )

    found = repository.get_by_order_id(
        authorization.order_id
    )

    assert found is not None
    assert found["refund_id"] == created["refund_id"]


def test_refund_not_found(repository):
    assert repository.get_by_request_id(
        "unknown-request"
    ) is None

    assert repository.get_by_order_id(
        "ORD-99999"
    ) is None


def test_persistence(
    repository,
    authorization,
):
    created = repository.create_refund(
        authorization
    )

    new_repository = RefundRepository(
        repository.db_path
    )

    found = new_repository.get_by_request_id(
        authorization.request_id
    )

    assert found is not None
    assert found["refund_id"] == created["refund_id"]
    assert new_repository.count_refunds() == 1


def test_multiple_independent_refunds(
    repository,
    authorization,
):
    repository.create_refund(authorization)

    second = authorization.model_copy(
        update={
            "request_id": "request-002",
            "order_id": "ORD-67890",
            "payment_id": "PAY-67890",
            "amount": 890.0,
        }
    )

    result = repository.create_refund(second)

    assert result["status"] == "completed"
    assert repository.count_refunds() == 2


def test_concurrent_idempotent_requests(
    repository,
    authorization,
):
    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(
            executor.map(
                repository.create_refund,
                [authorization] * 5,
            )
        )

    refund_ids = {
        result["refund_id"]
        for result in results
    }

    assert len(refund_ids) == 1
    assert repository.count_refunds() == 1

    assert sum(
        not result["idempotent_replay"]
        for result in results
    ) == 1


def test_concurrent_duplicate_refunds(
    repository,
    authorization,
):
    authorizations = [
        authorization.model_copy(
            update={
                "request_id": f"request-{index}",
            }
        )
        for index in range(5)
    ]

    def attempt_refund(item):
        try:
            repository.create_refund(item)
            return "completed"

        except DuplicateRefundError:
            return "duplicate"

    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(
            executor.map(
                attempt_refund,
                authorizations,
            )
        )

    assert results.count("completed") == 1
    assert results.count("duplicate") == 4
    assert repository.count_refunds() == 1
