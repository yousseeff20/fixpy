"""HTTP API tests."""

from __future__ import annotations

import asyncio
import json

import httpx
from typer.testing import CliRunner

from fixpy.api import MAX_REQUEST_BYTES, app
from fixpy.cli import app as cli_app

cli_runner = CliRunner()


def request(method: str, path: str, **kwargs) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send_request())


def test_health_endpoint():
    response = request("GET", "/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_analyze_endpoint_uses_fixpy_engine(tb_zero_division):
    response = request("POST", "/analyze", json={"traceback": tb_zero_division})

    assert response.status_code == 200
    payload = response.json()
    assert payload["exception_type"] == "ZeroDivisionError"
    assert payload["location"] == {
        "file": "app.py",
        "line": 5,
        "function": "<module>",
        "source_snippet": "result = 10 / 0",
    }


def test_api_response_matches_cli_json_contract(tb_zero_division):
    api_response = request("POST", "/analyze", json={"traceback": tb_zero_division})
    cli_response = cli_runner.invoke(cli_app, ["--json"], input=tb_zero_division)

    assert cli_response.exit_code == 0
    assert api_response.json() == json.loads(cli_response.stdout)


def test_analyze_endpoint_rejects_unrecognized_text():
    response = request("POST", "/analyze", json={"traceback": "not a traceback"})

    assert response.status_code == 422
    assert response.json()["detail"] == "No recognizable traceback found."


def test_analyze_endpoint_validates_traceback_input():
    for payload in ({}, {"traceback": ""}, {"traceback": " \n\t"}):
        response = request("POST", "/analyze", json=payload)
        assert response.status_code == 422


def test_analyze_endpoint_rejects_oversized_request_body():
    response = request(
        "POST",
        "/analyze",
        json={"traceback": "é" * (MAX_REQUEST_BYTES // 2 + 1)},
    )

    assert response.status_code == 413
    assert response.json()["detail"] == (
        "Request body exceeds the configured size limit."
    )


def test_analyze_endpoint_rejects_non_json_request():
    response = request(
        "POST",
        "/analyze",
        content="traceback",
        headers={"content-type": "text/plain"},
    )

    assert response.status_code == 422
