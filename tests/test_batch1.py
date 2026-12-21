import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from catalog import PAID_PATHS, ROUTES, route_prices  # noqa: E402
from feedback import FeedbackStore  # noqa: E402
from probe import DirectoryProbeMiddleware  # noqa: E402
from tools import (amount_in_korean, attach_josa, business_days,  # noqa: E402
                   extract_fields, korean_text)
from test_probe import FakeDownstream, run  # noqa: E402


class ExtractTests(unittest.TestCase):
    def test_extracts_amounts_dates_contacts_ids_with_spans(self):
        text = ("거래명세서 공급가액 1,000,000원 부가세 10만원 합계 110만원 "
                 "발행일 2026-12-19 사업자등록번호 123-45-67891 "
                 "연락처 010-1234-5678 메일 a@b.co.kr 우편번호 04524")
        result = extract_fields(text)
        amounts = [a["amount_krw"] for a in result["fields"]["amounts"]]
        self.assertEqual(amounts, [1_000_000, 100_000, 1_100_000])
        self.assertEqual(result["fields"]["dates"][0]["iso"], "2026-12-19")
        self.assertEqual(result["counts"]["phones"], 1)
        self.assertEqual(result["counts"]["emails"], 1)
        self.assertTrue(result["fields"]["business_numbers"][0]["checksum_valid"])
        self.assertEqual(result["fields"]["postal_codes"][0]["raw"], "04524")
        first = result["fields"]["amounts"][0]
        self.assertEqual(text[first["start"]:first["end"]], first["raw"])

    def test_eok_unit_and_empty_refused(self):
        result = extract_fields("계약금액 2.5억원")
        self.assertEqual(result["fields"]["amounts"][0]["amount_krw"],
                         250_000_000)
        with self.assertRaises(ValueError):
            extract_fields("  ")


class KoreanTextTests(unittest.TestCase):
    def test_josa_batchim_rules(self):
        self.assertEqual(attach_josa("사과", "을/를")["combined"], "사과를")
        self.assertEqual(attach_josa("책", "을/를")["combined"], "책을")
        self.assertEqual(attach_josa("서울", "으로/로")["combined"], "서울로")
        self.assertEqual(attach_josa("부산", "으로/로")["combined"], "부산으로")
        self.assertEqual(attach_josa("학교", "으로/로")["combined"], "학교로")
        self.assertEqual(attach_josa("3", "이/가")["combined"], "3이")
        with self.assertRaises(ValueError):
            attach_josa("사과", "은는")

    def test_amount_in_korean_contract_style(self):
        self.assertEqual(amount_in_korean(0), "영")
        self.assertEqual(amount_in_korean(1100000), "일백일십만")
        self.assertEqual(amount_in_korean(123456789),
                         "일억이천삼백사십오만육천칠백팔십구")
        with self.assertRaises(ValueError):
            amount_in_korean(-1)

    def test_bundle_and_metrics(self):
        result = korean_text({"text": "안녕하세요", "numbers": [1234567]})
        self.assertEqual(result["metrics"]["characters"], 5)
        self.assertEqual(result["metrics"]["bytes_utf8"], 15)
        self.assertEqual(result["numbers"][0]["formatted"], "1,234,567")
        with self.assertRaises(ValueError):
            korean_text({})


class BusinessDaysTests(unittest.TestCase):
    def test_check_holiday_and_weekend(self):
        self.assertFalse(business_days(
            {"operation": "check", "date": "2026-12-25"})["is_business_day"])
        self.assertTrue(business_days(
            {"operation": "check", "date": "2026-12-24"})["is_business_day"])

    def test_add_skips_holiday_and_weekend(self):
        result = business_days({"operation": "add", "date": "2026-12-24",
                                "days": 3})
        self.assertEqual(result["result"]["date"], "2026-12-30")

    def test_count_and_adjust(self):
        result = business_days({"operation": "count", "from": "2026-12-21",
                                "to": "2026-12-27"})
        self.assertEqual(result["business_days"], 4)  # Mon-Thu; Fri holiday
        adjusted = business_days({"operation": "adjust",
                                  "date": "2027-02-07", "rule": "next"})
        self.assertEqual(adjusted["result"]["date"], "2027-02-10")

    def test_unconfirmed_year_refused(self):
        with self.assertRaises(ValueError):
            business_days({"operation": "check", "date": "2028-01-03"})


