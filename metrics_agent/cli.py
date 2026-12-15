"""Command line: build, eval, serve."""

from __future__ import annotations

import json
import os
import sys

from metrics_agent.evaluate import run_eval, write_results
from metrics_agent.warehouse import build_warehouse, run_dbt_tests


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    command = args[0] if args else "serve"
    if command == "build":
        build_warehouse()
        return
    if command == "test-dbt":
        if not _warehouse_ready():
            build_warehouse()
        run_dbt_tests()
        return
    if command == "eval":
        backend = os.environ.get("LLM_BACKEND", "mock")
        report = run_eval(backend=backend)
        write_results(report)
        print(f"{report['correct']}/{report['questions']} correct")
        print(f"accuracy={report['accuracy']}")
        print(f"backend={report['backend']}")
        for item in report["results"]:
            mark = "pass" if item["passed"] else "fail"
            print(f"{mark}\t{item['id']}")
        return
    if command == "ask":
        if len(args) < 2:
            raise SystemExit('usage: metrics-agent ask "What is current MRR?"')
        _ask(" ".join(args[1:]))
        return
    if command == "tool-eval":
        from metrics_agent.tool_eval import main as tool_eval_main

        tool_eval_main()
        return
    if command == "serve":
        _serve()
        return
    if command == "demo":
        os.environ.setdefault("LLM_BACKEND", "mock")
        build_warehouse()
        _serve()
        return
    raise SystemExit("commands: build, test-dbt, eval, ask, tool-eval, serve, demo")


def _ask(question: str) -> None:
    """Answer one question the way the API does and print what it returns.

    Exits 1 when the answer carries an error, so a script can use it as a check.
    """
    from metrics_agent.agent import answer_question
    from metrics_agent.semantic import open_engine

    if not _warehouse_ready():
        build_warehouse()
    engine = open_engine()
    try:
        backend = os.environ.get("LLM_BACKEND", "mock")
        answer = answer_question(question, engine=engine, backend=backend)
    finally:
        engine.close()
    print(answer.openui)
    print(json.dumps({"rows": answer.rows, "queries": answer.queries, "error": answer.error}))
    if answer.error:
        raise SystemExit(1)


def _serve() -> None:
    import uvicorn

    from metrics_agent.app import app

    if not _warehouse_ready():
        build_warehouse()
    # The API has no authentication, so it listens on loopback unless HOST says otherwise.
    host = os.environ.get("HOST", "127.0.0.1")
    uvicorn.run(app, host=host, port=int(os.environ.get("PORT", "8000")))


def _warehouse_ready() -> bool:
    from metrics_agent.paths import duckdb_path

    return duckdb_path().exists()
