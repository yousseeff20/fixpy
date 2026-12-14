"""HTTP API for analyzing Python tracebacks."""

from __future__ import annotations

import os
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator
from starlette.responses import JSONResponse

from . import __version__
from .engine import analysis_to_dict, analyze_traceback

_DEFAULT_MAX_REQUEST_BYTES = 1_000_000


def _max_request_bytes() -> int:
    value = os.getenv("FIXPY_API_MAX_REQUEST_BYTES", str(_DEFAULT_MAX_REQUEST_BYTES))
    try:
        limit = int(value)
    except ValueError as exc:
        raise RuntimeError(
            "FIXPY_API_MAX_REQUEST_BYTES must be a positive integer."
        ) from exc
    if limit <= 0:
        raise RuntimeError("FIXPY_API_MAX_REQUEST_BYTES must be a positive integer.")
    return limit


MAX_REQUEST_BYTES = _max_request_bytes()


class RequestSizeLimitMiddleware:
    """Bound the request body buffered for traceback analysis."""

    def __init__(self, app: Any, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope["path"] != "/analyze":
            await self.app(scope, receive, send)
            return

        content_length = next(
            (
                value
                for key, value in scope.get("headers", [])
                if key.lower() == b"content-length"
            ),
            None,
        )
        if content_length is not None:
            try:
                declared_length = int(content_length)
            except ValueError:
                declared_length = 0
            if declared_length > self.max_bytes:
                await self._reject(scope, receive, send)
                return

        chunks: list[bytes] = []
        size = 0
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > self.max_bytes:
                await self._reject(scope, receive, send)
                return
            chunks.append(chunk)
            more_body = message.get("more_body", False)

        body = b"".join(chunks)
        body_sent = False

        async def replay_body() -> dict[str, Any]:
            nonlocal body_sent
            if body_sent:
                return {"type": "http.disconnect"}
            body_sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay_body, send)

    async def _reject(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        response = JSONResponse(
            status_code=413,
            content={"detail": "Request body exceeds the configured size limit."},
        )
        await response(scope, receive, send)


app = FastAPI(
    title="fixpy API",
    version=__version__,
    description="Analyze Python tracebacks with the fixpy engine.",
)
app.add_middleware(RequestSizeLimitMiddleware, max_bytes=MAX_REQUEST_BYTES)


class AnalyzeRequest(BaseModel):
    """Input payload for the traceback analysis endpoint."""

    traceback: str = Field(min_length=1, max_length=MAX_REQUEST_BYTES)

    @field_validator("traceback")
    @classmethod
    def traceback_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Traceback must not be blank.")
        return value


@app.get("/health")
def health() -> dict[str, str]:
    """Return service status."""
    return {"status": "ok", "version": __version__}


@app.post("/analyze")
def analyze(request: AnalyzeRequest) -> dict[str, object]:
    """Analyze traceback text with the same pipeline as the CLI."""
    result = analyze_traceback(request.traceback)
    if result is None:
        raise HTTPException(status_code=422, detail="No recognizable traceback found.")
    parsed, analysis = result
    return analysis_to_dict(parsed, analysis)
