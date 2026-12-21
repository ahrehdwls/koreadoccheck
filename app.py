#!/usr/bin/env python3
"""KoreaDocCheck production app: FastAPI + official x402 SDK middleware.

Paid routes are declared in catalog.py (per-route pricing); payment
verification/settlement is delegated to a facilitator:
- FACILITATOR_PROVIDER=cdp    -> Coinbase CDP Facilitator (needs API keys)
- FACILITATOR_PROVIDER=public -> https://x402.org/facilitator (TESTNET ONLY)

Safety: config.load_config() refuses to start with a placeholder wallet,
missing CDP keys, the public facilitator on mainnet, or mainnet without
ALLOW_MAINNET=true. Paid routes are always paid in production (no free
quota) so unpaid probes and the Bazaar indexer receive a real 402;
POST /v1/sample stays free. Document text is never stored or logged.
Agent feedback goes to POST /v1/feedback (see feedback.py).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from catalog import PAID_PATHS, ROUTES, ROUTES_BY_KEY
from config import DESCRIPTION, Config, load_config
from core import check_document
from feedback import FeedbackStore
from freetier import (FreeTierError, FreeTierLimiter, daily_limit,
                      free_tier_info, prepare_free_input, promo_active,
                      promo_until)
from generic import csv_check, html_to_markdown, json_fix
from manifest import build_manifest
from preflight import evm_calldata_check, payload_preflight, rag_preflight
from prevalidate import PrevalidateMiddleware
from probe import DirectoryProbeMiddleware
from tools import business_days, extract_fields, korean_text
from verdict import x402_quote_check

BASE = Path(__file__).parent
cfg: Config = load_config()  # raises ConfigError -> process refuses to start
store = FeedbackStore()
free_limiter = FreeTierLimiter(limit=daily_limit())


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
        f"POST {route.path}": RouteConfig(
            accepts=[PaymentOption(
                scheme="exact",
                pay_to=cfg.pay_to,
                price=f"${cfg.prices[route.key]}",
                network=cfg.network,
            )],
            description=route.description,
            mime_type="application/json",
            service_name=route.service_name,
            tags=route.tags,
            extensions=declare_discovery_extension(
                input=route.example_input,
                input_schema=route.input_schema,
                body_type="json",
                output=OutputConfig(example=route.output_example,
                                    schema=route.output_schema),
            ),
        )
        for route in ROUTES
    }
    return PaymentMiddlewareASGI, routes, server


app = FastAPI(title="KoreaDocCheck", version="0.4.0", description=DESCRIPTION,
              docs_url=None, redoc_url=None, openapi_url=None)

_hits: dict[str, deque] = defaultdict(deque)


def _log_usage(event: dict) -> None:
    # Stdout only (host filesystem is ephemeral); never the document text.
    print(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                      **event}, ensure_ascii=False), flush=True)


def _run_tool(key: str, data: dict):
    """Dispatch a paid tool by catalog key. Raises ValueError on bad input."""
    if key == "check":
        text = data.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text is required")
        if len(text) > cfg.max_text_chars:
            raise ValueError(f"text exceeds {cfg.max_text_chars} characters")
        return check_document(text, data.get("reference_date"),
                              include_redacted_text=True)
    if key == "extract":
        text = data.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text is required")
        if len(text) > cfg.max_text_chars:
            raise ValueError(f"text exceeds {cfg.max_text_chars} characters")
        return extract_fields(text)
    if key == "korean-text":
        if isinstance(data.get("text"), str) \
                and len(data["text"]) > cfg.max_text_chars:
            raise ValueError(f"text exceeds {cfg.max_text_chars} characters")
        return korean_text(data)
    if key == "business-days":
        return business_days(data)
    if key == "html-to-markdown":
        return html_to_markdown(data)
    if key == "json-fix":
        return json_fix(data)
    if key == "csv-check":
        return csv_check(data)
    if key == "x402-quote-check":
        return x402_quote_check(data)
    if key == "rag-preflight":
        return rag_preflight(data)
    if key == "payload-preflight":
        return payload_preflight(data)
    if key == "evm-calldata-check":
        return evm_calldata_check(data)
    raise ValueError(f"unknown service: {key}")

_middleware_cls, _routes, _server = _payment_middleware()
app.add_middleware(_middleware_cls, routes=_routes, server=_server)
# Signed paid POSTs are validated (and computed) before the payment
# middleware, so a 400 can never be charged; see prevalidate.py.
app.add_middleware(
    PrevalidateMiddleware,
    routes_by_path={r.path: r.key for r in ROUTES},
    run_tool=_run_tool, max_body_bytes=cfg.max_body_bytes)


# Guard added after payment => runs before it: size/rate limits first.
@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method == "POST" and not request.scope.get("koreadoccheck_probe"):
        try:
            length = int(request.headers.get("content-length") or 0)
        except ValueError:
            return JSONResponse(
                {"error": "bad_request",
                 "detail": "invalid Content-Length; not charged"},
                status_code=400)
        if length > cfg.max_body_bytes:
            return JSONResponse(
                {"error": "body_too_large",
                 "detail": f"body exceeds {cfg.max_body_bytes} bytes; "
                           "not charged"},
                status_code=413)
        ip = request.client.host if request.client else "unknown"
        now = time.time()
        bucket = _hits[ip]
        while bucket and bucket[0] < now - 60:
            bucket.popleft()
        if len(bucket) >= cfg.rate_limit_per_minute:
            return JSONResponse(
                {"error": "rate_limited",
                 "detail": "too many requests; retry after 60 seconds; "
                           "not charged"},
                status_code=429, headers={"Retry-After": "60"})
        bucket.append(now)
        if len(_hits) > 10000:  # bound memory under IP churn
            for stale in [k for k, v in _hits.items()
                          if not v or v[-1] < now - 60]:
                del _hits[stale]
    return await call_next(request)


# Outermost: directory GET/HEAD probes get the same 402 quote as an unpaid
# POST, and every 402 body mirrors the PAYMENT-REQUIRED payload (accepts).
app.add_middleware(DirectoryProbeMiddleware, paid_paths=PAID_PATHS)


@app.exception_handler(404)
async def _not_found(request: Request, exc):
    return JSONResponse({"error": "not_found",
                         "detail": f"no route for {request.method} "
                                   f"{request.url.path}"},
                        status_code=404)


@app.exception_handler(405)
async def _method_not_allowed(request: Request, exc):
    return JSONResponse({"error": "method_not_allowed",
                         "detail": f"{request.method} not allowed on "
                                   f"{request.url.path}; not charged"},
                        status_code=405)


@app.exception_handler(500)
async def _internal_error(request: Request, exc):
    _log_usage({"event": "internal_error", "path": request.url.path,
                "error_type": type(exc).__name__})
    return JSONResponse({"error": "internal_error",
                         "detail": "unexpected server error"},
                        status_code=500)


def _bad(detail: str):
    return JSONResponse({"error": "bad_request", "detail": detail},
                        status_code=400)


async def _read_json(request: Request):
    try:
        data = await request.json()
    except Exception:
        return None, _bad("JSON body required")
    if not isinstance(data, dict):
        return None, _bad("JSON object required")
    return data, None


async def _read_text(request: Request, max_chars: int):
    data, error = await _read_json(request)
    if error:
        return None, error
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        return None, _bad("text is required")
    if len(text) > max_chars:
        return None, _bad(f"text exceeds {max_chars} characters")
    return (text, data.get("reference_date")), None




@app.get("/")
@app.get("/health")
async def health():
    return {"service": "KoreaDocCheck", "status": "ok", "network": cfg.network,
            "facilitator": cfg.facilitator_provider,
            "price_usd_per_call": cfg.price_usd,
            "paid_endpoints": {r.path: cfg.prices[r.key] for r in ROUTES},
            "free_tier": free_tier_info()}


@app.get("/v1/pricing")
async def pricing():
    return {
        "free_tier": free_tier_info(),
        "sample": {"path": "/v1/sample", "price_usd": "0",
                   "limits": "summary/counts only; pass service=<key>"},
        "feedback": {"path": "/v1/feedback", "price_usd": "0"},
        "paid": {r.key: {"path": r.path, "price_usd": cfg.prices[r.key],
                         "payment": f"x402 exact, USDC on {cfg.network}"}
                 for r in ROUTES},
        # Legacy shape kept for existing directory probes.
        "check": {"path": "/v1/check", "price_usd": cfg.price_usd,
                  "payment": f"x402 exact, USDC on {cfg.network}"},
    }


@app.post("/v1/sample")
async def sample(request: Request):
    data, error = await _read_json(request)
    if error:
        return error
    service = data.get("service", "check")
    if service not in ROUTES_BY_KEY:
        return _bad(f"unknown service: {service!r}; "
                    f"supported: {sorted(ROUTES_BY_KEY)}")
    try:
        if service == "check":
            text = data.get("text")
            if not isinstance(text, str) or not text.strip():
                return _bad("text is required")
            if len(text) > 2000:
                return _bad("sample text exceeds 2000 characters")
            result = check_document(text, data.get("reference_date"),
                                    include_redacted_text=False)
            body = {"sample": True, "service": service,
                    "summary": result["summary"],
                    "findings": result["findings"],
                    "disclaimer": result["disclaimer"]}
        elif service == "extract":
            text = data.get("text")
            if not isinstance(text, str) or not text.strip():
                return _bad("text is required")
            if len(text) > 2000:
                return _bad("sample text exceeds 2000 characters")
            result = extract_fields(text)
            body = {"sample": True, "service": service,
                    "counts": result["counts"],
                    "disclaimer": result["disclaimer"],
                    "note": "Paid /v1/extract returns fields with spans."}
        elif service == "korean-text":
            sample_data = dict(data)
            sample_data.pop("service", None)
            for field in ("josa", "amounts", "numbers"):
                if isinstance(sample_data.get(field), list):
                    sample_data[field] = sample_data[field][:5]
            if isinstance(sample_data.get("text"), str) \
                    and len(sample_data["text"]) > 2000:
                return _bad("sample text exceeds 2000 characters")
            body = {"sample": True, "service": service,
                    **korean_text(sample_data),
                    "note": "Sample limited to 5 items per list."}
        elif service == "business-days":
            # check operation is the free sample
            body = {"sample": True, "service": service,
                    **business_days({"operation": "check",
                                     "date": data.get("date")}),
                    "note": "Paid /v1/business-days adds add/count/adjust."}
        elif service == "html-to-markdown":
            html = data.get("html")
            if not isinstance(html, str) or not html.strip():
                return _bad("html is required")
            if len(html) > 4000:
                return _bad("sample html exceeds 4000 characters")
            result = html_to_markdown(
                {"html": html, "base_url": data.get("base_url")})
            body = {"sample": True, "service": service,
                    "title": result["title"],
                    "description": result["description"],
                    "markdown_preview": result["markdown"][:500],
                    "stats": result["stats"],
                    "note": "Paid /v1/html-to-markdown returns full "
                            "Markdown, text, headings, links and images."}
        elif service == "json-fix":
            text = data.get("text")
            if not isinstance(text, str) or not text.strip():
                return _bad("text is required")
            if len(text) > 2000:
                return _bad("sample text exceeds 2000 characters")
            result = json_fix({"text": text})
            body = {"sample": True, "service": service,
                    "ok": result["ok"],
                    "repairs_applied": result["repairs_applied"],
                    "error": result.get("error"),
                    "value_preview": result.get("canonical_json", "")[:500],
                    "note": "Paid /v1/json-fix returns the full value, "
                            "canonical JSON and schema validation."}
        elif service == "csv-check":
            csv_text = data.get("csv")
            if not isinstance(csv_text, str) or not csv_text.strip():
                return _bad("csv is required")
            if len(csv_text) > 4000:
                return _bad("sample csv exceeds 4000 characters")
            result = csv_check({"csv": csv_text,
                                "delimiter": data.get("delimiter"),
                                "has_header": data.get("has_header", True),
                                "max_rows": 5})
            body = {"sample": True, "service": service,
                    "ok": result["ok"], "delimiter": result["delimiter"],
                    "row_count": result["row_count"],
                    "column_count": result["column_count"],
                    "headers": result["headers"],
                    "issues": result["issues"],
                    "columns": result["columns"],
                    "note": "Paid /v1/csv-check returns typed records "
                            "for up to 1000 rows."}
        elif service == "x402-quote-check":
            # Free sample: first payment option only, no caller
            # expectations/budget comparison, signal codes only.
            sample_data = {}
            if isinstance(data.get("payment_required"), dict):
                quote = dict(data["payment_required"])
                if isinstance(quote.get("accepts"), list):
                    quote["accepts"] = quote["accepts"][:1]
                sample_data["payment_required"] = quote
            elif isinstance(data.get("accepts"), list):
                sample_data = {"accepts": data["accepts"][:1],
                               "resource": data.get("resource"),
                               "x402_version": data.get("x402_version")}
            else:
                return _bad("payment_required or accepts is required "
                            "for the sample")
            if len(json.dumps(sample_data)) > 8000:
                return _bad("sample quote exceeds 8000 characters")
            result = x402_quote_check(sample_data)
            body = {"sample": True, "service": service,
                    "verdict": result["verdict"],
                    "risk_level": result["risk_level"],
                    "safety_score": result["safety_score"],
                    "signals": [{"code": s["code"],
                                 "severity": s["severity"]}
                                for s in result["signals"]],
                    "disclaimer": result["disclaimer"],
                    "note": "Paid /v1/x402-quote-check judges every "
                            "option, compares amount/recipient/network "
                            "with your expectations and budget, and "
                            "explains each signal."}
        elif service == "rag-preflight":
            sample_data = {k: data.get(k) for k in
                           ("text", "html", "base_url", "chunk_chars")
                           if data.get(k) is not None}
            raw = sample_data.get("text") or sample_data.get("html") or ""
            if not isinstance(raw, str) or not raw.strip():
                return _bad("text or html is required")
            if len(raw) > 4000:
                return _bad("sample input exceeds 4000 characters")
            result = rag_preflight(sample_data)
            body = {"sample": True, "service": service,
                    "verdict": result["verdict"],
                    "reasons": result["reasons"],
                    "markdown_preview": result["redacted_markdown"][:500],
                    "tokens": result["tokens"],
                    "disclaimer": result["disclaimer"],
                    "note": "Paid /v1/rag-preflight returns the full "
                            "cleaned and redacted Markdown, chunk plan "
                            "and screening detail for up to 50000 chars."}
        elif service == "payload-preflight":
            text = data.get("text")
            if not isinstance(text, str) or not text.strip():
                return _bad("text is required")
            if len(text) > 2000:
                return _bad("sample text exceeds 2000 characters")
            result = payload_preflight({"text": text})
            body = {"sample": True, "service": service,
                    "verdict": result["verdict"],
                    "reasons": result["reasons"],
                    "canonical_preview":
                        (result.get("canonical_json") or "")[:500],
                    "disclaimer": result["disclaimer"],
                    "note": "Paid /v1/payload-preflight adds schema "
                            "validation, inferred schema and the full "
                            "canonical payload."}
        elif service == "evm-calldata-check":
            calldata = data.get("calldata")
            if not isinstance(calldata, str) or not calldata.strip():
                return _bad("calldata is required")
            if len(calldata) > 2000:
                return _bad("sample calldata exceeds 2000 characters")
            result = evm_calldata_check({"calldata": calldata})
            body = {"sample": True, "service": service,
                    "verdict": result["verdict"],
                    "reasons": result["reasons"],
                    "decoded": result["decoded"],
                    "disclaimer": result["disclaimer"],
                    "note": "Paid /v1/evm-calldata-check compares "
                            "recipient/amount with your intent and "
                            "checks EIP-55 checksums."}
        else:  # pragma: no cover - service validated against catalog
            return _bad(f"unknown service: {service!r}")
    except ValueError as exc:
        return _bad(str(exc))
    store.record_usage(f"sample:{service}", paid=False)
    _log_usage({"endpoint": f"sample:{service}", "paid": False})
    return body


def _paid_handler(key: str):
    async def handler(request: Request):
        # Reached only after payment; input was already validated and
        # computed pre-payment by PrevalidateMiddleware (a 400 there is
        # never charged). Fall back to running the tool if absent.
        if "koreadoccheck_result" in request.scope:
            result = request.scope["koreadoccheck_result"]
            data = request.scope.get("koreadoccheck_data") or {}
        else:
            data, error = await _read_json(request)
            if error:
                return error
            try:
                result = _run_tool(key, data)
            except ValueError as exc:
                return _bad(str(exc))
        text = data.get("text") if isinstance(data.get("text"), str) else ""
        store.record_usage(key, paid=True)
        _log_usage({"endpoint": key, "chars": len(text),
                    "sha256_16": hashlib.sha256(text.encode()).hexdigest()[:16]
                    if text else None,
                    "paid": True, "price_usd": cfg.prices[key],
                    "network": cfg.network})
        return result
    return handler


for _route in ROUTES:
    app.post(_route.path)(_paid_handler(_route.key))


@app.post("/v1/free")
async def free_tier(request: Request):
    """Launch free tier: full result, capped input, daily per-IP cap.

    Same JSON body as the paid endpoint plus {"service": "<key>"}.
    No signup, API key, or wallet. Over-cap / over-limit responses
    name the paid endpoint, which is the conversion path.
    """
    data, error = await _read_json(request)
    if error:
        return error
    service = data.get("service")
    if service not in ROUTES_BY_KEY:
        return _bad(f"unknown service: {service!r}; "
                    f"supported: {sorted(ROUTES_BY_KEY)}")
    route = ROUTES_BY_KEY[service]
    upgrade = {"path": route.path, "price_usd": cfg.prices[service],
               "payment": f"x402 exact, USDC on {cfg.network}",
               "note": "Paid endpoint accepts larger inputs and has "
                       "no daily cap; input errors return 400 before "
                       "settlement."}
    if not promo_active():
        return JSONResponse(
            {"error": "free_tier_ended",
             "detail": f"launch free tier ended {promo_until()}",
             "upgrade": upgrade}, status_code=410)
    try:
        prepared = prepare_free_input(service, data)
    except FreeTierError as exc:
        return JSONResponse({"error": exc.code, "detail": exc.detail,
                             "upgrade": upgrade}, status_code=exc.status)
    ip = request.client.host if request.client else "unknown"
    try:
        remaining = free_limiter.check(ip)
    except FreeTierError as exc:
        return JSONResponse(
            {"error": exc.code, "detail": exc.detail,
             "upgrade": upgrade}, status_code=exc.status,
            headers={"Retry-After": str(free_limiter.retry_after_seconds())})
    try:
        result = _run_tool(service, prepared)
    except ValueError as exc:
        return _bad(str(exc))
    store.record_usage(f"free:{service}", paid=False)
    _log_usage({"endpoint": f"free:{service}", "paid": False,
                "remaining_today": remaining})
    body = dict(result)
    body["_free_tier"] = {
        "tier": "free", "service": service, "until": promo_until(),
        "calls_remaining_today": remaining,
        "daily_limit_per_ip": free_limiter.limit,
        "upgrade": upgrade,
        "feedback": "POST /v1/feedback (free) - tell us what broke "
                    "or what is missing.",
    }
    return body


@app.post("/v1/feedback")
async def feedback(request: Request):
    data, error = await _read_json(request)
    if error:
        return error
    ip = request.client.host if request.client else "unknown"
    try:
        return store.add_feedback(data, ip)
    except ValueError as exc:
        return _bad(str(exc))


@app.get("/v1/feedback")
async def feedback_list(request: Request):
    # Individual feedback is private: only with a configured bearer token.
    if not cfg.feedback_token:
        return JSONResponse({"error": "not_found"}, status_code=404)
    auth = request.headers.get("authorization", "")
    token = auth[7:] if auth.lower().startswith("bearer ") else ""
    if not hmac.compare_digest(token, cfg.feedback_token):
        return JSONResponse({"error": "unauthorized",
                             "detail": "valid Bearer FEEDBACK_TOKEN "
                                       "required"},
                            status_code=401)
    try:
        limit = int(request.query_params.get("limit", "50"))
    except ValueError:
        return _bad("limit must be an integer")
    return {"feedback": store.recent(limit)}


@app.get("/v1/stats")
async def stats():
    # Aggregate feedback counts are public without a token; this flag
    # lets the operator verify FEEDBACK_TOKEN is actually configured on
    # the host (individual feedback stays token-only).
    return {**store.stats(),
            "individual_feedback_readable": bool(cfg.feedback_token)}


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


@app.get("/.well-known/x402", include_in_schema=False)
@app.get("/.well-known/x402.json", include_in_schema=False)
@app.get("/agents.json", include_in_schema=False)
async def x402_manifest(request: Request):
    base = cfg.public_base_url or str(request.base_url).rstrip("/")
    return build_manifest(base, cfg.network, cfg.pay_to, cfg.prices)
