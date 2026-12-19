"""Paid-route catalog: single source of truth for pricing and discovery.

Adding a paid endpoint = one entry here + one handler in app.py. Prices can
be overridden per route via environment (PRICE_<KEY>_USD); the original
/v1/check also honors the legacy PRICE_USD variable so existing deployment
configuration keeps working.
"""
from __future__ import annotations

from dataclasses import dataclass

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
        service_name="KoreaDocCheck Korean Text", default_price_usd="0.005",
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
        service_name="KoreaDocCheck Business Days", default_price_usd="0.005",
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
            if float(price) <= 0:
                raise ValueError
        except ValueError:
            raise ValueError(
                f"{route.price_env} must be a positive number, got {price!r}"
            ) from None
        prices[route.key] = price
    return prices
