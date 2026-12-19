"""About figures and the exact-path binary relay."""
import asyncio
import hashlib
import json
from pathlib import Path
from unittest.mock import MagicMock

from bs4 import BeautifulSoup
import httpx
import pytest
from iii.channels import ChannelWriter
from starlette.testclient import TestClient

import iii_client
import routes.index
import routes.login
import routes.tasks
from app import app
from components.about import ABOUT_TEXT
from diagram_assets import DIAGRAM_PATHS
from main import BadRequest, MAX_DIAGRAM_BYTES, PNG_SIGNATURE, _HTTP_BINDINGS, _relay


ROOT = Path(__file__).resolve().parents[1]
APPROVED_SHA256 = {
    Path(name).name: digest
    for digest, name in (line.split() for line in (ROOT / "docs/diagrams/SHA256SUMS").read_text().splitlines())
    if name.endswith(".png")
}


@pytest.mark.parametrize("signed_in", [False, True])
def test_about_figures_and_existing_page(signed_in, monkeypatch):
    async def engine_call(name, payload):
        if name == "auth::login":
            return {"session_id": "about-test-session"}
        if name == "auth::verify":
            assert payload["session_id"] == "about-test-session"
            return {"user_id": "u1", "tenant_id": "t1", "email": "about@example.com"}
        if name == "tasks::list":
            return {"tasks": [], "counts": {"total": 0, "open": 0, "done": 0}}
        raise AssertionError(name)

    monkeypatch.setattr(iii_client, "call", engine_call)
    monkeypatch.setattr(routes.login, "call", engine_call)
    monkeypatch.setattr(routes.index, "call", engine_call)
    monkeypatch.setattr(routes.tasks, "call", engine_call)
    with TestClient(app, base_url="https://testserver") as client:
        if signed_in:
            login = BeautifulSoup(client.get("/login").text, "html.parser")
            csrf = login.select_one('input[name="csrf"]')["value"]
            response = client.post("/login", data={
                "csrf": csrf, "email": "about@example.com", "password": "test-password",
            })
            assert response.status_code == 200
        response = client.get("/about")
        assert response.status_code == 200
        assert response.headers["content-security-policy"] == client.get("/").headers["content-security-policy"]
        assert "img-src 'self';" in response.headers["content-security-policy"]
        assert response.headers["x-content-type-options"] == "nosniff"
        soup = BeautifulSoup(response.text, "html.parser")
        article = soup.select_one("article")
        rendered_copy = [node.get_text().strip() for node in article.select("h1, h2, p")]
        for paragraph in ABOUT_TEXT.strip().split("\n\n"):
            assert paragraph in rendered_copy
        assert article.select_one('a[href="https://iii.dev/docs/understanding-iii/engine"]').get_text() == "iii engine"
        assert article.select_one('a[href="https://cloud.iii.dev/"]').get_text() == "iii Cloud"
        figures = article.select("figure")
        assert len(figures) == 4
        anchors = [
            "The auth worker owns", "Task commands, mutations and outbox records",
            "Production runs on iii Cloud", "The authenticated SSE endpoint exists",
        ]
        for figure, anchor, path in zip(figures, anchors, DIAGRAM_PATHS.values()):
            assert figure.find_previous_sibling().get_text().strip().startswith(anchor)
            img = figure.select_one("img")
            assert img["src"] == path
            assert img["alt"].strip()
            assert int(img["width"]) > 0 and int(img["height"]) > 0
            assert figure.select_one("figcaption").get_text(strip=True)
            assert figure.select_one("figcaption a")["href"] == path
            assert (path, "GET") in _HTTP_BINDINGS
            asset = client.get(path)
            assert asset.status_code == 200
            assert asset.headers["content-type"] == "image/png"
            assert asset.headers["x-content-type-options"] == "nosniff"
            assert asset.content.startswith(PNG_SIGNATURE)
            assert hashlib.sha256(asset.content).hexdigest() == APPROVED_SHA256[Path(path).name]
        assert bool(soup.select_one('footer a[href="/dashboard"]')) == signed_in
        assert bool(soup.select_one('footer a[href="/signup"]')) != signed_in
        assert client.get("/static/diagrams/unknown.png").status_code == 404
        assert client.get("/tasks", follow_redirects=False).status_code == (200 if signed_in else 303)
        assert client.post("/logout", follow_redirects=False).status_code == (403 if signed_in else 303)


def request(path, writer=None, method="GET"):
    return {"method": method, "path": path, "headers": {}, "query_params": {}, "response": writer}


@pytest.mark.parametrize("path", DIAGRAM_PATHS.values())
def test_png_relay_sends_control_then_exact_binary(path):
    async def check():
        writer = MagicMock(spec=ChannelWriter)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
            result = await _relay(request(path, writer), client)
        approved = (ROOT / "workers/ui" / path.lstrip("/")).read_bytes()
        assert result is None
        assert [event[0] for event in writer.mock_calls] == [
            "send_message_async", "send_message_async", "write", "close_async",
        ]
        assert json.loads(writer.send_message_async.await_args_list[0].args[0]) == {
            "type": "set_status", "status_code": 200,
        }
        message = json.loads(writer.send_message_async.await_args_list[1].args[0])
        assert message["type"] == "set_headers"
        assert message["headers"]["content-type"] == "image/png"
        assert message["headers"]["x-content-type-options"] == "nosniff"
        assert message["headers"]["content-length"] == str(len(approved))
        writer.write.assert_awaited_once_with(approved)
        writer.close_async.assert_awaited_once()

    asyncio.run(check())


@pytest.mark.parametrize("path,media,body,has_writer", [
    (DIAGRAM_PATHS["architecture"], "image/png", PNG_SIGNATURE, False),
    (DIAGRAM_PATHS["architecture"], "text/html", b"<html>", True),
    (DIAGRAM_PATHS["architecture"], "image/png", b"not a PNG", True),
    (DIAGRAM_PATHS["architecture"], "image/png", PNG_SIGNATURE + b"0" * MAX_DIAGRAM_BYTES, True),
    ("/static/landing.css", "image/png", PNG_SIGNATURE, True),
])
def test_relay_rejects_unapproved_or_invalid_binary(path, media, body, has_writer):
    async def check():
        writer = MagicMock(spec=ChannelWriter) if has_writer else None
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda req: httpx.Response(200, headers={"content-type": media}, content=body)
        )) as client:
            result = await _relay(request(path, writer), client)
        assert result["status_code"] == 502
        if writer is not None:
            assert writer.mock_calls == []

    asyncio.run(check())


def test_relay_has_no_generic_image_routes():
    async def check():
        writer = MagicMock(spec=ChannelWriter)
        for path, method in [
            ("/static/diagrams/unknown.png", "GET"),
            ("/static/diagrams/", "GET"),
            ("/static/diagrams/task-command-lifecycle.dot", "GET"),
            (DIAGRAM_PATHS["architecture"], "POST"),
        ]:
            assert (await _relay(request(path, writer, method), None))["status_code"] == 404
        with pytest.raises(BadRequest):
            await _relay(request("/static/diagrams/%2e%2e/taskflow.v1.css", writer), None)
        assert writer.mock_calls == []

    assert {path for path, method in _HTTP_BINDINGS if path.startswith("/static/diagrams/")} == set(DIAGRAM_PATHS.values())
    asyncio.run(check())
