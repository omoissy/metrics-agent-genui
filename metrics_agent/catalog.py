"""Human-readable catalog derived from the SLayer dataset files."""

from __future__ import annotations

import yaml

from metrics_agent.paths import semantic_dir


def catalog_text() -> str:
    lines = [
        "Datasets and named metrics. Reference a metric as dataset.metric.",
        "Break a metric down with a dimension alias `dim` and alias the metric `value`.",
        "Time filters use a SLayer period: field in '2025', field in '2025-03', or field in '2025-Q1'.",
        "Relationships: fct_orders.customer -> dim_customers, fct_orders.ordered_on -> dim_date,",
        "fct_subscriptions.customer -> dim_customers, fct_subscriptions.started -> dim_date.",
    ]
    for path in sorted(semantic_dir().glob("*.yaml")):
        doc = yaml.safe_load(path.read_text())
        lines.append(f"Dataset {doc['name']}: {doc.get('description', '')}")
        for field in doc.get("fields") or []:
            if field.get("filter"):
                continue
            lines.append(f"  field {doc['name']}.{field['name']}: {field.get('description', '')}")
        for metric in doc.get("metrics") or []:
            lines.append(
                f"  metric {doc['name']}.{metric['name']}: {metric.get('description', '')}"
            )
    return "\n".join(lines)
