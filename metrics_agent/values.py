"""Plain-Python values for JSON and comparisons."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Protocol


def plain(value: object) -> object:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


class QueryResult(Protocol):
    """What the semantic layer returns: one mapping per row."""

    data: Sequence[Mapping[str, Any]]


def normalize_rows(result: QueryResult) -> list[dict[str, Any]]:
    rows = []
    for raw in result.data:
        rows.append({"dim": plain(raw.get("dim")), "value": plain(raw.get("value"))})
    return rows
