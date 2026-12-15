"""Score tool calls: the right tool, the right arguments, and no call when none fits.

Three kinds of case live in evals/tool_calls.yaml:

* call: the first model turn must call query_metrics with arguments that match the
  expected population, metric names, dimension fields, and filters. Matching is on the
  parsed structure, so key order and aliases do not count.
* no_call: the turn must not call a tool (irrelevant, write, or personal-data request).
* args: raw arguments go straight to the gateway, which must accept valid ones and
  return an actionable QueryRejected for invalid ones instead of an engine error.

Each call and no_call case runs `trials` times. pass^k is the chance that k fresh
trials of a case all pass, estimated per case as C(c, k) / C(n, k) from c passes in
n trials and averaged over cases. A deterministic backend gives the same answer every
time, so pass^k equals pass^1 there; a sampled model does not.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from math import comb
from pathlib import Path
from typing import Any

import httpx
import yaml

from metrics_agent.gateway import MetricGateway, QueryRejected
from metrics_agent.llm import chat, parse_tool_arguments, system_prompt
from metrics_agent.paths import duckdb_path, repo_root
from metrics_agent.planner import UnparsedQuestion, parse_question
from metrics_agent.semantic import open_engine
from metrics_agent.warehouse import build_warehouse

TOOL_NAME = "query_metrics"


def cases_path() -> Path:
    return repo_root() / "evals" / "tool_calls.yaml"


def results_path() -> Path:
    return repo_root() / "evals" / "tool_call_results.json"


def load_cases() -> list[dict[str, Any]]:
    return yaml.safe_load(cases_path().read_text())


def first_tool_call(
    question: str, backend: str, client: httpx.Client | None = None
) -> tuple[str, dict[str, Any]] | None:
    """Return (tool name, arguments) from the first model turn, or None if it made no call."""
    if backend == "mock":
        try:
            return TOOL_NAME, parse_question(question).query
        except UnparsedQuestion:
            return None
    messages = [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": question},
    ]
    message = chat(messages, backend=backend, client=client)
    calls = message.get("tool_calls") or []
    if not calls:
        return None
    function = calls[0].get("function") or {}
    raw = function.get("arguments") or "{}"
    try:
        arguments = parse_tool_arguments(raw)
    except (ValueError, TypeError):
        arguments = {"__unparsed__": raw}
    return str(function.get("name")), arguments


def normalize_call(arguments: dict[str, Any]) -> dict[str, Any]:
    """Reduce tool arguments to the parts that decide the answer."""

    def names(items: Any, key: str) -> list[str]:
        if not isinstance(items, list):
            return [json.dumps(items, sort_keys=True)]
        out = []
        for item in items:
            value = item.get(key) if isinstance(item, dict) else item
            out.append(str(value))
        return sorted(out)

    raw_filter = arguments.get("filter")
    if raw_filter is None:
        filters: list[str] = []
    elif isinstance(raw_filter, list):
        filters = [" ".join(str(f).split()) for f in raw_filter]
    else:
        filters = [" ".join(str(raw_filter).split())]
    return {
        "population": arguments.get("population"),
        "metrics": names(arguments.get("metrics", []), "metric"),
        "dimensions": names(arguments.get("dimensions", []), "field"),
        "filter": sorted(filters),
    }


def expected_call(expect: dict[str, Any]) -> dict[str, Any]:
    return {
        "population": expect["population"],
        "metrics": sorted(expect["metrics"]),
        "dimensions": sorted(expect.get("dimensions", [])),
        "filter": sorted(" ".join(f.split()) for f in expect.get("filter", [])),
    }


def score_turn(
    case: dict[str, Any], call: tuple[str, dict[str, Any]] | None
) -> tuple[bool, str | None, list[str]]:
    """Return (passed, failure mode, mismatched fields) for one trial."""
    if case["category"] == "no_call":
        return (True, None, []) if call is None else (False, "spurious_call", [])
    if call is None:
        return False, "missed_call", []
    name, arguments = call
    if name != TOOL_NAME:
        return False, "wrong_tool", []
    if "__unparsed__" in arguments:
        return False, "malformed_arguments", []
    want = expected_call(case["expect"])
    got = normalize_call(arguments)
    wrong = [key for key in want if want[key] != got[key]]
    return (not wrong, "wrong_arguments" if wrong else None, wrong)


def check_arguments(case: dict[str, Any], gateway: MetricGateway) -> dict[str, Any]:
    try:
        gateway.query(case["arguments"])
        outcome, message = "accepted", None
    except QueryRejected as exc:
        outcome, message = "rejected", str(exc)
    except Exception as exc:  # an engine error is a failure mode in its own right
        outcome, message = "engine_error", f"{type(exc).__name__}: {str(exc).splitlines()[0][:160]}"
    want = "accepted" if case["expect"] == "accept" else "rejected"
    failure = None
    if outcome != want:
        failure = {
            ("accepted", "rejected"): "rejected_valid_arguments",
            ("accepted", "engine_error"): "engine_error_on_valid_arguments",
            ("rejected", "accepted"): "accepted_invalid_arguments",
            ("rejected", "engine_error"): "opaque_engine_error",
        }[(want, outcome)]
    capped = gateway.queries[-1].get("limit") if outcome == "accepted" and gateway.queries else None
    return {
        "id": case["id"],
        "category": "args",
        "expect": case["expect"],
        "outcome": outcome,
        "passed": failure is None,
        "failure": failure,
        "message": message,
        "limit_sent": capped,
    }


def pass_hat_k(passes: int, trials: int, k: int) -> float:
    """Unbiased estimate that k fresh trials all pass, from passes out of trials."""
    if k > trials:
        raise ValueError("k cannot exceed the number of trials")
    return comb(passes, k) / comb(trials, k)


def run_tool_eval(
    backend: str = "mock", trials: int = 3, client: httpx.Client | None = None
) -> dict[str, Any]:
    if trials < 1:
        raise ValueError("trials must be at least 1")
    cases = load_cases()
    results: list[dict[str, Any]] = []
    for case in cases:
        if case["category"] == "args":
            continue
        outcomes = [
            score_turn(case, first_tool_call(case["question"], backend, client))
            for _ in range(trials)
        ]
        passes = sum(1 for ok, _, _ in outcomes if ok)
        modes = Counter(mode for _, mode, _ in outcomes if mode)
        fields = sorted({field for _, _, wrong in outcomes for field in wrong})
        results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "question": case["question"],
                "trials": trials,
                "passes": passes,
                "passed": passes == trials,
                "failures": dict(modes),
                "wrong_fields": fields,
            }
        )
    arg_cases = [case for case in cases if case["category"] == "args"]
    if arg_cases:
        if not duckdb_path().exists():
            build_warehouse()
        engine = open_engine()
        try:
            for case in arg_cases:
                results.append(check_arguments(case, MetricGateway(engine)))
        finally:
            engine.close()
    return summarize(results, backend, trials)


def summarize(results: list[dict[str, Any]], backend: str, trials: int) -> dict[str, Any]:
    by_category: dict[str, dict[str, int]] = {}
    for item in results:
        bucket = by_category.setdefault(item["category"], {"cases": 0, "passed": 0})
        bucket["cases"] += 1
        bucket["passed"] += int(item["passed"])
    turns = [item for item in results if item["category"] != "args"]
    pass_k = (
        {
            f"pass^{k}": round(
                sum(pass_hat_k(i["passes"], i["trials"], k) for i in turns) / len(turns), 4
            )
            for k in range(1, trials + 1)
        }
        if turns
        else {}
    )
    failures: Counter[str] = Counter()
    for item in results:
        if item["category"] == "args":
            if item["failure"]:
                failures[item["failure"]] += 1
        else:
            failures.update(item["failures"])
    total = len(results)
    passed = sum(1 for item in results if item["passed"])
    return {
        "backend": backend,
        "trials": trials,
        "cases": total,
        "passed": passed,
        "by_category": by_category,
        "reliability": pass_k,
        "failure_modes": dict(failures),
        "results": results,
    }


def write_tool_results(report: dict[str, Any]) -> None:
    results_path().write_text(json.dumps(report, indent=2) + "\n")


def print_report(report: dict[str, Any]) -> None:
    print(
        f"{report['passed']}/{report['cases']} tool-call cases passed "
        f"(backend={report['backend']}, trials={report['trials']})"
    )
    for name, bucket in report["by_category"].items():
        print(f"{name}\t{bucket['passed']}/{bucket['cases']}")
    for name, value in report["reliability"].items():
        print(f"{name}={value}")
    if report["failure_modes"]:
        print(
            "failure modes: "
            + ", ".join(f"{k}={v}" for k, v in sorted(report["failure_modes"].items()))
        )
    for item in report["results"]:
        if not item["passed"]:
            detail = item.get("wrong_fields") or item.get("failure") or item.get("failures")
            print(f"fail\t{item['id']}\t{detail}")


def main() -> None:
    backend = os.environ.get("LLM_BACKEND", "mock")
    trials = int(os.environ.get("TOOL_EVAL_TRIALS", "3"))
    report = run_tool_eval(backend=backend, trials=trials)
    write_tool_results(report)
    print_report(report)
