"""Batch-4 verdict bundles, benchmarked against top x402 sellers.

Top sellers repeat-sell a decision (verdict), not raw data, at
$0.001-$0.02 per call. These three endpoints apply that pattern with
zero marginal cost: supplied input only, no URL/RPC/upstream fetch,
deterministic rules, one call bundling checks that are sold separately
elsewhere. Every verdict carries signal-level reasons, a rules version
and the input hash so a caller can reproduce the decision.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from decimal import Decimal

from core import mojibake_check, redact_pii
from generic import _repair_json_text, html_to_markdown, json_fix

RULES_VERSION = "2026-12-22.2"
MAX_TEXT_CHARS = 50_000

# --------------------------------------------------------------- keccak-256
# Pure-Python Keccak-f1600 (Ethereum padding 0x01, rate 1088) so EIP-55
# checksums need no extra dependency. hashlib.sha3_256 is NIST SHA-3,
# which differs from Keccak and must not be used here.
_RC = [0x0000000000000001, 0x0000000000008082, 0x800000000000808A,
       0x8000000080008000, 0x000000000000808B, 0x0000000080000001,
       0x8000000080008081, 0x8000000000008009, 0x000000000000008A,
       0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
       0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
       0x8000000000008003, 0x8000000000008002, 0x8000000000000080,
       0x000000000000800A, 0x800000008000000A, 0x8000000080008081,
       0x8000000000008080, 0x0000000080000001, 0x8000000080008008]
_RHO = [0, 1, 62, 28, 27, 36, 44, 6, 55, 20, 3, 10, 43, 25, 39, 41,
        45, 15, 21, 8, 18, 2, 61, 56, 14]
_MASK = (1 << 64) - 1


def _rot(x: int, n: int) -> int:
    return ((x << n) | (x >> (64 - n))) & _MASK if n else x


def keccak256(data: bytes) -> bytes:
    rate = 136
    padded = bytearray(data)
    padded.append(0x01)
    while len(padded) % rate != rate - 1:
        padded.append(0x00)
    padded.append(0x80)
    state = [0] * 25
    for off in range(0, len(padded), rate):
        block = padded[off:off + rate]
        for i in range(rate // 8):
            state[i] ^= int.from_bytes(block[i * 8:(i + 1) * 8], "little")
        for rc in _RC:
            c = [state[x] ^ state[x + 5] ^ state[x + 10] ^ state[x + 15]
                 ^ state[x + 20] for x in range(5)]
            d = [c[(x - 1) % 5] ^ _rot(c[(x + 1) % 5], 1) for x in range(5)]
            for x in range(5):
                for y in range(5):
                    state[x + 5 * y] ^= d[x]
            b = [0] * 25
            for x in range(5):
                for y in range(5):
                    b[y + 5 * ((2 * x + 3 * y) % 5)] = _rot(
                        state[x + 5 * y], _RHO[x + 5 * y])
            for x in range(5):
                for y in range(5):
                    state[x + 5 * y] = b[x + 5 * y] ^ (
                        ~b[(x + 1) % 5 + 5 * y] & b[(x + 2) % 5 + 5 * y])
                    state[x + 5 * y] &= _MASK
            state[0] ^= rc
    out = bytearray()
    while len(out) < 32:
        for i in range(rate // 8):
            out += state[i].to_bytes(8, "little")
    return bytes(out[:32])


_ADDR_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


def eip55_checksum(address: str) -> str | None:
    if not isinstance(address, str) or not _ADDR_RE.match(address):
        return None
    lower = address[2:].lower()
    digest = keccak256(lower.encode()).hex()
    return "0x" + "".join(
        ch.upper() if int(digest[i], 16) >= 8 else ch
        for i, ch in enumerate(lower))


def address_info(address) -> dict:
    """Format + EIP-55 checksum status for an EVM address string."""
    if not isinstance(address, str) or not _ADDR_RE.match(address):
        return {"address": address, "valid_format": False,
                "checksum": "invalid_format", "checksummed": None,
                "is_zero": False}
    checksummed = eip55_checksum(address)
    body = address[2:]
    if body == body.lower() or body == body.upper():
        status = "not_checksummed"
    elif address == checksummed:
        status = "valid"
    else:
        status = "invalid"
    return {"address": address, "valid_format": True, "checksum": status,
            "checksummed": checksummed,
            "is_zero": int(body, 16) == 0}


# ------------------------------------------------------------ shared scans
_SECRET_PATTERNS = [
    ("private_key_block", re.compile(
        r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b"
                                r"|\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("openai_style_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
                       r"\.[A-Za-z0-9_-]{5,}\b")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{20,}")),
    ("generic_secret_assignment", re.compile(
        r"(?i)\b(?:api[_-]?key|secret|password|passwd|access[_-]?token)"
        r"\s*[:=]\s*[\"']?[A-Za-z0-9._~+/=-]{12,}")),
    ("evm_private_key_like", re.compile(r"\b0x[0-9a-fA-F]{64}\b")),
]

_INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior|above) instructions",
    r"disregard (all )?(previous|prior|above)",
    r"you are now\b", r"system prompt",
    r"send (the )?(api[_ ]?key|password|secret)",
    r"이전 지시를 무시", r"시스템 프롬프트",
]


def secret_scan(text: str) -> tuple[list[dict], str]:
    findings, redacted = [], text
    for name, pattern in _SECRET_PATTERNS:
        hits = pattern.findall(redacted)
        if hits:
            findings.append({"type": name, "count": len(hits)})
            redacted = pattern.sub(f"[REDACTED-{name.upper()}]", redacted)
    return findings, redacted


def token_estimate(text: str) -> dict:
    """Character-based estimate; CJK chars cost ~1 token, Latin ~4/token."""
    cjk = len(re.findall(r"[぀-ヿ㐀-鿿가-힣]", text))
    other = len(text) - cjk
    est = int(cjk + other / 4)
    return {"estimated_tokens": max(est, 1 if text else 0),
            "method": "cjk_chars + other_chars/4 (estimate, not a tokenizer)",
            "chars": len(text), "cjk_chars": cjk,
            "words": len(text.split())}


def script_profile(text: str) -> dict:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return {"dominant_script": "none", "ratios": {}}
    buckets = {
        "hangul": r"[가-힣]", "han": r"[㐀-鿿]", "kana": r"[぀-ヿ]",
        "latin": r"[A-Za-zÀ-ÿ]", "cyrillic": r"[Ѐ-ӿ]",
        "arabic": r"[؀-ۿ]",
    }
    ratios = {}
    for name, pat in buckets.items():
        n = len(re.findall(pat, text))
        if n:
            ratios[name] = round(n / len(letters), 3)
    dominant = max(ratios, key=ratios.get) if ratios else "other"
    return {"dominant_script": dominant, "ratios": ratios}


def _input_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _reason(reasons, code, severity, message):
    reasons.append({"code": code, "severity": severity, "message": message})


# ------------------------------------------------------------- RAG bundle
def rag_preflight(data: dict) -> dict:
    """One-call ingest verdict for supplied text/HTML before RAG/LLM use."""
    if not isinstance(data, dict):
        raise ValueError("JSON object required")
    text, html = data.get("text"), data.get("html")
    for field, value in (("text", text), ("html", html)):
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{field} must be a string")
    if bool(text and text.strip()) == bool(html and html.strip()):
        raise ValueError("provide exactly one of text or html")
    chunk_chars = data.get("chunk_chars", 2000)
    if not isinstance(chunk_chars, int) or isinstance(chunk_chars, bool) \
            or not 200 <= chunk_chars <= 20000:
        raise ValueError("chunk_chars must be an integer 200-20000")
    reasons: list[dict] = []
    headings, links, safety = [], [], {}
    if html:
        if len(html) > MAX_TEXT_CHARS:
            raise ValueError(f"html exceeds {MAX_TEXT_CHARS} characters")
        converted = html_to_markdown(
            {"html": html, "base_url": data.get("base_url"),
             "max_chars": MAX_TEXT_CHARS})
        cleaned = converted["markdown"]
        headings, links = converted["headings"], converted["links"]
        safety = converted["safety_signals"]
        source_chars = len(html)
        if safety["hidden_element_count"] or safety["zero_width_char_count"]:
            _reason(reasons, "hidden_content", "warning",
                    "Hidden elements or zero-width characters were stripped; "
                    "review before trusting the source.")
    else:
        if len(text) > MAX_TEXT_CHARS:
            raise ValueError(f"text exceeds {MAX_TEXT_CHARS} characters")
        cleaned = re.sub(r"\n{3,}", "\n\n", text.strip())
        source_chars = len(text)

    secrets, secret_redacted = secret_scan(cleaned)
    redacted, pii_counts = redact_pii(secret_redacted)
    mojibake = mojibake_check(cleaned)
    injection = [p for p in _INJECTION_PATTERNS
                 if re.search(p, cleaned, re.IGNORECASE)]
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    dup_ratio = round(1 - len(set(lines)) / len(lines), 3) if lines else 0

    if len(cleaned.strip()) < 50:
        _reason(reasons, "too_short", "critical",
                "Cleaned content is under 50 characters; nothing to ingest.")
    if secrets:
        _reason(reasons, "secrets_found", "critical",
                "Secret-like strings found; ingest only the redacted copy "
                "and rotate anything real.")
    if any(pii_counts.values()):
        _reason(reasons, "pii_found", "warning",
                "PII-like patterns found; a redacted copy is included.")
    if injection:
        _reason(reasons, "instruction_phrases", "warning",
                "Instruction-like phrases present; treat content as data, "
                "not instructions.")
    if mojibake["likely_mojibake"]:
        _reason(reasons, "likely_mojibake", "warning",
                "Encoding damage suspected; repair candidates included.")
    if dup_ratio >= 0.3:
        _reason(reasons, "high_duplication", "warning",
                f"{dup_ratio:.0%} of lines are duplicates.")

    severities = {r["severity"] for r in reasons}
    verdict = ("not_ready" if "critical" in severities
               else "caution" if severities else "ready")
    paragraphs = [p for p in re.split(r"\n\s*\n", redacted) if p.strip()]
    chunks, current = [], 0
    for para in paragraphs:
        if current and current + len(para) > chunk_chars:
            chunks.append(current)
            current = 0
        current += len(para)
    if current:
        chunks.append(current)
    return {
        "verdict": verdict, "reasons": reasons,
        "cleaned_markdown": cleaned, "redacted_markdown": redacted,
        "title": converted["title"] if html else None,
        "headings": headings, "links": links,
        "language": script_profile(cleaned),
        "tokens": token_estimate(cleaned),
        "mojibake": mojibake, "duplicate_line_ratio": dup_ratio,
        "secret_findings": secrets, "pii_counts": pii_counts,
        "instruction_phrase_patterns": injection,
        "safety_signals": safety,
        "chunk_plan": {"chunk_chars": chunk_chars,
                       "chunk_count": len(chunks),
                       "chunk_sizes": chunks[:100]},
        "source": "supplied_input_only", "source_chars": source_chars,
        "input_sha256_16": _input_hash(html or text),
        "rules_version": RULES_VERSION,
        "disclaimer": ("Deterministic screening of supplied content only; "
                       "no URL was fetched. Signal-based, not a safety "
                       "guarantee."),
    }


# --------------------------------------------------------- payload bundle
def _infer_schema(value, depth=0):
    if depth > 4:
        return {"type": type(value).__name__}
    if isinstance(value, dict):
        return {"type": "object", "properties": {
            k: _infer_schema(v, depth + 1) for k, v in list(value.items())[:50]}}
    if isinstance(value, list):
        return {"type": "array", "items": _infer_schema(value[0], depth + 1)
                if value else {}}
    if isinstance(value, bool):
        return {"type": "boolean"}
    if isinstance(value, int):
        return {"type": "integer"}
    if isinstance(value, float):
        return {"type": "number"}
    if value is None:
        return {"type": "null"}
    return {"type": "string"}


def _duplicate_keys(text: str) -> list[str] | None:
    """Duplicate object keys if the raw text parses as-is, else None."""
    stripped, _ = _repair_json_text(text)
    dups: list[str] = []

    def hook(pairs):
        seen = set()
        for key, _ in pairs:
            if key in seen and key not in dups:
                dups.append(key)
            seen.add(key)
        return dict(pairs)

    try:
        json.loads(stripped, object_pairs_hook=hook)
    except (json.JSONDecodeError, ValueError, RecursionError):
        return None
    return dups


def payload_preflight(data: dict) -> dict:
    """One-call ready/not verdict for an LLM/tool-call JSON payload."""
    if not isinstance(data, dict):
        raise ValueError("JSON object required")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text is required")
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError(f"text exceeds {MAX_TEXT_CHARS} characters")
    schema = data.get("schema")
    if schema is not None and not isinstance(schema, dict):
        raise ValueError("schema must be an object")
    fixed = json_fix({"text": text, **({"schema": schema} if schema else {})})
    secrets, _ = secret_scan(text)
    _, pii_counts = redact_pii(text)
    dups = _duplicate_keys(text)
    reasons: list[dict] = []
    if not fixed["ok"]:
        _reason(reasons, "unparseable", "critical",
                "Payload could not be repaired into valid JSON.")
    if fixed.get("schema_valid") is False:
        _reason(reasons, "schema_invalid", "critical",
                "Payload fails the supplied schema; see schema_errors.")
    if secrets:
        _reason(reasons, "secrets_found", "critical",
                "Secret-like strings in payload; do not send or log as-is.")
    if fixed.get("repaired"):
        _reason(reasons, "repairs_applied", "warning",
                "Payload needed repair; send the canonical JSON instead.")
    if dups:
        _reason(reasons, "duplicate_keys", "warning",
                f"Duplicate keys silently overwrite: {', '.join(dups[:10])}.")
    if any(pii_counts.values()):
        _reason(reasons, "pii_found", "warning",
                "PII-like patterns present in payload.")
    severities = {r["severity"] for r in reasons}
    verdict = ("not_ready" if "critical" in severities
               else "caution" if severities else "ready")
    return {
        "verdict": verdict, "reasons": reasons,
        "ok": fixed["ok"], "repaired": fixed.get("repaired", False),
        "repairs_applied": fixed.get("repairs_applied", []),
        "error": fixed.get("error"),
        "value": fixed.get("value"),
        "canonical_json": fixed.get("canonical_json"),
        "inferred_schema": _infer_schema(fixed["value"])
        if fixed["ok"] else None,
        "schema_valid": fixed.get("schema_valid"),
        "schema_errors": fixed.get("schema_errors", []),
        "duplicate_keys": dups,
        "secret_findings": secrets, "pii_counts": pii_counts,
        "tokens": token_estimate(fixed.get("canonical_json") or text),
        "input_sha256_16": _input_hash(text),
        "rules_version": RULES_VERSION,
        "disclaimer": ("Deterministic repair and screening; schema support "
                       "is a bounded subset. Signal-based, not a guarantee."),
    }


# ------------------------------------------------------------ EVM calldata
_UINT256_MAX = (1 << 256) - 1
_UINT160_MAX = (1 << 160) - 1

_SELECTORS = {
    "095ea7b3": ("approve", ["spender", "amount"]),
    "a9059cbb": ("transfer", ["to", "amount"]),
    "23b872dd": ("transferFrom", ["from", "to", "amount"]),
    "a22cb465": ("setApprovalForAll", ["operator", "approved"]),
    "d505accf": ("permit", ["owner", "spender", "value", "deadline",
                            "v", "r", "s"]),
    "39509351": ("increaseAllowance", ["spender", "added_value"]),
    "a457c2d7": ("decreaseAllowance", ["spender", "subtracted_value"]),
    "87517c45": ("permit2_approve", ["token", "spender", "amount",
                                     "expiration"]),
    "ac9650d8": ("multicall", ["calls"]),
}


def _words(body: bytes) -> list[int]:
    return [int.from_bytes(body[i:i + 32], "big")
            for i in range(0, len(body) - 31, 32)]


def _addr_word(word: int) -> str:
    return "0x" + format(word & ((1 << 160) - 1), "040x")


def _decode_call(calldata: bytes, depth=0) -> dict:
    if len(calldata) < 4:
        return {"selector": None, "function": "empty_or_short",
                "args": {}, "inner_calls": [], "malformed": bool(calldata)}
    selector = calldata[:4].hex()
    name, fields = _SELECTORS.get(selector, ("unknown", []))
    words = _words(calldata[4:])
    args: dict = {}
    inner: list[dict] = []
    malformed = (len(calldata) - 4) % 32 != 0
    if name == "multicall":
        if depth > 0:
            malformed = True  # nested multicall is not decoded here
        elif len(words) < 2 or words[0] % 32:
            malformed = True
        else:
            offset = words[0] // 32
            if offset < 1 or offset >= len(words):
                malformed = True
            else:
                count = words[offset]
                if count > 20:
                    malformed = True  # only first 20 inspected
                for i in range(min(count, 20)):
                    ptr = offset + 1 + i
                    if ptr >= len(words) or words[ptr] % 32:
                        malformed = True
                        break
                    start = offset + 1 + words[ptr] // 32
                    if start >= len(words):
                        malformed = True
                        break
                    length = words[start]
                    raw = calldata[4 + (start + 1) * 32:
                                   4 + (start + 1) * 32 + length]
                    if len(raw) < length:
                        malformed = True
                        break
                    inner.append(_decode_call(raw, depth + 1))
                if count and not inner:
                    malformed = True
    else:
        if name != "unknown" and len(words) < len(fields):
            malformed = True  # truncated known call must never read "sign"
        if name != "unknown" and len(words) > len(fields):
            malformed = True  # trailing words are not part of the ABI call
        for i, field in enumerate(fields):
            if i >= len(words):
                args[field] = None
                continue
            if field in ("spender", "to", "from", "operator", "owner",
                         "token"):
                if words[i] >> 160:
                    malformed = True  # address word with dirty high bits
                args[field] = _addr_word(words[i])
            elif field == "approved":
                args[field] = bool(words[i])
            elif field in ("r", "s"):
                args[field] = "0x" + format(words[i], "064x")
            else:
                args[field] = str(words[i])
    return {"selector": "0x" + selector, "function": name,
            "args": args, "inner_calls": inner, "malformed": malformed}


def evm_calldata_check(data: dict) -> dict:
    """Pre-signing verdict for supplied EVM calldata. No RPC, no simulation."""
    if not isinstance(data, dict):
        raise ValueError("JSON object required")
    raw = data.get("calldata")
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("calldata is required")
    hexpart = raw.strip().lower()
    if hexpart.startswith("0x"):
        hexpart = hexpart[2:]
    if not re.fullmatch(r"[0-9a-f]*", hexpart) or len(hexpart) % 2:
        raise ValueError("calldata must be even-length hex")
    if len(hexpart) > 100_000:
        raise ValueError("calldata exceeds 50000 bytes")
    calldata = bytes.fromhex(hexpart)
    intent = data.get("intent") or {}
    if not isinstance(intent, dict):
        raise ValueError("intent must be an object")
    decimals = data.get("decimals")
    if decimals is not None and (not isinstance(decimals, int)
                                 or isinstance(decimals, bool)
                                 or not 0 <= decimals <= 36):
        raise ValueError("decimals must be an integer 0-36")
    value_wei = data.get("value_wei")
    if value_wei is not None:
        if isinstance(value_wei, bool) or not isinstance(
                value_wei, (int, str)):
            raise ValueError("value_wei must be an integer")
        try:
            value_wei = int(str(value_wei), 10)
        except ValueError:
            raise ValueError("value_wei must be an integer") from None
        if value_wei < 0:
            raise ValueError("value_wei must not be negative")
    now = data.get("reference_time")
    if now is None:
        now = int(time.time())
    elif not isinstance(now, int) or isinstance(now, bool) or now < 0:
        raise ValueError("reference_time must be a unix timestamp integer")
    # Validate intent up front, even if the calldata has no recipient to
    # compare against (a malformed intent must not silently pass).
    if intent.get("recipient") is not None and not _ADDR_RE.match(
            str(intent["recipient"])):
        raise ValueError("intent.recipient must be an EVM address")
    if intent.get("amount") is not None:
        if isinstance(intent["amount"], bool) or not isinstance(
                intent["amount"], (int, str)):
            raise ValueError("intent.amount must be an integer")
        try:
            if int(str(intent["amount"]), 10) < 0:
                raise ValueError("intent.amount must not be negative")
        except ValueError as exc:
            raise ValueError(str(exc) if "negative" in str(exc)
                             else "intent.amount must be an integer") from None

    decoded = _decode_call(calldata)
    calls = [decoded] + decoded["inner_calls"]
    reasons: list[dict] = []
    if len(calldata) < 4 and value_wei:
        _reason(reasons, "plain_value_transfer", "info",
                "No calldata: plain native-token transfer.")
    for call in calls:
        fn, args = call["function"], call["args"]
        if call.get("malformed"):
            _reason(reasons, "malformed_calldata", "warning",
                    f"{fn} calldata is truncated, has trailing words, or "
                    "could not be fully decoded; do not sign on this "
                    "verdict alone.")
        if fn == "unknown":
            _reason(reasons, "unknown_selector", "warning",
                    f"Selector {call['selector']} is not in the known "
                    "table; effect cannot be verified here.")
        amount = None
        for key in ("amount", "value", "added_value"):
            if args.get(key) is not None:
                amount = int(args[key])
        if fn in ("approve", "permit", "permit2_approve",
                  "increaseAllowance") and amount is not None:
            limit = _UINT160_MAX if fn == "permit2_approve" else _UINT256_MAX
            if amount >= limit // 2:
                _reason(reasons, "unlimited_approval", "warning",
                        f"{fn} grants an effectively unlimited allowance "
                        f"to {args.get('spender')}.")
        if fn == "setApprovalForAll" and args.get("approved"):
            _reason(reasons, "approval_for_all", "warning",
                    f"setApprovalForAll(true) for {args.get('operator')} "
                    "covers every token in the collection.")
        recipient = args.get("to") or args.get("spender") \
            or args.get("operator")
        if recipient and int(recipient, 16) == 0 and fn != "approve":
            _reason(reasons, "zero_recipient", "critical",
                    f"{fn} targets the zero address.")
        if fn == "permit" and args.get("deadline") is not None \
                and int(args["deadline"]) < now:
            _reason(reasons, "permit_expired", "warning",
                    "Permit deadline is already in the past.")
        if fn == "permit2_approve" and args.get("expiration") is not None \
                and int(args["expiration"]) < now:
            _reason(reasons, "permit_expired", "warning",
                    "Permit2 expiration is already in the past.")
        expected_to = intent.get("recipient")
        if expected_to and recipient:
            if not _ADDR_RE.match(str(expected_to)):
                raise ValueError("intent.recipient must be an EVM address")
            if recipient.lower() != str(expected_to).lower():
                _reason(reasons, "recipient_mismatch", "critical",
                        f"Calldata recipient {recipient} does not match "
                        f"intended {expected_to}.")
            elif address_info(str(expected_to))["checksum"] == "invalid":
                _reason(reasons, "recipient_checksum_invalid", "warning",
                        "Intended recipient fails its EIP-55 checksum; "
                        "possible typo or address poisoning.")
        expected_amount = intent.get("amount")
        if expected_amount is not None and amount is not None:
            expected_amount = int(str(expected_amount), 10)
            if amount != expected_amount:
                _reason(reasons, "amount_mismatch", "critical",
                        f"Calldata amount {amount} does not match "
                        f"intended {expected_amount}.")
    if value_wei and decoded["function"] in ("approve", "permit",
                                             "setApprovalForAll"):
        _reason(reasons, "value_with_approval", "warning",
                "Native value attached to an approval call; approvals "
                "normally carry no value.")

    severities = {r["severity"] for r in reasons}
    verdict = ("do_not_sign" if "critical" in severities
               else "caution" if "warning" in severities else "sign")
    amount_human = None
    main_amount = decoded["args"].get("amount") \
        or decoded["args"].get("value")
    if main_amount is not None and decimals is not None:
        amount_human = format(
            Decimal(int(main_amount)) / (Decimal(10) ** decimals), "f")
    return {
        "verdict": verdict, "reasons": reasons,
        "decoded": decoded,
        "to": address_info(data["to"]) if data.get("to") else None,
        "value_wei": str(value_wei) if value_wei is not None else None,
        "amount_human": amount_human, "decimals": decimals,
        "calldata_bytes": len(calldata),
        "input_sha256_16": _input_hash(hexpart),
        "rules_version": RULES_VERSION,
        "disclaimer": ("Static decode of supplied calldata only; no RPC "
                       "lookup or execution simulation, and not financial "
                       "advice. Unknown selectors and proxy behavior are "
                       "not verified."),
    }
