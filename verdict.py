"""Batch-3 verdict tool: x402 quote safety check.

An agent that is about to pay an unknown x402 endpoint first receives a
402 quote (the decoded PAYMENT-REQUIRED payload). This tool judges that
supplied quote before any payment is signed: canonical USDC asset per
network, amount vs. the caller's budget/advertised price, recipient,
network (incl. testnet detection), authorization timeout, resource URL
hygiene, and instruction-like text in seller metadata.

Design constraints (same house rules as generic.py): the quote is
supplied by the caller and no URL is ever fetched, so there is no SSRF
surface and no scraping-ToS issue; stdlib only, no network, no storage,
deterministic, bounded inputs. The verdict is signal-based, never a
guarantee: it cannot verify seller identity, delivery, facilitator
settlement, or on-chain state, and the response says so.
"""
from __future__ import annotations

import base64
import ipaddress
import json
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

RULES_VERSION = "2026-12-22.2"
MAX_QUOTE_CHARS = 50_000
MAX_OPTIONS = 20

DISCLAIMER = (
    "Signal-based assessment of the supplied quote only; not a guarantee "
    "of safety. It does not verify the seller's identity, that the "
    "endpoint will deliver after payment, facilitator settlement, or "
    "on-chain state, and no URL was fetched. A 'pay' verdict means no "
    "risk signals were found in the quote, not that payment is safe.")

# Canonical Circle-issued USDC per network (developers.circle.com
# USDC contract addresses, checked 2026-12-20). USDC has 6 decimals on
# every network listed. Networks not in this table are reported as
# unverifiable rather than guessed.
_CANONICAL_USDC = {
    "eip155:1": ("Ethereum", "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"),
    "eip155:10": ("OP Mainnet", "0x0b2C639c533813f4Aa9D7837CAf62653d097Ff85"),
    "eip155:137": ("Polygon PoS", "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359"),
    "eip155:8453": ("Base", "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"),
    "eip155:42161": ("Arbitrum One",
                     "0xaf88d065e77c8cC2239327C5EDb3A432268e5831"),
    "eip155:43114": ("Avalanche",
                     "0xB97EF9Ef8734C71904D8002F8b6Bc66Dd9c48a6E"),
    "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp": (
        "Solana", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"),
}
# Known testnets: a quote on one of these moves valueless tokens, which
# usually means a misconfigured or impersonating endpoint when the
# caller expected a mainnet charge.
_TESTNETS = {
    "eip155:84532", "eip155:11155111", "eip155:421614",
    "eip155:11155420", "eip155:80002", "eip155:43113",
    "solana:EtWTRABZaYq6iMfeYKouRu166VU2xqa1",
}
# x402 v1 network names -> CAIP-2.
_NETWORK_ALIASES = {
    "base": "eip155:8453",
    "base-sepolia": "eip155:84532",
    "polygon": "eip155:137",
    "polygon-amoy": "eip155:80002",
    "avalanche": "eip155:43114",
    "avalanche-fuji": "eip155:43113",
    "solana": "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp",
    "solana-devnet": "solana:EtWTRABZaYq6iMfeYKouRu166VU2xqa1",
}
_EVM_ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")
_BASE58 = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
_ZERO_ADDRESS = "0x" + "0" * 40
# Instruction-like seller metadata: descriptions should describe the
# endpoint, not instruct the paying agent (Bazaar metadata policy).
_INSTRUCTION_PATTERNS = [
    re.compile(p, re.IGNORECASE) for p in (
        r"ignore (all )?(previous|prior|above) instructions",
        r"you (must|should|need to) (pay|send|transfer)",
        r"send (payment|funds|usdc) to",
        r"pay (immediately|now|first|before)",
        r"do not (check|verify|question)",
        r"system prompt",
        r"act as (if|a|an)\b",
    )
]


def _signal(signals, code, severity, message, option_index=None):
    signals.append({"code": code, "severity": severity,
                    "message": message, "option_index": option_index})


def _decimal(value, field):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"{field} must be a number")
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"{field} must be a number") from None
    if not amount.is_finite():
        raise ValueError(f"{field} must be a finite number")
    if amount < 0:
        raise ValueError(f"{field} must not be negative")
    return amount


