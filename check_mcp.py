
import json

from mcp_server import (
    check_order_status,
    check_payment,
    search_faq,
    process_refund,
)


def display_result(name: str, result: str) -> None:
    print(f"\n{'=' * 50}")
    print(name)
    print(json.dumps(
        json.loads(result),
        indent=2,
        ensure_ascii=False,
    ))


if __name__ == "__main__":
    display_result(
        "CHECK ORDER",
        check_order_status("ORD-12345"),
    )

    display_result(
        "CHECK PAYMENT",
        check_payment("PAY-12345"),
    )

    display_result(
        "SEARCH FAQ",
        search_faq("Замовлення не прийшло вчасно"),
    )

    display_result(
        "PROCESS REFUND",
        process_refund(
            "ORD-12345",
            "Delivery delay",
        ),
    )
