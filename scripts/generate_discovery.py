#!/usr/bin/env python3
"""Regenerate catalog-derived fields in openapi.json/service-metadata.json.

catalog.py is the single source of truth for each paid route's price,
description, input schema and example. Hand-edited copies in the served
discovery files drift (batch-4 OpenAPI examples were copy-pasted from
x402-quote-check), so run this after any catalog change:

    python3 scripts/generate_discovery.py

It rewrites, per paid route: OpenAPI POST summary/description/
requestBody schema+example, service-metadata endpoint price/summary,
and the metadata pricing table. Everything else is left untouched.
Exit code 1 with --check if the files are out of sync (for tests/CI).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from catalog import ROUTES  # noqa: E402


def sync_openapi(spec: dict) -> dict:
    for route in ROUTES:
        post = spec["paths"][route.path]["post"]
        post["summary"] = (f"{route.service_name}, "
                           f"${route.default_price_usd} USDC per call "
                           "via x402 (exact scheme)")
        post["description"] = route.description
        body = post.setdefault("requestBody", {"required": True})
        body["required"] = True
        media = body.setdefault("content", {}).setdefault(
            "application/json", {})
        media["schema"] = route.input_schema
        media["example"] = route.example_input
    return spec


def sync_metadata(meta: dict) -> dict:
    by_path = {r.path: r for r in ROUTES}
    for entry in meta["endpoints"]:
        route = by_path.get(entry["path"])
        if route and entry.get("method") == "POST" and entry.get("paid"):
            entry["price_usd"] = route.default_price_usd
            entry["summary"] = route.description
    meta["pricing"]["prices_usd"] = {
        r.key: r.default_price_usd for r in ROUTES}
    return meta


def main() -> int:
    check = "--check" in sys.argv
    changed = []
    for name, sync in (("openapi.json", sync_openapi),
                       ("service-metadata.json", sync_metadata)):
        path = ROOT / name
        original = path.read_text(encoding="utf-8")
        data = sync(json.loads(original))
        rendered = json.dumps(data, ensure_ascii=False,
                              separators=(",", ":"), sort_keys=True) + "\n"
        if rendered != original:
            changed.append(name)
            if not check:
                path.write_text(rendered, encoding="utf-8")
    if changed:
        print(("out of sync: " if check else "updated: ")
              + ", ".join(changed))
        return 1 if check else 0
    print("discovery files in sync with catalog")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