class CatalogTests(unittest.TestCase):
    def test_routes_and_per_route_prices(self):
        self.assertEqual(PAID_PATHS, ["/v1/check", "/v1/extract",
                                      "/v1/korean-text", "/v1/business-days",
                                      "/v1/html-to-markdown", "/v1/json-fix",
                                      "/v1/csv-check",
                                      "/v1/x402-quote-check",
                                      "/v1/rag-preflight",
                                      "/v1/payload-preflight",
                                      "/v1/evm-calldata-check"])
        prices = route_prices({"PRICE_USD": "0.02",
                               "PRICE_KOREAN_TEXT_USD": "0.003"})
        self.assertEqual(prices["check"], "0.02")  # legacy env honored
        self.assertEqual(prices["extract"], "0.01")
        self.assertEqual(prices["korean-text"], "0.003")
        self.assertEqual(prices["business-days"], "0.002")
        self.assertEqual(prices["html-to-markdown"], "0.002")
        self.assertEqual(prices["json-fix"], "0.001")
        self.assertEqual(prices["csv-check"], "0.002")
        for route in ROUTES:
            self.assertLessEqual(len(route.description), 500, route.key)
            self.assertLessEqual(len(route.tags), 5, route.key)

    def test_probe_covers_all_paid_paths(self):
        downstream = FakeDownstream()
        mw = DirectoryProbeMiddleware(downstream, paid_paths=PAID_PATHS)
        # FakeDownstream only quotes /v1/check; other paths must at least
        # be rewritten to a flagged POST probe instead of passing through.
        status, headers, body = run(mw, "GET", path="/v1/extract")
        self.assertEqual(downstream.seen, [("POST", "/v1/extract", True)])
        status, headers, body = run(
            mw, "GET", path="/v1/korean-text",
            headers=[(b"payment-signature", b"abc")])
        self.assertEqual(status, 405)


class FeedbackTests(unittest.TestCase):
    def test_feedback_validation_and_stats(self):
        store = FeedbackStore()
        reply = store.add_feedback(
            {"category": "bug", "message": "extract missed 만원",
             "endpoint": "/v1/extract", "rating": 4}, ip="1.2.3.4")
        self.assertTrue(reply["received"])
        item = store.recent()[0]
        self.assertNotIn("1.2.3.4", json.dumps(item))  # IP only hashed
        store.record_usage("extract", paid=True)
        store.record_usage("sample:extract", paid=False)
        stats = store.stats()
        self.assertEqual(stats["feedback_by_category"], {"bug": 1})
        self.assertEqual(stats["usage_since_start"]["extract"], {"paid": 1})
        with self.assertRaises(ValueError):
            store.add_feedback({"category": "spam", "message": "x"}, ip="x")
        with self.assertRaises(ValueError):
            store.add_feedback({"message": "x" * 1001}, ip="x")
        with self.assertRaises(ValueError):
            store.add_feedback({"message": "ok", "rating": 9}, ip="x")


class DiscoveryBatch1Tests(unittest.TestCase):
    def test_openapi_and_metadata_cover_new_routes(self):
        spec = json.loads((ROOT / "openapi.json").read_text(encoding="utf-8"))
        for path in PAID_PATHS + ["/v1/feedback", "/v1/stats"]:
            self.assertIn(path, spec["paths"], path)
        for path in PAID_PATHS:
            for method in ("get", "head", "post"):
                self.assertIn("402", spec["paths"][path][method]["responses"])
        self.assertEqual(
            set(spec["x-x402"]["paid_endpoints"]), set(PAID_PATHS))
        meta = json.loads((ROOT / "service-metadata.json").read_text())
        self.assertEqual(meta["pricing"]["prices_usd"]["korean-text"], "0.002")
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        for path in PAID_PATHS + ["/v1/feedback"]:
            self.assertIn(path, llms)


if __name__ == "__main__":
    unittest.main()
