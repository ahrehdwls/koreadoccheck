#!/usr/bin/env python3
"""Minimal MCP stdio server exposing the same checker as a tool.

Payment is expected to be handled by the hosting marketplace or an x402
wrapper in production; this local server performs no billing.
"""
from __future__ import annotations

import json
import sys

from core import check_document
from generic import csv_check, html_to_markdown, json_fix
from tools import business_days, extract_fields, korean_text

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
]

_HANDLERS = {
    "check_korean_document": lambda a: check_document(
        a.get("text", ""), a.get("reference_date")),
    "extract_korean_fields": lambda a: extract_fields(a.get("text", "")),
    "korean_text_tools": lambda a: korean_text(a),
    "korean_business_days": lambda a: business_days(a),
    "html_to_markdown": lambda a: html_to_markdown(a),
    "json_fix": lambda a: json_fix(a),
    "csv_check": lambda a: csv_check(a),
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
