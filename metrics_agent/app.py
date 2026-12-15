"""HTTP API and the built chat page."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from metrics_agent.agent import EXAMPLES, answer_question
from metrics_agent.paths import duckdb_path, web_dist
from metrics_agent.semantic import open_engine
from metrics_agent.warehouse import build_warehouse

# Largest request body the API reads, in bytes. A question is a sentence, so 16 KiB is ample.
MAX_BODY_BYTES = int(os.environ.get("MAX_BODY_BYTES", str(16 * 1024)))
MAX_MESSAGE_CHARS = 2000


class BodySizeLimit:
    """Reject request bodies over ``max_bytes`` with 413, with or without Content-Length."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    await _too_large(send, status=400, detail="invalid content-length")
                    return
                if declared > self.max_bytes:
                    await _too_large(send)
                    return
        received = 0
        too_large = False

        async def limited_receive() -> Message:
            nonlocal received, too_large
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    too_large = True
                    raise _BodyTooLarge()
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLarge:
            if too_large:
                await _too_large(send)


class _BodyTooLarge(Exception):
    pass


async def _too_large(send: Send, status: int = 413, detail: str = "request body too large") -> None:
    body = json.dumps({"detail": detail}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


app = FastAPI(title="Metrics Agent")
app.add_middleware(BodySizeLimit, max_bytes=MAX_BODY_BYTES)
_engine: Any = None


class Ask(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


def get_engine() -> Any:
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

    def chunks() -> Iterator[str]:
        delay = int(os.environ.get("STREAM_DELAY_MS", "20")) / 1000
        text = answer.openui
        step = 48
        for index in range(0, len(text), step):
            yield f"data: {json.dumps({'text': text[index : index + step]})}\n\n"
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
