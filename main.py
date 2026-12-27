
import argparse
import asyncio
import os

from typing import Any
from uuid import uuid4

from dotenv import load_dotenv

load_dotenv()

from hitl import (
    HumanDecision,
    RefundApprovalRequest,
)

from mcp_client import EcommerceMCPClient
from security.output_guardrail import redact_pii


EXIT_COMMANDS = {
    "exit",
    "quit",
    "q",
    "вихід",
}

AGENT_NAMES = {
    "orders": "Orders Agent",
    "billing": "Billing Agent",
    "tech": "Technical Support Agent",
}


def print_banner(
    framework: str,
    thread_id: str,
) -> None:
    """Display application information."""

    tracing_enabled = (
        os.getenv(
            "LANGSMITH_TRACING",
            "false",
        ).lower() == "true"
    )

    print("\n" + "=" * 65)
    print("E-COMMERCE CUSTOMER SUPPORT MAS")
    print("=" * 65)

    print(f"Framework: {framework}")
    print(f"Thread ID: {thread_id}")
    print("MCP Server: Connected")
    print("Security Guardrails: Enabled")
    print("Refund Authorization: Enabled")
    print("Human-in-the-Loop: Enabled")

    print(
        "LangSmith Tracing: "
        f"{'Enabled' if tracing_enabled else 'Disabled'}"
    )

    print("Refund Mode: Simulation")
    print("-" * 65)
    print("Type 'exit' to finish the session.")
    print("=" * 65)


async def create_workflow(
    framework: str,
):
    """Initialize the selected MAS framework."""

    mcp_client = EcommerceMCPClient()

    await mcp_client.initialize()

    if framework == "langgraph":

        from langchain_openai import ChatOpenAI

        from workflows.langgraph_workflow import (
            EcommerceSupportWorkflow,
        )

        llm = ChatOpenAI(
            model=os.getenv(
                "OPENAI_MODEL",
                "gpt-4.1-mini",
            ),
            temperature=0,
        )

        return EcommerceSupportWorkflow(
            llm=llm,
            mcp_client=mcp_client,
        )

    if framework == "crewai":

        from crewai_mas.workflow import (
            CrewAIWorkflow,
        )

        return CrewAIWorkflow(
            mcp_client=mcp_client,
        )

    raise ValueError("Unsupported framework")


async def execute_workflow(
    workflow,
    framework: str,
    user_input: str,
    thread_id: str,
) -> dict[str, Any]:
    """Execute a customer request."""

    if framework == "langgraph":

        return await workflow.run(
            user_input=user_input,
            thread_id=thread_id,
        )

    return await workflow.arun(
        user_input=user_input,
        thread_id=thread_id,
    )


async def resume_workflow(
    workflow,
    framework: str,
    thread_id: str,
    decision: HumanDecision,
) -> dict[str, Any]:
    """Resume workflow after operator approval."""

    if framework == "langgraph":

        return await workflow.resume(
            thread_id=thread_id,
            decision=decision,
        )

    return await workflow.aresume(
        thread_id=thread_id,
        decision=decision,
    )


def print_tool_results(
    result: dict[str, Any],
) -> None:
    """Display safe MCP execution summaries."""

    tool_results = result.get(
        "tool_results",
        [],
    )

    if not tool_results:
        return

    print("\nMCP Tool Execution:")

    for index, record in enumerate(
        tool_results,
        start=1,
    ):

        agent = record.get(
            "agent",
            "unknown",
        )

        tool = record.get(
            "tool",
            "unknown",
        )

        tool_result = record.get("result")

        error = (
            tool_result.get("error")
            if isinstance(tool_result, dict)
            else None
        )

        if error == "APPROVAL_REQUIRED":
            status = "WAITING FOR APPROVAL"

        elif error:
            status = f"BLOCKED/FAILED: {error}"

        else:
            status = "SUCCESS"

        print(
            redact_pii(
                f"  {index}. {agent} -> "
                f"{tool} [{status}]"
            )
        )


def print_response(
    result: dict[str, Any],
    verbose: bool = False,
) -> None:
    """Display sanitized agent response."""

    selected_agent = result.get(
        "selected_agent"
    )

    agent_name = AGENT_NAMES.get(
        selected_agent,
        "Customer Support",
    )

    response = redact_pii(
        result.get("response") or ""
    )

    print(f"\n{agent_name}:")
    print(response)

    if result.get("error"):

        print(
            "\nSecurity/Workflow Error: "
            f"{redact_pii(str(result['error']))}"
        )

    if verbose:

        print("\nWorkflow State:")

        print(
            "  Selected agent: "
            f"{selected_agent}"
        )

        print(
            "  Order ID: "
            f"{result.get('order_id')}"
        )

        print(
            "  Payment ID: "
            f"{result.get('payment_id')}"
        )

        print(
            "  Refund status: "
            f"{result.get('refund_status')}"
        )

        print_tool_results(result)


