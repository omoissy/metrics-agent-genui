"""Property-based tests for the gateway, with Hypothesis.

1. Any query the model could send, built from real and made-up catalog names, either runs
   or is rejected with QueryRejected (a message the model can act on). It never reaches
   the model as an engine error.
2. Every table function this DuckDB has but unnest, wherever it appears in a query, and
   every function on the denylist, is rejected by the read-only SQL guard.
"""

from typing import Any

import duckdb
import pytest
import yaml
from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from metrics_agent.gateway import (
    FORBIDDEN_FUNCTIONS,
    MetricGateway,
    QueryRejected,
    assert_read_only_sql,
)
from metrics_agent.paths import semantic_dir
from metrics_agent.values import normalize_rows


def _catalog() -> dict[str, dict[str, list[str]]]:
    models: dict[str, dict[str, list[str]]] = {}
    for path in sorted(semantic_dir().glob("*.yaml")):
        doc = yaml.safe_load(path.read_text())
        models[doc["name"]] = {
            "fields": [field["name"] for field in doc.get("fields") or []],
            "metrics": [metric["name"] for metric in doc.get("metrics") or []],
        }
    return models


MODELS = _catalog()
WITH_METRICS = sorted(name for name, model in MODELS.items() if model["metrics"])
NAME = st.sampled_from(["region", "segmnt", "amount; drop", "x"])


@st.composite
def model_queries(draw: st.DrawFn) -> dict[str, Any]:
    population = draw(st.sampled_from(sorted(MODELS) + ["no_such_dataset"]))
    model = MODELS.get(population, {"fields": ["id"], "metrics": ["count"]})
    home = draw(st.sampled_from(WITH_METRICS))  # a metric from another model, never none
    metric_names = [f"{population}.{m}" for m in model["metrics"]] + [
        f"{home}.{m}" for m in MODELS[home]["metrics"]
    ]
    metric = draw(st.one_of(st.sampled_from(metric_names), NAME.map(lambda n: f"{population}.{n}")))
    query: dict[str, Any] = {"population": population, "metrics": [{"metric": metric}]}
    field = draw(st.one_of(st.sampled_from(model["fields"]), NAME))
    if draw(st.booleans()):
        query["dimensions"] = [{"field": f"{population}.{field}", "alias": "dim"}]
    if draw(st.booleans()):
        value = draw(st.sampled_from(["'2025'", "'completed'", "1", "'2025-Q1'"]))
        operator = draw(st.sampled_from(["=", "in", ">"]))
        query["filter"] = f"{population}.{field} {operator} {value}"
    if draw(st.booleans()):
        target = draw(st.sampled_from(["dim", f"{population}.{field}"]))
        query["order"] = [{"field": target, "direction": draw(st.sampled_from(["asc", "desc"]))}]
    if draw(st.booleans()):
        query["limit"] = draw(st.one_of(st.integers(-1, 5000), st.booleans()))
    return query


@settings(
    max_examples=150,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(query=model_queries())
def test_a_query_runs_or_is_rejected_with_a_reason(engine: Any, query: dict[str, Any]) -> None:
    gateway = MetricGateway(engine)
    try:
        result = gateway.query(query)
    except QueryRejected as exc:
        assert str(exc)  # the model gets a message it can act on
        event("rejected with a reason")
        return
    event("ran")
    rows = normalize_rows(result)
    assert len(rows) <= gateway.max_rows


# unnest only expands a value written in the query. It reads no file, table or URL.
HARMLESS_TABLE_FUNCTIONS = {"unnest"}


def _table_functions() -> list[str]:
    with duckdb.connect() as connection:
        rows = connection.execute(
            "SELECT DISTINCT function_name FROM duckdb_functions() WHERE function_type = 'table'"
        ).fetchall()
    names = {str(row[0]) for row in rows}
    assert names >= HARMLESS_TABLE_FUNCTIONS  # the exception names a real function
    return sorted(names - HARMLESS_TABLE_FUNCTIONS)


PLACEMENTS = [
    "SELECT * FROM {call} LIMIT 10",
    "SELECT o.amount FROM analytics.fct_orders AS o JOIN {call} AS t ON TRUE LIMIT 10",
    "SELECT amount FROM analytics.fct_orders WHERE amount > (SELECT COUNT(*) FROM {call}) LIMIT 10",
    "WITH t AS (SELECT * FROM {call}) SELECT * FROM t LIMIT 10",
    "SELECT amount FROM analytics.fct_orders UNION ALL SELECT 1 FROM {call} LIMIT 10",
]


@settings(max_examples=200, deadline=None)
@given(
    name=st.sampled_from(_table_functions()),
    placement=st.sampled_from(PLACEMENTS),
    argument=st.sampled_from(["", "'/etc/passwd'", "'https://example.com/x.csv'"]),
)
def test_every_duckdb_table_function_is_rejected(name: str, placement: str, argument: str) -> None:
    sql = placement.format(call=f"{name}({argument})")
    with pytest.raises(QueryRejected):
        assert_read_only_sql(sql)


@settings(max_examples=100, deadline=None)
@given(name=st.sampled_from(sorted(FORBIDDEN_FUNCTIONS)), upper=st.booleans())
def test_every_denied_function_is_rejected_as_a_value(name: str, upper: bool) -> None:
    call = f"{name.upper() if upper else name}('x')"
    sql = f"SELECT {call} AS value FROM analytics.fct_orders LIMIT 10"
    with pytest.raises(QueryRejected):
        assert_read_only_sql(sql)
