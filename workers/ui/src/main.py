"""TaskFlow's explicit iii/UDS lifecycle. Importing does not connect or bind.

The public edge is iii HTTP, never a direct worker TCP port. The inspected HTTP
provider supports channel streaming, but loses duplicate query/header values
before invocation and has no authenticated peer address. Do not invent those
values here. The approved About PNGs use binary response channels; live SSE
remains separate from this bounded relay.
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import asynccontextmanager
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit
from uuid import uuid4

import httpx
from iii.channels import ChannelWriter
from starlette.responses import JSONResponse
import iii_client
from diagram_assets import DIAGRAM_PATHS
from sse_bridge import STREAMING_REASON

logger = logging.getLogger(__name__)
MAX_BODY = 256 * 1024
MAX_RESPONSE = 2 * 1024 * 1024
MAX_DIAGRAM_BYTES = 512 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
REQUEST_SECONDS = 15
_HTTP_BINDINGS = [
    ("/", "GET"), ("/about", "GET"), ("/dashboard", "GET"), ("/account", "GET"), ("/account/github/link", "POST"), ("/login", "GET"), ("/login", "POST"), ("/login/github", "GET"), ("/redirect/github", "GET"),
    ("/signup", "GET"), ("/signup", "POST"), ("/signup/github", "GET"),
    ("/logout", "POST"), ("/tasks", "GET"), ("/tasks", "POST"),
    ("/tasks/fragment", "GET"), ("/tasks/update", "POST"),
    ("/tasks/toggle", "POST"), ("/tasks/delete", "POST"),
    ("/static/taskflow.v1.css", "GET"), ("/static/landing.css", "GET"),
    ("/static/taskflow.v1.js", "GET"), ("/static/mermaid-init.js", "GET"),
    *((path, "GET") for path in DIAGRAM_PATHS.values()),
    ("/healthz", "GET"), ("/readyz", "GET"), ("/events", "GET"),
]
_REQUEST_HEADERS = {
    "cookie", "content-type", "accept", "accept-language", "origin", "referer",
    "x-csrf-token", "hx-request", "hx-target", "hx-current-url", "hx-trigger",
    "hx-trigger-name", "hx-prompt", "hx-boosted", "hx-history-restore-request",
    "if-none-match", "if-modified-since",
}
_RESPONSE_HEADERS = {
    "content-type", "set-cookie", "location", "content-security-policy",
    "x-content-type-options", "x-frame-options", "referrer-policy",
    "strict-transport-security",
    "cache-control", "vary", "etag", "last-modified", "retry-after",
    "hx-redirect", "hx-retarget", "hx-reswap", "hx-push-url", "hx-replace-url",
    "hx-refresh", "hx-trigger", "hx-trigger-after-swap", "hx-trigger-after-settle",
}
REQUEST_SCHEMA = {
    "type": "object", "required": ["method", "path", "headers", "query_params"],
    "properties": {"method": {"type": "string"}, "path": {"type": "string"},
        "headers": {"type": "object"}, "query_params": {"type": "object"},
        "path_params": {"type": "object"}, "body": {},
        "request_body": {"type": "object", "description": "SDK-resolved ChannelReader"},
        "response": {"type": "object", "description": "SDK-resolved ChannelWriter for approved About PNGs"},
        "trigger": {"type": ["object", "null"]}},
}
RESPONSE_SCHEMA = {
    "type": ["object", "null"], "required": ["status_code", "headers", "body"],
    "properties": {"status_code": {"type": "integer"}, "body": {"type": "string"},
        "headers": {"type": "array", "items": {"type": "string"}}},
}


class BadRequest(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def reply(status, message):
    return {"status_code": status, "body": message, "headers": [
        "Content-Type: text/plain; charset=utf-8", "Cache-Control: no-store",
        "X-Content-Type-Options: nosniff"]}


def request_parts(data):
    # The SDK delivers payload directly, recursively resolving channel refs;
    # it does NOT wrap it in data/payload or convert it to StreamRequest.
    # Accept Mapping implementations as well as dict, without arbitrary getattr.
    if not isinstance(data, Mapping):
        raise BadRequest("Expected an HTTP request object")
    method, path = data.get("method"), data.get("path")
    if method not in {"GET", "POST", "HEAD"} or not isinstance(path, str):
        raise BadRequest("Invalid method or path")
    trigger = data.get("trigger")
    if trigger is not None:
        if not isinstance(trigger, Mapping) or trigger.get("type") != "http":
            raise BadRequest("Invalid HTTP trigger metadata")
        if trigger.get("method") not in (None, method):
            raise BadRequest("Conflicting request methods")
        path = trigger.get("path") or path
    if (not isinstance(path, str) or len(path) > 2048 or not path.startswith("/")
            or path.startswith("//") or any(c in path for c in "?#\\\r\n\x00")
            or any(c in unquote(path) for c in "\\\r\n\x00")
            or any(p in {".", ".."} for p in unquote(path).split("/"))):
        raise BadRequest("Ambiguous request path")
    headers = data.get("headers", {})
    if not isinstance(headers, Mapping):
        raise BadRequest("Invalid headers")
    clean = {}
    for key, value in headers.items():
        if not isinstance(key, str) or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", key):
            raise BadRequest("Invalid header name")
        key = key.lower()
        if key in clean or not isinstance(value, str) or any(c in value for c in "\r\n\x00"):
            raise BadRequest("Ambiguous request headers")
        clean[key] = value
    if sum(len(k) + len(v) for k, v in clean.items()) > 32768:
        raise BadRequest("Request headers too large", 431)
    if "transfer-encoding" in clean or clean.get("content-encoding", "identity") != "identity":
        raise BadRequest("Unsupported request encoding", 415)
    length = clean.get("content-length")
    if length is not None and (not re.fullmatch(r"[0-9]+", length) or len(length) > 10):
        raise BadRequest("Invalid content length")
    if length is not None and int(length) > MAX_BODY:
        raise BadRequest("Request body too large", 413)
    query = data.get("query_params", {})
    if not isinstance(query, Mapping):
        raise BadRequest("Invalid query parameters")
    pairs = []
    for key, value in query.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise BadRequest("Repeated or structured query values are unsupported")
        pairs.append((key, value))
    encoded = urlencode(pairs, encoding="utf-8", errors="strict")
    if len(encoded) > 8192:
        raise BadRequest("Query too large", 414)
    return method, path, clean, encoded


async def request_bytes(data, headers, method):
    # The provider opens a body channel even for requests that declare no body
    # and never signals EOF on it; awaiting such a channel burns the drain
    # timeout and returns 504. Drain it only when a body is actually declared.
    length = headers.get("content-length")
    declares_body = method not in {"GET", "HEAD"} and length is not None and int(length) > 0
    reader = data.get("request_body")
    if reader is not None and declares_body:
        if not hasattr(reader, "__aiter__") or not callable(getattr(reader, "close_async", None)):
            raise BadRequest("Request channel was not resolved by SDK")
        chunks, size = [], 0
        try:
            async with asyncio.timeout(5):
                async for chunk in reader:
                    if not isinstance(chunk, bytes):
                        raise BadRequest("Invalid body channel frame")
                    size += len(chunk)
                    if size > MAX_BODY:
                        raise BadRequest("Request body too large", 413)
                    chunks.append(chunk)
        finally:
            await reader.close_async()
        content = b"".join(chunks)
        # HTTP body is a best-effort parsed JSON mirror, not a second body.
        # Always prefer the lossless channel; never coerce JSON into form data.
    else:
        # An unused channel must be released, not left open on the engine.
        if reader is not None and hasattr(reader, "close_async"):
            try:
                await reader.close_async()
            except Exception:
                pass
        value = data.get("body")
        if value is None:
            content = b""
        elif isinstance(value, bytes):
            content = value
        elif isinstance(value, str):
            content = value.encode("utf-8")
        else:
            raise BadRequest("Structured body requires the raw request channel")
    if len(content) > MAX_BODY:
        raise BadRequest("Request body too large", 413)
    if "content-length" in headers and int(headers["content-length"]) != len(content):
        raise BadRequest("Content length mismatch")
    if method in {"GET", "HEAD"} and content:
        raise BadRequest("Body on a safe request is unsupported")
    media = headers.get("content-type", "").split(";", 1)[0].strip().lower()
    # FastHTML forms default to multipart/form-data; relay it as raw bytes and
    # let the application parse it (Starlette's req.form() handles both). Only
    # urlencoded is strictly validated here for ambiguity.
    if content and media not in {"application/x-www-form-urlencoded", "application/json",
                                 "multipart/form-data"}:
        raise BadRequest("Unsupported request content type", 415)
    if content and media == "application/x-www-form-urlencoded":
        try:
            text = content.decode("utf-8", errors="strict")
            if re.search(r"%(?![0-9a-fA-F]{2})", text):
                raise ValueError("invalid escape")
            pairs = parse_qsl(text, keep_blank_values=True, strict_parsing=True,
                              encoding="utf-8", errors="strict", max_num_fields=128)
            if len({k for k, _ in pairs}) != len(pairs):
                raise ValueError("duplicate field")
        except (UnicodeError, ValueError):
            raise BadRequest("Ambiguous or invalid form body") from None
    return content


async def _relay(data, client):
    method, path, headers, query = request_parts(data)
    if (path, method) not in _HTTP_BINDINGS:
        return reply(404, "Not found")
    if path == "/events":
        return reply(501, STREAMING_REASON)
    body = await request_bytes(data, headers, method)
    forwarded = {k: v for k, v in headers.items() if k in _REQUEST_HEADERS}
    # No forwarding of user-controlled Host, Forwarded, X-Forwarded-*, X-Real-IP,
    # content-length or connection headers. Uvicorn proxy_headers is disabled.
    forwarded["accept-encoding"] = "identity"
    url = "http://taskflow-local" + path + ("?" + query if query else "")
    request = client.build_request(method, url, headers=forwarded, content=body)
    # A pooled HTTP client's cookie jar must NEVER become cross-user state.
    # build_request may merge its jar, so explicitly replace the Cookie field.
    request.headers.pop("cookie", None)
    if "cookie" in forwarded:
        request.headers["cookie"] = forwarded["cookie"]
    response = await client.send(request, stream=True, follow_redirects=False)
    try:
        media = response.headers.get("content-type", "").split(";", 1)[0].lower()
        if media == "text/event-stream":
            return reply(501, STREAMING_REASON)
        if path in DIAGRAM_PATHS.values() and response.status_code == 200:
            return await _relay_diagram(data, response, media)
        if media and not (media.startswith("text/") or media in {
            "application/json", "application/javascript", "application/xml", "image/svg+xml"}):
            return reply(502, "Unsupported binary response from application")
        chunks, size = [], 0
        async for chunk in response.aiter_bytes():
            size += len(chunk)
            if size > MAX_RESPONSE:
                return reply(502, "Application response exceeds relay limit")
            chunks.append(chunk)
        text = b"".join(chunks).decode("utf-8", errors="strict")
        out = [f"{k}: {v}" for k, v in response.headers.multi_items() if k.lower() in _RESPONSE_HEADERS]
        if not any(h.lower().startswith("cache-control:") for h in out):
            out.append("Cache-Control: no-store")
        return {"status_code": response.status_code, "body": text, "headers": out}
    finally:
        await response.aclose()
        client.cookies.clear()


async def _relay_diagram(data, response, media):
    """Deliver only a bounded, complete PNG over the provider's response channel."""
    writer = data.get("response")
    if not isinstance(writer, ChannelWriter):
        return reply(502, "Diagram response channel unavailable")
    if media != "image/png":
        return reply(502, "Invalid diagram content type")
    content = bytearray()
    async for chunk in response.aiter_bytes():
        if len(content) + len(chunk) > MAX_DIAGRAM_BYTES:
            return reply(502, "Diagram exceeds relay limit")
        content.extend(chunk)
    if not content.startswith(PNG_SIGNATURE):
        return reply(502, "Invalid PNG diagram")

    headers = {
        key: value for key, value in response.headers.items()
        if key in _RESPONSE_HEADERS and key != "set-cookie"
    }
    headers.update({
        "content-type": "image/png",
        "content-length": str(len(content)),
        "x-content-type-options": "nosniff",
        "cache-control": "no-store",
    })
    # Control messages precede the binary frames, matching stream-edge's contract.
    await writer.send_message_async(json.dumps({"type": "set_status", "status_code": 200}))
    await writer.send_message_async(json.dumps({"type": "set_headers", "headers": headers}))
    await writer.write(bytes(content))
    await writer.close_async()
    return None


