"""Compare agent answers with ground-truth SQL over the warehouse.

The SQL in evals/questions.yaml is the specification of each metric. The agent
never sees it. Accuracy is the share of questions whose SLayer rows match.
"""

from __future__ import annotations

import json
from typing import Any

import duckdb
import yaml

from metrics_agent.agent import answer_question
from metrics_agent.paths import duckdb_path, eval_questions_path, eval_results_path
from metrics_agent.semantic import open_engine
from metrics_agent.values import plain
from metrics_agent.warehouse import build_warehouse

MONEY_TOLERANCE = 0.02


def load_questions() -> list[dict[str, Any]]:
    return yaml.safe_load(eval_questions_path().read_text())


def expected_rows(question: dict[str, Any]) -> list[dict]:
    connection = duckdb.connect(str(duckdb_path()), read_only=True)
    try:
        cursor = connection.execute(question["sql"])
        fetched = cursor.fetchall()
    finally:
        connection.close()
    if question["shape"] == "scalar":
        value = plain(fetched[0][0]) if fetched else None
        return [{"dim": None, "value": value}]
    rows = [{"dim": plain(row[0]), "value": plain(row[1])} for row in fetched]
    # The ground-truth SQL has no ORDER BY; sort so evals/results.json is the same every run.
    return sorted(rows, key=_sort_key)


def rows_match(expected: list[dict], actual: list[dict], kind: str) -> bool:
    if len(expected) != len(actual):
        return False
    left = sorted(expected, key=_sort_key)
    right = sorted(actual, key=_sort_key)
    for one, other in zip(left, right, strict=True):
        if str(one["dim"]) != str(other["dim"]):
            return False
        if not values_match(one["value"], other["value"], kind):
            return False
    return True


def values_match(expected: float | str | None, actual: float | str | None, kind: str) -> bool:
    if expected is None or actual is None:
        return expected is None and actual is None
    if kind == "count":
        return int(expected) == int(round(float(actual)))
    return abs(float(expected) - float(actual)) <= MONEY_TOLERANCE


def run_eval(backend: str = "mock") -> dict[str, Any]:
    if not duckdb_path().exists():
        build_warehouse()
    questions = load_questions()
    expected = {question["id"]: expected_rows(question) for question in questions}
    engine = open_engine()
    results = []
    try:
        for question in questions:
            answer = answer_question(question["question"], engine=engine, backend=backend)
            passed = answer.error is None and rows_match(
                expected[question["id"]], answer.rows, question["kind"]
            )
            results.append(
                {
                    "id": question["id"],
                    "question": question["question"],
                    "kind": question["kind"],
                    "passed": passed,
                    "expected": expected[question["id"]],
                    "actual": answer.rows,
                    "queries": answer.queries,
                    "error": answer.error,
                }
            )
    finally:
        engine.close()
    correct = sum(1 for item in results if item["passed"])
    total = len(results)
    return {
        "backend": backend,
        "questions": total,
        "correct": correct,
        "accuracy": correct / total if total else 0,
        "results": results,
    }


def write_results(report: dict[str, Any]) -> None:
    eval_results_path().write_text(json.dumps(report, indent=2) + "\n")


def _sort_key(row: dict) -> tuple:
    return (row["dim"] is None, str(row["dim"]))
