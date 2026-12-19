import asyncio
import base64
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from probe import DirectoryProbeMiddleware  # noqa: E402

PAYLOAD = {
    "x402Version": 2,
    "resource": {"url": "https://koreadoccheck.onrender.com/v1/check",
                 "serviceName": "KoreaDocCheck"},
    "accepts": [{"scheme": "exact", "network": "eip155:8453",
                 "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                 "amount": "10000",
                 "payTo": "0x000000000000000000000000000000000000dEaD",
                 "maxTimeoutSeconds": 300,
                 "extra": {"name": "USD Coin", "version": "2"}}],
    "extensions": {"bazaar": {"info": {}}},
}
HEADER = base64.b64encode(json.dumps(PAYLOAD).encode())


class FakeDownstream:
    """Stands in for guard + x402 payment middleware + FastAPI."""

    def __init__(self):
        self.seen = []

    async def __call__(self, scope, receive, send):
        self.seen.append((scope["method"], scope["path"],
                          scope.get("koreadoccheck_probe", False)))
        if scope["path"] == "/v1/check" and scope["method"] == "POST":
            # SDK-style 402: requirements only in the header, empty-ish body.
            body = b"{}"
            await send({"type": "http.response.start", "status": 402,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"content-length", str(len(body)).encode()),
                                    (b"payment-required", HEADER)]})
            await send({"type": "http.response.body", "body": body})
        elif scope["path"] == "/v1/sample":
            body = b'{"sample": true}'
            await send({"type": "http.response.start", "status": 200,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
        else:
            body = b'{"detail": "Method Not Allowed"}'
            await send({"type": "http.response.start", "status": 405,
                        "headers": [(b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})


def run(middleware, method, path="/v1/check", headers=()):
    scope = {"type": "http", "method": method, "path": path,
             "headers": list(headers)}
    messages = []

    async def receive():
        return {"type": "http.request", "body": b"{}", "more_body": False}

    async def send(message):
        messages.append(message)

    asyncio.run(middleware(scope, receive, send))
    start = next(m for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages
                    if m["type"] == "http.response.body")
    return start["status"], dict(start["headers"]), body


class DirectoryProbeTests(unittest.TestCase):
    def setUp(self):
        self.downstream = FakeDownstream()
        self.mw = DirectoryProbeMiddleware(self.downstream)

    def test_get_probe_returns_402_with_accepts_in_header_and_body(self):
        status, headers, body = run(self.mw, "GET")
        self.assertEqual(status, 402)
        self.assertEqual(headers[b"payment-required"], HEADER)
        payload = json.loads(body)
        self.assertEqual(payload["accepts"], PAYLOAD["accepts"])
        self.assertEqual(payload["accepts"][0]["network"], "eip155:8453")
        self.assertEqual(int(headers[b"content-length"]), len(body))
        # Downstream saw an unpaid POST probe, flagged for the rate guard.
        self.assertEqual(self.downstream.seen, [("POST", "/v1/check", True)])

    def test_head_probe_returns_402_headers_without_body(self):
        status, headers, body = run(self.mw, "HEAD")
        self.assertEqual(status, 402)
        self.assertEqual(headers[b"payment-required"], HEADER)
        self.assertEqual(body, b"")
        self.assertGreater(int(headers[b"content-length"]), 0)

    def test_get_with_payment_signature_refused_without_charge(self):
        status, headers, body = run(
            self.mw, "GET", headers=[(b"payment-signature", b"abc")])
        self.assertEqual(status, 405)
        self.assertEqual(headers[b"allow"], b"POST")
        self.assertEqual(self.downstream.seen, [])  # never reached payment

    def test_post_unpaid_402_body_mirrors_accepts(self):
        status, headers, body = run(self.mw, "POST")
        self.assertEqual(status, 402)
        self.assertEqual(headers[b"payment-required"], HEADER)
        self.assertEqual(json.loads(body)["accepts"], PAYLOAD["accepts"])
        self.assertEqual(self.downstream.seen, [("POST", "/v1/check", False)])

    def test_other_paths_pass_through_unchanged(self):
        status, headers, body = run(self.mw, "POST", path="/v1/sample")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"sample": True})


class MainnetMetadataTests(unittest.TestCase):
    def test_no_testnet_in_served_metadata(self):
        for name in ("service-metadata.json", "openapi.json", "llms.txt",
                     "listing-copy.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("84532", text, name)
            self.assertNotIn("Sepolia", text, name)

    def test_metadata_networks_mainnet_only(self):
        meta = json.loads((ROOT / "service-metadata.json").read_text())
        self.assertEqual(meta["pricing"]["networks"], ["eip155:8453"])

    def test_openapi_documents_probe_and_mainnet(self):
        spec = json.loads((ROOT / "openapi.json").read_text())
        check = spec["paths"]["/v1/check"]
        for method in ("get", "head", "post"):
            self.assertIn("402", check[method]["responses"])
        self.assertEqual(spec["x-x402"]["network"], "eip155:8453")
        self.assertIn("8453", spec["servers"][0]["description"])


if __name__ == "__main__":
    unittest.main()
