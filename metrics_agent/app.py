"""HTTP API and the built chat page."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from metrics_agent.agent import EXAMPLES, answer_question
from metrics_agent.paths import web_dist
from metrics_agent.semantic import open_engine
from metrics_agent.paths import duckdb_path
from metrics_agent.warehouse import build_warehouse

app = FastAPI(title="Metrics Agent")
_engine = None


class Ask(BaseModel):
    message: str


def get_engine():
    global _engine
    if _engine is None:
        if not duckdb_path().exists():
            build_warehouse()
        _engine = open_engine()
    return _engine


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "backend": os.environ.get("LLM_BACKEND", "ollama")}


@app.get("/api/examples")
def examples() -> dict:
    return {"examples": EXAMPLES}


@app.post("/api/ask")
def ask(body: Ask) -> dict:
    answer = answer_question(body.message, engine=get_engine())
    return {
        "openui": answer.openui,
        "rows": answer.rows,
        "queries": answer.queries,
        "error": answer.error,
    }


@app.post("/api/chat")
def chat(body: Ask) -> StreamingResponse:
    answer = answer_question(body.message, engine=get_engine())

    def chunks():
        delay = int(os.environ.get("STREAM_DELAY_MS", "20")) / 1000
        text = answer.openui
        step = 48
        for index in range(0, len(text), step):
            yield f"data: {json.dumps({'text': text[index:index + step]})}\n\n"
            if delay:
                time.sleep(delay)
        yield f"data: {json.dumps({'done': True, 'error': answer.error})}\n\n"

    return StreamingResponse(chunks(), media_type="text/event-stream")


def mount_web() -> None:
    dist = web_dist()
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(dist / "index.html")

    @app.get("/{page}")
    def page(page: str) -> FileResponse:
        candidate = dist / page
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(dist / "index.html")


if web_dist().is_dir():
    mount_web()
