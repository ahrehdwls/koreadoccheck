"""Deterministic Korean utilities for AI agents (batch 1 expansion).

Three paid tools share the KoreaDocCheck x402 route:
- extract_fields: structured extraction from Korean business text
- korean_text: josa (particle) attachment, amount-in-Korean-words,
  character/byte counts, number formatting
- business_days: Korean public-holiday aware business-day arithmetic

No external data, no network, no storage. Holiday tables are curated per
year from the official holiday rules; years outside the table are refused
instead of guessed. Temporary holidays/election days are included only
where already confirmed in the table.
"""
from __future__ import annotations

import bisect
import math
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from datetime import date, timedelta

from core import (BIZ_RE, DATE_RES, EMAIL_RE, PHONE_RE, normalize_text,
                  validate_business_number)

# ---------------------------------------------------------------- extract

_UNIT_MULTIPLIERS = {"원": 1, "만원": 10_000, "억원": 100_000_000,
                     "천원": 1_000, "백만원": 1_000_000, "천만원": 10_000_000}
AMOUNT_RE = re.compile(
    r"(?<!\d)([0-9][0-9,]*(?:\.[0-9]+)?)\s*(억원|천만원|백만원|만원|천원|원)(?![가-힣])")
POSTAL_RE = re.compile(r"(?<!\d)(\d{5})(?!\d)")


def _span(m: re.Match) -> dict:
    return {"start": m.start(), "end": m.end()}


