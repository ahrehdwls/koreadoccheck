"""Pre-payment input validation for paid POST routes.

The x402 payment middleware verifies a signature and settles around the
handler. Input errors must be a 400 that is never charged, so a signed
paid POST is parsed and run through its (deterministic, side-effect-free)
tool here, *before* the payment middleware sees it:

- Bad input -> 400 here; the payment middleware never runs, so no
  verification or settlement can happen for that request.
- Good input -> the computed result is stashed in the ASGI scope and the
  handler returns it after payment, so the tool runs exactly once.
- Unsigned POST -> passed through untouched, so unpaid probes still get
  the plain 402 quote (and no free compute).

This middleware sits inside the rate/size guard, so fake-signature
requests are rate-limited before any compute happens.
"""
from __future__ import annotations

import json

from probe import PAYMENT_HEADERS, _header


class PrevalidateMiddleware:
    """run_tool(key, data) -> result dict, raising ValueError on bad input."""

    def __init__(self, app, routes_by_path: dict, run_tool, max_body_bytes: int):
        self.app = app
        self.routes_by_path = routes_by_path  # path -> catalog key
        self.run_tool = run_tool
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope, receive, send):
        route_key = None
        if scope.get("type") == "http" and scope.get("method") == "POST":
            route_key = self.routes_by_path.get(scope.get("path"))
        headers = scope.get("headers") or []
        signed = any(_header(headers, name) for name in PAYMENT_HEADERS)
        if route_key is None or not signed:
            await self.app(scope, receive, send)
            return

        body = b""
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body") or b""
            if len(body) > self.max_body_bytes:
                await self._send_json(send, 413, {
                    "error": "body_too_large",
                    "detail": f"body exceeds {self.max_body_bytes} bytes; "
                              "not charged"})
                return
            if not message.get("more_body"):
                break

        try:
            data = json.loads(body) if body else None
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            data = None
        if not isinstance(data, dict):
            await self._send_json(send, 400, {
                "error": "bad_request",
                "detail": "JSON object body required; not charged"})
            return
        try:
            result = self.run_tool(route_key, data)
        except ValueError as exc:
            await self._send_json(send, 400, {
                "error": "bad_request",
                "detail": f"{exc}; not charged"})
            return

        scope = dict(scope)
        scope["koreadoccheck_result"] = result
        scope["koreadoccheck_data"] = data

        async def replay_receive():
            return {"type": "http.request", "body": body,
                    "more_body": False}

        await self.app(scope, replay_receive, send)

    @staticmethod
    async def _send_json(send, status: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length",
                                 str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
