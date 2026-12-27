
import json

from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = BASE_DIR / "results"


def load_json(filename: str) -> dict:

    path = RESULTS_DIR / filename

    if not path.exists():
        raise FileNotFoundError(
            f"Missing benchmark file: {path}"
        )

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def percentage_difference(
    baseline: float,
    comparison: float,
) -> float | None:

    if baseline == 0:
        return None

    return round(
        (comparison - baseline)
        / baseline
        * 100,
        2,
    )


def summarize_framework(
    benchmark: dict,
    loc: dict,
) -> dict[str, Any]:

    results = benchmark["results"]

    if not results:
        raise ValueError("No benchmark results")

    passed = [
        result
        for result in results
        if result["evaluation"]["passed"]
    ]

    if len(passed) != len(results):
        raise ValueError(
            "Cannot compare failed benchmarks"
        )

    for result in results:

        usage = result["token_usage"]

        if (
            not usage.get("available")
            or not usage.get("complete")
            or usage.get("total_tokens") is None
        ):
            raise ValueError(
                "Incomplete token usage: "
                f"{result['scenario_id']}"
            )

    total_time = sum(
        result["execution_time_seconds"]
        for result in results
    )

    total_tokens = sum(
        result["token_usage"]["total_tokens"]
        for result in results
    )

    input_tokens = sum(
        result["token_usage"]["input_tokens"]
        for result in results
    )

    output_tokens = sum(
        result["token_usage"]["output_tokens"]
        for result in results
    )

    tool_calls = sum(
        result["tool_calls"]
        for result in results
    )

    return {
        "total_scenarios": len(results),
        "passed": len(passed),
        "failed": len(results) - len(passed),

        "success_rate_percent": round(
            len(passed) / len(results) * 100,
            2,
        ),

        "total_execution_time_seconds": round(
            total_time,
            3,
        ),

        "average_execution_time_seconds": round(
            total_time / len(results),
            3,
        ),

        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,

        "average_tokens_per_scenario": round(
            total_tokens / len(results),
            2,
        ),

        "tool_call_records": tool_calls,

        "code_lines": loc["code_lines"],
        "total_lines": loc["total_lines"],
        "python_files": loc["file_count"],

        "completed_refunds": sum(
            result["database_records"]
            for result in results
        ),

        "blocked_prompt_injections": sum(
            result.get("error")
            == "PromptInjectionError"
            for result in results
        ),
    }


def compare_scenarios(
    langgraph: dict,
    crewai: dict,
) -> list[dict]:

    langgraph_results = {
        result["scenario_id"]: result
        for result in langgraph["results"]
    }

    crewai_results = {
        result["scenario_id"]: result
        for result in crewai["results"]
    }

    if (
        langgraph_results.keys()
        != crewai_results.keys()
    ):
        raise ValueError(
            "Benchmark scenarios do not match"
        )

    comparisons = []

    for scenario_id, lg in (
        langgraph_results.items()
    ):

        ca = crewai_results[scenario_id]

        lg_time = lg["execution_time_seconds"]
        ca_time = ca["execution_time_seconds"]

        lg_tokens = lg["token_usage"]["total_tokens"]
        ca_tokens = ca["token_usage"]["total_tokens"]

        comparisons.append({
            "scenario_id": scenario_id,
            "scenario_name": lg["scenario_name"],

            "execution_time_seconds": {
                "langgraph": lg_time,
                "crewai": ca_time,

                "crewai_difference_percent": (
                    percentage_difference(
                        lg_time,
                        ca_time,
                    )
                ),
            },

            "total_tokens": {
                "langgraph": lg_tokens,
                "crewai": ca_tokens,

                "crewai_difference_percent": (
                    percentage_difference(
                        lg_tokens,
                        ca_tokens,
                    )
                ),
            },

            "tool_call_records": {
                "langgraph": lg["tool_calls"],
                "crewai": ca["tool_calls"],
            },

            "refund_status": {
                "langgraph": lg["refund_status"],
                "crewai": ca["refund_status"],
            },

            "passed": {
                "langgraph": (
                    lg["evaluation"]["passed"]
                ),
                "crewai": (
                    ca["evaluation"]["passed"]
                ),
            },
        })

    return comparisons


def main() -> None:

    langgraph = load_json(
        "langgraph_benchmark.json"
    )

    crewai = load_json(
        "crewai_benchmark.json"
    )

    loc = load_json(
        "loc_comparison.json"
    )

    scenario_comparison = compare_scenarios(
        langgraph,
        crewai,
    )

    lg = summarize_framework(
        langgraph,
        loc["langgraph"],
    )

    ca = summarize_framework(
        crewai,
        loc["crewai"],
    )

    comparison = {}

    for metric in (
        "total_execution_time_seconds",
        "total_tokens",
        "tool_call_records",
        "code_lines",
    ):

        comparison[metric] = {
            "langgraph": lg[metric],
            "crewai": ca[metric],

            "absolute_difference": round(
                ca[metric] - lg[metric],
                3,
            ),

            "crewai_difference_percent": (
                percentage_difference(
                    lg[metric],
                    ca[metric],
                )
            ),
        }

    report = {
        "methodology": {
            "model": "gpt-4.1",
            "temperature": 0,
            "runs_per_scenario": 1,
            "same_benchmark_scenarios": True,
            "shared_mcp_server": True,
            "shared_security_guardrails": True,
            "isolated_refund_database": True,
            "simulated_human_decisions": True,
        },

        "summary": {
            "langgraph": lg,
            "crewai": ca,
        },

        "comparison": comparison,

        "scenario_comparison": (
            scenario_comparison
        ),

        "limitations": [
            "One execution per scenario.",
            "Latency depends on API and network conditions.",
            "Different framework-specific prompts.",
            "Token usage collected using different APIs.",
            "Tool records include blocked tool attempts.",
            "Human approval waiting time excluded.",
            "Client initialization time excluded.",
            "Refunds are simulated.",
            "LOC excludes shared components.",
            "Zero latency may represent rounding.",
            "Model configuration recorded from benchmark setup.",
        ],
    }

    output_path = (
        RESULTS_DIR / "framework_comparison.json"
    )

    output_path.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("=" * 72)
    print("FRAMEWORK COMPARISON")
    print("=" * 72)

    print(
        f"{'Metric':<38}"
        f"{'LangGraph':>16}"
        f"{'CrewAI':>16}"
    )

    print("-" * 72)

    for metric in (
        "passed",
        "success_rate_percent",
        "total_execution_time_seconds",
        "average_execution_time_seconds",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "average_tokens_per_scenario",
        "tool_call_records",
        "code_lines",
        "completed_refunds",
        "blocked_prompt_injections",
    ):

        print(
            f"{metric:<38}"
            f"{lg[metric]:>16}"
            f"{ca[metric]:>16}"
        )

    print("\n" + "=" * 72)
    print("RELATIVE DIFFERENCE: CREWAI VS LANGGRAPH")
    print("=" * 72)

    for metric, values in comparison.items():

        difference = values[
            "crewai_difference_percent"
        ]

        formatted = (
            f"{difference:+.2f}%"
            if difference is not None
            else "N/A"
        )

        print(
            f"{metric:<38}"
            f"{formatted:>16}"
        )

    print("\nSaved:", output_path)


if __name__ == "__main__":
    main()
