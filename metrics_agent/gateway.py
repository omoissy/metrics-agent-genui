"""The only query path the agent is allowed to use.

Three layers guard the warehouse:

1. The caller's input must be a SLayer query object, never SQL.
2. SLayer compiles that object without running it, and the compiled SQL must be a
   single read-only SELECT (optionally with a WITH clause) over the analytics marts,
   with no file, network, or extension functions and a row cap.
3. The DuckDB datasource is opened read-only (see ``metrics_agent.semantic``), so a
   write fails in the database even if the checks above were bypassed.
"""

from __future__ import annotations

import json
import re
from typing import Any

import sqlglot
from sqlglot import exp

ALLOWED_FIELDS = {"population", "metrics", "dimensions", "filter", "order", "limit"}

# Server-side cap on rows returned by one query.
MAX_ROWS = 1000

# Schemas the compiled SQL may read from. dbt builds the marts into this schema.
ALLOWED_SCHEMAS = {"analytics"}

# DuckDB functions that read files, URLs, other databases, or extensions.
FORBIDDEN_FUNCTIONS = {
    "read_csv",
    "read_csv_auto",
    "read_parquet",
    "parquet_scan",
    "parquet_metadata",
    "parquet_schema",
    "read_json",
    "read_json_auto",
    "read_json_objects",
    "read_json_objects_auto",
    "read_ndjson",
    "read_ndjson_auto",
    "read_ndjson_objects",
    "read_text",
    "read_blob",
    "read_xlsx",
    "sniff_csv",
    "glob",
    "iceberg_scan",
    "iceberg_metadata",
    "delta_scan",
    "sqlite_scan",
    "sqlite_attach",
    "postgres_scan",
    "postgres_attach",
    "postgres_query",
    "mysql_scan",
    "mysql_query",
    "query",
    "query_table",
    "http_get",
    "http_post",
    "install",
    "load",
    "getenv",
    "current_setting",
    "duckdb_settings",
    "duckdb_secrets",
    "duckdb_extensions",
    "which_secret",
}

# Statement and clause node types that never belong in a metric read.
_FORBIDDEN_NODE_NAMES = (
    "Insert",
    "Update",
    "Delete",
    "Merge",
    "Create",
    "Drop",
    "Alter",
    "AlterTable",
    "TruncateTable",
    "Command",
    "Pragma",
    "Set",
    "Copy",
    "Attach",
    "Detach",
    "Install",
    "Use",
    "Transaction",
    "Commit",
    "Rollback",
    "Into",
    "Export",
    "Describe",
    "Kill",
)
_FORBIDDEN_NODES = tuple(getattr(exp, name) for name in _FORBIDDEN_NODE_NAMES if hasattr(exp, name))

class QueryRejected(ValueError):
    """Raised when a caller tries to pass SQL or an unsupported query shape."""


def assert_slayer_query(query: dict[str, Any]) -> None:
    if not isinstance(query, dict):
        raise QueryRejected("query_metrics takes one SLayer query object")
    extra = set(query) - ALLOWED_FIELDS
    if extra:
        raise QueryRejected("only SLayer query fields are accepted: " + ", ".join(sorted(ALLOWED_FIELDS)))
    if not isinstance(query.get("population"), str) or not query["population"].strip():
        raise QueryRejected("population is required")
    if not query.get("metrics"):
        raise QueryRejected("metrics are required")
    if "limit" in query:
        limit = query["limit"]
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise QueryRejected("limit must be a positive integer")
    blob = json.dumps(query)
    if ";" in blob or re.search(r"\bselect\b", blob, flags=re.IGNORECASE):
        raise QueryRejected("raw SQL is not allowed; query metrics through SLayer")


def cap_limit(query: dict[str, Any], max_rows: int = MAX_ROWS) -> dict[str, Any]:
    """Return a copy of the query whose limit is at most ``max_rows``."""
    capped = dict(query)
    requested = capped.get("limit")
    capped["limit"] = max_rows if requested is None else min(int(requested), max_rows)
    return capped


def _function_name(node: exp.Func) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name).lower()
    return node.sql_name().lower()


def _cte_names(tree: exp.Expression) -> set[str]:
    return {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}


def assert_read_only_sql(sql: str, max_rows: int = MAX_ROWS) -> None:
    """Accept exactly one SELECT or WITH ... SELECT over the allowed schemas, capped at ``max_rows``."""
    if not isinstance(sql, str) or not sql.strip():
        raise QueryRejected("compiled query is empty")
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.SqlglotError as exc:
        raise QueryRejected("compiled query could not be parsed") from exc
    if len(statements) != 1:
        raise QueryRejected("exactly one statement is allowed")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise QueryRejected("only SELECT or WITH queries are allowed")
    for node in tree.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise QueryRejected("compiled query contains a statement that is not a read")
        if isinstance(node, exp.Func) and _function_name(node) in FORBIDDEN_FUNCTIONS:
            raise QueryRejected("compiled query calls a function that reads outside the warehouse")
    ctes = _cte_names(tree)
    for table in tree.find_all(exp.Table):
        if isinstance(table.this, exp.Func):
            name = _function_name(table.this)
            raise QueryRejected(f"table functions are not allowed: {name}")
        if not isinstance(table.this, exp.Identifier):
            raise QueryRejected("compiled query reads from something other than a warehouse table")
        if not table.db and table.name.lower() in ctes:
            continue
        if table.db.lower() not in ALLOWED_SCHEMAS:
            raise QueryRejected("compiled query reads outside the analytics schema")
    limit = tree.args.get("limit")
    if limit is None:
        raise QueryRejected("compiled query has no row limit")
    value = limit.expression if isinstance(limit, exp.Limit) else None
    if not isinstance(value, exp.Literal) or not value.is_int or int(value.this) > max_rows:
        raise QueryRejected(f"compiled query must be limited to {max_rows} rows")


class MetricGateway:
    def __init__(self, engine: Any, max_rows: int = MAX_ROWS) -> None:
        self.engine = engine
        self.max_rows = max_rows
        self.queries: list[dict[str, Any]] = []

    def query(self, query: dict[str, Any]) -> Any:
        assert_slayer_query(query)
        capped = cap_limit(query, self.max_rows)
        self.queries.append(capped)
        compiled = self.engine.execute_sync(query=capped, dry_run=True)
        assert_read_only_sql(getattr(compiled, "sql", None), self.max_rows)
        return self.engine.execute_sync(query=capped)
