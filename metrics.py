
import ast
import json

from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"


FRAMEWORK_DIRECTORIES = {
    "langgraph": [
        BASE_DIR / "agents",
        BASE_DIR / "workflows",
    ],
    "crewai": [
        BASE_DIR / "crewai_mas",
    ],
}


def count_file_lines(
    file_path: Path,
) -> dict[str, int]:

    source = file_path.read_text(
        encoding="utf-8"
    )

    lines = source.splitlines()

    tree = ast.parse(source)

    docstring_lines = set()

    for node in ast.walk(tree):

        if isinstance(
            node,
            (
                ast.Module,
                ast.ClassDef,
                ast.FunctionDef,
                ast.AsyncFunctionDef,
            ),
        ):

            if not node.body:
                continue

            first = node.body[0]

            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):

                docstring_lines.update(
                    range(
                        first.lineno,
                        first.end_lineno + 1,
                    )
                )

    blank_lines = 0
    comment_lines = 0
    documentation_lines = 0
    code_lines = 0

    for number, line in enumerate(
        lines,
        start=1,
    ):

        stripped = line.strip()

        if not stripped:

            blank_lines += 1

        elif number in docstring_lines:

            documentation_lines += 1

        elif stripped.startswith("#"):

            comment_lines += 1

        else:

            code_lines += 1

    return {
        "total_lines": len(lines),
        "code_lines": code_lines,
        "blank_lines": blank_lines,
        "comment_lines": comment_lines,
        "documentation_lines": documentation_lines,
    }


def collect_framework_metrics(
    directories: list[Path],
) -> dict[str, Any]:

    totals = {
        "total_lines": 0,
        "code_lines": 0,
        "blank_lines": 0,
        "comment_lines": 0,
        "documentation_lines": 0,
    }

    files = []

    for directory in directories:

        for file_path in sorted(
            directory.rglob("*.py")
        ):

            if file_path.name in {
                "__init__.py",
                "prompts.py",
            }:
                continue

            metrics = count_file_lines(
                file_path
            )

            files.append({
                "file": str(
                    file_path.relative_to(BASE_DIR)
                ),
                **metrics,
            })

            for key in totals:

                totals[key] += metrics[key]

    return {
        "file_count": len(files),
        **totals,
        "files": files,
    }


def main() -> None:

    RESULTS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    results = {}

    for framework, directories in (
        FRAMEWORK_DIRECTORIES.items()
    ):

        metrics = collect_framework_metrics(
            directories
        )

        results[framework] = metrics

        print("\n" + "=" * 60)
        print(framework.upper())
        print("=" * 60)

        for file in metrics["files"]:

            print(
                f"{file['file']:<40}"
                f"{file['code_lines']:>6}"
            )

        print("-" * 60)

        print(
            "Python files:",
            metrics["file_count"],
        )

        print(
            "Total lines:",
            metrics["total_lines"],
        )

        print(
            "Code lines:",
            metrics["code_lines"],
        )

        print(
            "Blank lines:",
            metrics["blank_lines"],
        )

        print(
            "Comment lines:",
            metrics["comment_lines"],
        )

        print(
            "Documentation lines:",
            metrics["documentation_lines"],
        )

    langgraph_loc = results[
        "langgraph"
    ]["code_lines"]

    crewai_loc = results[
        "crewai"
    ]["code_lines"]

    results["comparison"] = {
        "langgraph_loc": langgraph_loc,
        "crewai_loc": crewai_loc,
        "difference": crewai_loc - langgraph_loc,
    }

    print("\n" + "=" * 60)
    print("FRAMEWORK COMPARISON")
    print("=" * 60)

    print("LangGraph LOC:", langgraph_loc)
    print("CrewAI LOC:", crewai_loc)

    if langgraph_loc:

        difference_percent = (
            (crewai_loc - langgraph_loc)
            / langgraph_loc
            * 100
        )

        results["comparison"][
            "difference_percent"
        ] = round(difference_percent, 2)

        print(
            "CrewAI LOC difference:",
            f"{difference_percent:+.2f}%",
        )

    output_path = (
        RESULTS_DIR / "loc_comparison.json"
    )

    output_path.write_text(
        json.dumps(
            results,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("\nSaved:", output_path)


if __name__ == "__main__":
    main()