class Transport:
    def __init__(self, engine=None):
        self.engine = engine or iii_client.EngineClient()
        self.client = None
        self.loop = None
        self.handles = []
        self.active = set()
        self.started = False
        self.stopping = False
        self.bindings_verified = False
        self.probe_token = str(uuid4())
        self.probe_task = None
        self.tempdir = None
        self.socket_path = None
        self.gate = None

    async def start(self):
        if self.started:
            return
        if self.stopping:
            raise RuntimeError("transport cannot restart after close")
        self.loop = asyncio.get_running_loop()
        self.gate = asyncio.Semaphore(32)
        # Per-process private directory avoids unlinking another replica's socket.
        self.tempdir = tempfile.TemporaryDirectory(prefix="taskflow-ui-")
        self.socket_path = str(Path(self.tempdir.name) / "app.sock")
        self.client = httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=self.socket_path, retries=0),
            timeout=httpx.Timeout(10, connect=2, pool=2),
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
            follow_redirects=False, trust_env=False,
        )
        try:
            iii_client.set_owner(self.engine)
            await self.engine.start()
            self.started = True
        except BaseException:
            await self.close()
            raise

    def register(self):
        if self.handles or self.engine.client is None:
            return
        try:
            self.handles.append(self.engine.client.register_function(
                "ui::http_entry", self.entry,
                description="Bounded TaskFlow HTTP relay; UTF-8 responses and four approved PNG channels, no SSE or trusted peer-IP forwarding",
                request_format=REQUEST_SCHEMA, response_format=RESPONSE_SCHEMA,
            ))
            for path, method in _HTTP_BINDINGS:
                self.handles.append(self.engine.client.observe({
                    "function_id": "http::on-request",
                    "args": {"path": path, "method": method},
                }, "ui::http_entry"))
            # SDK retains each UUID for reconnect replay. Do not list+register,
            # adopt a different owner's binding, or re-register on reconnect.
            # HTTP provider atomically rejects same-route/different-ID conflicts.
            # Observer state and the end-to-end probe both gate readiness.
            self.probe_task = self.loop.create_task(self.verify_bindings())
        except BaseException:
            self.unregister()
            raise

    async def verify_bindings(self):
        # An unpredictable response identifies this process, rather than a stale
        # replica or a conflicting owner. Never send sessions through this client.
        edge = os.environ.get("HTTP_EDGE_URL", "http://127.0.0.1:3111").rstrip("/")
        try:
            base = urlsplit(edge)
            port = base.port or (443 if base.scheme == "https" else 80)
            if (base.scheme not in {"http", "https"} or not base.hostname
                    or base.username is not None or base.query or base.fragment):
                raise ValueError("invalid HTTP probe base")
        except ValueError:
            logger.error("HTTP_EDGE_URL must be an HTTP(S) base URL without credentials, query, or fragment")
            return
        logger.info("UI HTTP probe uses %s host=%s port=%s", base.scheme, base.hostname, port)
        # The SQLite production image has a supervisor heartbeat; the cloud
        # runtime must explicitly verify auth has finished database bootstrap.
        require_auth = os.environ.get("DOMAIN_DB_DIALECT") == "postgres"
        async with httpx.AsyncClient(timeout=3, trust_env=False, follow_redirects=False) as probe:
            while not self.stopping:
                self.bindings_verified = False
                target = "HTTP worker"
                try:
                    response = await probe.get(edge + "/healthz")
                    if response.status_code != 200:
                        logger.warning("UI HTTP worker probe returned %s for /healthz", response.status_code)
                    elif response.headers.get("x-taskflow-probe") != self.probe_token:
                        logger.warning("UI HTTP worker /healthz did not reach this UI instance")
                    else:
                        target = "local Unix socket"
                        local = await self.client.get("http://taskflow-local/healthz")
                        verified = (
                            self.engine.connected and all(handle.state == "active" for handle in self.handles[1:])
                            and local.status_code == 200
                        )
                        if verified and require_auth:
                            try:
                                auth = await self.engine.call("auth::ready", {}, timeout_ms=3000)
                                verified = isinstance(auth, Mapping) and auth.get("ready") is True
                            except Exception:
                                verified = False
                            if not verified:
                                logger.warning("UI HTTP route is reachable but auth is not ready")
                        self.bindings_verified = verified
                except (httpx.HTTPError, OSError) as exc:
                    # No URLs, response content or probe tokens in deployment logs.
                    logger.warning("UI %s probe failed (%s); readiness remains false", target, type(exc).__name__)
                await asyncio.sleep(5)

    def unregister(self):
        for handle in reversed(self.handles):
            try:
                if hasattr(handle, "dispose"):
                    handle.dispose()
                else:
                    handle.unregister()
            except Exception:
                logger.exception("Failed to unregister an owned UI handle")
        self.handles.clear()
        self.bindings_verified = False

    def readiness(self):
        ready = self.started and not self.stopping and self.engine.connected and self.bindings_verified
        deployment_marker = os.environ.get("TASKFLOW_DEPLOYMENT_READY_FILE")
        if deployment_marker:
            try:
                # The Railway supervisor refreshes this only while every worker is ready.
                ready = ready and time.time() - Path(deployment_marker).stat().st_mtime < 20
            except OSError:
                ready = False
        return {"ready": ready, "engine_connected": self.engine.connected,
                "bindings_verified": self.bindings_verified, "streaming": "disabled",
                "verification": "owned HTTP health route and local application self-probe"}

    async def entry(self, data):
        if self.loop is None or self.loop.is_closed() or self.stopping:
            return reply(503, "UI lifecycle unavailable")
        # The owned application loop is ours, not an SDK private attribute.
        if asyncio.get_running_loop() is self.loop:
            return await self.handle(data)
        future = asyncio.run_coroutine_threadsafe(self.handle(data), self.loop)
        try:
            return await asyncio.wrap_future(future)
        except asyncio.CancelledError:
            future.cancel()
            raise

    async def handle(self, data):
        if self.stopping:
            return reply(503, "UI shutting down")
        task = asyncio.current_task()
        self.active.add(task)
        try:
            async with asyncio.timeout(REQUEST_SECONDS):
                async with self.gate:
                    method, path, _, _ = request_parts(data)
                    if path == "/healthz" and method == "GET":
                        result = reply(200, "alive")
                        result["headers"].append("X-TaskFlow-Probe: " + self.probe_token)
                        return result
                    if path == "/readyz" and method == "GET":
                        status = self.readiness()
                        return reply(200 if status["ready"] else 503, json.dumps(status))
                    return await _relay(data, self.client)
        except BadRequest as exc:
            return reply(exc.status, str(exc))
        except (TimeoutError, httpx.TimeoutException):
            return reply(504, "Application request timed out")
        except Exception:
            reference = str(uuid4())
            logger.exception("UI relay failed reference=%s", reference)
            return reply(502, "TaskFlow temporarily unavailable. Reference: " + reference)
        finally:
            self.active.discard(task)

    async def close(self):
        self.stopping = True
        if self.probe_task is not None:
            self.probe_task.cancel()
            await asyncio.gather(self.probe_task, return_exceptions=True)
            self.probe_task = None
        self.unregister()
        tasks = tuple(self.active)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        try:
            await self.engine.close()
        finally:
            iii_client.set_owner(None)
            if self.client is not None:
                await self.client.aclose()
                self.client = None
            if self.tempdir is not None:
                self.tempdir.cleanup()
                self.tempdir = None
            self.started = False