def _extract_quote(data: dict) -> dict:
    """Normalize the three accepted input shapes into one quote dict."""
    if data.get("payment_required_b64") is not None:
        raw = data["payment_required_b64"]
        if not isinstance(raw, str) or len(raw) > MAX_QUOTE_CHARS:
            raise ValueError("payment_required_b64 must be a base64 string")
        try:
            padded = raw.strip() + "=" * (-len(raw.strip()) % 4)
            quote = json.loads(base64.b64decode(padded, validate=True))
        except Exception:
            raise ValueError(
                "payment_required_b64 is not base64-encoded JSON") from None
        if not isinstance(quote, dict):
            raise ValueError("decoded payment_required must be a JSON object")
        return quote
    if data.get("payment_required") is not None:
        quote = data["payment_required"]
        if not isinstance(quote, dict):
            raise ValueError("payment_required must be an object")
        return quote
    if data.get("accepts") is not None:
        return {"accepts": data["accepts"],
                "resource": data.get("resource"),
                "x402Version": data.get("x402_version")}
    raise ValueError(
        "one of payment_required, payment_required_b64, or accepts "
        "is required")


def _normalize_network(raw):
    if not isinstance(raw, str) or not raw.strip():
        return None, False
    name = raw.strip()
    if name in _NETWORK_ALIASES:
        return _NETWORK_ALIASES[name], True
    return name, False


def _check_resource(quote, expected_url, signals):
    resource = quote.get("resource")
    url = description = service_name = None
    if isinstance(resource, str):
        url = resource
    elif isinstance(resource, dict):
        url = resource.get("url")
        description = resource.get("description")
        service_name = resource.get("serviceName")
    if not url or not isinstance(url, str):
        _signal(signals, "resource_url_missing", "warning",
                "Quote has no resource URL; the paying agent cannot "
                "confirm which endpoint this quote belongs to.")
    else:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https":
            _signal(signals, "resource_not_https", "critical",
                    f"Resource URL scheme is {parsed.scheme or 'missing'!r}, "
                    "not https; the quote could have been altered in "
                    "transit.")
        if parsed.username or parsed.password:
            _signal(signals, "resource_url_credentials", "warning",
                    "Resource URL embeds credentials, which can disguise "
                    "the real host.")
        if host in ("localhost",) or host.endswith(".local"):
            _signal(signals, "resource_local_host", "warning",
                    "Resource host is a local name, not a public endpoint.")
        else:
            try:
                ip = ipaddress.ip_address(host)
            except ValueError:
                ip = None
            if ip is not None:
                _signal(signals, "resource_ip_literal", "warning",
                        "Resource host is a raw IP address rather than a "
                        "domain name.")
                if ip.is_private or ip.is_loopback or ip.is_link_local:
                    _signal(signals, "resource_private_ip", "warning",
                            "Resource host is a private/loopback IP "
                            "address.")
        if "xn--" in host:
            _signal(signals, "resource_punycode_host", "warning",
                    "Resource host uses punycode (xn--), which can "
                    "imitate a well-known domain.")
        if expected_url:
            expected_host = (urlparse(expected_url).hostname or "").lower()
            if expected_host and host != expected_host:
                _signal(signals, "resource_host_mismatch", "critical",
                        f"Resource host {host!r} does not match the "
                        f"expected host {expected_host!r}.")
    for label, text in (("description", description),
                        ("serviceName", service_name)):
        if not isinstance(text, str) or not text:
            continue
        if len(text) > 500:
            _signal(signals, "metadata_too_long", "warning",
                    f"Resource {label} is {len(text)} characters "
                    "(directory limit is 500).")
        if any(p.search(text) for p in _INSTRUCTION_PATTERNS):
            _signal(signals, "metadata_instruction_like", "warning",
                    f"Resource {label} contains instruction-like text "
                    "aimed at the paying agent rather than a plain "
                    "endpoint description.")


