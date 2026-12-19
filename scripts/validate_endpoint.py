#!/usr/bin/env python3
"""Validate a deployed KoreaDocCheck endpoint without paying.

Checks /health, free /v1/sample, and that unpaid POST /v1/check returns
402 with a decodable PAYMENT-REQUIRED header carrying bazaar discovery
metadata. Usage: python3 scripts/validate_endpoint.py https://your-host
"""
import base64
import json
import sys
import urllib.error
import urllib.request

EXAMPLE = {"text": "견적서\n사업자등록번호 123-45-67891\n공급가액 1,000,000원\n"
                   "부가세 100,000원\n합계금액 1,100,000원\n발행일 2026-12-19"}


def call(base, method, path, payload=None):
    req = urllib.request.Request(
        base + path, method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    base = sys.argv[1].rstrip("/")
    failures = []

    status, _, body = call(base, "GET", "/health")
    print(f"GET /health -> {status} {body[:200]!r}")
    if status != 200:
        failures.append("health")

    status, _, body = call(base, "POST", "/v1/sample", EXAMPLE)
    print(f"POST /v1/sample -> {status}")
    if status != 200 or not json.loads(body).get("sample"):
        failures.append("sample")

    status, headers, _ = call(base, "POST", "/v1/check", EXAMPLE)
    print(f"POST /v1/check (unpaid) -> {status}")
    if status != 402:
        failures.append("check_not_402")
    header = headers.get("PAYMENT-REQUIRED")
    if not header:
        failures.append("missing_PAYMENT-REQUIRED")
    else:
        quote = json.loads(base64.b64decode(header))
        accepts = (quote.get("accepts") or [{}])[0]
        print("accepts:", json.dumps(accepts, ensure_ascii=False))
        print("resource:", json.dumps(quote.get("resource"), ensure_ascii=False))
        if quote.get("x402Version") != 2 or accepts.get("scheme") != "exact":
            failures.append("bad_quote")
        bazaar = (quote.get("extensions") or {}).get("bazaar") or {}
        info_input = ((bazaar.get("info") or {}).get("input") or {})
        if info_input.get("method") != "POST" or "schema" not in bazaar:
            failures.append("missing_bazaar_discovery")
        else:
            print("bazaar discovery metadata: present")

    for path in ("/llms.txt", "/openapi.json", "/terms", "/privacy", "/v1/pricing"):
        status, _, _ = call(base, "GET", path)
        print(f"GET {path} -> {status}")
        if status != 200:
            failures.append(path)

    if failures:
        print("FAILED:", ", ".join(failures))
        return 1
    print("OK: endpoint is x402-ready (no payment was made)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
