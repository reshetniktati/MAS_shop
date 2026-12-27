
from dotenv import load_dotenv

load_dotenv()

from langchain_core.tracers.langchain import (
    wait_for_all_tracers,
)

from langsmith.run_helpers import (
    get_current_run_tree,
)

from crewai_mas.tracing import (
    crewai_trace,
    check_langsmith_connection,
)


@crewai_trace(
    name="CrewAI Tracing Test",
    run_type="chain",
)
def test_trace(
    user_input: str,
) -> dict:

    run = get_current_run_tree()

    if run is None:
        raise RuntimeError(
            "LangSmith tracing is not enabled"
        )

    return {
        "framework": "crewai",
        "response": "Tracing works",
        "status": "success",
        "run_id": str(run.id),
        "trace_id": str(run.trace_id),
    }


def main() -> None:

    print("Checking LangSmith connection...")

    assert check_langsmith_connection()

    print("LangSmith authentication successful")

    result = test_trace(
        "Check CrewAI tracing"
    )

    print("\nTrace result:")

    for key, value in result.items():
        print(f"  {key}: {value}")

    wait_for_all_tracers()

    print("\nTrace submission finished")


if __name__ == "__main__":
    main()
