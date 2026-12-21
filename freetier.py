"""Launch free tier: full results, small inputs, daily per-IP cap.

Merit package (2026-12-22, mok direction): new agents will not pay an
unknown seller, and the summary-only sample does not prove pipeline fit.
Until FREE_TIER_UNTIL (default 2027-01-19, the one-month evaluation
point) every paid service can be called in full via POST /v1/free with
the same JSON body plus {"service": "<key>"}: no signup, no API key,
no wallet. Cannibalization guards: input caps far below paid limits
(4,000 chars vs 20,000-50,000), list/row/option caps, and a daily
per-IP-hash call cap. Over-cap and over-limit responses name the paid
endpoint and price, which is the conversion path. Paid prices are
unchanged, so directory listings stay accurate.

State is in-memory on an ephemeral free host: counters reset on
restart, which only ever grants a few extra free calls. IPs are kept
only as truncated SHA-256 hashes, like feedback.py.
"""
from __future__ import annotations

import hashlib
import os
import time
from datetime import date

DEFAULT_UNTIL = "2027-01-19"
DEFAULT_DAILY_LIMIT = 20
MAX_INPUT_CHARS = 4000
MAX_LIST_ITEMS = 10
MAX_CSV_ROWS = 50
MAX_QUOTE_OPTIONS = 3

# Primary large-input field per service (char cap applies to it).
_TEXT_FIELDS = {
    "check": ("text",),
    "extract": ("text",),
    "korean-text": ("text",),
    "business-days": (),
    "html-to-markdown": ("html",),
    "json-fix": ("text",),
    "csv-check": ("csv",),
    "x402-quote-check": ("payment_required_b64",),
    "rag-preflight": ("text", "html"),
    "payload-preflight": ("text",),
    "evm-calldata-check": ("calldata",),
}


class FreeTierError(Exception):
    def __init__(self, status: int, code: str, detail: str):
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


def promo_until(env: dict | None = None) -> str:
    env = os.environ if env is None else env
    return (env.get("FREE_TIER_UNTIL") or DEFAULT_UNTIL).strip()


def daily_limit(env: dict | None = None) -> int:
    env = os.environ if env is None else env
    try:
        return max(0, int(env.get("FREE_TIER_DAILY_LIMIT")
                          or DEFAULT_DAILY_LIMIT))
    except ValueError:
        return DEFAULT_DAILY_LIMIT


def promo_active(today: date | None = None,
                 env: dict | None = None) -> bool:
    env = os.environ if env is None else env
    if (env.get("FREE_TIER_ENABLED") or "true").strip().lower() \
            in ("0", "false", "no"):
        return False
    today = today or date.today()
    try:
        until = date.fromisoformat(promo_until(env))
    except ValueError:
        return False
    return today <= until


def free_tier_info(env: dict | None = None) -> dict:
    return {
        "path": "/v1/free",
        "price_usd": "0",
        "active": promo_active(env=env),
        "until": promo_until(env),
        "daily_limit_per_ip": daily_limit(env),
        "max_input_chars": MAX_INPUT_CHARS,
        "how": ("POST /v1/free with {\"service\": \"<key>\", ...same "
                "fields as the paid endpoint}. Full result, no signup, "
                "no API key, no wallet. Larger inputs and higher "
                "volume use the paid endpoint (x402)."),
    }


def prepare_free_input(service: str, data: dict) -> dict:
    """Validate free-tier caps; return the input to run (clamped copy).

    Raises FreeTierError(413) when an input exceeds the free cap so the
    caller can point at the paid endpoint instead of silently
    truncating the agent's data.
    """
    if service not in _TEXT_FIELDS:
        raise FreeTierError(400, "unknown_service",
                            f"unknown service: {service!r}")
    prepared = {k: v for k, v in data.items() if k != "service"}
    for field in _TEXT_FIELDS[service]:
        value = prepared.get(field)
        if isinstance(value, str) and len(value) > MAX_INPUT_CHARS:
            raise FreeTierError(
                413, "free_tier_input_too_large",
                f"{field} exceeds the free-tier limit of "
                f"{MAX_INPUT_CHARS} characters; the paid endpoint "
                f"accepts larger inputs")
    if service == "korean-text":
        for field in ("josa", "amounts", "numbers"):
            if isinstance(prepared.get(field), list) \
                    and len(prepared[field]) > MAX_LIST_ITEMS:
                raise FreeTierError(
                    413, "free_tier_input_too_large",
                    f"{field} exceeds the free-tier limit of "
                    f"{MAX_LIST_ITEMS} items")
    if service == "csv-check":
        rows = prepared.get("max_rows")
        if not isinstance(rows, int) or isinstance(rows, bool) \
                or rows > MAX_CSV_ROWS:
            prepared["max_rows"] = MAX_CSV_ROWS
    if service == "x402-quote-check":
        quote = prepared.get("payment_required")
        if isinstance(quote, dict) \
                and isinstance(quote.get("accepts"), list) \
                and len(quote["accepts"]) > MAX_QUOTE_OPTIONS:
            raise FreeTierError(
                413, "free_tier_input_too_large",
                f"accepts exceeds the free-tier limit of "
                f"{MAX_QUOTE_OPTIONS} payment options")
        if isinstance(prepared.get("accepts"), list) \
                and len(prepared["accepts"]) > MAX_QUOTE_OPTIONS:
            raise FreeTierError(
                413, "free_tier_input_too_large",
                f"accepts exceeds the free-tier limit of "
                f"{MAX_QUOTE_OPTIONS} payment options")
    return prepared


class FreeTierLimiter:
    """Daily per-IP-hash counter; clock injectable for tests."""

    def __init__(self, limit: int = DEFAULT_DAILY_LIMIT, clock=time.time):
        self.limit = limit
        self._clock = clock
        self._day: str | None = None
        self._counts: dict[str, int] = {}

    def _today(self) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(self._clock()))

    def check(self, ip: str) -> int:
        """Consume one free call; return calls remaining today.

        Raises FreeTierError(429) when the daily cap is reached.
        """
        today = self._today()
        if today != self._day:
            self._day = today
            self._counts = {}
        key = hashlib.sha256(ip.encode()).hexdigest()[:16]
        used = self._counts.get(key, 0)
        if used >= self.limit:
            raise FreeTierError(
                429, "free_tier_daily_limit",
                f"free tier is limited to {self.limit} calls per day "
                f"per IP during the launch promotion; the paid "
                f"endpoint has no daily cap")
        self._counts[key] = used + 1
        return self.limit - used - 1

    def retry_after_seconds(self) -> int:
        now = self._clock()
        return max(1, int(86400 - (now % 86400)))
