"""Deterministic checks for Korean business documents.

No external data, no network calls, no storage of document text.
Checksum validity does NOT prove a business exists or is active.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date

WEIGHTS = [1, 3, 7, 1, 3, 7, 1, 3, 5]
BIZ_RE = re.compile(r"(?<!\d)(\d{3})[- ](\d{2})[- ](\d{5})(?!\d)")
BIZ_LABEL_RE = re.compile(r"사업자(?:등록)?번호\D{0,12}(\d{10})(?!\d)")
PHONE_RE = re.compile(r"(?<!\d)(01[016789]|02|0[3-6][1-5])[- ]?(\d{3,4})[- ]?(\d{4})(?!\d)")
EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}"
    r"@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*"
    r"\.[A-Za-z]{2,24}(?![A-Za-z0-9])")
RRN_LIKE_RE = re.compile(r"(?<!\d)\d{6}[- ]?[1-8]\d{6}(?!\d)")
DATE_RES = [
    re.compile(r"(?<!\d)(20\d{2})[-./](\d{1,2})[-./](\d{1,2})(?!\d)"),
    re.compile(r"(20\d{2})년\s*(\d{1,2})월\s*(\d{1,2})일"),
]
AMOUNT_LABELS = {
    "supply_amount": ["공급가액", "공급 금액", "공급금액"],
    "vat_amount": ["부가세", "부가가치세", "세액"],
    "total_amount": ["합계금액", "합계 금액", "총금액", "총 금액", "청구금액", "합계", "총액"],
}


def normalize_text(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def business_check_digit(first_nine: str) -> int:
    digits = [int(c) for c in first_nine]
    total = sum(d * w for d, w in zip(digits, WEIGHTS))
    total += (digits[8] * 5) // 10
    return (10 - (total % 10)) % 10


def validate_business_number(raw: str) -> dict:
    digits = re.sub(r"\D", "", raw)
    if len(digits) != 10:
        return {"input": raw, "digits": digits, "format_valid": False,
                "checksum_valid": False, "error": "사업자등록번호는 숫자 10자리여야 합니다."}
    expected = business_check_digit(digits[:9])
    return {
        "input": raw,
        "digits": digits,
        "formatted": f"{digits[:3]}-{digits[3:5]}-{digits[5:]}",
        "format_valid": True,
        "checksum_valid": expected == int(digits[9]),
        "expected_check_digit": expected,
        "type_code": digits[3:5],
        "note": "체크섬 통과는 실제 등록·영업 상태를 보장하지 않습니다. 홈택스 조회가 별도로 필요합니다.",
    }


def _amount_after_label(text: str, labels: list[str]):
    for label in labels:
        m = re.search(re.escape(label) +
                      r"\D{0,16}?([0-9][0-9,]{0,24})\s*(?:원|KRW)?", text)
        if m:
            digits = m.group(1).replace(",", "")
            if len(digits) <= 18:  # ignore absurd digit runs, never crash
                return int(digits), label
    return None, None


def check_amounts(text: str) -> dict:
    found, labels = {}, {}
    for key, names in AMOUNT_LABELS.items():
        value, label = _amount_after_label(text, names)
        if value is not None:
            found[key] = value
            labels[key] = label
    checks = []
    if {"supply_amount", "vat_amount", "total_amount"} <= found.keys():
        expected_total = found["supply_amount"] + found["vat_amount"]
        checks.append({
            "name": "supply_plus_vat_equals_total",
            "passed": expected_total == found["total_amount"],
            "expected_total": expected_total,
            "actual_total": found["total_amount"],
            "difference": found["total_amount"] - expected_total,
        })
    if {"supply_amount", "vat_amount"} <= found.keys():
        expected_vat = round(found["supply_amount"] * 0.10)
        checks.append({
            "name": "vat_is_10_percent_of_supply",
            "passed": abs(expected_vat - found["vat_amount"]) <= 1,
            "expected_vat": expected_vat,
            "actual_vat": found["vat_amount"],
            "tolerance_krw": 1,
            "note": "면세·영세율·반올림 방식에 따라 달라질 수 있습니다.",
        })
    if {"total_amount", "vat_amount"} <= found.keys() and "supply_amount" not in found:
        found["derived_supply_amount"] = found["total_amount"] - found["vat_amount"]
    return {"amounts_krw": found, "matched_labels": labels, "checks": checks}


def check_dates(text: str, reference: date | None = None) -> list[dict]:
    out, seen = [], set()
    for pattern in DATE_RES:
        for m in pattern.finditer(text):
            raw = m.group(0)
            if raw in seen:
                continue
            seen.add(raw)
            y, mo, d = map(int, m.groups())
            try:
                parsed = date(y, mo, d)
                valid = True
            except ValueError:
                parsed, valid = None, False
            item = {"input": raw, "valid_calendar_date": valid,
                    "iso": parsed.isoformat() if parsed else None}
            if parsed and reference:
                item["days_from_reference"] = (parsed - reference).days
            out.append(item)
    return out


def _hangul_ratio(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if "\uac00" <= c <= "\ud7a3") / len(letters)


def mojibake_check(text: str) -> dict:
    suspicious = len(re.findall(r"[ÃÂìíîïðñòóôõö�]", text))
    candidates = []
    for enc in ("cp949", "latin-1"):
        try:
            repaired = text.encode(enc).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        if repaired != text and _hangul_ratio(repaired) > _hangul_ratio(text):
            candidates.append({"via": f"encode {enc} -> decode utf-8",
                               "hangul_ratio": round(_hangul_ratio(repaired), 3),
                               "preview": repaired[:200]})
    return {"suspicious_characters": suspicious,
            "hangul_ratio": round(_hangul_ratio(text), 3),
            "repair_candidates": candidates,
            "likely_mojibake": bool(candidates) or suspicious >= 3}


def redact_pii(text: str) -> tuple[str, dict]:
    counts = {"resident_registration_like": 0, "phone": 0, "email": 0}
    def repl_rrn(m):
        counts["resident_registration_like"] += 1
        return "[REDACTED-RRN-LIKE]"
    def repl_phone(m):
        counts["phone"] += 1
        return "[REDACTED-PHONE]"
    def repl_email(m):
        counts["email"] += 1
        return "[REDACTED-EMAIL]"
    redacted = RRN_LIKE_RE.sub(repl_rrn, text)
    redacted = PHONE_RE.sub(repl_phone, redacted)
    redacted = EMAIL_RE.sub(repl_email, redacted)
    return redacted, counts


def check_document(text: str, reference_date: str | None = None,
                   include_redacted_text: bool = True) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text must be a non-empty string")
    normalized = normalize_text(text)
    if reference_date is not None and not isinstance(reference_date, str):
        raise ValueError("reference_date must be an ISO date string")
    try:
        reference = date.fromisoformat(reference_date) \
            if reference_date else None
    except ValueError:
        raise ValueError(
            "reference_date must be an ISO date string (YYYY-MM-DD)") from None

    biz_inputs = ["-".join(m.groups()) for m in BIZ_RE.finditer(normalized)]
    biz_inputs += [m.group(1) for m in BIZ_LABEL_RE.finditer(normalized)]
    businesses, seen = [], set()
    for raw in biz_inputs:
        digits = re.sub(r"\D", "", raw)
        if digits not in seen:
            seen.add(digits)
            businesses.append(validate_business_number(raw))

    amounts = check_amounts(normalized)
    dates = check_dates(normalized, reference)
    redacted, pii_counts = redact_pii(normalized)
    mojibake = mojibake_check(normalized)
    phones = sorted({"-".join(m.groups()) for m in PHONE_RE.finditer(normalized)})
    emails = sorted(set(EMAIL_RE.findall(normalized)))

    findings = []
    for b in businesses:
        if not b["checksum_valid"]:
            findings.append({"severity": "error", "code": "business_number_checksum",
                             "message": f"{b['formatted']} 체크섬 불일치 (예상 검증숫자 {b['expected_check_digit']})"})
    for c in amounts["checks"]:
        if not c["passed"]:
            findings.append({"severity": "error", "code": c["name"],
                             "message": "금액 관계가 맞지 않습니다.", "detail": c})
    for d in dates:
        if not d["valid_calendar_date"]:
            findings.append({"severity": "error", "code": "invalid_date",
                             "message": f"존재하지 않는 날짜: {d['input']}"})
    if pii_counts["resident_registration_like"]:
        findings.append({"severity": "warning", "code": "possible_resident_registration_number",
                         "message": "주민등록번호로 보이는 패턴이 있어 가렸습니다. 원문 공유 범위를 확인하세요."})
    if mojibake["likely_mojibake"]:
        findings.append({"severity": "warning", "code": "possible_mojibake",
                         "message": "한글 인코딩이 깨졌을 가능성이 있습니다."})
    if not businesses:
        findings.append({"severity": "info", "code": "no_business_number_found",
                         "message": "사업자등록번호 패턴을 찾지 못했습니다."})

    result = {
        "ok": not any(f["severity"] == "error" for f in findings),
        "summary": {
            "business_numbers_found": len(businesses),
            "business_numbers_checksum_valid": sum(1 for b in businesses if b["checksum_valid"]),
            "amount_checks_passed": sum(1 for c in amounts["checks"] if c["passed"]),
            "amount_checks_total": len(amounts["checks"]),
            "dates_found": len(dates),
            "findings": len(findings),
            "errors": sum(1 for f in findings if f["severity"] == "error"),
            "warnings": sum(1 for f in findings if f["severity"] == "warning"),
        },
        "business_numbers": businesses,
        "amounts": amounts,
        "dates": dates,
        "contacts": {"phones": phones, "emails": emails},
        "pii_counts": pii_counts,
        "mojibake": mojibake,
        "findings": findings,
        "disclaimer": "형식·산술 점검 결과입니다. 사업자 실존·휴폐업, 세무 처리의 적정성을 보장하지 않습니다.",
    }
    if include_redacted_text:
        result["redacted_text"] = redacted
    return result
