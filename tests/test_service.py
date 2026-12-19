import base64
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["USAGE_LOG"] = str(Path(tempfile.mkdtemp()) / "usage.jsonl")
os.environ["FREE_QUOTA_PER_DAY"] = "1"

from core import check_document, validate_business_number  # noqa: E402
import server  # noqa: E402

GOOD = ("견적서\n사업자등록번호 123-45-67891\n공급가액 1,000,000원\n"
        "부가세 100,000원\n합계금액 1,100,000원\n발행일 2026-12-19\n"
        "연락처 010-1234-5678, a@example.com")
FAKE_ID = "900101" + "-" + "1" + "234567"  # synthetic, for redaction test only
BAD = ("사업자등록번호 123-45-67892\n공급가액 1,000,000원 부가세 90,000원 "
       "합계금액 1,100,000원\n날짜 2026-02-30\n주민 " + FAKE_ID)


class CoreTests(unittest.TestCase):
    def test_checksum(self):
        self.assertTrue(validate_business_number("123-45-67891")["checksum_valid"])
        self.assertFalse(validate_business_number("123-45-67892")["checksum_valid"])

    def test_good_document(self):
        result = check_document(GOOD, "2026-12-19")
        self.assertTrue(result["ok"])
        self.assertEqual(result["summary"]["amount_checks_passed"], 2)
        self.assertIn("[REDACTED-PHONE]", result["redacted_text"])

    def test_bad_document(self):
        result = check_document(BAD)
        self.assertFalse(result["ok"])
        codes = {f["code"] for f in result["findings"]}
        self.assertIn("business_number_checksum", codes)
        self.assertIn("invalid_date", codes)
        self.assertIn("[REDACTED-RRN-LIKE]", result["redacted_text"])
        self.assertNotIn(FAKE_ID, result["redacted_text"])


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def call(self, path, payload=None, headers=None):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"Content-Type": "application/json", **(headers or {})},
            method="POST" if payload is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.headers, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, e.headers, json.loads(e.read())

    def test_sample_free_and_check_flow(self):
        status, _, body = self.call("/v1/sample", {"text": GOOD})
        self.assertEqual(status, 200)
        self.assertTrue(body["sample"])

        status, headers, _ = self.call("/v1/check", {"text": GOOD})
        self.assertEqual(status, 200)  # free quota (1/day in tests)
        self.assertEqual(headers.get("X-Free-Quota-Remaining"), "0")

        status, headers, body = self.call("/v1/check", {"text": GOOD})
        self.assertEqual(status, 402)
        quote = json.loads(base64.b64decode(headers["PAYMENT-REQUIRED"]))
        self.assertEqual(quote["x402Version"], 2)
        self.assertEqual(quote["accepts"][0]["amount"], "10000")  # $0.01 USDC
        self.assertEqual(quote["accepts"][0]["scheme"], "exact")

        status, headers, body = self.call(
            "/v1/check", {"text": GOOD}, {"X-Mock-Payment": "demo-paid"})
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        receipt = json.loads(base64.b64decode(headers["PAYMENT-RESPONSE"]))
        self.assertTrue(receipt["mock"])

    def test_bad_request(self):
        status, _, _ = self.call("/v1/check", {"text": ""})
        self.assertEqual(status, 400)


class McpTests(unittest.TestCase):
    def test_mcp_roundtrip(self):
        requests = "\n".join(json.dumps(r) for r in [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "check_korean_document",
                        "arguments": {"text": GOOD}}},
        ]) + "\n"
        proc = subprocess.run([sys.executable, str(ROOT / "mcp_server.py")],
                              input=requests, capture_output=True, text=True,
                              timeout=10, cwd=ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(lines[1]["result"]["tools"][0]["name"],
                         "check_korean_document")
        self.assertTrue(lines[2]["result"]["structuredContent"]["ok"])


if __name__ == "__main__":
    unittest.main()