def extract_fields(text: str) -> dict:
    """Extract structured fields with character spans from Korean text."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text must be a non-empty string")
    normalized = normalize_text(text)

    amounts = []
    for m in AMOUNT_RE.finditer(normalized):
        digits = m.group(1).replace(",", "")
        if len(digits.replace(".", "")) > 18:
            continue  # absurd digit run: skip, never overflow/crash
        try:
            value = Decimal(digits) * _UNIT_MULTIPLIERS[m.group(2)]
        except InvalidOperation:
            continue
        amounts.append({
            "raw": m.group(0), "amount_krw": int(value.to_integral_value()),
            "unit": m.group(2), **_span(m),
        })

    dates = []
    seen_dates = set()
    for pattern in DATE_RES:
        for m in pattern.finditer(normalized):
            if m.start() in seen_dates:
                continue
            seen_dates.add(m.start())
            y, mo, d = map(int, m.groups())
            try:
                iso = date(y, mo, d).isoformat()
            except ValueError:
                iso = None
            dates.append({"raw": m.group(0), "iso": iso,
                          "valid_calendar_date": iso is not None, **_span(m)})
    dates.sort(key=lambda x: x["start"])

    phones = [{"raw": m.group(0), "formatted": "-".join(m.groups()), **_span(m)}
              for m in PHONE_RE.finditer(normalized)]
    emails = [{"raw": m.group(0), **_span(m)}
              for m in EMAIL_RE.finditer(normalized)]
    businesses = []
    for m in BIZ_RE.finditer(normalized):
        raw = "-".join(m.groups())
        checked = validate_business_number(raw)
        businesses.append({"raw": raw, "formatted": checked["formatted"],
                           "checksum_valid": checked["checksum_valid"], **_span(m)})
    biz_spans = sorted((b["start"], b["end"]) for b in businesses)
    biz_starts = [s for s, _ in biz_spans]

    def _inside_biz(pos: int) -> bool:
        i = bisect.bisect_right(biz_starts, pos) - 1
        return i >= 0 and biz_spans[i][0] <= pos < biz_spans[i][1]

    postals = [{"raw": m.group(1), **_span(m)}
               for m in POSTAL_RE.finditer(normalized)
               if not _inside_biz(m.start())]

    fields = {"amounts": amounts, "dates": dates, "phones": phones,
              "emails": emails, "business_numbers": businesses,
              "postal_codes": postals}
    return {
        "fields": fields,
        "counts": {k: len(v) for k, v in fields.items()},
        "disclaimer": ("Pattern-based extraction; amounts and dates are not "
                       "verified against source documents, and a valid "
                       "business-number checksum does not prove a business "
                       "exists or is active."),
    }


# ------------------------------------------------------------- korean text

# (with_batchim, without_batchim); 으로/로 also depends on ㄹ batchim.
_JOSA_PAIRS = {
    "은/는": ("은", "는"), "이/가": ("이", "가"), "을/를": ("을", "를"),
    "과/와": ("과", "와"), "으로/로": ("으로", "로"),
    "이나/나": ("이나", "나"), "이랑/랑": ("이랑", "랑"),
    "으로서/로서": ("으로서", "로서"), "으로써/로써": ("으로써", "로써"),
    "으로부터/로부터": ("으로부터", "로부터"),
    "아/야": ("아", "야"), "이여/여": ("이여", "여"),
}


def _final_jongseong(word: str) -> int | None:
    """Jongseong index of the last Hangul syllable (0 = no batchim)."""
    for ch in reversed(word.strip()):
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            return (code - 0xAC00) % 28
        if ch.isdigit():
            # Korean reading of digits: 0 영,1 일,2 이,3 삼,4 사,5 오,
            # 6 육,7 칠,8 팔,9 구 -> batchim for 0,1,3,6,7,8.
            return {0: 21, 1: 8, 2: 0, 3: 16, 4: 0,
                    5: 0, 6: 1, 7: 8, 8: 8, 9: 0}[int(ch)]
        if ch.isalpha():
            return None  # Latin etc.: caller decides; report unknown
    return None


def attach_josa(word: str, pair: str) -> dict:
    if pair not in _JOSA_PAIRS:
        raise ValueError(f"unsupported josa pair: {pair!r}; "
                         f"supported: {sorted(_JOSA_PAIRS)}")
    if not isinstance(word, str) or not word.strip() or len(word) > 1000:
        raise ValueError("word must be a non-empty string (<=1000 chars)")
    word = word.strip()
    jong = _final_jongseong(word)
    with_b, without_b = _JOSA_PAIRS[pair]
    if jong is None:
        chosen, basis = without_b, "unknown_final_sound_default_no_batchim"
    elif pair.startswith("으로") or pair.startswith("으로서") \
            or pair.startswith("으로써") or pair.startswith("으로부터"):
        # ㄹ batchim (jongseong 8) takes 로-forms like no batchim.
        chosen = without_b if jong in (0, 8) else with_b
        basis = "batchim" if jong else "no_batchim"
        if jong == 8:
            basis = "rieul_batchim"
    else:
        chosen = with_b if jong else without_b
        basis = "batchim" if jong else "no_batchim"
    return {"word": word, "pair": pair, "particle": chosen,
            "combined": word + chosen, "basis": basis}


_DIGITS_KO = ["", "일", "이", "삼", "사", "오", "육", "칠", "팔", "구"]
_SMALL_UNITS = ["", "십", "백", "천"]
_BIG_UNITS = ["", "만", "억", "조", "경"]


def amount_in_korean(amount: int) -> str:
    """Korean contract-style amount words, e.g. 1100000 -> 일백일십만."""
    if not isinstance(amount, int) or isinstance(amount, bool):
        raise ValueError("amount must be an integer")
    if amount < 0 or amount >= 10 ** 20:
        raise ValueError("amount must be between 0 and 10^20-1")
    if amount == 0:
        return "영"
    groups = []
    n = amount
    while n:
        groups.append(n % 10_000)
        n //= 10_000
    parts = []
    for idx in range(len(groups) - 1, -1, -1):
        group = groups[idx]
        if not group:
            continue
        digits = []
        for pos in range(3, -1, -1):
            d = (group // 10 ** pos) % 10
            if d:
                # Contract style keeps 일 before 십/백/천 (일십, 일백).
                digits.append(_DIGITS_KO[d] + _SMALL_UNITS[pos])
        parts.append("".join(digits) + _BIG_UNITS[idx])
    return "".join(parts)


def text_metrics(text: str) -> dict:
    normalized = unicodedata.normalize("NFC", text)
    return {
        "characters": len(normalized),
        "characters_without_spaces": len(re.sub(r"\s", "", normalized)),
        "bytes_utf8": len(normalized.encode("utf-8")),
        "bytes_euc_kr": len(normalized.encode("euc-kr", errors="replace")),
        "lines": normalized.count("\n") + 1 if normalized else 0,
        "words": len(normalized.split()),
    }


def korean_text(payload: dict) -> dict:
    """Bundle: any of josa[], amounts[], text (metrics), numbers[]."""
    if not isinstance(payload, dict):
        raise ValueError("JSON object required")
    out: dict = {}
    if payload.get("josa") is not None:
        items = payload["josa"]
        if not isinstance(items, list) or len(items) > 100:
            raise ValueError("josa must be a list of at most 100 items")
        out["josa"] = [attach_josa(i.get("word", ""), i.get("pair", ""))
                       if isinstance(i, dict) else
                       (_ for _ in ()).throw(ValueError("josa items must be objects"))
                       for i in items]
    if payload.get("amounts") is not None:
        amounts = payload["amounts"]
        if not isinstance(amounts, list) or len(amounts) > 100:
            raise ValueError("amounts must be a list of at most 100 integers")
        out["amounts"] = [{"amount": a, "korean": amount_in_korean(a),
                           "contract_form": f"금{amount_in_korean(a)}원정"}
                          for a in amounts]
    if payload.get("text") is not None:
        if not isinstance(payload["text"], str):
            raise ValueError("text must be a string")
        out["metrics"] = text_metrics(payload["text"])
    if payload.get("numbers") is not None:
        numbers = payload["numbers"]
        if not isinstance(numbers, list) or len(numbers) > 100:
            raise ValueError("numbers must be a list of at most 100 numbers")
        out["numbers"] = [{"value": n, "formatted": f"{n:,}"}
                          if isinstance(n, (int, float))
                          and not isinstance(n, bool)
                          and (not isinstance(n, float)
                               or math.isfinite(n)) else
                          (_ for _ in ()).throw(ValueError("numbers must be numeric"))
                          for n in numbers]
    if not out:
        raise ValueError("provide at least one of: josa, amounts, text, numbers")
    return out


# ------------------------------------------------------------ business days

# Curated confirmed holidays (관공서 공휴일 incl. substitute holidays and
# confirmed election/temporary days). Sources checked 2026-12-20 against
# published 2026/2027 holiday tables based on 관공서의 공휴일에 관한 규정
# and the official 월력요항. Update every December; never guess a year.
HOLIDAYS: dict[int, dict[str, str]] = {
    2026: {
        "2026-01-01": "신정", "2026-02-16": "설날 연휴", "2026-02-17": "설날",
        "2026-02-18": "설날 연휴", "2026-03-01": "삼일절",
        "2026-03-02": "대체공휴일(삼일절)", "2026-05-01": "노동절",
        "2026-05-05": "어린이날", "2026-05-24": "부처님오신날",
        "2026-05-25": "대체공휴일(부처님오신날)", "2026-06-03": "전국동시지방선거일",
        "2026-06-06": "현충일", "2026-07-17": "제헌절", "2026-08-15": "광복절",
        "2026-08-17": "대체공휴일(광복절)", "2026-09-24": "추석 연휴",
        "2026-09-25": "추석", "2026-09-26": "추석 연휴", "2026-10-03": "개천절",
        "2026-10-05": "대체공휴일(개천절)", "2026-10-09": "한글날",
        "2026-12-25": "성탄절",
    },
    2027: {
        "2027-01-01": "신정", "2027-02-06": "설날 연휴", "2027-02-07": "설날",
        "2027-02-08": "설날 연휴", "2027-02-09": "대체공휴일(설날)",
        "2027-03-01": "삼일절", "2027-05-01": "노동절",
        "2027-05-03": "대체공휴일(노동절)", "2027-05-05": "어린이날",
        "2027-05-13": "부처님오신날", "2027-06-06": "현충일",
        "2027-07-17": "제헌절", "2027-07-19": "대체공휴일(제헌절)",
        "2027-08-15": "광복절", "2027-08-16": "대체공휴일(광복절)",
        "2027-09-14": "추석 연휴", "2027-09-15": "추석",
        "2027-09-16": "추석 연휴", "2027-10-03": "개천절",
        "2027-10-04": "대체공휴일(개천절)", "2027-10-09": "한글날",
        "2027-10-11": "대체공휴일(한글날)", "2027-12-25": "성탄절",
        "2027-12-27": "대체공휴일(성탄절)",
    },
}
SUPPORTED_YEARS = sorted(HOLIDAYS)
_WEEKDAYS_KO = ["월", "화", "수", "목", "금", "토", "일"]


def _parse_date(value, field: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO date string (YYYY-MM-DD)")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{field} must be an ISO date string (YYYY-MM-DD)") from None
    if parsed.year not in HOLIDAYS:
        raise ValueError(
            f"unsupported year {parsed.year}; supported years: {SUPPORTED_YEARS}. "
            "We refuse to guess holidays for unconfirmed years.")
    return parsed


def _holiday_name(d: date) -> str | None:
    return HOLIDAYS.get(d.year, {}).get(d.isoformat())


def is_business_day(d: date) -> bool:
    return d.weekday() < 5 and _holiday_name(d) is None


def _describe(d: date) -> dict:
    return {"date": d.isoformat(), "weekday": _WEEKDAYS_KO[d.weekday()],
            "is_business_day": is_business_day(d),
            "holiday": _holiday_name(d)}


def _add_business_days(start: date, days: int) -> date:
    if abs(days) > 366:
        raise ValueError("days must be between -366 and 366")
    step = 1 if days >= 0 else -1
    remaining, current = abs(days), start
    while remaining:
        current += timedelta(days=step)
        if current.year not in HOLIDAYS:
            raise ValueError(
                f"result leaves supported years {SUPPORTED_YEARS}")
        if is_business_day(current):
            remaining -= 1
    return current


def business_days(payload: dict) -> dict:
    """Operations: check / add / count / adjust. One operation per call."""
    if not isinstance(payload, dict):
        raise ValueError("JSON object required")
    op = payload.get("operation")
    base = {"supported_years": SUPPORTED_YEARS,
            "note": ("Korean public holidays incl. substitute holidays; "
                     "temporary holidays are included only where confirmed "
                     "in the table.")}
    if op == "check":
        return {**base, "operation": op,
                **_describe(_parse_date(payload.get("date"), "date"))}
    if op == "add":
        start = _parse_date(payload.get("date"), "date")
        days = payload.get("days")
        if not isinstance(days, int) or isinstance(days, bool):
            raise ValueError("days must be an integer")
        result = _add_business_days(start, days)
        return {**base, "operation": op, "from": _describe(start),
                "days": days, "result": _describe(result)}
    if op == "count":
        start = _parse_date(payload.get("from"), "from")
        end = _parse_date(payload.get("to"), "to")
        if end < start:
            raise ValueError("to must be on or after from")
        if (end - start).days > 731:
            raise ValueError("range must be at most 731 days")
        count, holidays, current = 0, [], start
        while current <= end:
            if is_business_day(current):
                count += 1
            name = _holiday_name(current)
            if name and current.weekday() < 5:
                holidays.append({"date": current.isoformat(), "name": name})
            current += timedelta(days=1)
        return {**base, "operation": op, "from": start.isoformat(),
                "to": end.isoformat(), "business_days": count,
                "weekday_holidays": holidays}
    if op == "adjust":
        start = _parse_date(payload.get("date"), "date")
        rule = payload.get("rule", "next")
        if rule not in ("next", "previous"):
            raise ValueError("rule must be 'next' or 'previous'")
        result = start if is_business_day(start) else _add_business_days(
            start, 1 if rule == "next" else -1)
        return {**base, "operation": op, "rule": rule,
                "from": _describe(start), "result": _describe(result)}
    raise ValueError("operation must be one of: check, add, count, adjust")
