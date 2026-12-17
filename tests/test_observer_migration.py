"""HTTP bindings use the 0.26 observer contract and dispose before the target."""
import asyncio
from types import SimpleNamespace

from main import Transport, _HTTP_BINDINGS


def test_http_registration_and_disposal():
    calls = []

    class Function:
        def unregister(self):
            calls.append(("unregister",))

    class Observer:
        state = "active"

        def dispose(self):
            calls.append(("dispose",))

    class Client:
        def register_function(self, function_id, handler, **kwargs):
            calls.append(("function", function_id))
            return Function()

        def observe(self, source, target):
            calls.append(("observe", source, target))
            return Observer()

    async def check():
        transport = Transport(engine=SimpleNamespace(client=Client()))
        transport.loop = asyncio.get_running_loop()

        async def no_probe():
            return

        transport.verify_bindings = no_probe
        transport.register()
        await transport.probe_task
        assert calls[0] == ("function", "ui::http_entry")
        assert calls[1:] == [
            ("observe", {"function_id": "http::on-request", "args": {"path": path, "method": method}}, "ui::http_entry")
            for path, method in _HTTP_BINDINGS
        ]
        calls.clear()
        transport.unregister()
        assert calls == [("dispose",)] * len(_HTTP_BINDINGS) + [("unregister",)]
        assert transport.handles == []
        assert transport.bindings_verified is False

    asyncio.run(check())
