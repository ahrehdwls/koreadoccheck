#!/usr/bin/env python3
"""KoreaDocCheck production app: FastAPI + official x402 SDK middleware.

Payment verification/settlement is delegated to a facilitator:
- FACILITATOR_PROVIDER=cdp    -> Coinbase CDP Facilitator (needs API keys)
- FACILITATOR_PROVIDER=public -> https://x402.org/facilitator (TESTNET ONLY)

Safety: config.load_config() refuses to start with a placeholder wallet,
missing CDP keys, the public facilitator on mainnet, or mainnet without
ALLOW_MAINNET=true. POST /v1/check is always paid in production (no free
quota) so unpaid probes and the Bazaar indexer receive a real 402;
POST /v1/sample stays free. Document text is never stored or logged.
"""
from __future__ import annotations

import hashlib
import json
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from config import (DESCRIPTION, EXAMPLE_INPUT, INPUT_SCHEMA, OUTPUT_EXAMPLE,
                    OUTPUT_SCHEMA, TAGS, Config, load_config)
from core import check_document
from probe import DirectoryProbeMiddleware

BASE = Path(__file__).parent
cfg: Config = load_config()  # raises ConfigError -> process refuses to start


def _facilitator_client():
    from x402.http import FacilitatorConfig, HTTPFacilitatorClient

    if cfg.facilitator_provider == "cdp":
        from cdp.x402 import create_facilitator_config

        return HTTPFacilitatorClient(
            create_facilitator_config(cfg.cdp_api_key_id, cfg.cdp_api_key_secret))
    return HTTPFacilitatorClient(FacilitatorConfig(url="https://x402.org/facilitator"))


def _payment_middleware():
    from x402.extensions.bazaar import (OutputConfig,
                                        bazaar_resource_server_extension,
                                        declare_discovery_extension)
    from x402.http import PaymentOption
    from x402.http.middleware.fastapi import PaymentMiddlewareASGI
    from x402.http.types import RouteConfig
    from x402.mechanisms.evm.exact import ExactEvmServerScheme
    from x402.server import x402ResourceServer

    server = x402ResourceServer(_facilitator_client())
    server.register(cfg.network, ExactEvmServerScheme())
    server.register_extension(bazaar_resource_server_extension)
    routes = {
        "POST /v1/check": RouteConfig(
            accepts=[PaymentOption(
                scheme="exact",
                pay_to=cfg.pay_to,
                price=f"${cfg.price_usd}",
                network=cfg.network,
            )],
            description=DESCRIPTION,
            mime_type="application/json",
            service_name="KoreaDocCheck",
            tags=TAGS,
            extensions=declare_discovery_extension(
                input=EXAMPLE_INPUT,
                input_schema=INPUT_SCHEMA,
                body_type="json",
                output=OutputConfig(example=OUTPUT_EXAMPLE, schema=OUTPUT_SCHEMA),
            ),
        )
    }
    return PaymentMiddlewareASGI, routes, server


app = FastAPI(title="KoreaDocCheck", version="0.2.0", description=DESCRIPTION,
              docs_url=None, redoc_url=None)

_hits: dict[str, deque] = defaultdict(deque)


def _log_usage(event: dict) -> None:
    # Stdout only (host filesystem is ephemeral); never the document text.
    print(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                      **event}, ensure_ascii=False), flush=True)


_middleware_cls, _routes, _server = _payment_middleware()
app.add_middleware(_middleware_cls, routes=_routes, server=_server)

# Guard added last => outermost: size/rate limits run before payment.
@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method == "POST" and not request.scope.get("koreadoccheck_probe"):
        length = int(request.headers.get("content-length") or 0)
        if length > cfg.max_body_bytes:
            return JSONResponse({"error": "body_too_large"}, status_code=413)
        ip = request.client.host if request.client else "unknown"
        now = time.time()
        bucket = _hits[ip]
        while bucket and bucket[0] < now - 60:
            bucket.popleft()
        if len(bucket) >= cfg.rate_limit_per_minute:
            return JSONResponse({"error": "rate_limited"}, status_code=429,
                                headers={"Retry-After": "60"})
        bucket.append(now)
    return await call_next(request)


# Outermost: directory GET/HEAD probes get the same 402 quote as an unpaid
# POST, and every 402 body mirrors the PAYMENT-REQUIRED payload (accepts).
app.add_middleware(DirectoryProbeMiddleware)


async def _read_text(request: Request, max_chars: int):
    try:
        data = await request.json()
    except Exception:
        return None, JSONResponse({"error": "bad_request",
                                   "detail": "JSON body required"}, status_code=400)
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        return None, JSONResponse({"error": "bad_request",
                                   "detail": "text is required"}, status_code=400)
    if len(text) > max_chars:
        return None, JSONResponse(
            {"error": "text_too_long",
             "detail": f"text exceeds {max_chars} characters"}, status_code=400)
    return (text, data.get("reference_date")), None


@app.get("/")
@app.get("/health")
async def health():
    return {"service": "KoreaDocCheck", "status": "ok", "network": cfg.network,
            "facilitator": cfg.facilitator_provider,
            "price_usd_per_call": cfg.price_usd}


@app.get("/v1/pricing")
async def pricing():
    return {
        "sample": {"path": "/v1/sample", "price_usd": "0",
                   "limits": "summary only, text <= 2000 chars"},
        "check": {"path": "/v1/check", "price_usd": cfg.price_usd,
                  "payment": f"x402 exact, USDC on {cfg.network}"},
    }


@app.post("/v1/sample")
async def sample(request: Request):
    parsed, error = await _read_text(request, 2000)
    if error:
        return error
    text, reference = parsed
    result = check_document(text, reference, include_redacted_text=False)
    _log_usage({"endpoint": "sample", "chars": len(text),
                "sha256_16": hashlib.sha256(text.encode()).hexdigest()[:16],
                "paid": False})
    return {"sample": True, "summary": result["summary"],
            "findings": result["findings"], "disclaimer": result["disclaimer"]}


@app.post("/v1/check")
async def check(request: Request):
    # Reached only after the x402 middleware verified and settled payment.
    parsed, error = await _read_text(request, cfg.max_text_chars)
    if error:
        return error
    text, reference = parsed
    result = check_document(text, reference, include_redacted_text=True)
    _log_usage({"endpoint": "check", "chars": len(text),
                "sha256_16": hashlib.sha256(text.encode()).hexdigest()[:16],
                "paid": True, "price_usd": cfg.price_usd, "network": cfg.network})
    return result


def _static(name: str, media_type: str):
    path = BASE / name
    if not path.exists():
        return JSONResponse({"error": "not_found"}, status_code=404)
    return PlainTextResponse(path.read_text(encoding="utf-8"),
                             media_type=media_type)


@app.get("/llms.txt")
async def llms_txt():
    return _static("llms.txt", "text/plain")


@app.get("/terms")
async def terms():
    return _static("legal/terms.md", "text/plain")


@app.get("/privacy")
async def privacy():
    return _static("legal/privacy.md", "text/plain")


@app.get("/service-metadata.json")
async def service_metadata():
    return _static("service-metadata.json", "application/json")


@app.get("/openapi.json", include_in_schema=False)
async def openapi_json():
    return _static("openapi.json", "application/json")
