import json

import httpx

from metrics_agent.agent import answer_question
from metrics_agent.planner import parse_question
from metrics_agent.seeds import write_seeds
from metrics_agent.paths import warehouse_dir


def test_seeds_match_the_generator(warehouse, tmp_path):
    write_seeds(tmp_path)
    for name in ("customers.csv", "orders.csv", "subscriptions.csv"):
        assert (tmp_path / name).read_text() == (warehouse_dir() / "seeds" / name).read_text()


def test_paraphrase_uses_the_same_metric():
    left = parse_question("What was total completed revenue in 2025?")
    right = parse_question("Total completed revenue for 2025")
    assert left.query == right.query


def test_segment_chart_comes_from_slayer(engine):
    answer = answer_question(
        "What is completed revenue by customer segment?",
        engine=engine,
        backend="mock",
    )
    assert answer.error is None
    assert answer.queries[0]["population"] == "fct_orders"
    assert "BarChart" in answer.openui
    assert "Table" in answer.openui
    assert {row["dim"] for row in answer.rows} == {"smb", "mid_market", "enterprise"}
    assert all(isinstance(row["value"], float) for row in answer.rows)


def test_llm_must_call_slayer_before_showing_a_number(engine):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": 'root = Stack([t])\nt = TextContent("Revenue is 99999")',
                        }
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    answer = answer_question("What is current MRR?", engine=engine, backend="ollama", client=client)
    assert answer.error == "no metric query"
    assert "99999" not in answer.openui


def test_llm_tool_loop_runs_the_slayer_query(engine, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        if len(calls) == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "query_metrics",
                                            "arguments": json.dumps(
                                                {
                                                    "population": "dim_customers",
                                                    "metrics": [
                                                        {
                                                            "metric": "dim_customers.customer_count",
                                                            "alias": "value",
                                                        }
                                                    ],
                                                }
                                            ),
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": 'root = Stack([header])\nheader = CardHeader("Customers")',
                        }
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    answer = answer_question(
        "How many customers are there?", engine=engine, backend="openai", client=client
    )
    assert answer.error is None
    assert answer.rows[0]["value"] == 30
    tool_message = calls[1]["messages"][-1]["content"]
    assert '"value": 30' in tool_message or '"value": 30.0' in tool_message
