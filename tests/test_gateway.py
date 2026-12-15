import json

import pytest

from metrics_agent.gateway import MetricGateway, QueryRejected, assert_slayer_query


def test_rejects_sql_and_unknown_fields():
    with pytest.raises(QueryRejected):
        assert_slayer_query({"sql": "select 1"})
    with pytest.raises(QueryRejected):
        assert_slayer_query(
            {
                "population": "fct_orders",
                "metrics": ["select * from fct_orders"],
            }
        )
    with pytest.raises(QueryRejected):
        assert_slayer_query({"population": "fct_orders"})


def test_accepts_a_metric_query():
    query = {
        "population": "fct_orders",
        "metrics": [{"metric": "fct_orders.revenue", "alias": "value"}],
        "filter": "fct_orders.order_date in '2025'",
    }
    assert_slayer_query(query)
    assert "select" not in json.dumps(query).lower()


REVENUE = {
    "population": "fct_orders",
    "metrics": [{"metric": "fct_orders.revenue", "alias": "value"}],
}


@pytest.mark.parametrize(
    ("extra", "bad"),
    [
        ({"dimensions": [{"field": "fct_orders.region"}]}, "fct_orders.region"),
        ({"order": [{"field": "fct_orders.regoin", "direction": "desc"}]}, "fct_orders.regoin"),
        ({"filter": "fct_orders.state = 'completed'"}, "fct_orders.state"),
    ],
    ids=["dimension", "order", "filter"],
)
def test_an_unknown_field_is_rejected_with_its_name_and_the_valid_fields(engine, extra, bad):
    with pytest.raises(QueryRejected) as caught:
        MetricGateway(engine).query({**REVENUE, **extra})
    message = str(caught.value)
    assert message.startswith(f"unknown reference {bad!r}")
    assert "status" in message and "revenue" in message  # what the model can use instead
