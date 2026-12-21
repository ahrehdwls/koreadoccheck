#!/usr/bin/env python3
"""Validate a deployed KoreaDocCheck endpoint without paying.

Checks /health, free /v1/sample, that unpaid POSTs to every paid route
return 402 with a decodable PAYMENT-REQUIRED header carrying bazaar
discovery metadata at the expected per-route price, that directory
GET/HEAD probes return the same 402 with `accepts` mirrored in the JSON
body, and that /v1/stats answers.
Usage: python3 scripts/validate_endpoint.py https://your-host
"""
import base64
import http.client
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
        headers={"Content-Type": "application/json",
                 "Accept-Encoding": "identity"})
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            try:
                body = resp.read()
            except http.client.IncompleteRead as exc:
                body = exc.partial
            return resp.status, resp.headers, body
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
        except http.client.IncompleteRead as exc:
            body = exc.partial
        return e.code, e.headers, body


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

    status, _, body = call(base, "POST", "/v1/free",
                           {"service": "json-fix",
                            "text": "{name: 'kim', ok: True}"})
    print(f"POST /v1/free (json-fix) -> {status}")
    try:
        free_body = json.loads(body)
    except Exception:
        free_body = {}
    if status != 200 or not free_body.get("_free_tier"):
        failures.append("free_tier")

    status, headers, body = call(base, "POST", "/v1/check", EXAMPLE)
    print(f"POST /v1/check (unpaid) -> {status}")
    if status != 402:
        failures.append("check_not_402")
    try:
        if not json.loads(body).get("accepts"):
            failures.append("post_402_body_missing_accepts")
    except Exception:
        failures.append("post_402_body_not_json")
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

    # Directory probes: GET/HEAD must return the same 402 quote, not 405.
    for method in ("GET", "HEAD"):
        status, headers, body = call(base, method, "/v1/check")
        print(f"{method} /v1/check (probe) -> {status}")
        if status != 402 or not headers.get("PAYMENT-REQUIRED"):
            failures.append(f"{method.lower()}_probe_not_402")
        elif method == "GET":
            try:
                probe_accepts = json.loads(body).get("accepts") or []
                if not probe_accepts:
                    failures.append("get_probe_body_missing_accepts")
                else:
                    print("probe accepts:", json.dumps(probe_accepts[0],
                                                        ensure_ascii=False))
            except Exception:
                failures.append("get_probe_body_not_json")

    # Batch-1 paid routes: per-route pricing must show in the 402 quote.
    for path, amount in (("/v1/extract", "10000"),
                         ("/v1/korean-text", "2000"),
                         ("/v1/business-days", "2000"),
                         ("/v1/html-to-markdown", "2000"),
                         ("/v1/json-fix", "1000"),
                         ("/v1/csv-check", "2000"),
                         ("/v1/x402-quote-check", "3000"),
                         ("/v1/rag-preflight", "3000"),
                         ("/v1/payload-preflight", "2000"),
                         ("/v1/evm-calldata-check", "5000")):
        for method in ("GET", "POST"):
            status, headers, body = call(base, method, path,
                                         {} if method == "POST" else None)
            print(f"{method} {path} (unpaid) -> {status}")
            header = headers.get("PAYMENT-REQUIRED")
            if status != 402 or not header:
                failures.append(f"{path}_{method.lower()}_not_402")
                continue
            quote = json.loads(base64.b64decode(header))
            got = (quote.get("accepts") or [{}])[0].get("amount")
            if got != amount:
                failures.append(f"{path}_amount_{got}_ne_{amount}")
            try:
                if not json.loads(body).get("accepts"):
                    failures.append(f"{path}_body_missing_accepts")
            except Exception:
                failures.append(f"{path}_body_not_json")

    for path in ("/llms.txt", "/openapi.json", "/terms", "/privacy",
                 "/v1/pricing", "/v1/stats"):
        status, _, _ = call(base, "GET", path)
        print(f"GET {path} -> {status}")
        if status != 200:
            failures.append(path)

    # Discovery manifest must list every paid route at catalog prices.
    status, _, body = call(base, "GET", "/.well-known/x402")
    print(f"GET /.well-known/x402 -> {status}")
    if status != 200:
        failures.append("manifest_not_200")
    else:
        resources = json.loads(body).get("resources") or []
        if len(resources) != 11:
            failures.append(f"manifest_resources_{len(resources)}_ne_11")
        for resource in resources:
            accept = (resource.get("accepts") or [{}])[0]
            if accept.get("network") != "eip155:8453" \
                    or not accept.get("payTo") or not accept.get("amount"):
                failures.append("manifest_bad_accept")
                break

    if failures:
        print("FAILED:", ", ".join(failures))
        return 1
    print("OK: endpoint is x402-ready (no payment was made)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
