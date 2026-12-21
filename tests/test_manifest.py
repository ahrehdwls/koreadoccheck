import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from catalog import ROUTES, route_prices  # noqa: E402
from manifest import build_manifest  # noqa: E402

PAY_TO = "0x8b1DBde7f7b6f9A11227dc96Ad5d0C30baB59FF9"


class ManifestTest(unittest.TestCase):
    def test_covers_every_paid_route_with_base_units(self):
        manifest = build_manifest("https://koreadoccheck.onrender.com/",
                                  "eip155:8453", PAY_TO, route_prices({}))
        self.assertEqual(manifest["x402Version"], 2)
        resources = manifest["resources"]
        self.assertEqual(len(resources), len(ROUTES))
        by_url = {r["resource"]: r for r in resources}
        check = by_url["https://koreadoccheck.onrender.com/v1/check"]
        self.assertEqual(check["method"], "POST")
        accept = check["accepts"][0]
        self.assertEqual(accept["amount"], "10000")  # $0.01 in USDC units
        self.assertEqual(accept["network"], "eip155:8453")
        self.assertEqual(
            accept["asset"],
            "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913")
        self.assertEqual(accept["payTo"], PAY_TO)
        json_fix = by_url["https://koreadoccheck.onrender.com/v1/json-fix"]
        self.assertEqual(json_fix["accepts"][0]["amount"], "1000")


if __name__ == "__main__":
    unittest.main()
