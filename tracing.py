
import os

from functools import lru_cache

from langsmith import Client, tracing_context

from security.trace_guardrail import (
    sanitize_trace_data,
)


@lru_cache(maxsize=1)
def get_secure_langsmith_client() -> Client:
    """Create a shared LangSmith client with data sanitization."""

    return Client(
        hide_inputs=sanitize_trace_data,
        hide_outputs=sanitize_trace_data,
        hide_metadata=sanitize_trace_data,
    )


def secure_tracing_context(
    framework: str,
):
    """Configure secure tracing for a framework."""

    return tracing_context(
        client=get_secure_langsmith_client(),
        project_name=os.getenv(
            "LANGSMITH_PROJECT",
            "ecommerce-support-mas",
        ),
        tags=[
            framework,
            "ecommerce-support",
        ],
        metadata={
            "framework": framework,
        },
    )


def check_langsmith_connection() -> bool:
    """Verify LangSmith authentication."""

    client = get_secure_langsmith_client()

    next(
        iter(client.list_projects(limit=1)),
        None,
    )

    return True
