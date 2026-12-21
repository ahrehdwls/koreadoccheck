#!/usr/bin/env python3
"""Minimal MCP stdio server exposing the same checker as a tool.

Payment is expected to be handled by the hosting marketplace or an x402
wrapper in production; this local server performs no billing.
"""
from __future__ import annotations

import json
import sys

from core import check_document
from freetier import free_tier_info
from generic import csv_check, html_to_markdown, json_fix
from preflight import evm_calldata_check, payload_preflight, rag_preflight
from tools import business_days, extract_fields, korean_text
from verdict import x402_quote_check

TOOLS = [{
    "name": "check_korean_document",
    "description": ("Check a Korean business document (invoice, quote, contract text): "
                    "business registration number checksum, VAT arithmetic, calendar "
                    "dates, mojibake hints, and PII redaction. Checksum validity does "
                    "not prove a business exists or is active."),
    "inputSchema": {
        "type": "object",
        "required": ["text"],
        "properties": {
            "text": {"type": "string", "maxLength": 20000},
            "reference_date": {"type": "string", "format": "date"},
        },
    },
}, {
        "name": "extract_korean_fields",
        "description": ("Extract structured fields (amounts in KRW incl. 만원/억원 "
                        "units, dates, phones, emails, business numbers, postal "
                        "codes) with character spans from Korean business text."),
        "inputSchema": {"type": "object", "required": ["text"],
                        "properties": {"text": {"type": "string", "maxLength": 20000}}},
    },
    {
        "name": "korean_text_tools",
        "description": ("Korean text utilities: josa (particle) attachment, "
                        "contract-style amount in Korean words, character/byte "
                        "counts, number formatting. Provide any subset of "
                        "josa/amounts/text/numbers."),
        "inputSchema": {"type": "object", "properties": {
            "josa": {"type": "array"}, "amounts": {"type": "array"},
            "text": {"type": "string"}, "numbers": {"type": "array"}}},
    },
    {
        "name": "korean_business_days",
        "description": ("Korean business-day arithmetic with confirmed public "
                        "holidays (2026-2027): operation check/add/count/adjust. "
                        "Unconfirmed years are refused."),
        "inputSchema": {"type": "object", "required": ["operation"],
                        "properties": {"operation": {"type": "string"},
                                       "date": {"type": "string"},
                                       "days": {"type": "integer"},
                                       "from": {"type": "string"},
                                       "to": {"type": "string"},
                                       "rule": {"type": "string"}}},
    },
    {
        "name": "html_to_markdown",
        "description": ("Convert supplied HTML to clean Markdown, text, "
                        "metadata, headings, links and tables. No URL is "
                        "fetched."),
        "inputSchema": {"type": "object", "required": ["html"],
                        "properties": {"html": {"type": "string"},
                                       "base_url": {"type": "string"},
                                       "max_chars": {"type": "integer"}}},
    },
    {
        "name": "json_fix",
        "description": ("Repair common LLM JSON failures (fences, prose, "
                        "trailing commas, single quotes, unquoted keys, "
                        "Python literals, truncation) and optionally "
                        "validate a JSON-Schema subset."),
        "inputSchema": {"type": "object", "required": ["text"],
                        "properties": {"text": {"type": "string"},
                                       "schema": {"type": "object"}}},
    },
    {
        "name": "csv_check",
        "description": ("CSV/TSV preflight: delimiter, ragged/duplicate "
                        "rows, column types and null rates, plus typed "
                        "JSON records."),
        "inputSchema": {"type": "object", "required": ["csv"],
                        "properties": {"csv": {"type": "string"},
                                       "delimiter": {"type": "string"},
                                       "has_header": {"type": "boolean"},
                                       "max_rows": {"type": "integer"}}},
    },
    {
        "name": "x402_quote_check",
        "description": ("Pre-payment safety verdict (pay/caution/"
                        "do_not_pay) for a supplied x402 402 quote: "
                        "canonical USDC asset per network, amount vs "
                        "max/advertised price, recipient/network "
                        "mismatch, testnet, timeout and metadata "
                        "signals. No URL is fetched; signal-based, "
                        "not a guarantee."),
        "inputSchema": {"type": "object", "properties": {
            "payment_required": {"type": "object"},
            "payment_required_b64": {"type": "string"},
            "accepts": {"type": "array"},
            "resource": {},
            "x402_version": {"type": "integer"},
            "expected_pay_to": {"type": "string"},
            "expected_network": {"type": "string"},
            "expected_asset": {"type": "string"},
            "expected_resource_url": {"type": "string"},
            "max_price_usd": {"type": ["number", "string"]},
            "advertised_price_usd": {"type": ["number", "string"]}}},
    },
    {
        "name": "rag_preflight",
        "description": ("Ingest verdict (ready/caution/not_ready) for "
                        "supplied text or HTML before RAG/LLM use: "
                        "cleaned Markdown, redacted copy, token "
                        "estimate, PII/secret/instruction screening, "
                        "chunk plan. No URL is fetched."),
        "inputSchema": {"type": "object", "properties": {
            "text": {"type": "string"}, "html": {"type": "string"},
            "base_url": {"type": "string"},
            "chunk_chars": {"type": "integer"}}},
    },
    {
        "name": "payload_preflight",
        "description": ("Ready/caution/not_ready verdict for an LLM or "
                        "tool-call JSON payload: repair, canonical "
                        "JSON, inferred schema, schema validation, "
                        "duplicate keys, secret/PII screening."),
        "inputSchema": {"type": "object", "required": ["text"],
                        "properties": {"text": {"type": "string"},
                                       "schema": {"type": "object"}}},
    },
    {
        "name": "evm_calldata_check",
        "description": ("Pre-signing verdict (sign/caution/do_not_sign) "
                        "for supplied EVM calldata: decodes ERC-20 "
                        "approve/transfer, setApprovalForAll, permit, "
                        "Permit2 and multicall; flags unlimited "
                        "approvals and intent mismatch. Static decode "
                        "only, no RPC or simulation."),
        "inputSchema": {"type": "object", "required": ["calldata"],
                        "properties": {
                            "calldata": {"type": "string"},
                            "to": {"type": "string"},
                            "value_wei": {"type": ["integer", "string"]},
                            "decimals": {"type": "integer"},
                            "intent": {"type": "object"}}},
    },
]