def request_operator_decision(
    request: RefundApprovalRequest,
) -> HumanDecision:
    """Collect a simulated operator decision."""

    print("\n" + "=" * 65)
    print("HUMAN APPROVAL REQUIRED")
    print("=" * 65)

    print("Operation: process_refund")
    print(f"Request ID: {request.request_id}")
    print(f"Order ID: {request.order_id}")
    print(f"Payment ID: {request.payment_id}")

    print(
        f"Amount: {request.amount:.2f} "
        f"{request.currency}"
    )

    print(
        f"Reason: {redact_pii(request.reason)}"
    )

    print("Mode: Simulation")

    print("-" * 65)
    print("SIMULATED OPERATOR INTERFACE")
    print("No real money will be transferred.")

    while True:

        decision = input(
            "Operator decision [approve/reject]: "
        ).strip().lower()

        if decision in {"approve", "reject"}:
            break

        print(
            "Invalid decision. "
            "Enter 'approve' or 'reject'."
        )

    return HumanDecision(
        request_id=request.request_id,
        decision=decision,
        operator_id="demo-operator",
        comment=(
            "Decision submitted through "
            "the simulated operator CLI."
        ),
    )


def print_refund_summary(
    result: dict[str, Any],
) -> None:
    """Display the final refund outcome."""

    status = result.get("refund_status")

    print("\n" + "-" * 65)
    print("REFUND RESULT")
    print("-" * 65)

    print(f"Status: {status}")

    print(
        "Human approved: "
        f"{result.get('human_approved')}"
    )

    if status == "completed":

        refund = result.get(
            "refund_result"
        ) or {}

        print(
            f"Refund ID: "
            f"{refund.get('refund_id')}"
        )

        print(
            f"Order ID: "
            f"{refund.get('order_id')}"
        )

        print(
            f"Amount: "
            f"{refund.get('amount')} "
            f"{refund.get('currency')}"
        )

        print("Mode: Simulation")

    elif status == "rejected":

        print(
            "Refund rejected by operator."
        )

        print("No refund was executed.")

    elif status == "failed":

        print(
            "Refund execution could not "
            "be confirmed."
        )

    print("-" * 65)


async def run_session(
    framework: str,
    verbose: bool = False,
) -> None:
    """Run an interactive support session."""

    thread_id = f"demo-{uuid4()}"

    workflow = await create_workflow(
        framework
    )

    print_banner(
        framework=framework,
        thread_id=thread_id,
    )

    while True:

        user_input = input(
            "\nCustomer: "
        ).strip()

        if user_input.lower() in EXIT_COMMANDS:
            break

        if not user_input:

            print(
                "Please enter your request."
            )

            continue

        result = await execute_workflow(
            workflow=workflow,
            framework=framework,
            user_input=user_input,
            thread_id=thread_id,
        )

        print_response(
            result,
            verbose=verbose,
        )

        if result.get("refund_status") == "pending":

            request = RefundApprovalRequest.model_validate(
                result.get("approval_request")
            )

            decision = request_operator_decision(
                request
            )

            result = await resume_workflow(
                workflow=workflow,
                framework=framework,
                thread_id=thread_id,
                decision=decision,
            )

            print_response(
                result,
                verbose=verbose,
            )

            print_refund_summary(result)

    print("\n" + "=" * 65)
    print("Session completed.")
    print("=" * 65)


def parse_args():

    parser = argparse.ArgumentParser(
        description=(
            "Interactive E-commerce "
            "Customer Support MAS"
        )
    )

    parser.add_argument(
        "--framework",
        choices=["langgraph", "crewai"],
        default="langgraph",
        help="Select the MAS framework.",
    )

    parser.add_argument(
        "--verbose",
        action="store_true",
        help=(
            "Display workflow state "
            "and MCP tool execution."
        ),
    )

    return parser.parse_args()


def main() -> None:

    args = parse_args()

    try:

        asyncio.run(
            run_session(
                framework=args.framework,
                verbose=args.verbose,
            )
        )

    except (KeyboardInterrupt, EOFError):

        print("\nSession terminated.")

    except Exception as error:

        print(
            "\nApplication error: "
            f"{type(error).__name__}"
        )

        raise SystemExit(1) from None

    finally:

        from langchain_core.tracers.langchain import (
            wait_for_all_tracers,
        )

        from tracing import (
            get_secure_langsmith_client,
        )

        wait_for_all_tracers()

        client = get_secure_langsmith_client()

        if hasattr(client, "flush"):
            client.flush()


if __name__ == "__main__":
    main()

