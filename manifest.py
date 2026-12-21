"""x402 discovery manifest (/.well-known/x402), built from the catalog.

Agent402 and similar crawlers read this manifest first; without it they
fall back to OpenAPI/agents.json/llms.txt heuristics, which on
2026-12-21 left KoreaDocCheck health=0.4, routable=false on Agent402
despite every paid route answering a correct 402. Amounts are USDC base
units (6 decimals), matching the accepts shape of a live 402 quote.
"""
from __future__ import annotations

from decimal import Decimal

from catalog import ROUTES

USDC_ASSET = {
    "eip155:8453": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",  # Base
    "eip155:84532": "0x036CbD53842c5426634e7929541eC2318f3dCF7e",  # Base Sepolia
}


def build_manifest(base_url: str, network: str, pay_to: str,
                   prices: dict) -> dict:
    base = base_url.rstrip("/")
    if network not in USDC_ASSET:
        raise ValueError(f"no canonical USDC asset known for {network!r}")
    asset = USDC_ASSET[network]
    resources = []
    for route in ROUTES:
        amount = str(int((Decimal(prices[route.key]) * 1_000_000)
                             .to_integral_value()))
        resources.append({
            "resource": f"{base}{route.path}",
            "method": "POST",
            "description": route.description,
            "accepts": [{
                "scheme": "exact",
                "network": network,
                "amount": amount,
                "asset": asset,
                "payTo": pay_to,
                "maxTimeoutSeconds": 300,
                "extra": {"name": "USD Coin", "version": "2"},
            }],
        })
    return {"x402Version": 2, "resources": resources}
