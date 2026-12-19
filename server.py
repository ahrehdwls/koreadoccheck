#!/usr/bin/env python3
"""KoreaDocCheck MVP: HTTP API with a mock x402 payment gate.

Stdlib only. Local/demo use. Real x402 settlement is NOT implemented:
PAYMENT_MODE=mock accepts X-Mock-Payment: demo-paid for local testing.
Any other mode refuses paid calls until a facilitator is wired in after approval.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
import time
from collections import defaultdict, deque
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from core import check_document

PRICE_USD = os.environ.get("PRICE_USD", "0.01")
PRICE_ATOMIC = str(int(round(float(PRICE_USD) * 1_000_000)))  # USDC: 6 decimals
FREE_QUOTA_PER_DAY = int(os.environ.get("FREE_QUOTA_PER_DAY", "3"))
RATE_LIMIT_PER_MINUTE = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "30"))
MAX_BODY_BYTES = int(os.environ.get("MAX_BODY_BYTES", "65536"))
MAX_TEXT_CHARS = int(os.environ.get("MAX_TEXT_CHARS", "20000"))
PAYMENT_MODE = os.environ.get("PAYMENT_MODE", "mock")
X402_NETWORK = os.environ.get("X402_NETWORK", "eip155:84532")  # Base Sepolia testnet
X402_ASSET = os.environ.get("X402_ASSET", "0x036CbD53842c5426634e7929541eC2318f3dCF7e")
X402_PAY_TO = os.environ.get("X402_PAY_TO", "0x0000000000000000000000000000000000000000")
USAGE_LOG = Path(os.environ.get("USAGE_LOG", Path(__file__).with_name("usage.jsonl")))

_lock = threading.Lock()
_hits: dict[str, deque] = defaultdict(deque)
_free_used: dict[tuple[str, str], int] = defaultdict(int)


def payment_required(resource_url: str) -> dict:
    return {
        "x402Version": 2,
        "error": "Payment required",
        "resource": {
            "url": resource_url,
            "description": ("Deterministic checks for Korean business document text: "
                            "business registration number checksum, supply amount/VAT/total "
                            "arithmetic, calendar date validity, Korean mojibake hints, and "
                            "PII redaction. Returns structured JSON findings. Checksum "
                            "validity does not prove a business exists or is active. Free "
                            "summary sample at POST /v1/sample; full check at POST /v1/check."),
            "mimeType": "application/json",
            "serviceName": "KoreaDocCheck",
            "tags": ["korea", "document-check", "vat", "business-number", "pii-redaction"],
        },
        # Shape preview only: production app.py generates this via the official
        # SDK declare_discovery_extension helper; hand-rolled declarations are
        # not relied on for cataloging.
        "extensions": {"bazaar": {"info": {
            "input": {"type": "http", "method": "POST", "bodyType": "json",
                      "body": {"text": "견적서\n사업자등록번호 123-45-67891\n공급가액 1,000,000원\n부가세 100,000원\n합계금액 1,100,000원\n발행일 2026-12-19",
                               "reference_date": "2026-12-19"}},
            "output": {"type": "json",
                       "example": {"ok": True, "summary": {"business_numbers_found": 1,
                                   "amount_checks_passed": 2, "amount_checks_total": 2,
                                   "errors": 0, "warnings": 0}, "findings": []}},
        }}},
        "accepts": [{
            "scheme": "exact",
            "network": X402_NETWORK,
            "amount": PRICE_ATOMIC,
            "asset": X402_ASSET,
            "payTo": X402_PAY_TO,
            "maxTimeoutSeconds": 60,
            "extra": {"name": "USDC", "version": "2"},
        }],
    }


def log_usage(event: dict) -> None:
    event = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **event}
    with _lock:
        with USAGE_LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")


class Handler(BaseHTTPRequestHandler):
    server_version = "KoreaDocCheck/0.1"

    def log_message(self, *args):  # keep stdout clean; usage goes to JSONL
        pass

    def _send(self, status: int, payload, headers: dict | None = None,
              content_type: str = "application/json"):
        body = payload if isinstance(payload, bytes) else (
            payload.encode() if isinstance(payload, str)
            else json.dumps(payload, ensure_ascii=False).encode())
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _rate_limited(self) -> bool:
        now = time.time()
        with _lock:
            bucket = _hits[self.client_address[0]]
            while bucket and bucket[0] < now - 60:
                bucket.popleft()
            if len(bucket) >= RATE_LIMIT_PER_MINUTE:
                return True
            bucket.append(now)
            return False

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY_BYTES:
            raise ValueError(f"body must be 1..{MAX_BODY_BYTES} bytes")
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            raise ValueError("Content-Type must be application/json")
        data = json.loads(self.rfile.read(length).decode("utf-8"))
        text = data.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text is required")
        if len(text) > MAX_TEXT_CHARS:
            raise ValueError(f"text exceeds {MAX_TEXT_CHARS} characters")
        return data

    def do_GET(self):
        if self.path in ("/", "/health"):
            return self._send(200, {"service": "KoreaDocCheck", "status": "ok",
                                    "payment_mode": PAYMENT_MODE,
                                    "price_usd_per_call": PRICE_USD,
                                    "free_quota_per_day": FREE_QUOTA_PER_DAY})
        if self.path == "/v1/pricing":
            return self._send(200, {
                "sample": {"path": "/v1/sample", "price_usd": "0",
                           "limits": "summary only, text <= 2000 chars"},
                "check": {"path": "/v1/check", "price_usd": PRICE_USD,
                          "free_quota_per_day_per_ip": FREE_QUOTA_PER_DAY,
                          "payment": "x402 exact, USDC (mock gate in this MVP)"},
            })
        static = {"/llms.txt": ("llms.txt", "text/plain"),
                  "/terms": ("legal/terms.md", "text/plain"),
                  "/privacy": ("legal/privacy.md", "text/plain"),
                  "/openapi.json": ("openapi.json", "application/json"),
                  "/service-metadata.json": ("service-metadata.json", "application/json")}
        if self.path in static:
            name, ctype = static[self.path]
            path = Path(__file__).with_name(name)
            if path.exists():
                return self._send(200, path.read_bytes(), content_type=ctype)
            return self._send(404, {"error": "not_found"})
        if self.path == "/openapi.json":
            return self._send(200, openapi())
        return self._send(404, {"error": "not_found"})

    def do_POST(self):
        if self.path not in ("/v1/sample", "/v1/check"):
            return self._send(404, {"error": "not_found"})
        if self._rate_limited():
            return self._send(429, {"error": "rate_limited"},
                              {"Retry-After": "60"})
        try:
            data = self._read_json()
        except (ValueError, json.JSONDecodeError) as exc:
            return self._send(400, {"error": "bad_request", "detail": str(exc)})

        text = data["text"]
        digest = hashlib.sha256(text.encode()).hexdigest()[:16]
        reference = data.get("reference_date")

        if self.path == "/v1/sample":
            if len(text) > 2000:
                return self._send(400, {"error": "sample_text_too_long",
                                        "detail": "sample allows <= 2000 chars; use /v1/check"})
            result = check_document(text, reference, include_redacted_text=False)
            log_usage({"endpoint": "sample", "chars": len(text), "sha256_16": digest,
                       "paid": False})
            return self._send(200, {"sample": True, "summary": result["summary"],
                                    "findings": result["findings"],
                                    "disclaimer": result["disclaimer"]})

        # /v1/check payment gate
        ip = self.client_address[0]
        today = date.today().isoformat()
        mock_paid = (PAYMENT_MODE == "mock"
                     and self.headers.get("X-Mock-Payment") == "demo-paid")
        has_signature = bool(self.headers.get("PAYMENT-SIGNATURE"))
        with _lock:
            free_left = FREE_QUOTA_PER_DAY - _free_used[(ip, today)]
            use_free = free_left > 0 and not mock_paid and not has_signature
            if use_free:
                _free_used[(ip, today)] += 1
                free_left -= 1
        if has_signature and PAYMENT_MODE != "mock":
            log_usage({"endpoint": "check", "chars": len(text), "sha256_16": digest,
                       "paid": False, "outcome": "facilitator_not_configured"})
            return self._send(501, {"error": "payment_not_configured",
                                    "detail": "Real x402 facilitator/wallet not wired in this MVP."})
        if not use_free and not mock_paid:
            quote = payment_required(f"http://{self.headers.get('Host', 'localhost')}/v1/check")
            encoded = base64.b64encode(json.dumps(quote).encode()).decode()
            log_usage({"endpoint": "check", "chars": len(text), "sha256_16": digest,
                       "paid": False, "outcome": "402"})
            return self._send(402, {"error": "payment_required",
                                    "price_usd": PRICE_USD,
                                    "free_quota_exhausted": True,
                                    "x402": quote},
                              {"PAYMENT-REQUIRED": encoded})

        result = check_document(text, reference, include_redacted_text=True)
        log_usage({"endpoint": "check", "chars": len(text), "sha256_16": digest,
                   "paid": bool(mock_paid), "free_quota": bool(use_free),
                   "price_usd": PRICE_USD if mock_paid else "0"})
        headers = {"X-Free-Quota-Remaining": str(max(free_left, 0))}
        if mock_paid:
            receipt = {"success": True, "mock": True, "network": X402_NETWORK,
                       "amount": PRICE_ATOMIC, "payTo": X402_PAY_TO}
            headers["PAYMENT-RESPONSE"] = base64.b64encode(
                json.dumps(receipt).encode()).decode()
        return self._send(200, result, headers)


def openapi() -> dict:
    body = {"type": "object", "required": ["text"], "properties": {
        "text": {"type": "string", "maxLength": MAX_TEXT_CHARS},
        "reference_date": {"type": "string", "format": "date"}}}
    return {"openapi": "3.1.0",
            "info": {"title": "KoreaDocCheck", "version": "0.1.0",
                     "description": "Korean business document checks for AI agents. "
                                    f"Full check ${PRICE_USD}/call via x402 after free quota."},
            "paths": {
                "/v1/sample": {"post": {"summary": "Free summary-only sample",
                                        "requestBody": {"content": {"application/json": {"schema": body}}},
                                        "responses": {"200": {"description": "Summary and findings"}}}},
                "/v1/check": {"post": {"summary": "Full document check (x402 paid)",
                                       "requestBody": {"content": {"application/json": {"schema": body}}},
                                       "responses": {"200": {"description": "Full result"},
                                                     "402": {"description": "x402 Payment Required"}}}},
            }}


def main():
    port = int(os.environ.get("PORT", "4021"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"KoreaDocCheck listening on http://127.0.0.1:{port} (payment_mode={PAYMENT_MODE})")
    server.serve_forever()


if __name__ == "__main__":
    main()
