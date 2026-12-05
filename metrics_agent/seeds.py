"""Deterministic seed generator for the warehouse.

The CSVs are the warehouse source. Amounts and dates come from this formula,
and metric values are computed later from the built tables. Nothing here is a
reported business result.
"""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

CUSTOMER_COUNT = 30
ORDERS_PER_CUSTOMER = 8
SEGMENTS = ("smb", "mid_market", "enterprise")
REGIONS = ("amer", "emea", "apac")
PLAN_FOR_SEGMENT = {"smb": "starter", "mid_market": "growth", "enterprise": "scale"}
PLAN_PRICE = {"starter": 49, "growth": 149, "scale": 499}
SIGNUP_ORIGIN = date(2024, 6, 1)


def customer_rows() -> list[dict[str, str]]:
    rows = []
    for i in range(1, CUSTOMER_COUNT + 1):
        segment = SEGMENTS[(i - 1) % 3]
        region = REGIONS[((i - 1) // 3) % 3]
        signup = SIGNUP_ORIGIN + timedelta(days=(i - 1) * 18)
        rows.append(
            {
                "customer_id": str(i),
                "segment": segment,
                "region": region,
                "signup_date": signup.isoformat(),
            }
        )
    return rows


def subscription_rows(customers: list[dict[str, str]]) -> list[dict[str, str]]:
    rows = []
    for customer in customers:
        i = int(customer["customer_id"])
        plan = PLAN_FOR_SEGMENT[customer["segment"]]
        started = customer["signup_date"]
        if i % 6 == 0:
            status = "cancelled"
            ended = (date.fromisoformat(started) + timedelta(days=180)).isoformat()
        else:
            status = "active"
            ended = ""
        rows.append(
            {
                "subscription_id": str(i),
                "customer_id": str(i),
                "plan": plan,
                "monthly_amount": str(PLAN_PRICE[plan]),
                "status": status,
                "started_on": started,
                "ended_on": ended,
            }
        )
    return rows


def order_rows(customers: list[dict[str, str]]) -> list[dict[str, str]]:
    rows = []
    order_id = 1
    span = CUSTOMER_COUNT * ORDERS_PER_CUSTOMER - 1
    for customer in customers:
        i = int(customer["customer_id"])
        for k in range(ORDERS_PER_CUSTOMER):
            n = (i - 1) * ORDERS_PER_CUSTOMER + k
            order_date = date(2025, 1, 1) + timedelta(days=n * 364 // span)
            if k == 7:
                status = "refunded"
            elif k == 6 and i % 2 == 0:
                status = "cancelled"
            else:
                status = "completed"
            cents = 4800 + ((i * 7919 + k * 104729) % 40000) + ((i + k) % 4) * 25
            rows.append(
                {
                    "order_id": str(order_id),
                    "customer_id": str(i),
                    "order_date": order_date.isoformat(),
                    "status": status,
                    "amount": f"{cents / 100:.2f}",
                }
            )
            order_id += 1
    return rows


def write_seeds(seed_dir: Path) -> None:
    seed_dir.mkdir(parents=True, exist_ok=True)
    customers = customer_rows()
    _write(seed_dir / "customers.csv", customers)
    _write(seed_dir / "subscriptions.csv", subscription_rows(customers))
    _write(seed_dir / "orders.csv", order_rows(customers))


def _write(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
