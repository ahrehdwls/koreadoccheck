import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from freetier import (MAX_CSV_ROWS, MAX_INPUT_CHARS, FreeTierError,  # noqa: E402
                      FreeTierLimiter, daily_limit, free_tier_info,
                      prepare_free_input, promo_active, promo_until)


class PromoWindowTest(unittest.TestCase):
    def test_default_window(self):
        self.assertEqual(promo_until({}), "2027-01-19")
        self.assertTrue(promo_active(date(2026, 12, 22), {}))
        self.assertTrue(promo_active(date(2027, 1, 19), {}))
        self.assertFalse(promo_active(date(2027, 1, 20), {}))

    def test_env_overrides(self):
        env = {"FREE_TIER_UNTIL": "2026-12-31",
               "FREE_TIER_DAILY_LIMIT": "5"}
        self.assertTrue(promo_active(date(2026, 12, 31), env))
        self.assertFalse(promo_active(date(2027, 1, 1), env))
        self.assertEqual(daily_limit(env), 5)
        self.assertFalse(promo_active(
            date(2026, 12, 22), {"FREE_TIER_ENABLED": "false"}))
        self.assertEqual(daily_limit({"FREE_TIER_DAILY_LIMIT": "x"}), 20)

    def test_info_shape(self):
        info = free_tier_info({})
        self.assertEqual(info["path"], "/v1/free")
        self.assertEqual(info["price_usd"], "0")
        self.assertEqual(info["max_input_chars"], MAX_INPUT_CHARS)


class PrepareInputTest(unittest.TestCase):
    def test_service_key_stripped(self):
        prepared = prepare_free_input(
            "json-fix", {"service": "json-fix", "text": "{a: 1}"})
        self.assertEqual(prepared, {"text": "{a: 1}"})

    def test_oversize_text_rejected_413(self):
        with self.assertRaises(FreeTierError) as ctx:
            prepare_free_input("check",
                               {"text": "x" * (MAX_INPUT_CHARS + 1)})
        self.assertEqual(ctx.exception.status, 413)
        self.assertEqual(ctx.exception.code, "free_tier_input_too_large")

    def test_at_cap_accepted(self):
        prepared = prepare_free_input(
            "rag-preflight", {"html": "x" * MAX_INPUT_CHARS})
        self.assertEqual(len(prepared["html"]), MAX_INPUT_CHARS)

    def test_list_cap(self):
        with self.assertRaises(FreeTierError):
            prepare_free_input("korean-text",
                               {"josa": [{"word": "a", "pair": "을/를"}] * 11})

    def test_csv_rows_clamped_not_rejected(self):
        prepared = prepare_free_input("csv-check",
                                      {"csv": "a\n1\n", "max_rows": 1000})
        self.assertEqual(prepared["max_rows"], MAX_CSV_ROWS)
        prepared = prepare_free_input("csv-check", {"csv": "a\n1\n"})
        self.assertEqual(prepared["max_rows"], MAX_CSV_ROWS)

    def test_quote_options_cap(self):
        quote = {"accepts": [{}, {}, {}, {}]}
        with self.assertRaises(FreeTierError):
            prepare_free_input("x402-quote-check",
                               {"payment_required": quote})
        with self.assertRaises(FreeTierError):
            prepare_free_input("x402-quote-check",
                               {"accepts": [{}, {}, {}, {}]})

    def test_unknown_service(self):
        with self.assertRaises(FreeTierError) as ctx:
            prepare_free_input("nope", {})
        self.assertEqual(ctx.exception.status, 400)


class LimiterTest(unittest.TestCase):
    def test_daily_cap_and_remaining(self):
        limiter = FreeTierLimiter(limit=3, clock=lambda: 1_800_000_000)
        self.assertEqual(limiter.check("203.0.113.1"), 2)
        self.assertEqual(limiter.check("203.0.113.1"), 1)
        self.assertEqual(limiter.check("203.0.113.1"), 0)
        with self.assertRaises(FreeTierError) as ctx:
            limiter.check("203.0.113.1")
        self.assertEqual(ctx.exception.status, 429)
        # A different IP has its own budget.
        self.assertEqual(limiter.check("203.0.113.2"), 2)

    def test_day_rollover_resets(self):
        now = [1_800_000_000]
        limiter = FreeTierLimiter(limit=1, clock=lambda: now[0])
        self.assertEqual(limiter.check("203.0.113.1"), 0)
        with self.assertRaises(FreeTierError):
            limiter.check("203.0.113.1")
        now[0] += 86400
        self.assertEqual(limiter.check("203.0.113.1"), 0)

    def test_raw_ip_not_stored(self):
        limiter = FreeTierLimiter(limit=5, clock=lambda: 1_800_000_000)
        limiter.check("203.0.113.9")
        self.assertNotIn("203.0.113.9", limiter._counts)


class DocsTest(unittest.TestCase):
    def test_free_tier_documented(self):
        for name in ("llms.txt", "listing-copy.md", "README.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("/v1/free", text, name)

    def test_openapi_has_free_path(self):
        import json
        spec = json.loads((ROOT / "openapi.json").read_text("utf-8"))
        self.assertIn("/v1/free", spec["paths"])


if __name__ == "__main__":
    unittest.main()
