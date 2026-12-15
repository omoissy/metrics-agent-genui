"""Answer one metric question through SLayer and OpenUI."""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx

from metrics_agent.gateway import MetricGateway, QueryRejected
from metrics_agent.llm import chat, parse_tool_arguments, system_prompt
from metrics_agent.openui_lang import render_message, render_openui
from metrics_agent.planner import Plan, UnparsedQuestion, parse_question
from metrics_agent.values import normalize_rows

logger = logging.getLogger(__name__)

EXAMPLES = [
    "What is completed revenue by customer segment?",
    "What is completed revenue by month in 2025?",
    "What is MRR by plan?",
    "What was total completed revenue in 2025?",
]


@dataclass
class MetricAnswer:
    question: str
    openui: str
    rows: list[dict]
    queries: list[dict] = field(default_factory=list)
    error: str | None = None


def answer_question(
    question: str,
    *,
    engine: Any,
    backend: str | None = None,
    client: httpx.Client | None = None,
) -> MetricAnswer:
    chosen = (backend or os.environ.get("LLM_BACKEND", "ollama")).lower()
    gateway = MetricGateway(engine)
    if chosen == "mock":
        return _answer_mock(question, gateway)
    if chosen not in {"ollama", "openai"}:
        return MetricAnswer(
            question=question,
            openui=render_message("Unknown backend", "Set LLM_BACKEND to ollama, openai, or mock."),
            rows=[],
            error="unknown backend",
        )
    return _answer_llm(question, gateway, chosen, client)


def _answer_mock(question: str, gateway: MetricGateway) -> MetricAnswer:
    try:
        plan = parse_question(question)
    except UnparsedQuestion as exc:
        return MetricAnswer(
            question=question, openui=render_message("No governed metric", str(exc)), rows=[]
        )
    return _from_plan(question, gateway, plan)


def _from_plan(question: str, gateway: MetricGateway, plan: Plan) -> MetricAnswer:
    try:
        result = gateway.query(plan.query)
    except QueryRejected as exc:
        return MetricAnswer(
            question=question,
            openui=render_message("Query rejected", str(exc)),
            rows=[],
            queries=list(gateway.queries),
            error=str(exc),
        )
    except Exception as exc:
        reference = _log_failure("metric query failed", exc)
        return MetricAnswer(
            question=question,
            openui=render_message(
                "Metric query failed", f"The query could not be run. Reference: {reference}."
            ),
            rows=[],
            queries=list(gateway.queries),
            error=f"metric query failed (reference {reference})",
        )
    rows = normalize_rows(result)
    return MetricAnswer(
        question=question,
        openui=render_openui(plan, rows),
        rows=rows,
        queries=list(gateway.queries),
    )


def _answer_llm(
    question: str,
    gateway: MetricGateway,
    backend: str,
    client: httpx.Client | None,
) -> MetricAnswer:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": question},
    ]
    last_rows: list[dict] = []
    succeeded = False
    try:
        for _ in range(4):
            message = chat(messages, backend=backend, client=client)
            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                content = _strip_fence(message.get("content") or "")
                if not succeeded:
                    return MetricAnswer(
                        question=question,
                        openui=render_message(
                            "No metric query",
                            "The model answered without calling SLayer, "
                            "so this reply has no figures.",
                        ),
                        rows=[],
                        queries=list(gateway.queries),
                        error="no metric query",
                    )
                return MetricAnswer(
                    question=question,
                    openui=content
                    or render_message("Empty reply", "The model returned no OpenUI."),
                    rows=last_rows,
                    queries=list(gateway.queries),
                )
            messages.append(
                {
                    "role": "assistant",
                    "content": message.get("content") or "",
                    "tool_calls": tool_calls,
                }
            )
            for call in tool_calls:
                function = call.get("function") or {}
                name = function.get("name")
                payload: dict[str, Any]
                if name != "query_metrics":
                    payload = {"error": "only query_metrics is available"}
                else:
                    try:
                        arguments = parse_tool_arguments(function.get("arguments") or "{}")
                        result = gateway.query(arguments)
                        last_rows = normalize_rows(result)
                        succeeded = True
                        payload = {"columns": list(result.columns), "rows": last_rows}
                    except QueryRejected as exc:
                        payload = {"error": str(exc)}
                    except Exception as exc:
                        reference = _log_failure("tool call failed", exc)
                        payload = {"error": "query failed", "reference": reference}
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id", ""),
                        "content": json_dumps(payload),
                    }
                )
    except (httpx.HTTPError, ConnectionError, TimeoutError) as exc:
        reference = _log_failure("model call failed", exc)
        return MetricAnswer(
            question=question,
            openui=render_message(
                "Model unavailable",
                f"{backend} did not answer. Start it, or run with LLM_BACKEND=mock. "
                f"Reference: {reference}.",
            ),
            rows=[],
            queries=list(gateway.queries),
            error=f"model unavailable (reference {reference})",
        )
    return MetricAnswer(
        question=question,
        openui=render_message(
            "No final answer", "The model kept calling tools without rendering OpenUI."
        ),
        rows=last_rows,
        queries=list(gateway.queries),
        error="no final answer",
    )


def _log_failure(what: str, exc: BaseException) -> str:
    """Log the full error server-side and return a reference id that is safe to show a client."""
    reference = uuid.uuid4().hex[:12]
    logger.error("%s [reference %s]", what, reference, exc_info=exc)
    return reference


def _strip_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z]*\n", "", stripped)
        stripped = re.sub(r"\n```$", "", stripped)
    return stripped.strip()


def json_dumps(payload: dict) -> str:
    return json.dumps(payload)