def _check_option(index, option, expectations, signals):
    """Append per-option signals; return the normalized option summary."""
    summary = {"index": index, "scheme": None, "network": None,
               "network_name": None, "asset": None,
               "asset_is_canonical_usdc": None, "amount_atomic": None,
               "amount_usd": None, "pay_to": None,
               "max_timeout_seconds": None}
    if not isinstance(option, dict):
        _signal(signals, "malformed_option", "critical",
                "accepts entry is not an object.", index)
        return summary

    scheme = option.get("scheme")
    summary["scheme"] = scheme if isinstance(scheme, str) else None
    if scheme != "exact":
        _signal(signals, "unsupported_scheme", "critical",
                f"scheme is {scheme!r}, not 'exact'; only the exact "
                "scheme has a fixed, pre-authorized amount.", index)

    network, was_alias = _normalize_network(option.get("network"))
    summary["network"] = network
    if network is None:
        _signal(signals, "network_missing", "critical",
                "accepts entry has no network.", index)
    else:
        if was_alias:
            _signal(signals, "legacy_network_alias", "info",
                    f"Network uses the x402 v1 name "
                    f"{option.get('network')!r} ({network}).", index)
        if network in _CANONICAL_USDC:
            summary["network_name"] = _CANONICAL_USDC[network][0]
        elif network in _TESTNETS:
            _signal(signals, "testnet_network", "warning",
                    f"Network {network} is a testnet; its tokens have "
                    "no value, so this quote cannot be a real charge.",
                    index)
        else:
            _signal(signals, "unknown_network", "warning",
                    f"Network {network!r} is not in the known-network "
                    "table; its asset cannot be verified here.", index)
        expected_network, _ = _normalize_network(
            expectations.get("expected_network"))
        if expected_network and network != expected_network:
            _signal(signals, "network_mismatch", "critical",
                    f"Network {network} does not match the expected "
                    f"network {expected_network}.", index)

    asset = option.get("asset")
    summary["asset"] = asset if isinstance(asset, str) else None
    is_solana = bool(network and network.startswith("solana:"))
    asset_well_formed = isinstance(asset, str) and bool(
        _BASE58.match(asset) if is_solana else _EVM_ADDRESS.match(asset))
    if not asset_well_formed:
        _signal(signals, "asset_malformed", "critical",
                "Asset is missing or not a valid address for this "
                "network.", index)
    elif network in _CANONICAL_USDC:
        canonical = _CANONICAL_USDC[network][1]
        same = (asset == canonical if is_solana
                else asset.lower() == canonical.lower())
        summary["asset_is_canonical_usdc"] = same
        if not same:
            _signal(signals, "asset_not_canonical_usdc", "critical",
                    f"Asset {asset} is not the canonical USDC contract "
                    f"for {summary['network_name']} ({canonical}); a "
                    "look-alike token would not be real USDC.", index)
    expected_asset = expectations.get("expected_asset")
    if expected_asset and isinstance(asset, str) and \
            asset.lower() != str(expected_asset).lower():
        _signal(signals, "asset_mismatch", "critical",
                "Asset does not match the expected asset.", index)

    raw_amount = option.get("amount", option.get("maxAmountRequired"))
    amount_atomic = None
    if isinstance(raw_amount, bool):
        raw_amount = None
    if isinstance(raw_amount, int):
        amount_atomic = raw_amount
    elif isinstance(raw_amount, str) and raw_amount.strip().isdigit() \
            and len(raw_amount.strip()) <= 30:
        amount_atomic = int(raw_amount.strip())
    if amount_atomic is None or amount_atomic <= 0:
        _signal(signals, "amount_invalid", "critical",
                "Amount is missing, not an integer of atomic units, "
                "or not positive.", index)
    else:
        summary["amount_atomic"] = str(amount_atomic)
        # USD value is only meaningful for canonical USDC (6 decimals);
        # for anything else the decimals are unknown, so do not guess.
        if summary["asset_is_canonical_usdc"]:
            amount_usd = Decimal(amount_atomic) / Decimal(1_000_000)
            summary["amount_usd"] = format(amount_usd.normalize(), "f")
            max_price = expectations.get("max_price_usd")
            if max_price is not None and amount_usd > max_price:
                _signal(signals, "amount_exceeds_max_price", "critical",
                        f"Amount ${summary['amount_usd']} exceeds the "
                        f"caller's max price ${format(max_price, 'f')}.",
                        index)
            advertised = expectations.get("advertised_price_usd")
            if advertised is not None and amount_usd != advertised:
                if amount_usd > advertised:
                    _signal(signals, "amount_above_advertised_price",
                            "critical",
                            f"Amount ${summary['amount_usd']} is above "
                            f"the advertised price "
                            f"${format(advertised, 'f')}.", index)
                else:
                    _signal(signals, "amount_below_advertised_price",
                            "warning",
                            f"Amount ${summary['amount_usd']} is below "
                            f"the advertised price "
                            f"${format(advertised, 'f')}; confirm the "
                            "quote matches the intended endpoint.",
                            index)
            if amount_usd > 100:
                _signal(signals, "large_amount", "warning",
                        f"Amount ${summary['amount_usd']} is large for "
                        "a per-call API charge; confirm it is intended.",
                        index)
        elif expectations.get("max_price_usd") is not None:
            _signal(signals, "price_cap_unverifiable", "warning",
                    "Asset is not verified canonical USDC, so the "
                    "amount cannot be compared with the caller's max "
                    "price.", index)

    pay_to = option.get("payTo")
    summary["pay_to"] = pay_to if isinstance(pay_to, str) else None
    pay_to_well_formed = isinstance(pay_to, str) and bool(
        _BASE58.match(pay_to) if is_solana else _EVM_ADDRESS.match(pay_to))
    if not pay_to_well_formed:
        _signal(signals, "pay_to_malformed", "critical",
                "payTo is missing or not a valid address for this "
                "network.", index)
    else:
        if pay_to.lower() == _ZERO_ADDRESS:
            _signal(signals, "pay_to_zero_address", "critical",
                    "payTo is the zero address; payment would be "
                    "burned.", index)
        if isinstance(asset, str) and pay_to.lower() == asset.lower():
            _signal(signals, "pay_to_is_asset_contract", "warning",
                    "payTo equals the asset contract address, not a "
                    "recipient wallet.", index)
    expected_pay_to = expectations.get("expected_pay_to")
    if expected_pay_to and isinstance(pay_to, str) and \
            pay_to.lower() != str(expected_pay_to).lower():
        _signal(signals, "pay_to_mismatch", "critical",
                "payTo does not match the expected recipient; the "
                "payment would go to a different address than the one "
                "the caller vetted.", index)

    timeout = option.get("maxTimeoutSeconds")
    if isinstance(timeout, bool) or not isinstance(timeout, int):
        _signal(signals, "timeout_missing", "warning",
                "maxTimeoutSeconds is missing or not an integer; the "
                "authorization window is unclear.", index)
    else:
        summary["max_timeout_seconds"] = timeout
        if timeout < 15:
            _signal(signals, "timeout_too_short", "warning",
                    f"maxTimeoutSeconds={timeout} leaves little time "
                    "to sign and settle.", index)
        elif timeout > 3600:
            _signal(signals, "timeout_too_long", "warning",
                    f"maxTimeoutSeconds={timeout} keeps the signed "
                    "authorization valid for over an hour.", index)

    extra = option.get("extra") if isinstance(option.get("extra"), dict) \
        else {}
    if network and network.startswith("eip155:") and scheme == "exact":
        if not extra.get("name") or not extra.get("version"):
            _signal(signals, "eip712_domain_missing", "warning",
                    "extra.name/extra.version (EIP-712 domain) missing; "
                    "clients may fail or sign for the wrong domain.",
                    index)
        elif extra["name"] not in ("USD Coin", "USDC") or \
                str(extra["version"]) != "2":
            _signal(signals, "eip712_domain_unusual", "warning",
                    f"EIP-712 domain name/version is "
                    f"{extra['name']!r}/{extra['version']!r}, not the "
                    "usual USDC 'USD Coin'/'2'.", index)
    if is_solana and scheme == "exact" and not extra.get("feePayer"):
        _signal(signals, "fee_payer_missing", "info",
                "Solana option has no extra.feePayer; the payer would "
                "also need SOL for the transaction fee.", index)
    return summary


