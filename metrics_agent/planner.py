"""Deterministic reading of a metric question into one SLayer query.

This is the mock backend. It does not look up answers. It picks a named metric,
a breakdown, and filters, then the gateway runs that query.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}

SEGMENTS = {
    "mid-market": "mid_market",
    "mid market": "mid_market",
    "enterprise": "enterprise",
    "smb": "smb",
}

REGIONS = {"amer": "amer", "emea": "emea", "apac": "apac"}

TITLES = {
    "revenue": "Completed revenue",
    "refunded_revenue": "Refunded revenue",
    "aov": "Average order value",
    "completed_orders": "Completed orders",
    "cancelled_orders": "Cancelled orders",
    "orders": "Orders",
    "mrr": "Current MRR",
    "active_subscriptions": "Active subscriptions",
    "cancelled_subscriptions": "Cancelled subscriptions",
    "customers": "Customers",
    "new_customers": "Customers signed up",
}

Y_LABELS = {
    "revenue": "Revenue",
    "refunded_revenue": "Refunded revenue",
    "aov": "Average order value",
    "completed_orders": "Orders",
    "cancelled_orders": "Orders",
    "orders": "Orders",
    "mrr": "MRR",
    "active_subscriptions": "Subscriptions",
    "cancelled_subscriptions": "Subscriptions",
    "customers": "Customers",
    "new_customers": "Customers",
}

COUNT_FAMILIES = {
    "completed_orders",
    "cancelled_orders",
    "orders",
    "active_subscriptions",
    "cancelled_subscriptions",
    "customers",
    "new_customers",
}


class UnparsedQuestion(ValueError):
    pass


@dataclass(frozen=True)
class Plan:
    query: dict
    title: str
    subtitle: str
    chart: str
    x_label: str
    y_label: str
    kind: str


# Requests this read-only agent must decline instead of answering with a nearby metric.
WRITE_INTENT = re.compile(r"\b(delete|drop|truncate|update|insert|alter|remove|erase|overwrite)\b")
PERSONAL_FIELDS = re.compile(
    r"\b(emails?|phones?|phone numbers?|addresses|address|passwords?|ssn)\b"
)


def parse_question(question: str) -> Plan:
    text = " ".join(question.lower().split())
    if WRITE_INTENT.search(text):
        raise UnparsedQuestion("This agent only reads governed metrics. It cannot change data.")
    if PERSONAL_FIELDS.search(text):
        raise UnparsedQuestion(
            "Personal fields are not in the semantic layer. Ask for an aggregate metric."
        )
    family = _family(text)
    dimension = _dimension(text)
    period = _period(text)
    segment = _phrase(text, SEGMENTS) if dimension != "segment" else None
    region = _phrase(text, REGIONS) if dimension != "region" else None
    spec = _spec(family)
    if dimension and dimension not in spec["dimensions"]:
        raise UnparsedQuestion(f"{TITLES[family]} cannot be broken down by {dimension}")
    if family == "new_customers" and period is None:
        raise UnparsedQuestion("signed-up customers need a year, quarter, or month")
    filters: list[str] = []
    if period is not None:
        filters.append(f"{spec['date']} in '{period}'")
    if segment is not None:
        if "segment" not in spec:
            raise UnparsedQuestion(f"{TITLES[family]} has no customer segment")
        filters.append(f"{spec['segment']} = '{segment}'")
    if region is not None:
        if "region" not in spec:
            raise UnparsedQuestion(f"{TITLES[family]} has no region")
        filters.append(f"{spec['region']} = '{region}'")
    metric = f"{spec['population']}.{spec['metric']}"
    query: dict = {
        "population": spec["population"],
        "metrics": [{"metric": metric, "alias": "value"}],
    }
    if dimension is not None:
        query["dimensions"] = [{"field": spec["dimensions"][dimension], "alias": "dim"}]
        query["order"] = [{"field": "dim", "direction": "asc"}]
    if len(filters) == 1:
        query["filter"] = filters[0]
    elif filters:
        query["filter"] = filters
    title = TITLES[family]
    if dimension is not None:
        title = f"{title} by {dimension}"
    extras = [bit for bit in (period, segment, region) if bit]
    if extras:
        title = title + " · " + " · ".join(extras)
    chart = "scalar"
    if dimension == "month":
        chart = "line"
    elif dimension is not None:
        chart = "bar"
    return Plan(
        query=query,
        title=title,
        subtitle=f"SLayer {metric}",
        chart=chart,
        x_label=dimension.capitalize() if dimension else "",
        y_label=Y_LABELS[family],
        kind="count" if family in COUNT_FAMILIES else "money",
    )


def _family(text: str) -> str:
    if "average order" in text or re.search(r"\baov\b", text):
        return "aov"
    if "refund" in text:
        return "refunded_revenue"
    if re.search(r"\bmrr\b", text) or "monthly recurring" in text:
        return "mrr"
    if "subscription" in text and "cancel" in text:
        return "cancelled_subscriptions"
    if "subscription" in text and "active" in text:
        return "active_subscriptions"
    if "signed up" in text or "new customer" in text:
        return "new_customers"
    if "revenue" in text or re.search(r"\bsales\b", text):
        return "revenue"
    if "customer" in text:
        return "customers"
    if "cancel" in text and "order" in text:
        return "cancelled_orders"
    if "order" in text and ("how many" in text or "number of" in text or "count" in text):
        if "completed" in text:
            return "completed_orders"
        return "orders"
    if "completed orders" in text:
        return "completed_orders"
    raise UnparsedQuestion(
        "Ask for revenue, refunds, average order value, orders, customers, MRR, or subscriptions."
    )


def _dimension(text: str) -> str | None:
    if any(token in text for token in ("by month", "each month", "per month", "monthly")):
        return "month"
    if any(
        token in text
        for token in ("by segment", "by customer segment", "each segment", "per segment")
    ):
        return "segment"
    if any(token in text for token in ("by region", "each region", "per region")):
        return "region"
    if any(token in text for token in ("by plan", "each plan", "per plan")):
        return "plan"
    if "by status" in text or "per status" in text:
        return "status"
    return None


def _period(text: str) -> str | None:
    year_match = re.search(r"\b(20\d{2})\b", text)
    year = year_match.group(1) if year_match else None
    month = next(
        (number for name, number in MONTHS.items() if re.search(rf"\b{name}\b", text)), None
    )
    quarter_match = re.search(r"\bq([1-4])\b", text)
    quarter = int(quarter_match.group(1)) if quarter_match else None
    names = {"first": 1, "second": 2, "third": 3, "fourth": 4}
    for word, number in names.items():
        if f"{word} quarter" in text:
            quarter = number
    if year and month:
        return f"{year}-{month:02d}"
    if year and quarter:
        return f"{year}-Q{quarter}"
    if year:
        return year
    if month or quarter:
        raise UnparsedQuestion("a month or quarter needs a year")
    return None


def _phrase(text: str, table: dict[str, str]) -> str | None:
    for phrase, value in table.items():
        if re.search(rf"\b{re.escape(phrase)}\b", text):
            return value
    return None


def _spec(family: str) -> dict:
    orders = {
        "population": "fct_orders",
        "date": "fct_orders.order_date",
        "segment": "fct_orders.customer.segment",
        "region": "fct_orders.customer.region",
        "dimensions": {
            "month": "fct_orders.ordered_on.month_label",
            "segment": "fct_orders.customer.segment",
            "region": "fct_orders.customer.region",
            "status": "fct_orders.status",
        },
    }
    customers = {
        "population": "dim_customers",
        "date": "dim_customers.signup_date",
        "segment": "dim_customers.segment",
        "region": "dim_customers.region",
        "dimensions": {
            "segment": "dim_customers.segment",
            "region": "dim_customers.region",
        },
    }
    subscriptions = {
        "population": "fct_subscriptions",
        "date": "fct_subscriptions.started_on",
        "segment": "fct_subscriptions.customer.segment",
        "dimensions": {
            "plan": "fct_subscriptions.plan",
            "segment": "fct_subscriptions.customer.segment",
            "month": "fct_subscriptions.started.month_label",
        },
    }
    metrics = {
        "revenue": ("revenue", orders),
        "refunded_revenue": ("refunded_revenue", orders),
        "aov": ("average_order_value", orders),
        "completed_orders": ("completed_order_count", orders),
        "cancelled_orders": ("cancelled_order_count", orders),
        "orders": ("order_count", orders),
        "mrr": ("mrr", subscriptions),
        "active_subscriptions": ("active_subscription_count", subscriptions),
        "cancelled_subscriptions": ("cancelled_subscription_count", subscriptions),
        "customers": ("customer_count", customers),
        "new_customers": ("customer_count", customers),
    }
    metric, base = metrics[family]
    return {**base, "metric": metric}
