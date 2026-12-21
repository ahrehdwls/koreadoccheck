"""Regression tests for the 2026-12-22 audit hardening pass.

Each test pins a defect found by adversarial probing: malformed caller
schemas crashing as paid 500s, ReDoS, non-finite JSON, truncated EVM
calldata reading "sign", discovery-file drift from the catalog, and
signed-but-invalid paid requests reaching the payment middleware.
"""
import asyncio
import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from catalog import ROUTES, route_prices  # noqa: E402
from core import check_document  # noqa: E402
from feedback import FeedbackStore  # noqa: E402
from generic import csv_check, html_to_markdown, json_fix  # noqa: E402
from preflight import evm_calldata_check, payload_preflight  # noqa: E402
from prevalidate import PrevalidateMiddleware  # noqa: E402
from tools import extract_fields  # noqa: E402
from verdict import x402_quote_check  # noqa: E402


class SchemaSafetyTest(unittest.TestCase):
    def test_malformed_schema_fields_are_errors_not_exceptions(self):
        cases = [
            {"properties": {"a": {"type": "string", "minLength": "x"}}},
            {"required": {"a": 1}},
            {"enum": 5},
            {"properties": {"a": {"type": "bogus"}}},
        ]
        for schema in cases:
            result = json_fix({"text": '{"a": "x"}', "schema": schema})
            self.assertTrue(result["ok"])
            self.assertFalse(result["schema_valid"], schema)
        result = json_fix({"text": "[1]", "schema": {"minItems": "x"}})
        self.assertFalse(result["schema_valid"])

    def test_catastrophic_pattern_refused_quickly(self):
        start = time.time()
        result = json_fix({
            "text": json.dumps({"a": "a" * 40 + "!"}),
            "schema": {"properties": {"a": {"pattern": "(a+)+$"}}}})
        self.assertLess(time.time() - start, 2)
        self.assertFalse(result["schema_valid"])
        self.assertIn("too complex", result["schema_errors"][0]["error"])

    def test_ordinary_pattern_still_works(self):
        result = json_fix({
            "text": '{"a": "AB12"}',
            "schema": {"properties": {"a": {"pattern": "^[A-Z]{2}[0-9]+$"}}}})
        self.assertTrue(result["schema_valid"])

    def test_deep_nesting_and_non_finite_are_verdicts_not_crashes(self):
        self.assertFalse(json_fix({"text": "[" * 5000 + "]" * 5000})["ok"])
        self.assertFalse(json_fix({"text": '{"a": 1e999}'})["ok"])
        self.assertFalse(
            payload_preflight({"text": "[" * 5000 + "]" * 5000})["ok"])


class InputRobustnessTest(unittest.TestCase):
    def test_check_long_digit_run_is_fast_and_finds_email(self):
        start = time.time()
        result = check_document(
            "사업자등록번호 " + "1" * 19000 + " a.b+c@example.co.kr")
        self.assertLess(time.time() - start, 2)
        self.assertEqual(result["contacts"]["emails"],
                         ["a.b+c@example.co.kr"])

    def test_extract_huge_amount_does_not_overflow(self):
        result = extract_fields("1" * 20000 + "원 합계 110만원")
        self.assertEqual(result["counts"]["amounts"], 1)
        self.assertEqual(result["fields"]["amounts"][0]["amount_krw"],
                         1100000)

    def test_csv_non_finite_and_formula_cells(self):
        result = csv_check({"csv": "a,b\n1e999,=cmd|' /C calc'!A0\n"})
        self.assertEqual(result["records"][0]["a"], "1e999")
        self.assertIn("formula_like_cells",
                      [i["type"] for i in result["issues"]])

    def test_html_many_elements_not_quadratic(self):
        start = time.time()
        html_to_markdown({"html": "<p>x</p>" * 6000})
        self.assertLess(time.time() - start, 2)

    def test_quote_huge_amount_digits(self):
        result = x402_quote_check({"accepts": [{
            "scheme": "exact", "network": "eip155:8453",
            "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
            "amount": "9" * 5000,
            "payTo": "0x8b1DBde7f7b6f9A11227dc96Ad5d0C30baB59FF9"}]})
        self.assertEqual(result["verdict"], "do_not_pay")

    def test_price_env_rejects_nan_inf_and_sub_atomic(self):
        for bad in ("nan", "inf", "0.0000001", "-1", "0"):
            with self.assertRaises(ValueError):
                route_prices({"PRICE_USD": bad})
        self.assertEqual(route_prices({"PRICE_USD": "0.0015"})["check"],
                         "0.0015")


