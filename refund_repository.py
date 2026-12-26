
import os
import sqlite3

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from security.refund_authorization import (
    RefundAuthorization,
)


BASE_DIR = Path(__file__).resolve().parent


class RefundRepositoryError(Exception):
    """Base refund repository error."""


class DuplicateRefundError(RefundRepositoryError):
    """Order or payment has already been refunded."""


class RefundConflictError(RefundRepositoryError):
    """Request ID was reused with different refund details."""


class RefundRepository:
    """Persistent repository for simulated refunds."""

    def __init__(
        self,
        db_path: str | Path | None = None,
    ) -> None:

        configured_path = (
            db_path
            if db_path is not None
            else os.getenv(
                "REFUND_DB_PATH",
                "data/refunds.db",
            )
        )

        self.db_path = Path(configured_path)

        if not self.db_path.is_absolute():
            self.db_path = BASE_DIR / self.db_path

        self.db_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.initialize()

    def connect(self) -> sqlite3.Connection:
        """Create a database connection."""

        connection = sqlite3.connect(
            self.db_path,
            timeout=10,
        )

        connection.row_factory = sqlite3.Row

        return connection

    def initialize(self) -> None:
        """Create the refund ledger."""

        connection = self.connect()

        try:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS refunds (
                    refund_id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL UNIQUE,
                    order_id TEXT NOT NULL UNIQUE,
                    payment_id TEXT NOT NULL UNIQUE,
                    amount REAL NOT NULL CHECK(amount > 0),
                    currency TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    operator_id TEXT NOT NULL,
                    status TEXT NOT NULL
                        CHECK(status = 'completed'),
                    created_at TEXT NOT NULL
                )
            """)

            connection.commit()

        finally:
            connection.close()

    def get_by_request_id(
        self,
        request_id: str,
    ) -> dict[str, Any] | None:
        """Find a refund by approval request ID."""

        connection = self.connect()

        try:
            row = connection.execute(
                """
                SELECT *
                FROM refunds
                WHERE request_id = ?
                """,
                (request_id,),
            ).fetchone()

            return dict(row) if row else None

        finally:
            connection.close()

    def get_by_order_id(
        self,
        order_id: str,
    ) -> dict[str, Any] | None:
        """Find an existing refund for an order."""

        connection = self.connect()

        try:
            row = connection.execute(
                """
                SELECT *
                FROM refunds
                WHERE order_id = ?
                """,
                (order_id,),
            ).fetchone()

            return dict(row) if row else None

        finally:
            connection.close()

    def create_refund(
        self,
        authorization: RefundAuthorization,
    ) -> dict[str, Any]:
        """Atomically record an authorized simulated refund."""

        connection = self.connect()

        try:
            # Prevent concurrent refund writes.
            connection.execute("BEGIN IMMEDIATE")

            existing = connection.execute(
                """
                SELECT *
                FROM refunds
                WHERE request_id = ?
                """,
                (authorization.request_id,),
            ).fetchone()

            if existing:
                record = dict(existing)

                # Same request must have identical details.
                expected = {
                    "order_id": authorization.order_id,
                    "payment_id": authorization.payment_id,
                    "amount": authorization.amount,
                    "currency": authorization.currency,
                    "reason": authorization.reason,
                    "operator_id": authorization.operator_id,
                }

                if any(
                    record[key] != value
                    for key, value in expected.items()
                ):
                    raise RefundConflictError(
                        "Refund request details mismatch"
                    )

                connection.commit()

                return {
                    **record,
                    "idempotent_replay": True,
                    "simulated": True,
                }

            duplicate = connection.execute(
                """
                SELECT refund_id
                FROM refunds
                WHERE order_id = ?
                   OR payment_id = ?
                """,
                (
                    authorization.order_id,
                    authorization.payment_id,
                ),
            ).fetchone()

            if duplicate:
                raise DuplicateRefundError(
                    "Order or payment has already been refunded"
                )

            refund = {
                "refund_id": f"REF-{uuid4().hex}",
                "request_id": authorization.request_id,
                "order_id": authorization.order_id,
                "payment_id": authorization.payment_id,
                "amount": authorization.amount,
                "currency": authorization.currency,
                "reason": authorization.reason,
                "operator_id": authorization.operator_id,
                "status": "completed",
                "created_at": datetime.now(
                    timezone.utc
                ).isoformat(),
            }

            connection.execute(
                """
                INSERT INTO refunds (
                    refund_id,
                    request_id,
                    order_id,
                    payment_id,
                    amount,
                    currency,
                    reason,
                    operator_id,
                    status,
                    created_at
                )
                VALUES (
                    :refund_id,
                    :request_id,
                    :order_id,
                    :payment_id,
                    :amount,
                    :currency,
                    :reason,
                    :operator_id,
                    :status,
                    :created_at
                )
                """,
                refund,
            )

            connection.commit()

            return {
                **refund,
                "idempotent_replay": False,
                "simulated": True,
            }

        except Exception:
            connection.rollback()
            raise

        finally:
            connection.close()

    def count_refunds(self) -> int:
        """Return the number of completed refunds."""

        connection = self.connect()

        try:
            row = connection.execute(
                "SELECT COUNT(*) FROM refunds"
            ).fetchone()

            return int(row[0])

        finally:
            connection.close()