def build_app(transport):
    from app import app
    import routes.index  # noqa: F401
    import routes.login  # noqa: F401
    import routes.tasks  # noqa: F401
    from starlette.routing import Route

    async def health(request):
        return JSONResponse({"alive": True}, headers={"Cache-Control": "no-store"})

    async def ready(request):
        result = transport.readiness()
        return JSONResponse(result, status_code=200 if result["ready"] else 503,
                            headers={"Cache-Control": "no-store"})

    async def events(request):
        return JSONResponse({"error": "streaming_unsupported", "message": STREAMING_REASON},
                            status_code=501, headers={"Cache-Control": "no-store"})

    # Plain Starlette routes bypass authentication beforeware for probes and
    # deterministic unsupported-feature reporting; no session data is exposed.
    app.router.routes[0:0] = [Route("/healthz", health), Route("/readyz", ready), Route("/events", events)]
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        async with original(application):
            try:
                transport.register()
                yield
            finally:
                await transport.close()
    app.router.lifespan_context = lifespan
    return app


async def serve():
    import uvicorn
    transport = Transport()
    try:
        application = build_app(transport)
        await transport.start()
        server = uvicorn.Server(uvicorn.Config(
            application, uds=transport.socket_path, loop="asyncio", log_level="info",
            proxy_headers=False, timeout_graceful_shutdown=20,
        ))
        await server.serve()
    finally:
        await transport.close()


if __name__ == "__main__":
    asyncio.run(serve())
