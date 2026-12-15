import json
import subprocess

from metrics_agent.evaluate import run_eval
from metrics_agent.paths import eval_results_path, repo_root


def test_eval_accuracy(warehouse):
    report = run_eval(backend="mock")
    assert report["questions"] == 20
    missed = [item["id"] for item in report["results"] if not item["passed"]]
    assert missed == []
    assert report["correct"] == 20
    assert report["accuracy"] == 1
    committed = json.loads(eval_results_path().read_text())
    assert committed["correct"] == report["correct"]
    assert committed["accuracy"] == report["accuracy"]
    assert [item["id"] for item in committed["results"]] == [
        item["id"] for item in report["results"]
    ]
    for fresh, stored in zip(report["results"], committed["results"], strict=True):
        assert fresh["passed"] is True
        assert stored["passed"] is True
        assert fresh["actual"] == stored["actual"]


def test_openui_parses_with_the_library(engine):
    from metrics_agent.agent import answer_question

    answer = answer_question(
        "What is completed revenue by customer segment?",
        engine=engine,
        backend="mock",
    )
    script = repo_root() / "web" / "scripts" / "check-openui.mjs"
    node_modules = repo_root() / "web" / "node_modules"
    if not node_modules.is_dir():
        import pytest

        pytest.skip("web dependencies are not installed")
    completed = subprocess.run(
        ["node", str(script)],
        input=answer.openui,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr + "\n" + answer.openui
