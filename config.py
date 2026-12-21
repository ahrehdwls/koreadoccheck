"""Production configuration with payment safety switches.

Pure stdlib so the safety rules are unit-testable without the x402 SDK.
The app refuses to start (ConfigError) instead of ever accepting a payment
it cannot settle: placeholder wallet, missing facilitator keys, public
testnet facilitator on mainnet, or mainnet without explicit opt-in.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

TESTNET = "eip155:84532"  # Base Sepolia
MAINNET = "eip155:8453"   # Base
ZERO_ADDRESS = "0x" + "0" * 40
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")

DESCRIPTION = (
    "Deterministic checks for Korean business document text: business "
    "registration number checksum, supply amount/VAT/total arithmetic, "
    "calendar date validity, Korean mojibake hints, and PII redaction. "
    "Returns structured JSON findings. Checksum validity does not prove a "
    "business exists or is active. Free summary sample at POST /v1/sample; "
    "full check at POST /v1/check."
)
TAGS = ["korea", "document-check", "vat", "business-number", "pii-redaction"]
EXAMPLE_INPUT = {
    "text": ("견적서\n사업자등록번호 123-45-67891\n공급가액 1,000,000원\n"
             "부가세 100,000원\n합계금액 1,100,000원\n발행일 2026-12-19"),
    "reference_date": "2026-12-19",
}
INPUT_SCHEMA = {
    "type": "object",
    "required": ["text"],
    "additionalProperties": False,
    "properties": {
        "text": {"type": "string", "minLength": 1, "maxLength": 20000,
                 "description": "Korean business document text (invoice, quote, contract excerpt)."},
        "reference_date": {"type": "string", "format": "date",
                           "description": "Optional ISO date used to report days_from_reference."},
    },
}
OUTPUT_EXAMPLE = {
    "ok": True,
    "summary": {"business_numbers_found": 1, "business_numbers_checksum_valid": 1,
                "amount_checks_passed": 2, "amount_checks_total": 2,
                "dates_found": 1, "findings": 0, "errors": 0, "warnings": 0},
    "findings": [],
}
OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "ok": {"type": "boolean"},
        "summary": {"type": "object"},
        "business_numbers": {"type": "array", "items": {"type": "object"}},
        "amounts": {"type": "object"},
        "dates": {"type": "array", "items": {"type": "object"}},
        "findings": {"type": "array", "items": {"type": "object"}},
        "redacted_text": {"type": "string"},
        "disclaimer": {"type": "string"},
    },
}


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Config:
    facilitator_provider: str  # "cdp" | "public"
    network: str
    allow_mainnet: bool
    pay_to: str
    cdp_api_key_id: str
    cdp_api_key_secret: str = field(repr=False)
    price_usd: str  # legacy alias of prices["check"]
    prices: dict  # route key -> USD price string (see catalog.py)
    feedback_token: str = field(repr=False)
    rate_limit_per_minute: int
    max_body_bytes: int
    max_text_chars: int
    public_base_url: str

    @property
    def is_mainnet(self) -> bool:
        return self.network == MAINNET


def load_config(env: dict | None = None) -> Config:
    env = os.environ if env is None else env
    get = lambda k, d="": (env.get(k) or d).strip()

    provider = get("FACILITATOR_PROVIDER", "cdp").lower()
    network = get("X402_NETWORK", MAINNET)
    allow_mainnet = get("ALLOW_MAINNET", "false").lower() in ("1", "true", "yes")
    pay_to = get("X402_PAY_TO")
    key_id = get("CDP_API_KEY_ID")
    key_secret = get("CDP_API_KEY_SECRET")
    price = get("PRICE_USD", "0.01")
    # Per-route prices; imported lazily to avoid a config<->catalog cycle
    # (catalog imports the check description/schemas from this module).
    from catalog import route_prices
    try:
        prices = route_prices(env)
    except ValueError as exc:
        raise ConfigError(str(exc)) from None
    price = prices["check"]

    if provider not in ("cdp", "public"):
        raise ConfigError(f"FACILITATOR_PROVIDER must be cdp or public, got {provider!r}")
    if network not in (TESTNET, MAINNET):
        raise ConfigError(f"X402_NETWORK must be {TESTNET} (Base Sepolia) or {MAINNET} (Base), got {network!r}")
    if not ADDRESS_RE.match(pay_to) or pay_to.lower() == ZERO_ADDRESS:
        raise ConfigError("X402_PAY_TO must be a real receiving wallet address; "
                          "placeholder/zero address refuses to start")
    if network == MAINNET and not allow_mainnet:
        raise ConfigError("Mainnet refused: set ALLOW_MAINNET=true only after "
                          "testnet verification and explicit approval")
    if provider == "public" and network == MAINNET:
        raise ConfigError("Public x402.org facilitator is testnet-only; "
                          "use FACILITATOR_PROVIDER=cdp for mainnet")
    if provider == "cdp" and not (key_id and key_secret):
        raise ConfigError("CDP_API_KEY_ID and CDP_API_KEY_SECRET are required "
                          "for FACILITATOR_PROVIDER=cdp; refusing to accept "
                          "payments without facilitator credentials")
    def bounded_int(name, default, low, high):
        raw = get(name, str(default))
        try:
            value = int(raw)
        except ValueError:
            raise ConfigError(f"{name} must be an integer, got {raw!r}") \
                from None
        if not low <= value <= high:
            raise ConfigError(
                f"{name} must be between {low} and {high}, got {value}")
        return value

    # Default body cap must fit the largest catalog input (evm calldata
    # 100002 chars, 50k-char text/html with JSON escaping) or those paid
    # routes could never receive their advertised maximum input.
    rate_limit = bounded_int("RATE_LIMIT_PER_MINUTE", 30, 1, 10000)
    max_body = bounded_int("MAX_BODY_BYTES", 262144, 1024, 1048576)
    max_text = bounded_int("MAX_TEXT_CHARS", 20000, 100, 200000)
    public_base = get("PUBLIC_BASE_URL").rstrip("/")
    if public_base and not public_base.startswith(("https://", "http://")):
        raise ConfigError("PUBLIC_BASE_URL must be an http(s) URL")

    return Config(
        facilitator_provider=provider,
        network=network,
        allow_mainnet=allow_mainnet,
        pay_to=pay_to,
        cdp_api_key_id=key_id,
        cdp_api_key_secret=key_secret,
        price_usd=price,
        prices=prices,
        feedback_token=get("FEEDBACK_TOKEN"),
        rate_limit_per_minute=rate_limit,
        max_body_bytes=max_body,
        max_text_chars=max_text,
        public_base_url=public_base,
    )
