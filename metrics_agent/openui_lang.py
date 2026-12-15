"""Turn SLayer rows into OpenUI Lang for the built-in React library."""

from __future__ import annotations

from metrics_agent.planner import Plan


def render_openui(plan: Plan, rows: list[dict]) -> str:
    if not rows or (plan.chart == "scalar" and rows[0].get("value") is None):
        return render_message(plan.title, "No rows matched.")
    if plan.chart == "scalar":
        shown = format_value(rows[0]["value"], plan.kind)
        number = literal_number(rows[0]["value"], plan.kind)
        return "\n".join(
            [
                "root = Stack([header, kpi, table])",
                f"header = CardHeader({quote(plan.title)}, {quote(plan.subtitle)})",
                "kpi = Card([caption, figure])",
                f'caption = TextContent({quote(plan.y_label)}, "small")',
                f'figure = TextContent({quote(shown)}, "large-heavy")',
                f'colLabel = Col("Metric", [{quote(plan.y_label)}])',
                f'colValue = Col("Value", [{number}], "number")',
                "table = Table([colLabel, colValue])",
            ]
        )
    labels = ", ".join(quote(str(row["dim"])) for row in rows)
    values = ", ".join(literal_number(row["value"], plan.kind) for row in rows)
    chart = "LineChart" if plan.chart == "line" else "BarChart"
    variant = "linear" if plan.chart == "line" else "grouped"
    return "\n".join(
        [
            "root = Stack([header, chart, table])",
            f"header = CardHeader({quote(plan.title)}, {quote(plan.subtitle)})",
            f"labels = [{labels}]",
            f"values = [{values}]",
            f"series = Series({quote(plan.y_label)}, values)",
            f"chart = {chart}(labels, [series], {quote(variant)}, "
            f"{quote(plan.x_label)}, {quote(plan.y_label)}, 280)",
            f"colDim = Col({quote(plan.x_label)}, labels)",
            f'colVal = Col({quote(plan.y_label)}, values, "number")',
            "table = Table([colDim, colVal])",
        ]
    )


def render_message(title: str, body: str) -> str:
    return "\n".join(
        [
            "root = Stack([header, note])",
            f"header = CardHeader({quote(title)})",
            f"note = TextContent({quote(body)})",
        ]
    )


def format_value(value: float | str | None, kind: str) -> str:
    if value is None:
        return "null"
    number = float(value)
    if kind == "count":
        return f"{int(round(number)):,}"
    return f"{number:,.2f}"


def literal_number(value: float | str | None, kind: str) -> str:
    if value is None:
        return "null"
    number = float(value)
    if kind == "count":
        return str(int(round(number)))
    return f"{number:.2f}"


def quote(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'
