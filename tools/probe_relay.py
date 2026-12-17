import asyncio
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "workers", "webui", "src")

# Execute only the head of main.py (imports + relay functions). This avoids
# constructing the SDK client (which happens below the app factory).
src = open(os.path.join(SRC, "main.py")).read()
head = src.split("SKIP_ANON = ")[0]
# Second segment: the http-entry constants + relay functions (up to the
# engine-surface section). Pure functions - safe to run standalone.
seg = "_HTTP_BINDINGS = [" + src.split("_HTTP_BINDINGS = [")[1].split("def register_engine_functions")[0]
# Stub the app-framework imports the head pulls in; only the relay needs to run.
import types

for mod in ("fasthtml", "fasthtml.common", "iii", "iii.errors", "starlette", "starlette.middleware", "starlette.middleware.sessions"):
    sys.modules.setdefault(mod, types.ModuleType(mod))
common = sys.modules["fasthtml.common"]
for name in ("APIRouter", "Beforeware", "EventStream", "fast_app"):
    setattr(common, name, lambda *a, **k: None)
sess = sys.modules["starlette.middleware.sessions"]
sess.SessionMiddleware = object
errmod = sys.modules["iii.errors"]

class _IE(Exception):
    pass

errmod.InvocationError = _IE
# Stub the project-local modules the head imports; only the relay runs.
for local in ("iii_client", "auth", "errors", "routes", "routes.index", "routes.login", "routes.tasks", "sse_bridge"):
    m = types.ModuleType(local)
    sys.modules[local] = m
# Attributes the head references at import time:
sys.modules["auth"].SESSION_SECRET = "stub"
sys.modules["auth"].ensure_csrf = lambda *a, **k: None
sys.modules["auth"].login_required = lambda *a, **k: None
sys.modules["auth"].verify_csrf = lambda *a, **k: None
sys.modules["errors"].invocation_error_handler = None
sys.modules["errors"].not_found = None
sys.modules["errors"].server_error = None
sys.modules["routes.index"].index_router = None
sys.modules["routes.index"].require_auth = None
sys.modules["routes.login"].login_router = None
sys.modules["routes.tasks"].tasks_router = None
sys.modules["sse_bridge"].TASKS_STREAM = "tasks_events4"
sys.modules["sse_bridge"].on_task_event = None
sys.modules["sse_bridge"].set_ui_loop = None
sys.modules["sse_bridge"].subscribe = None
ns = {}
os.chdir(SRC)  # ui_proxy/ui_http_entry expect to run from the src dir
exec(compile(head, "main_head", "exec"), ns)
exec(compile(seg, "main_relay", "exec"), ns)


async def go():
    class RB:
        async def read_all(self):
            return b"csrf=cdca6e8250d31baec3d45b52dd399c8f&email=curltest@taskflow.dev&password=drive-through-1"

    payload = {
        "body": None,
        "headers": {
            "cookie": "session_=x",
        },
        "method": "POST",
        "path": "/login",
        "path_params": {},
        "query_params": {},
        "request_body": RB(),
        "response": object(),
        "trigger": {},
    }
    r = await ns["ui_http_entry"](dict(payload))
    print("branch-channel status:", r["status_code"], "| headers:", str(r.get("headers"))[:300])

    payload2 = dict(payload)
    payload2["body"] = {"csrf": "x", "email": "j@k.l", "password": "abcdefgh"}
    payload2["request_body"] = None
    r2 = await ns["ui_http_entry"](dict(payload2))
    print("branch-json status:", r2["status_code"], "| body head:", str(r2.get("body"))[:200])


asyncio.run(go())
