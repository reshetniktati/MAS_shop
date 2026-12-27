
import os

from langsmith import traceable

from tracing import (
    get_secure_langsmith_client,
    check_langsmith_connection,
)

from security.trace_guardrail import (
    sanitize_trace_data,
)


def crewai_trace(
    name: str,
    run_type: str = "chain",
):
    """Configure secure CrewAI tracing."""

    return traceable(
        name=name,
        run_type=run_type,
        client=get_secure_langsmith_client(),
        project_name=os.getenv(
            "LANGSMITH_PROJECT",
            "ecommerce-support-mas",
        ),
        tags=[
            "crewai",
            "ecommerce-support",
        ],
        metadata={
            "framework": "crewai",
        },
        process_inputs=sanitize_trace_data,
        process_outputs=sanitize_trace_data,
    )
