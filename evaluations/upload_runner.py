"""Measures how often the agent is right on three different files.

Each question has a reference query written by a person. The agent passes when
its own query result contains the same values and its text names the same winner.
A question that the file cannot answer passes when the agent does not return a
made-up result.

Run: python -m evaluations.upload_runner
It uses your Groq key, with about 2 to 3 AI requests per question.
"""

import asyncio
import json
import math
import sys
import time
from pathlib import Path

from backend.config import SAMPLE_DIR
from backend.dataset_agent import answer_question
from backend.datasets import create_dataset, delete_dataset
from backend.query import run_query

FOLDER = Path(__file__).parent
PAUSE = 8  # seconds between questions, for the per-minute limits of free Groq keys


def same(expected, actual) -> bool:
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        # The agent may round, or give a share as 0.35 instead of 35
        return any(
            math.isclose(expected, value, rel_tol=0.005, abs_tol=0.006)
            for value in (actual, actual * 100)
        )
    return str(expected).strip().lower() == str(actual).strip().lower()


def result_matches(expected: dict, results: list[dict]) -> bool:
    """True if one of the first rows of a result holds every expected value."""
    return any(
        all(any(same(value, cell) for cell in row.values()) for value in expected.values())
        for result in results
        for row in result["rows"][:12]
    )


async def main() -> int:
    questions = json.loads(
        (FOLDER / "datasets" / "upload_questions.json").read_text(encoding="utf-8")
    )
    datasets, report = {}, []

    try:
        for number, case in enumerate(questions):
            if case["file"] not in datasets:
                content = (SAMPLE_DIR / case["file"]).read_bytes()
                datasets[case["file"]] = create_dataset(case["file"], content, "evaluation")

            dataset = datasets[case["file"]]
            started = time.perf_counter()

            try:
                answer = await answer_question(dataset, case["question"], [])
                error = None
            except Exception as problem:
                answer, error = {"answer": "", "results": [], "check": None, "retry_count": 0}, str(problem)

            if error:
                passed = False
            elif case["answer_sql"] is None:
                passed = not any(result["rows"] for result in answer["results"])
            else:
                expected = run_query(dataset["id"], case["answer_sql"])["rows"][0]
                # The text must also name the right winner, not only the table
                named = all(
                    value.lower() in answer["answer"].lower()
                    for value in expected.values()
                    if isinstance(value, str)
                )
                passed = named and result_matches(expected, answer["results"])

            unmatched = (answer["check"] or {}).get("unmatched", [])
            report.append(
                {
                    "id": case["id"],
                    "passed": passed,
                    "error": error,
                    "numbers_not_found": unmatched,
                    "retries": answer["retry_count"],
                    "seconds": round(time.perf_counter() - started, 1),
                    "sql": [result["sql"] for result in answer["results"]],
                    "answer": answer["answer"],
                }
            )
            print(f"{'PASS' if passed else 'FAIL'}  {case['id']:<20} {error or ''}")

            if number < len(questions) - 1:
                await asyncio.sleep(PAUSE)
    finally:
        for dataset in datasets.values():
            delete_dataset(dataset["id"])

    passed = sum(item["passed"] for item in report)
    print(f"\n{passed} of {len(report)} passed")
    folder = FOLDER / "reports"
    folder.mkdir(exist_ok=True)
    path = folder / f"uploads_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(
        json.dumps({"passed": passed, "total": len(report), "results": report}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Report: {path}")
    return 0 if passed == len(report) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
