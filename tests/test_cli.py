import json

import pytest

from metrics_agent import cli
from metrics_agent.evaluate import _sort_key, expected_rows, load_questions


def test_ask_prints_the_rows_and_queries(warehouse, capsys, monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "mock")
    cli.main(["ask", "What", "is", "current", "MRR?"])
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["error"] is None
    assert len(payload["rows"]) == 1
    assert payload["queries"][0]["population"] == "fct_subscriptions"


def test_ask_exits_1_when_the_answer_has_an_error(warehouse, capsys, monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "no-such-backend")
    with pytest.raises(SystemExit) as stopped:
        cli.main(["ask", "What is current MRR?"])
    assert stopped.value.code == 1
    assert '"error": "unknown backend"' in capsys.readouterr().out


def test_ask_needs_a_question():
    with pytest.raises(SystemExit, match="usage"):
        cli.main(["ask"])


def test_ground_truth_rows_come_back_in_a_fixed_order(warehouse):
    for question in load_questions():
        rows = expected_rows(question)
        assert rows == sorted(rows, key=_sort_key), question["id"]
