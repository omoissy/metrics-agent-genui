"""Plain-Python values for JSON and comparisons."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal


def plain(value: object) -> object:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def normalize_rows(result: object) -> list[dict]:
    rows = []
    for raw in result.data:
        rows.append({"dim": plain(raw.get("dim")), "value": plain(raw.get("value"))})
    return rows
