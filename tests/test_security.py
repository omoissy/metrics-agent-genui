import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from metrics_agent import cli
from metrics_agent.agent import answer_question
from metrics_agent.gateway import (
    MAX_ROWS,
    MetricGateway,
    QueryRejected,
    assert_read_only_sql,
    assert_slayer_query,
    cap_limit,
)
from metrics_agent.semantic import connection_string

REVENUE = {
    "population": "fct_orders",
    "metrics": [{"metric": "fct_orders.revenue", "alias": "value"}],
}


class StubEngine:
    """Returns a fixed compiled SQL string on dry run, or raises a fixed error."""

    def __init__(self, sql: str = "", error: Exception | None = None) -> None:
        self.sql = sql
        self.error = error
        self.executed = False

    def execute_sync(self, *, query, dry_run=False):
        if self.error is not None:
            raise self.error
        if dry_run:
            return type("Compiled", (), {"sql": self.sql})()
        self.executed = True
        return type("Result", (), {"data": [], "columns": []})()


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE analytics.fct_orders",
        "INSERT INTO analytics.fct_orders VALUES (1)",
        "CREATE TABLE analytics.pwn AS SELECT 1 AS x",
        "ATTACH 'other.duckdb' AS other",
        "COPY analytics.fct_orders TO '/tmp/out.csv'",
        "INSTALL httpfs",
        "PRAGMA version",
        "SET threads = 1",
    ],
)
def test_write_and_admin_statements_are_rejected(sql):
    with pytest.raises(QueryRejected):
        assert_read_only_sql(sql)


def test_multiple_statements_are_rejected():
    with pytest.raises(QueryRejected, match="exactly one statement"):
        assert_read_only_sql(
            "SELECT 1 AS x FROM analytics.fct_orders LIMIT 1; DROP TABLE analytics.fct_orders"
        )


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM read_csv('/etc/passwd') LIMIT 5",
        "SELECT * FROM read_parquet('s3://bucket/x.parquet') LIMIT 5",
        "SELECT read_text('/etc/passwd') AS x FROM analytics.fct_orders LIMIT 1",
        "SELECT * FROM glob('*') LIMIT 5",
        "SELECT * FROM '/etc/passwd' LIMIT 5",
        "SELECT * FROM 'https://example.com/x.csv' LIMIT 5",
    ],
)
def test_file_and_network_reads_are_rejected(sql):
    with pytest.raises(QueryRejected):
        assert_read_only_sql(sql)


def test_reads_outside_the_marts_schema_are_rejected():
    with pytest.raises(QueryRejected, match="analytics schema"):
        assert_read_only_sql("SELECT * FROM main.secrets LIMIT 5")


def test_a_capped_select_with_a_cte_is_accepted():
    assert_read_only_sql(
        "WITH t AS (SELECT amount FROM analytics.fct_orders) "
        "SELECT SUM(amount) AS value FROM t LIMIT 1000"
    )


def test_limit_is_capped_and_required():
    assert cap_limit(REVENUE)["limit"] == MAX_ROWS
    assert cap_limit({**REVENUE, "limit": 50_000})["limit"] == MAX_ROWS
    assert cap_limit({**REVENUE, "limit": 10})["limit"] == 10
    with pytest.raises(QueryRejected, match="no row limit"):
        assert_read_only_sql("SELECT amount FROM analytics.fct_orders")
    with pytest.raises(QueryRejected, match="limited to"):
        assert_read_only_sql(f"SELECT amount FROM analytics.fct_orders LIMIT {MAX_ROWS + 1}")
    for bad in (0, -1, "10", True):
        with pytest.raises(QueryRejected):
            assert_slayer_query({**REVENUE, "limit": bad})


def test_gateway_applies_the_cap_to_the_compiled_query(engine):
    gateway = MetricGateway(engine)
    gateway.query(
        {
            "population": "fct_orders",
            "metrics": [{"metric": "fct_orders.revenue", "alias": "value"}],
            "dimensions": ["fct_orders.order_id"],
            "limit": 50_000,
        }
    )
    assert gateway.queries[0]["limit"] == MAX_ROWS


def test_gateway_refuses_to_run_compiled_sql_that_fails_the_check():
    stub = StubEngine(sql="SELECT * FROM read_csv('/etc/passwd') LIMIT 5")
    with pytest.raises(QueryRejected):
        MetricGateway(stub).query(dict(REVENUE))
    assert stub.executed is False


def test_warehouse_connection_is_read_only(warehouse):
    db = sa.create_engine(connection_string())
    try:
        with db.connect() as conn:
            orders = conn.exec_driver_sql("SELECT COUNT(*) FROM analytics.fct_orders").scalar()
            assert orders is not None and orders > 0
            with pytest.raises(Exception, match="read-only"):
                conn.exec_driver_sql("CREATE TABLE analytics.pwn AS SELECT 1 AS x")
    finally:
        db.dispose()


def test_query_failure_returns_a_generic_error_with_a_reference():
    secret = "IO Error: could not open /home/someone/private/warehouse.duckdb"
    answer = answer_question(
        "What is completed revenue by customer segment?",
        engine=StubEngine(error=RuntimeError(secret)),
        backend="mock",
    )
    assert answer.error is not None
    assert answer.error.startswith("metric query failed (reference ")
    assert "/home/someone" not in answer.error
    assert "/home/someone" not in answer.openui
    assert "Reference:" in answer.openui


def test_model_failure_returns_a_generic_error_with_a_reference():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connect to 10.0.0.5:11434 failed: secret-token-abc")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    answer = answer_question(
        "What is current MRR?", engine=StubEngine(), backend="ollama", client=client
    )
    assert answer.error is not None
    assert answer.error.startswith("model unavailable (reference ")
    assert "secret-token-abc" not in answer.openui
    assert "10.0.0.5" not in answer.openui


def test_request_body_size_is_limited():
    from metrics_agent.app import MAX_BODY_BYTES, app

    client = TestClient(app)
    big = '{"message": "' + "a" * (MAX_BODY_BYTES + 1) + '"}'
    response = client.post("/api/ask", content=big, headers={"content-type": "application/json"})
    assert response.status_code == 413
    response = client.post("/api/ask", json={"message": "a" * 5000})
    assert response.status_code == 422


def test_server_binds_loopback_by_default(monkeypatch):
    import uvicorn

    seen: dict[str, object] = {}
    monkeypatch.delenv("HOST", raising=False)
    monkeypatch.setattr(cli, "_warehouse_ready", lambda: True)
    monkeypatch.setattr(uvicorn, "run", lambda app, host, port: seen.update(host=host, port=port))
    cli._serve()
    assert seen["host"] == "127.0.0.1"
    monkeypatch.setenv("HOST", "0.0.0.0")
    cli._serve()
    assert seen["host"] == "0.0.0.0"


def test_metrics_agent_root_overrides_the_checkout(monkeypatch, tmp_path):
    from metrics_agent import paths

    monkeypatch.setenv("METRICS_AGENT_ROOT", str(tmp_path))
    assert paths.repo_root() == tmp_path.resolve()
    assert paths.duckdb_path() == tmp_path.resolve() / "warehouse" / "warehouse.duckdb"
    monkeypatch.delenv("METRICS_AGENT_ROOT")
    assert paths.repo_root() == paths.Path(paths.__file__).resolve().parents[1]