class EvmVerdictTest(unittest.TestCase):
    def test_truncated_approve_is_not_sign(self):
        result = evm_calldata_check({"calldata": "0x095ea7b3"})
        self.assertEqual(result["verdict"], "caution")
        self.assertIn("malformed_calldata",
                      [r["code"] for r in result["reasons"]])

    def test_malformed_multicall_is_not_sign(self):
        result = evm_calldata_check(
            {"calldata": "0xac9650d8" + "00" * 200})
        self.assertNotEqual(result["verdict"], "sign")

    def test_trailing_words_flagged(self):
        result = evm_calldata_check(
            {"calldata": "0x095ea7b3" + "00" * 64 + "ff" * 32})
        self.assertIn("malformed_calldata",
                      [r["code"] for r in result["reasons"]])

    def test_reference_time_type_checked(self):
        with self.assertRaises(ValueError):
            evm_calldata_check({"calldata": "0xd505accf" + "00" * 224,
                                "reference_time": "x"})

    def test_valid_approve_still_signs(self):
        route = [r for r in ROUTES if r.key == "evm-calldata-check"][0]
        result = evm_calldata_check(route.example_input)
        self.assertEqual(result["verdict"], "sign")


class DiscoverySyncTest(unittest.TestCase):
    def test_openapi_matches_catalog(self):
        spec = json.loads((ROOT / "openapi.json").read_text())
        for route in ROUTES:
            post = spec["paths"][route.path]["post"]
            media = post["requestBody"]["content"]["application/json"]
            self.assertEqual(media["example"], route.example_input,
                             route.key)
            self.assertEqual(media["schema"], route.input_schema,
                             route.key)
            self.assertEqual(post["description"], route.description,
                             route.key)
            self.assertIn(f"${route.default_price_usd}", post["summary"])

    def test_metadata_matches_catalog(self):
        meta = json.loads((ROOT / "service-metadata.json").read_text())
        self.assertEqual(meta["pricing"]["prices_usd"],
                         {r.key: r.default_price_usd for r in ROUTES})
        paid = {e["path"]: e for e in meta["endpoints"]
                if e.get("method") == "POST" and e.get("paid")}
        for route in ROUTES:
            self.assertEqual(paid[route.path]["price_usd"],
                             route.default_price_usd)

    def test_llms_lists_every_route_and_price(self):
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        for route in ROUTES:
            self.assertIn(route.path, llms)
            self.assertIn(f"${route.default_price_usd}", llms)


class FeedbackAggregateTest(unittest.TestCase):
    def test_endpoint_aggregate_without_token(self):
        store = FeedbackStore()
        store.add_feedback({"message": "x", "endpoint": "/v1/json-fix"},
                           "127.0.0.1")
        store.add_feedback({"message": "y", "endpoint": "whatever"},
                           "127.0.0.1")
        stats = store.stats()
        self.assertEqual(stats["feedback_by_endpoint"],
                         {"json-fix": 1, "other": 1})


class PrevalidateTest(unittest.TestCase):
    def _run(self, body: bytes, signed: bool):
        seen = []

        async def downstream(scope, receive, send):
            seen.append(scope.get("koreadoccheck_result"))
            payload = b'{"ok": true}'
            await send({"type": "http.response.start", "status": 200,
                        "headers": [(b"content-length",
                                     str(len(payload)).encode())]})
            await send({"type": "http.response.body", "body": payload})

        def run_tool(key, data):
            if not data.get("text"):
                raise ValueError("text is required")
            return {"echo": data["text"]}

        mw = PrevalidateMiddleware(downstream, {"/v1/check": "check"},
                                   run_tool, max_body_bytes=1024)
        headers = [(b"payment-signature", b"sig")] if signed else []
        scope = {"type": "http", "method": "POST", "path": "/v1/check",
                 "headers": headers}
        messages = []

        async def receive():
            return {"type": "http.request", "body": body,
                    "more_body": False}

        async def send(message):
            messages.append(message)

        asyncio.run(mw(scope, receive, send))
        status = messages[0]["status"]
        payload = b"".join(m.get("body", b"") for m in messages[1:])
        return status, json.loads(payload), seen

    def test_signed_bad_input_400_before_payment(self):
        status, payload, seen = self._run(b"{}", signed=True)
        self.assertEqual(status, 400)
        self.assertIn("not charged", payload["detail"])
        self.assertEqual(seen, [])  # payment middleware never reached

    def test_signed_good_input_stashes_result(self):
        status, _, seen = self._run(b'{"text": "hi"}', signed=True)
        self.assertEqual(status, 200)
        self.assertEqual(seen, [{"echo": "hi"}])

    def test_unsigned_passes_through_for_402_quote(self):
        status, _, seen = self._run(b"{}", signed=False)
        self.assertEqual(status, 200)  # downstream would answer 402
        self.assertEqual(seen, [None])


if __name__ == "__main__":
    unittest.main()
