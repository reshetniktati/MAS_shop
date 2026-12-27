
from typing import Any

from langchain_core.callbacks import (
    UsageMetadataCallbackHandler,
)

from benchmarks.token_usage import (
    TokenUsageCollector,
)


def collect_langgraph_usage(
    callback: UsageMetadataCallbackHandler,
    collector: TokenUsageCollector,
) -> dict[str, Any]:

    for model_name, usage in (
        callback.usage_metadata.items()
    ):

        collector.add(
            source=f"langgraph.{model_name}",
            input_tokens=usage.get(
                "input_tokens"
            ),
            output_tokens=usage.get(
                "output_tokens"
            ),
            total_tokens=usage.get(
                "total_tokens"
            ),
        )

    return collector.to_dict()
