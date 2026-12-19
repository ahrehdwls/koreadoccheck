#!/usr/bin/env python3
"""Pay one KoreaDocCheck call on Base Sepolia testnet with the x402 SDK.

Prerequisites (mok provides; nothing here creates accounts or wallets):
  pip install -r requirements.txt
  export TESTNET_PRIVATE_KEY=0x...   # throwaway testnet wallet, funded with
                                     # Base Sepolia USDC from a faucet
  python3 scripts/testnet_check.py https://your-host

Safety: refuses to run if the 402 quote is not Base Sepolia (eip155:84532)
or the price exceeds $0.05. Never put a mainnet key in TESTNET_PRIVATE_KEY.
"""
import asyncio
import base64
import json
import os
import sys

EXAMPLE = {"text": "견적서\n사업자등록번호 123-45-67891\n공급가액 1,000,000원\n"
                   "부가세 100,000원\n합계금액 1,100,000원\n발행일 2026-12-19",
           "reference_date": "2026-12-19"}
TESTNET = "eip155:84532"
MAX_ATOMIC = 50_000  # $0.05 USDC ceiling for a test payment


async def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    key = os.environ.get("TESTNET_PRIVATE_KEY", "")
    if not key:
        print("TESTNET_PRIVATE_KEY is not set; refusing to continue.")
        return 2
    base = sys.argv[1].rstrip("/")

    import httpx
    from eth_account import Account
    from x402 import x402Client
    from x402.http.clients.httpx import x402AsyncTransport
    from x402.mechanisms.evm import EthAccountSigner
    from x402.mechanisms.evm.exact import ExactEvmScheme

    # Pre-flight: inspect the unpaid quote before signing anything.
    async with httpx.AsyncClient(timeout=90) as plain:
        resp = await plain.post(base + "/v1/check", json=EXAMPLE)
    if resp.status_code != 402:
        print(f"Expected 402, got {resp.status_code}: {resp.text[:300]}")
        return 1
    quote = json.loads(base64.b64decode(resp.headers["PAYMENT-REQUIRED"]))
    accepts = quote["accepts"][0]
    print("quote:", json.dumps(accepts, ensure_ascii=False))
    if accepts["network"] != TESTNET:
        print(f"Refusing: network is {accepts['network']}, not Base Sepolia testnet.")
        return 1
    if int(accepts["amount"]) > MAX_ATOMIC:
        print(f"Refusing: amount {accepts['amount']} exceeds test ceiling.")
        return 1

    account = Account.from_key(key)
    print(f"paying from testnet wallet {account.address}")
    client = x402Client()
    client.register("eip155:*", ExactEvmScheme(signer=EthAccountSigner(account)))
    # Honor an egress proxy if the environment requires one.
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    transport = x402AsyncTransport(
        client, transport=httpx.AsyncHTTPTransport(proxy=proxy))
    async with httpx.AsyncClient(transport=transport, timeout=120) as http:
        resp = await http.post(base + "/v1/check", json=EXAMPLE)
    print("status:", resp.status_code)
    receipt = resp.headers.get("PAYMENT-RESPONSE")
    if receipt:
        print("settlement:", json.dumps(
            json.loads(base64.b64decode(receipt)), ensure_ascii=False))
    print("body:", resp.text[:1000])
    return 0 if resp.status_code == 200 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
