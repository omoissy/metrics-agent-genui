"""The only query path the agent is allowed to use."""

from __future__ import annotations

import json
import re
from typing import Any

ALLOWED_FIELDS = {"population", "metrics", "dimensions", "filter", "order", "limit"}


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
    blob = json.dumps(query)
    if ";" in blob or re.search(r"\bselect\b", blob, flags=re.IGNORECASE):
        raise QueryRejected("raw SQL is not allowed; query metrics through SLayer")


class MetricGateway:
    def __init__(self, engine: Any) -> None:
        self.engine = engine
        self.queries: list[dict[str, Any]] = []

    def query(self, query: dict[str, Any]) -> Any:
        assert_slayer_query(query)
        self.queries.append(query)
        return self.engine.execute_sync(query=query)
