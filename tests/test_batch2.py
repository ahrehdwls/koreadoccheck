"""Batch-2 general-purpose tools: html-to-markdown, json-fix, csv-check."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from generic import csv_check, html_to_markdown, json_fix  # noqa: E402
import mcp_server  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class HtmlToMarkdownTests(unittest.TestCase):
    HTML = ("<html lang='en'><head><title>Doc</title>"
            "<meta name='description' content='About doc'>"
            "<link rel='canonical' href='/doc'></head><body>"
            "<nav>menu links</nav><script>track()</script>"
            "<h1>Heading</h1><p>Hello <strong>world</strong> "
            "<a href='/about'>about</a></p>"
            "<p style='display:none'>hidden secret</p>"
            "<ul><li>one</li><li>two</li></ul>"
            "<table><tr><th>A</th><th>B</th></tr>"
            "<tr><td>1</td><td>2</td></tr></table>"
            "<img src='/i.png' alt='pic'></body></html>")

    def test_conversion(self):
        result = html_to_markdown(
            {"html": self.HTML, "base_url": "https://example.com/x/"})
        self.assertEqual(result["title"], "Doc")
        self.assertEqual(result["description"], "About doc")
        self.assertEqual(result["lang"], "en")
        self.assertEqual(result["canonical"], "https://example.com/doc")
        md = result["markdown"]
        self.assertIn("# Heading", md)
        self.assertIn("**world**", md)
        self.assertIn("[about](https://example.com/about)", md)
        self.assertIn("- one", md)
        self.assertIn("| A | B |", md)
        self.assertNotIn("menu links", md)
        self.assertNotIn("track()", md)
        self.assertNotIn("hidden secret", md)
        self.assertEqual(result["headings"],
                         [{"level": 1, "text": "Heading"}])
        self.assertEqual(result["images"],
                         [{"src": "https://example.com/i.png", "alt": "pic"}])
        self.assertGreater(
            result["stats"]["estimated_token_reduction_pct"], 0)
        self.assertEqual(
            result["safety_signals"]["hidden_element_count"], 1)

    def test_limits_and_validation(self):
        with self.assertRaises(ValueError):
            html_to_markdown({"html": ""})
        with self.assertRaises(ValueError):
            html_to_markdown({"html": "x" * 50001})
        with self.assertRaises(ValueError):
            html_to_markdown({"html": "<p>x</p>",
                              "base_url": "ftp://example.com"})
        result = html_to_markdown(
            {"html": "<p>" + "word " * 200 + "</p>", "max_chars": 100})
        self.assertTrue(result["stats"]["truncated"])
        self.assertLessEqual(len(result["markdown"]), 100)


class JsonFixTests(unittest.TestCase):
    def test_repairs_llm_output(self):
        result = json_fix({"text": (
            "Here is the result:\n```json\n"
            "{name: 'kim', tags: ['a', 'b',], ok: True, note: None, "
            "score: NaN}\n```\nHope that helps!")})
        self.assertTrue(result["ok"])
        self.assertEqual(result["value"],
                         {"name": "kim", "tags": ["a", "b"], "ok": True,
                          "note": None, "score": None})
        for repair in ("removed_markdown_fence", "single_quotes_to_double",
                       "quoted_unquoted_keys", "removed_trailing_commas",
                       "python_or_nan_literals"):
            self.assertIn(repair, result["repairs_applied"])
        self.assertEqual(json.loads(result["canonical_json"]),
                         result["value"])

    def test_truncated_and_comments(self):
        result = json_fix({"text": '{"a": [1, 2, // two\n{"b": "cut'})
        self.assertTrue(result["ok"])
        self.assertEqual(result["value"], {"a": [1, 2, {"b": "cut"}]})
        self.assertIn("closed_truncated_json", result["repairs_applied"])
        self.assertIn("removed_comments", result["repairs_applied"])

    def test_unrecoverable_reported_not_invented(self):
        result = json_fix({"text": "not json at all"})
        self.assertFalse(result["ok"])
        self.assertIn("error", result)

    def test_schema_validation_paths(self):
        result = json_fix({
            "text": '{"name": 3, "extra": true}',
            "schema": {"type": "object", "required": ["name", "age"],
                       "additionalProperties": False,
                       "properties": {"name": {"type": "string"}}}})
        self.assertTrue(result["ok"])
        self.assertFalse(result["schema_valid"])
        paths = {e["path"] for e in result["schema_errors"]}
        self.assertEqual(paths, {"$.name", "$.age", "$.extra"})

    def test_validation(self):
        with self.assertRaises(ValueError):
            json_fix({"text": ""})
        with self.assertRaises(ValueError):
            json_fix({"text": "{}", "schema": "nope"})


class CsvCheckTests(unittest.TestCase):
    def test_preflight_and_typed_records(self):
        result = csv_check({"csv": (
            "name,age,joined,active\n"
            "kim,30,2026-01-02,true\n"
            "lee,,2026-02-03,false\n"
            "kim,30,2026-01-02,true\n"
            "ragged,1\n")})
        self.assertTrue(result["ok"])
        self.assertEqual(result["delimiter"], ",")
        self.assertEqual(result["row_count"], 4)
        types = {i["type"] for i in result["issues"]}
        self.assertIn("ragged_rows", types)
        self.assertIn("duplicate_rows", types)
        columns = {c["name"]: c for c in result["columns"]}
        self.assertEqual(columns["age"]["inferred_type"], "integer")
        self.assertEqual(columns["age"]["null_count"], 1)
        self.assertEqual(columns["joined"]["inferred_type"], "date")
        self.assertEqual(columns["active"]["inferred_type"], "boolean")
        self.assertEqual(result["records"][0],
                         {"name": "kim", "age": 30,
                          "joined": "2026-01-02", "active": True})
        self.assertIsNone(result["records"][1]["age"])

    def test_tsv_and_duplicate_headers(self):
        result = csv_check({"csv": "a\ta\n1\t2\n", "max_rows": 0})
        self.assertEqual(result["delimiter"], "\t")
        self.assertEqual(result["headers"], ["a", "a_2"])
        self.assertIn("duplicate_header",
                      {i["type"] for i in result["issues"]})
        self.assertEqual(result["records"], [])
        self.assertTrue(result["records_truncated"])

    def test_validation(self):
        with self.assertRaises(ValueError):
            csv_check({"csv": ""})
        with self.assertRaises(ValueError):
            csv_check({"csv": "a,b", "delimiter": ":"})
        with self.assertRaises(ValueError):
            csv_check({"csv": "a,b", "max_rows": 1001})


class DiscoveryBatch2Tests(unittest.TestCase):
    def test_metadata_prices_and_mcp_tools(self):
        metadata = json.loads((ROOT / "service-metadata.json").read_text())
        prices = metadata["pricing"]["prices_usd"]
        self.assertEqual(prices["html-to-markdown"], "0.002")
        self.assertEqual(prices["json-fix"], "0.001")
        self.assertEqual(prices["csv-check"], "0.002")
        names = [t["name"] for t in mcp_server.TOOLS]
        for name in ("html_to_markdown", "json_fix", "csv_check"):
            self.assertIn(name, names)
        reply = mcp_server.handle({
            "method": "tools/call", "id": 1,
            "params": {"name": "json_fix",
                       "arguments": {"text": "{a: 1,}"}}})
        self.assertEqual(reply["result"]["structuredContent"]["value"],
                         {"a": 1})


if __name__ == "__main__":
    unittest.main()
