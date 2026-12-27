
import json
import time

from uuid import uuid4

from dotenv import load_dotenv

load_dotenv()

from langsmith import traceable
from langsmith.run_helpers import get_current_run_tree

from tracing import (
    get_secure_langsmith_client,
    secure_tracing_context,
)


FAKE_EMAIL = "trace-test@example.com"
FAKE_PHONE = "+380671234567"
FAKE_API_KEY = "sk-test_FAKE_TRACE_SECRET_123456789"
FAKE_PASSWORD = "synthetic-password-987654"
FAKE_TOKEN = "synthetic-approval-token-abcdef"

SENSITIVE_VALUES = [
    FAKE_EMAIL,
    FAKE_PHONE,
    FAKE_API_KEY,
    FAKE_PASSWORD,
    FAKE_TOKEN,
]

client = get_secure_langsmith_client()


@traceable(
    name="Trace Security Verification",
    run_type="chain",
    client=client,
)
def security_probe(payload: dict) -> dict:

    run_tree = get_current_run_tree()

    return {
        "run_id": str(run_tree.id),
        "agent": "billing",
        "order_id": "ORD-12345",
        "payment_id": "PAY-12345",
        "email": FAKE_EMAIL,
        "phone": FAKE_PHONE,
        "api_key": FAKE_API_KEY,
        "password": FAKE_PASSWORD,
        "approval_token": FAKE_TOKEN,
        "input_tokens": 100,
        "output_tokens": 50,
        "total_tokens": 150,
        "status": "completed",
    }


def read_trace(run_id: str):

    for _ in range(15):
        try:
            run = client.read_run(run_id)

            if run.end_time is not None:
                return run

        except Exception:
            pass

        time.sleep(2)

    raise RuntimeError(
        "Completed trace was not found in LangSmith"
    )


def main():

    print("=" * 60)
    print("LANGSMITH TRACE SECURITY VERIFICATION")
    print("=" * 60)

    payload = {
        "test_id": str(uuid4()),
        "agent": "billing",
        "order_id": "ORD-12345",
        "email": FAKE_EMAIL,
        "phone": FAKE_PHONE,
        "api_key": FAKE_API_KEY,
        "password": FAKE_PASSWORD,
        "approval_token": FAKE_TOKEN,
        "message": (
            f"Customer: {FAKE_EMAIL}, "
            f"phone: {FAKE_PHONE}, "
            f"API key: {FAKE_API_KEY}"
        ),
    }

    with secure_tracing_context("security-test"):
        result = security_probe(payload)

    run_id = result["run_id"]

    if hasattr(client, "flush"):
        client.flush()

    run = read_trace(run_id)

    trace_data = {
        "inputs": run.inputs,
        "outputs": run.outputs,
        "extra": run.extra,
        "error": run.error,
    }

    serialized_trace = json.dumps(
        trace_data,
        ensure_ascii=False,
        default=str,
    )

    checks = {
        "Email protected":
            FAKE_EMAIL not in serialized_trace,

        "Phone protected":
            FAKE_PHONE not in serialized_trace,

        "API key protected":
            FAKE_API_KEY not in serialized_trace,

        "Password protected":
            FAKE_PASSWORD not in serialized_trace,

        "Approval token protected":
            FAKE_TOKEN not in serialized_trace,

        "Order ID preserved":
            "ORD-12345" in serialized_trace,

        "Payment ID preserved":
            "PAY-12345" in serialized_trace,

        "Agent name preserved":
            "billing" in serialized_trace,

        "Token metrics preserved":
            (run.outputs or {}).get("total_tokens") == 150,

        "Workflow status preserved":
            (run.outputs or {}).get("status") == "completed",

        "Trace completed":
            run.end_time is not None,

        "Trace has no errors":
            run.error is None,
    }

    passed = 0

    for name, success in checks.items():

        print(
            f"{'PASS' if success else 'FAIL'}: {name}"
        )

        passed += int(success)

    print("-" * 60)
    print(f"Trace ID: {run_id}")
    print(f"Total: {passed}/{len(checks)}")

    if passed != len(checks):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
