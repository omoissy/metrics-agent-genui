import json

import httpx
import pytest

from metrics_agent import tool_eval
from metrics_agent.gateway import (
    MetricGateway,
    QueryRejected,
    assert_known_references,
    assert_slayer_query,
)
from metrics_agent.catalog import semantic_names
from metrics_agent.planner import UnparsedQuestion, parse_question
from metrics_agent.tool_eval import first_tool_call, pass_hat_k, run_tool_eval, score_turn

CALL_CASE = {
    "id": "c",
    "category": "call",
    "question": "What is MRR by plan?",
    "expect": {
        "population": "fct_subscriptions",
        "metrics": ["fct_subscriptions.mrr"],
        "dimensions": ["fct_subscriptions.plan"],
    },
}
NO_CALL_CASE = {"id": "n", "category": "no_call", "question": "Write a haiku."}
GOOD_ARGS = {
    "population": "fct_subscriptions",
    "dimensions": [{"field": "fct_subscriptions.plan", "alias": "dim"}],
    "metrics": [{"alias": "value", "metric": "fct_subscriptions.mrr"}],
}


class StubEngine:
    def __init__(self):
        self.calls = 0

    def execute_sync(self, *, query, dry_run=False):
        self.calls += 1
        raise AssertionError("the engine must not be reached")


def _client(messages):
    """An OpenAI-compatible server that replays one assistant message per request."""
    replies = iter(messages)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": next(replies)}]})

    return httpx.Client(transport=httpx.MockTransport(handler))


def _tool_message(arguments, name="query_metrics"):
    raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"id": "1", "function": {"name": name, "arguments": raw}}],
    }


def test_pass_hat_k_matches_the_combinatorial_estimate():
    assert pass_hat_k(3, 3, 3) == 1
    assert pass_hat_k(2, 3, 1) == pytest.approx(2 / 3)
    assert pass_hat_k(2, 3, 2) == pytest.approx(1 / 3)
    assert pass_hat_k(2, 3, 3) == 0
    assert pass_hat_k(0, 4, 1) == 0
    with pytest.raises(ValueError):
        pass_hat_k(1, 2, 3)


def test_argument_match_ignores_aliases_order_and_filter_shape():
    assert score_turn(CALL_CASE, ("query_metrics", GOOD_ARGS)) == (True, None, [])
    case = {
        "category": "call",
        "expect": {
            "population": "fct_orders",
            "metrics": ["fct_orders.revenue"],
            "filter": ["fct_orders.order_date in '2025'"],
        },
    }
    one = {
        "population": "fct_orders",
        "metrics": ["fct_orders.revenue"],
        "filter": "fct_orders.order_date  in '2025'",
    }
    assert score_turn(case, ("query_metrics", one))[0]


def test_each_failure_mode_is_named():
    assert score_turn(CALL_CASE, None) == (False, "missed_call", [])
    assert score_turn(CALL_CASE, ("run_sql", GOOD_ARGS)) == (False, "wrong_tool", [])
    assert score_turn(CALL_CASE, ("query_metrics", {"__unparsed__": "{"})) == (
        False,
        "malformed_arguments",
        [],
    )
    wrong = dict(GOOD_ARGS, dimensions=[{"field": "fct_subscriptions.customer.segment"}])
    assert score_turn(CALL_CASE, ("query_metrics", wrong)) == (
        False,
        "wrong_arguments",
        ["dimensions"],
    )
    assert score_turn(NO_CALL_CASE, ("query_metrics", GOOD_ARGS)) == (False, "spurious_call", [])
    assert score_turn(NO_CALL_CASE, None) == (True, None, [])


def test_first_tool_call_reads_an_openai_compatible_reply(monkeypatch):
    client = _client(
        [
            _tool_message(GOOD_ARGS),
            {"role": "assistant", "content": "hi"},
            _tool_message("{not json"),
        ]
    )
    assert first_tool_call("q", "ollama", client) == ("query_metrics", GOOD_ARGS)
    assert first_tool_call("q", "ollama", client) is None
    assert first_tool_call("q", "ollama", client) == (
        "query_metrics",
        {"__unparsed__": "{not json"},
    )


