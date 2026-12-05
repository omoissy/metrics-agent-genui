"""OpenAI-compatible chat for Ollama and hosted models.

The model may call query_metrics. It never receives a SQL tool.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

from metrics_agent.catalog import catalog_text
from metrics_agent.paths import openui_prompt_path

TOOL = {
    "type": "function",
    "function": {
        "name": "query_metrics",
        "description": "Run one SLayer metric query. Raw SQL is rejected.",
        "parameters": {
            "type": "object",
            "properties": {
                "population": {"type": "string"},
                "metrics": {"type": "array", "items": {}},
                "dimensions": {"type": "array", "items": {}},
                "filter": {},
                "order": {"type": "array"},
                "limit": {"type": "integer"},
            },
            "required": ["population", "metrics"],
            "additionalProperties": False,
        },
    },
}


def backend_config(name: str) -> dict[str, str]:
    if name == "ollama":
        return {
            "base_url": os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1").rstrip("/"),
            "model": os.environ.get("OLLAMA_MODEL", "llama3.2"),
            "api_key": os.environ.get("OLLAMA_API_KEY", "ollama"),
        }
    if name == "openai":
        return {
            "base_url": os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
            "model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
            "api_key": os.environ.get("OPENAI_API_KEY", ""),
        }
    raise ValueError(f"unknown LLM backend {name}")


def system_prompt() -> str:
    library = ""
    path = openui_prompt_path()
    if path.exists():
        library = path.read_text()
    return (
        "You answer business metric questions for one company warehouse.\n"
        "Call query_metrics before you use any number. The tool accepts a SLayer query "
        "and rejects SQL. Do not invent a number that the tool did not return.\n"
        "After the tool returns, reply with only OpenUI Lang that charts or tables those rows.\n"
        "Use Stack as root, CardHeader, Table, Col, BarChart or LineChart, and Series. "
        "Copy labels and numbers from the tool result.\n\n"
        f"{catalog_text()}\n\n"
        f"{library}"
    )


def chat(
    messages: list[dict[str, Any]],
    *,
    backend: str,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    config = backend_config(backend)
    if backend == "openai" and not config["api_key"]:
        raise ConnectionError("OPENAI_API_KEY is not set")
    owns_client = client is None
    client = client or httpx.Client(timeout=120)
    try:
        response = client.post(
            f"{config['base_url']}/chat/completions",
            headers={"Authorization": f"Bearer {config['api_key']}"},
            json={
                "model": config["model"],
                "temperature": 0,
                "messages": messages,
                "tools": [TOOL],
            },
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]
    finally:
        if owns_client:
            client.close()


def parse_tool_arguments(raw: str | dict) -> dict:
    if isinstance(raw, dict):
        return raw
    return json.loads(raw)
