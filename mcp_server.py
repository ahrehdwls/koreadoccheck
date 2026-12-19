#!/usr/bin/env python3
"""Minimal MCP stdio server exposing the same checker as a tool.

Payment is expected to be handled by the hosting marketplace or an x402
wrapper in production; this local server performs no billing.
"""
from __future__ import annotations

import json
import sys

from core import check_document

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
}]


def handle(req: dict) -> dict | None:
    method, rid = req.get("method"), req.get("id")
    if method == "initialize":
        result = {"protocolVersion": "2024-11-05",
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "korea-doc-check", "version": "0.1.0"}}
    elif method == "notifications/initialized":
        return None
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = req.get("params") or {}
        if params.get("name") != "check_korean_document":
            return {"jsonrpc": "2.0", "id": rid,
                    "error": {"code": -32602, "message": "unknown tool"}}
        args = params.get("arguments") or {}
        try:
            checked = check_document(args.get("text", ""), args.get("reference_date"))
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