TOOLS.append({
    "name": "free_tier_info",
    "description": ("Launch free tier of the hosted KoreaDocCheck API: "
                    "POST /v1/free returns the full result for any of "
                    "the 11 services with no signup, API key, or "
                    "wallet (input up to 4000 chars, 20 calls/day per "
                    "IP, until 2027-01-19). Larger inputs use the paid "
                    "x402 endpoints."),
    "inputSchema": {"type": "object", "properties": {}},
})

_HANDLERS = {
    "free_tier_info": lambda a: free_tier_info(),
    "check_korean_document": lambda a: check_document(
        a.get("text", ""), a.get("reference_date")),
    "extract_korean_fields": lambda a: extract_fields(a.get("text", "")),
    "korean_text_tools": lambda a: korean_text(a),
    "korean_business_days": lambda a: business_days(a),
    "html_to_markdown": lambda a: html_to_markdown(a),
    "json_fix": lambda a: json_fix(a),
    "csv_check": lambda a: csv_check(a),
    "x402_quote_check": lambda a: x402_quote_check(a),
    "rag_preflight": lambda a: rag_preflight(a),
    "payload_preflight": lambda a: payload_preflight(a),
    "evm_calldata_check": lambda a: evm_calldata_check(a),
}


def handle(req: dict) -> dict | None:
    method, rid = req.get("method"), req.get("id")
    if method == "initialize":
        result = {"protocolVersion": "2024-11-05",
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "korea-doc-check", "version": "0.4.0"}}
    elif method == "notifications/initialized":
        return None
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = req.get("params") or {}
        handler = _HANDLERS.get(params.get("name"))
        if handler is None:
            return {"jsonrpc": "2.0", "id": rid,
                    "error": {"code": -32602, "message": "unknown tool"}}
        args = params.get("arguments") or {}
        try:
            checked = handler(args)
        except (ValueError, TypeError) as exc:
            return {"jsonrpc": "2.0", "id": rid, "result": {
                "isError": True,
                "content": [{"type": "text", "text": str(exc)}]}}
        result = {"content": [{"type": "text",
                               "text": json.dumps(checked, ensure_ascii=False)}],
                  "structuredContent": checked}
    else:
        return {"jsonrpc": "2.0", "id": rid,
                "error": {"code": -32601, "message": "method not found"}}
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            response = handle(json.loads(line))
        except json.JSONDecodeError:
            response = {"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700, "message": "parse error"}}
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
