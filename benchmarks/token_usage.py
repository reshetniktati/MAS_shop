
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TokenUsageCollector:

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0

    successful_requests: int = 0
    usage_records: int = 0
    missing_records: int = 0

    records: list[dict[str, Any]] = field(
        default_factory=list
    )

    def add(
        self,
        source: str,
        input_tokens: int | None,
        output_tokens: int | None,
        total_tokens: int | None,
        successful_requests: int = 0,
    ) -> None:

        if (
            input_tokens is None
            or output_tokens is None
        ):

            self.missing_records += 1

            self.records.append({
                "source": source,
                "available": False,
            })

            return

        if total_tokens is None:

            total_tokens = (
                input_tokens + output_tokens
            )

        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.total_tokens += total_tokens

        self.successful_requests += (
            successful_requests
        )

        self.usage_records += 1

        self.records.append({
            "source": source,
            "available": True,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
            "successful_requests": (
                successful_requests
            ),
        })

    def to_dict(self) -> dict[str, Any]:

        available = self.usage_records > 0

        return {
            "available": available,
            "complete": (
                available
                and self.missing_records == 0
            ),
            "input_tokens": (
                self.input_tokens
                if available
                else None
            ),
            "output_tokens": (
                self.output_tokens
                if available
                else None
            ),
            "total_tokens": (
                self.total_tokens
                if available
                else None
            ),
            "successful_requests": (
                self.successful_requests
            ),
            "usage_records": self.usage_records,
            "missing_records": self.missing_records,
            "records": self.records,
        }


ACTIVE_COLLECTOR: ContextVar[
    TokenUsageCollector | None
] = ContextVar(
    "active_token_collector",
    default=None,
)


def record_crewai_usage(
    source: str,
    usage: Any,
) -> None:

    collector = ACTIVE_COLLECTOR.get()

    if collector is None:
        return

    if usage is None:

        collector.add(
            source=source,
            input_tokens=None,
            output_tokens=None,
            total_tokens=None,
        )

        return

    collector.add(
        source=source,
        input_tokens=getattr(
            usage,
            "prompt_tokens",
            None,
        ),
        output_tokens=getattr(
            usage,
            "completion_tokens",
            None,
        ),
        total_tokens=getattr(
            usage,
            "total_tokens",
            None,
        ),
        successful_requests=getattr(
            usage,
            "successful_requests",
            0,
        ) or 0,
    )
