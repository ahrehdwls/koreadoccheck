import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT))

from config import DESCRIPTION, ConfigError, load_config  # noqa: E402

GOOD_ENV = {
    "FACILITATOR_PROVIDER": "cdp",
    "X402_NETWORK": "eip155:84532",
    "ALLOW_MAINNET": "false",
    "X402_PAY_TO": "0x000000000000000000000000000000000000dEaD",
    "CDP_API_KEY_ID": "test-id",
    "CDP_API_KEY_SECRET": "test-secret",
    "PRICE_USD": "0.01",
}


class ConfigSafetyTests(unittest.TestCase):
    def test_valid_testnet_config(self):
        cfg = load_config(dict(GOOD_ENV))
        self.assertFalse(cfg.is_mainnet)
        self.assertEqual(cfg.price_usd, "0.01")

    def test_placeholder_wallet_refused(self):
        env = dict(GOOD_ENV, X402_PAY_TO="0x" + "0" * 40)
        with self.assertRaises(ConfigError):
            load_config(env)

    def test_missing_wallet_refused(self):
        env = dict(GOOD_ENV)
        del env["X402_PAY_TO"]
        with self.assertRaises(ConfigError):
            load_config(env)

    def test_missing_cdp_keys_refused(self):
        with self.assertRaises(ConfigError):
            load_config(dict(GOOD_ENV, CDP_API_KEY_SECRET=""))

    def test_mainnet_requires_opt_in(self):
        with self.assertRaises(ConfigError):
            load_config(dict(GOOD_ENV, X402_NETWORK="eip155:8453"))

    def test_public_facilitator_mainnet_refused(self):
        env = dict(GOOD_ENV, FACILITATOR_PROVIDER="public",
                   X402_NETWORK="eip155:8453", ALLOW_MAINNET="true")
        with self.assertRaises(ConfigError):
            load_config(env)

    def test_public_facilitator_testnet_ok_without_keys(self):
        env = dict(GOOD_ENV, FACILITATOR_PROVIDER="public",
                   CDP_API_KEY_ID="", CDP_API_KEY_SECRET="")
        self.assertEqual(load_config(env).facilitator_provider, "public")

    def test_description_within_cdp_limit(self):
        self.assertLessEqual(len(DESCRIPTION), 500)


class DiscoveryArtifactTests(unittest.TestCase):
    def test_openapi_valid_and_complete(self):
        spec = json.loads((ROOT / "openapi.json").read_text(encoding="utf-8"))
        self.assertEqual(spec["openapi"], "3.1.0")
        for path in ("/v1/sample", "/v1/check", "/health", "/llms.txt",
                     "/terms", "/privacy"):
            self.assertIn(path, spec["paths"])
        check = spec["paths"]["/v1/check"]["post"]["responses"]
        self.assertIn("402", check)

    def test_metadata_matches_config(self):
        meta = json.loads((ROOT / "service-metadata.json").read_text(encoding="utf-8"))
        check = next(e for e in meta["endpoints"]
                     if e["path"] == "/v1/check" and e["method"] == "POST")
        self.assertEqual(check["summary"], DESCRIPTION)
        self.assertEqual(meta["pricing"]["price_usd"], "0.01")
        self.assertEqual(meta["pricing"]["prices_usd"]["check"], "0.01")
        self.assertLessEqual(len(meta["tags"]), 5)

    def test_llms_and_legal_exist(self):
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        self.assertIn("/v1/sample", llms)
        self.assertIn("not stored", llms)
        for name in ("legal/terms.md", "legal/privacy.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("법률 자문이 아닙니다", text)

    def test_env_example_has_no_real_secrets(self):
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("CDP_API_KEY_SECRET=\n", text)
        self.assertIn("ALLOW_MAINNET=false", text)


if __name__ == "__main__":
    unittest.main()