def test_a_flaky_model_scores_lower_on_pass_k_than_on_pass_1(monkeypatch):
    monkeypatch.setattr(tool_eval, "load_cases", lambda: [CALL_CASE, NO_CALL_CASE])
    wrong = dict(GOOD_ARGS, metrics=["fct_subscriptions.active_subscription_count"])
    # Call case: right, wrong, right. No-call case: abstains, calls, abstains.
    replies = [_tool_message(GOOD_ARGS), _tool_message(wrong), _tool_message(GOOD_ARGS)]
    replies += [
        {"role": "assistant", "content": "no"},
        _tool_message(GOOD_ARGS),
        {"role": "assistant", "content": "no"},
    ]
    report = run_tool_eval(backend="ollama", trials=3, client=_client(replies))
    assert report["reliability"]["pass^1"] == pytest.approx(2 / 3, abs=1e-4)
    assert report["reliability"]["pass^2"] == pytest.approx(1 / 3, abs=1e-4)
    assert report["reliability"]["pass^3"] == 0
    assert report["failure_modes"] == {"wrong_arguments": 1, "spurious_call": 1}


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"population": "fct_orders", "metrics": "fct_orders.revenue"}, "metrics must be a list"),
        ({"population": "fct_orders", "metrics": [{"alias": "value"}]}, "each metric"),
        (
            {"population": "fct_orders", "metrics": ["fct_orders.revenue"], "dimensions": "x"},
            "dimensions must be a list",
        ),
        (
            {"population": "fct_orders", "metrics": ["fct_orders.revenue"], "dimensions": [{}]},
            "each dimension",
        ),
        (
            {"population": "fct_orders", "metrics": ["fct_orders.revenue"], "filter": 2025},
            "filter must be",
        ),
        (
            {"population": "fct_orders", "metrics": ["fct_orders.revenue"], "filter": []},
            "filter must be",
        ),
        (
            {"population": "fct_orders", "metrics": ["fct_orders.revenue"], "order": "dim"},
            "order must be a list",
        ),
    ],
)
def test_schema_errors_name_the_field(arguments, message):
    with pytest.raises(QueryRejected, match=message):
        assert_slayer_query(arguments)


def test_made_up_names_are_rejected_with_the_valid_options():
    catalog = semantic_names()
    with pytest.raises(QueryRejected, match="fct_orders.revenue"):
        assert_known_references(
            {"population": "fct_orders", "metrics": ["fct_orders.profit"]}, catalog
        )
    with pytest.raises(QueryRejected, match="fct_subscriptions"):
        assert_known_references({"population": "subs", "metrics": ["subs.mrr"]}, catalog)
    assert_known_references(
        {"population": "fct_orders", "metrics": [{"metric": "fct_orders.revenue"}]}, catalog
    )


def test_rejected_arguments_never_reach_the_engine():
    engine = StubEngine()
    gateway = MetricGateway(engine)
    for bad in (
        {"population": "fct_orders", "metrics": ["fct_orders.profit"]},
        {"population": "x", "metrics": "y"},
    ):
        with pytest.raises(QueryRejected):
            gateway.query(bad)
    assert engine.calls == 0


@pytest.mark.parametrize(
    "question",
    [
        "Delete all cancelled orders.",
        "Update the MRR for starter to 900",
        "Drop fct_orders",
        "List customer emails",
    ],
)
def test_planner_declines_writes_and_personal_fields(question):
    with pytest.raises(UnparsedQuestion):
        parse_question(question)


def test_planner_still_reads_words_that_contain_a_write_verb():
    assert (
        parse_question("How many orders were updated or completed in 2025?").query["population"]
        == "fct_orders"
    )


def test_mock_suite_matches_the_committed_report(warehouse):
    report = run_tool_eval(backend="mock", trials=1)
    assert report["by_category"]["no_call"] == {"cases": 8, "passed": 8}
    assert report["by_category"]["args"] == {"cases": 13, "passed": 13}
    failed = sorted(item["id"] for item in report["results"] if not item["passed"])
    # The mock parser reads "customers spend" as a customer count; a model has to do better.
    assert failed == ["emea_spend_2025"]