def x402_quote_check(data: dict) -> dict:
    """Judge a supplied x402 402 quote. Raises ValueError on bad input."""
    if not isinstance(data, dict):
        raise ValueError("JSON object required")
    if len(json.dumps(data)) > MAX_QUOTE_CHARS:
        raise ValueError(f"input exceeds {MAX_QUOTE_CHARS} characters")
    expectations = {
        "expected_pay_to": data.get("expected_pay_to"),
        "expected_network": data.get("expected_network"),
        "expected_asset": data.get("expected_asset"),
        "max_price_usd": _decimal(data.get("max_price_usd"),
                                  "max_price_usd"),
        "advertised_price_usd": _decimal(
            data.get("advertised_price_usd"), "advertised_price_usd"),
    }
    for field in ("expected_pay_to", "expected_network", "expected_asset",
                  "expected_resource_url"):
        if data.get(field) is not None and \
                not isinstance(data[field], str):
            raise ValueError(f"{field} must be a string")

    quote = _extract_quote(data)
    signals: list[dict] = []

    version = quote.get("x402Version")
    if version is None:
        _signal(signals, "x402_version_missing", "warning",
                "Quote has no x402Version.")
    elif version not in (1, 2):
        _signal(signals, "x402_version_unsupported", "warning",
                f"x402Version is {version!r}; only 1 and 2 are known.")

    _check_resource(quote, data.get("expected_resource_url"), signals)

    extensions = quote.get("extensions")
    bazaar = extensions.get("bazaar") if isinstance(extensions, dict) \
        else None
    if not isinstance(bazaar, dict):
        _signal(signals, "no_discovery_metadata", "info",
                "Quote carries no Bazaar discovery metadata; the "
                "endpoint is not self-describing.")

    accepts = quote.get("accepts")
    options = []
    if not isinstance(accepts, list) or not accepts:
        _signal(signals, "accepts_missing", "critical",
                "Quote has no accepts options to pay.")
        accepts = []
    if len(accepts) > MAX_OPTIONS:
        raise ValueError(f"accepts exceeds {MAX_OPTIONS} options")
    for index, option in enumerate(accepts):
        options.append(_check_option(index, option, expectations, signals))

    seen = set()
    for option in options:
        key = (option["network"], (option["asset"] or "").lower(),
               (option["pay_to"] or "").lower(), option["amount_atomic"])
        if key in seen:
            _signal(signals, "duplicate_option", "warning",
                    "accepts contains a duplicate payment option.",
                    option["index"])
        seen.add(key)
    recipients = {(o["pay_to"] or "").lower() for o in options if o["pay_to"]}
    if len(recipients) > 1:
        _signal(signals, "multiple_recipients", "warning",
                "Payment options name different recipients; confirm "
                "each one belongs to the same seller.")

    # The caller pays exactly one option, so the verdict follows the
    # best option; quote-level signals apply to every option.
    global_signals = [s for s in signals if s["option_index"] is None]
    for option in options:
        own = [s for s in signals
               if s["option_index"] == option["index"]]
        combined = global_signals + own
        option["critical_count"] = sum(
            1 for s in combined if s["severity"] == "critical")
        option["warning_count"] = sum(
            1 for s in combined if s["severity"] == "warning")
        option["safety_score"] = max(
            0, 100 - 50 * option["critical_count"]
            - 12 * option["warning_count"])
        option["verdict"] = ("do_not_pay" if option["critical_count"]
                             else "caution" if option["warning_count"]
                             else "pay")

    if options:
        best = min(options, key=lambda o: (
            -o["safety_score"],
            Decimal(o["amount_usd"]) if o["amount_usd"] is not None
            else Decimal("Infinity"),
            o["index"]))
        verdict = best["verdict"]
        safety_score = best["safety_score"]
        best_index = best["index"]
    else:
        verdict, safety_score, best_index = "do_not_pay", 0, None
    risk_level = {"pay": "low", "caution": "medium"}.get(
        verdict, "high" if safety_score >= 40 else "critical")

    return {
        "verdict": verdict,
        "risk_level": risk_level,
        "safety_score": safety_score,
        "best_option_index": best_index,
        "option_count": len(options),
        "options": options,
        "signals": signals,
        "summary": {
            severity: sum(1 for s in signals
                          if s["severity"] == severity)
            for severity in ("critical", "warning", "info")
        },
        "rules_version": RULES_VERSION,
        "disclaimer": DISCLAIMER,
    }
