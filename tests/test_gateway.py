import json

import pytest

from metrics_agent.gateway import QueryRejected, assert_slayer_query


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
