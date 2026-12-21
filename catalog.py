"""Paid-route catalog: single source of truth for pricing and discovery.

Adding a paid endpoint = one entry here + one handler in app.py. Prices can
be overridden per route via environment (PRICE_<KEY>_USD); the original
/v1/check also honors the legacy PRICE_USD variable so existing deployment
configuration keeps working.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from config import (DESCRIPTION as CHECK_DESCRIPTION, EXAMPLE_INPUT,
                    INPUT_SCHEMA, OUTPUT_EXAMPLE, OUTPUT_SCHEMA, TAGS as CHECK_TAGS)


@dataclass(frozen=True)
class PaidRoute:
    key: str
    path: str
    service_name: str
    default_price_usd: str
    description: str  # <= 500 chars (CDP Bazaar limit)
    tags: list
    example_input: dict
    input_schema: dict
    output_example: dict
    output_schema: dict

    @property
    def price_env(self) -> str:
        return f"PRICE_{self.key.upper().replace('-', '_')}_USD"


def _obj(properties: dict, required: list | None = None) -> dict:
    schema = {"type": "object", "additionalProperties": False,
              "properties": properties}
    if required:
        schema["required"] = required
    return schema


ROUTES: list[PaidRoute] = [
    PaidRoute(
        key="check", path="/v1/check", service_name="KoreaDocCheck",
        default_price_usd="0.01", description=CHECK_DESCRIPTION,
        tags=CHECK_TAGS, example_input=EXAMPLE_INPUT,
        input_schema=INPUT_SCHEMA, output_example=OUTPUT_EXAMPLE,
        output_schema=OUTPUT_SCHEMA),
    PaidRoute(
        key="extract", path="/v1/extract", service_name="KoreaDocCheck Extract",
        default_price_usd="0.01",
        description=(
            "Structured extraction from Korean business document text: "
            "amounts (만원/억원 units converted to KRW), dates, phone "
            "numbers, emails, business registration numbers with checksum "
            "validity, and postal codes, each with character spans. "
            "Deterministic pattern matching, no LLM. Free counts-only "
            "sample at POST /v1/sample with service=extract."),
        tags=["korea", "extraction", "document", "structured-data", "invoice"],
        example_input={"text": ("거래명세서 공급가액 1,000,000원 부가세 10만원 "
                                "합계 110만원 발행일 2026-12-19 "
                                "사업자등록번호 123-45-67891 연락처 010-1234-5678")},
        input_schema=_obj({"text": {"type": "string", "minLength": 1,
                                    "maxLength": 20000}}, ["text"]),
        output_example={"counts": {"amounts": 3, "dates": 1, "phones": 1,
                                   "emails": 0, "business_numbers": 1,
                                   "postal_codes": 0}},
        output_schema=_obj({"fields": {"type": "object"},
                            "counts": {"type": "object"},
                            "disclaimer": {"type": "string"}})),
    PaidRoute(
        key="korean-text", path="/v1/korean-text",
        service_name="KoreaDocCheck Korean Text", default_price_usd="0.002",
        description=(
            "Korean text utilities for agents generating Korean: josa "
            "(particle) attachment by batchim rules (은/는, 이/가, 을/를, "
            "으로/로 incl. rieul exception), contract-style amount in "
            "Korean words (금일백일십만원정), character and UTF-8/EUC-KR "
            "byte counts, and number formatting. Deterministic, no LLM. "
            "Free sample at POST /v1/sample with service=korean-text."),
        tags=["korea", "korean-text", "josa", "particles", "text-utility"],
        example_input={"josa": [{"word": "사과", "pair": "을/를"},
                                {"word": "책", "pair": "으로/로"}],
                       "amounts": [1100000], "text": "안녕하세요"},
        input_schema=_obj({
            "josa": {"type": "array", "maxItems": 100, "items": _obj(
                {"word": {"type": "string"}, "pair": {"type": "string"}},
                ["word", "pair"])},
            "amounts": {"type": "array", "maxItems": 100,
                        "items": {"type": "integer"}},
            "text": {"type": "string", "maxLength": 20000},
            "numbers": {"type": "array", "maxItems": 100,
                        "items": {"type": "number"}},
        }),
        output_example={"josa": [{"word": "사과", "pair": "을/를",
                                  "particle": "를", "combined": "사과를"}],
                        "amounts": [{"amount": 1100000,
                                     "korean": "일백일십만",
                                     "contract_form": "금일백일십만원정"}]},
        output_schema=_obj({"josa": {"type": "array"},
                            "amounts": {"type": "array"},
                            "metrics": {"type": "object"},
                            "numbers": {"type": "array"}})),
    PaidRoute(
        key="business-days", path="/v1/business-days",
        service_name="KoreaDocCheck Business Days", default_price_usd="0.002",
        description=(
            "Korean business-day arithmetic using confirmed public "
            "holidays incl. substitute holidays (2026-2027): check a "
            "date, add/subtract N business days, count business days in "
            "a range, or adjust to the next/previous business day. "
            "Unconfirmed years are refused, never guessed. Free sample "
            "at POST /v1/sample with service=business-days."),
        tags=["korea", "business-days", "holidays", "calendar", "scheduling"],
        example_input={"operation": "add", "date": "2026-12-24", "days": 3},
        input_schema=_obj({
            "operation": {"type": "string",
                          "enum": ["check", "add", "count", "adjust"]},
            "date": {"type": "string", "format": "date"},
            "days": {"type": "integer"},
            "from": {"type": "string", "format": "date"},
            "to": {"type": "string", "format": "date"},
            "rule": {"type": "string", "enum": ["next", "previous"]},
        }, ["operation"]),
        output_example={"operation": "add",
                        "result": {"date": "2026-12-30", "weekday": "수",
                                   "is_business_day": True, "holiday": None}},
        output_schema=_obj({"operation": {"type": "string"},
                            "supported_years": {"type": "array"},
                            "result": {"type": "object"}})),
    PaidRoute(
        key="html-to-markdown", path="/v1/html-to-markdown",
        service_name="Agent HTML to Markdown", default_price_usd="0.002",
        description=(
            "Convert supplied HTML into clean Markdown, plain text, "
            "title/description metadata, heading outline, links, images "
            "and tables, stripping scripts, navigation and hidden "
            "elements. No URL is fetched, so it is safe for pages your "
            "agent already retrieved. Returns an estimated token "
            "reduction. Free sample at POST /v1/sample with "
            "service=html-to-markdown."),
        tags=["html", "markdown", "web-content", "extraction", "tokens"],
        example_input={"html": ("<html><head><title>Example</title></head>"
                                "<body><nav>menu</nav><h1>Hello</h1>"
                                "<p>World <a href=\"/about\">about</a></p>"
                                "</body></html>"),
                       "base_url": "https://example.com/"},
        input_schema=_obj({
            "html": {"type": "string", "minLength": 1, "maxLength": 50000},
            "base_url": {"type": "string", "format": "uri"},
            "max_chars": {"type": "integer", "minimum": 100,
                          "maximum": 50000},
        }, ["html"]),
        output_example={"title": "Example",
                        "markdown": "# Hello\n\nWorld [about](https://example.com/about)",
                        "stats": {"estimated_token_reduction_pct": 40.0}},
        output_schema=_obj({"title": {"type": "string"},
                            "description": {"type": "string"},
                            "markdown": {"type": "string"},
                            "text": {"type": "string"},
                            "headings": {"type": "array"},
                            "links": {"type": "array"},
                            "images": {"type": "array"},
                            "stats": {"type": "object"}})),
    PaidRoute(
        key="json-fix", path="/v1/json-fix",
        service_name="Agent JSON Repair", default_price_usd="0.001",
        description=(
            "Repair common LLM JSON output failures: markdown fences, "
            "surrounding prose, trailing commas, single quotes, "
            "unquoted keys, comments, Python True/False/None, NaN, "
            "control characters and truncated containers. Returns the "
            "parsed value, canonical JSON, each repair applied, and "
            "optional JSON-Schema-subset validation errors with paths. "
            "Free sample at POST /v1/sample with service=json-fix."),
        tags=["json", "repair", "llm-output", "validation", "structured-data"],
        example_input={"text": ("```json\n{name: 'kim', tags: ['a',], "
                                "ok: True}\n```"),
                       "schema": {"type": "object", "required": ["name"]}},
        input_schema=_obj({
            "text": {"type": "string", "minLength": 1, "maxLength": 50000},
            "schema": {"type": "object"},
        }, ["text"]),
        output_example={"ok": True, "repaired": True,
                        "repairs_applied": ["removed_markdown_fence",
                                            "quoted_unquoted_keys"],
                        "value": {"name": "kim"}},
        output_schema=_obj({"ok": {"type": "boolean"},
                            "repaired": {"type": "boolean"},
                            "repairs_applied": {"type": "array"},
                            "value": {},
                            "canonical_json": {"type": "string"},
                            "schema_valid": {"type": "boolean"},
                            "schema_errors": {"type": "array"}})),
    PaidRoute(
        key="csv-check", path="/v1/csv-check",
        service_name="Agent CSV Preflight", default_price_usd="0.002",
        description=(
            "CSV/TSV preflight before an agent imports or analyzes "
            "data: delimiter detection, ragged and duplicate rows, "
            "duplicate headers, per-column inferred types, null rates, "
            "distinct counts and numeric ranges, plus typed JSON "
            "records. Deterministic, no LLM. Free sample at "
            "POST /v1/sample with service=csv-check."),
        tags=["csv", "data-quality", "validation", "tabular", "conversion"],
        example_input={"csv": "name,age\nkim,30\nlee,\n", "max_rows": 100},
        input_schema=_obj({
            "csv": {"type": "string", "minLength": 1, "maxLength": 50000},
            "delimiter": {"type": "string", "enum": [",", "\t", ";", "|"]},
            "has_header": {"type": "boolean"},
            "max_rows": {"type": "integer", "minimum": 0, "maximum": 1000},
        }, ["csv"]),
        output_example={"ok": True, "delimiter": ",", "row_count": 2,
                        "column_count": 2,
                        "records": [{"name": "kim", "age": 30}]},
        output_schema=_obj({"ok": {"type": "boolean"},
                            "delimiter": {"type": "string"},
                            "row_count": {"type": "integer"},
                            "column_count": {"type": "integer"},
                            "headers": {"type": "array"},
                            "issues": {"type": "array"},
                            "columns": {"type": "array"},
                            "records": {"type": "array"}})),
    PaidRoute(
        key="x402-quote-check", path="/v1/x402-quote-check",
        service_name="Agent x402 Quote Safety Check",
        default_price_usd="0.003",
        description=(
            "Pre-payment safety verdict for an x402 402 quote your "
            "agent is about to pay: pass the decoded PAYMENT-REQUIRED "
            "payload (or its base64 form) and get pay/caution/"
            "do_not_pay with signal-level reasons - canonical USDC "
            "asset per network, amount vs your max/advertised price, "
            "recipient and network mismatch, testnet detection, "
            "timeout and metadata-instruction signals. Supplied quote "
            "only; no URL is fetched. Signal-based, not a guarantee. "
            "Free sample at POST /v1/sample with "
            "service=x402-quote-check."),
        tags=["x402", "payment-safety", "verification", "risk", "agents"],
        example_input={
            "payment_required": {
                "x402Version": 2,
                "resource": {"url": "https://api.example.com/v1/thing",
                             "description": "Example paid endpoint",
                             "serviceName": "Example",
                             "mimeType": "application/json"},
                "accepts": [{
                    "scheme": "exact", "network": "eip155:8453",
                    "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                    "amount": "5000",
                    "payTo": "0x000000000000000000000000000000000000dEaD",
                    "maxTimeoutSeconds": 300,
                    "extra": {"name": "USD Coin", "version": "2"}}],
                "extensions": {"bazaar": {"info": {}}}},
            "max_price_usd": 0.01, "advertised_price_usd": "0.005"},
        input_schema=_obj({
            "payment_required": {"type": "object"},
            "payment_required_b64": {"type": "string",
                                     "maxLength": 50000},
            "accepts": {"type": "array", "maxItems": 20,
                        "items": {"type": "object"}},
            "resource": {},
            "x402_version": {"type": "integer"},
            "expected_pay_to": {"type": "string"},
            "expected_network": {"type": "string"},
            "expected_asset": {"type": "string"},
            "expected_resource_url": {"type": "string",
                                      "format": "uri"},
            "max_price_usd": {"type": ["number", "string"]},
            "advertised_price_usd": {"type": ["number", "string"]},
        }),
        output_example={"verdict": "pay", "risk_level": "low",
                        "safety_score": 100, "best_option_index": 0,
                        "option_count": 1, "signals": [],
                        "summary": {"critical": 0, "warning": 0,
                                    "info": 0}},
        output_schema=_obj({"verdict": {"type": "string",
                                       "enum": ["pay", "caution",
                                                "do_not_pay"]},
                            "risk_level": {"type": "string"},
                            "safety_score": {"type": "integer"},
                            "best_option_index": {"type": ["integer",
                                                          "null"]},
                            "option_count": {"type": "integer"},
                            "options": {"type": "array"},
                            "signals": {"type": "array"},
                            "summary": {"type": "object"},
                            "disclaimer": {"type": "string"}})),
    PaidRoute(
        key="rag-preflight", path="/v1/rag-preflight",
        service_name="Agent RAG Ingest Preflight",
        default_price_usd="0.003",
        description=(
            "One-call ingest verdict (ready/caution/not_ready) for "
            "supplied text or HTML before RAG or LLM use: cleaned "
            "Markdown, redacted copy, language/script profile, token "
            "estimate, mojibake and duplicate-line checks, "
            "PII/secret/instruction-phrase screening, and a chunk "
            "plan. No URL is fetched; your content goes nowhere else. "
            "Free sample at POST /v1/sample with service=rag-preflight."),
        tags=["rag", "ingest", "markdown", "pii", "preflight"],
        example_input={"html": ("<html><head><title>Release notes</title>"
                                "</head><body><nav>menu</nav><h1>Release "
                                "notes</h1><p>Version 2 ships faster "
                                "sync and offline mode for field teams.</p>"
                                "</body></html>"),
                       "chunk_chars": 2000},
        input_schema=_obj({
            "text": {"type": "string", "minLength": 1, "maxLength": 50000},
            "html": {"type": "string", "minLength": 1, "maxLength": 50000},
            "base_url": {"type": "string", "format": "uri"},
            "chunk_chars": {"type": "integer", "minimum": 200,
                            "maximum": 20000},
        }),
        output_example={"verdict": "ready", "reasons": [],
                        "cleaned_markdown": "# Release notes\n\nVersion 2 "
                                            "ships faster sync.",
                        "tokens": {"estimated_tokens": 12}},
        output_schema=_obj({"verdict": {"type": "string",
                                       "enum": ["ready", "caution",
                                                "not_ready"]},
                            "reasons": {"type": "array"},
                            "cleaned_markdown": {"type": "string"},
                            "redacted_markdown": {"type": "string"},
                            "language": {"type": "object"},
                            "tokens": {"type": "object"},
                            "chunk_plan": {"type": "object"},
                            "disclaimer": {"type": "string"}})),
    PaidRoute(
        key="payload-preflight", path="/v1/payload-preflight",
        service_name="Agent Payload Preflight",
        default_price_usd="0.002",
        description=(
            "One-call ready/caution/not_ready verdict for an LLM or "
            "tool-call JSON payload: repair of common JSON breakage, "
            "canonical JSON, inferred schema, optional schema "
            "validation with error paths, duplicate-key detection, "
            "secret/PII screening and token estimate. Send the "
            "canonical form, not the raw model output. Free sample "
            "at POST /v1/sample with service=payload-preflight."),
        tags=["json", "tool-call", "validation", "preflight", "llm-output"],
        example_input={"text": ("```json\n{tool: 'search', args: "
                                "{query: 'base usdc', limit: 5,},}\n```"),
                       "schema": {"type": "object",
                                  "required": ["tool", "args"]}},
        input_schema=_obj({
            "text": {"type": "string", "minLength": 1, "maxLength": 50000},
            "schema": {"type": "object"},
        }, ["text"]),
        output_example={"verdict": "caution", "ok": True,
                        "canonical_json": "{\"args\":{\"limit\":5,"
                                          "\"query\":\"base usdc\"},"
                                          "\"tool\":\"search\"}"},
        output_schema=_obj({"verdict": {"type": "string",
                                       "enum": ["ready", "caution",
                                                "not_ready"]},
                            "reasons": {"type": "array"},
                            "ok": {"type": "boolean"},
                            "canonical_json": {"type": "string"},
                            "inferred_schema": {"type": "object"},
                            "schema_valid": {"type": "boolean"},
                            "duplicate_keys": {"type": "array"},
                            "disclaimer": {"type": "string"}})),
    PaidRoute(
        key="evm-calldata-check", path="/v1/evm-calldata-check",
        service_name="Agent EVM Calldata Safety Check",
        default_price_usd="0.005",
        description=(
            "Pre-signing verdict (sign/caution/do_not_sign) for "
            "supplied EVM calldata: decodes ERC-20 "
            "approve/transfer/transferFrom, setApprovalForAll, "
            "EIP-2612 permit, Permit2 approve and multicall; flags "
            "unlimited approvals, zero recipients, expired permits "
            "and recipient/amount mismatch vs your intent, with "
            "EIP-55 checksum checks. Static decode only, no RPC or "
            "simulation. Free sample at POST /v1/sample with "
            "service=evm-calldata-check."),
        tags=["evm", "calldata", "approval", "payment-safety", "agents"],
        example_input={
            "calldata": ("0x095ea7b300000000000000000000000011111111"
                         "1111111111111111111111111111111100000000000000000000000000000000000000000000000000000000000f4240"),
            "to": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
            "decimals": 6,
            "intent": {"recipient":
                       "0x1111111111111111111111111111111111111111",
                       "amount": "1000000"}},
        input_schema=_obj({
            "calldata": {"type": "string", "minLength": 2,
                         "maxLength": 100002},
            "to": {"type": "string"},
            "value_wei": {"type": ["integer", "string"]},
            "decimals": {"type": "integer", "minimum": 0, "maximum": 36},
            "intent": _obj({
                "recipient": {"type": "string"},
                "amount": {"type": ["integer", "string"]},
            }),
            "reference_time": {"type": "integer"},
        }, ["calldata"]),
        output_example={"verdict": "sign", "reasons": [],
                        "decoded": {"function": "approve"},
                        "amount_human": "1"},
        output_schema=_obj({"verdict": {"type": "string",
                                       "enum": ["sign", "caution",
                                                "do_not_sign"]},
                            "reasons": {"type": "array"},
                            "decoded": {"type": "object"},
                            "amount_human": {"type": ["string", "null"]},
                            "disclaimer": {"type": "string"}})),
]

ROUTES_BY_PATH = {r.path: r for r in ROUTES}
ROUTES_BY_KEY = {r.key: r for r in ROUTES}
PAID_PATHS = [r.path for r in ROUTES]


def route_prices(env: dict) -> dict[str, str]:
    """Resolve per-route prices from env with legacy PRICE_USD fallback."""
    prices = {}
    for route in ROUTES:
        price = (env.get(route.price_env) or "").strip()
        if not price and route.key == "check":
            price = (env.get("PRICE_USD") or "").strip()
        price = price or route.default_price_usd
        try:
            amount = Decimal(price)
        except InvalidOperation:
            amount = None
        # USDC has 6 decimals: a price that is non-finite, non-positive,
        # or finer than one atomic unit cannot be quoted or settled
        # exactly (float() would have accepted nan/inf here).
        if amount is None or not amount.is_finite() or amount <= 0 \
                or amount > 1000 or -amount.as_tuple().exponent > 6:
            raise ValueError(
                f"{route.price_env} must be a positive USD amount with "
                f"at most 6 decimal places, got {price!r}")
        prices[route.key] = price
    return prices
