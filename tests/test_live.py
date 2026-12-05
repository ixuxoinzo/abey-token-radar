"""Live tests — hit the real Abey RPC + XSwap subgraph.

These prove the project reads REAL data (not fixtures). Skip with:
    python3 tests/run_tests.py --no-live
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.abey import AbeyRPC, get_factory_pairs  # noqa: E402
from src.scan import run_scan  # noqa: E402
from src.subgraph import get_factory  # noqa: E402


class TestLiveAbey(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rpc = AbeyRPC()

    def test_rpc_chain_id_is_179(self):
        self.assertEqual(self.rpc.eth_chain_id().lower(), "0xb3")

    def test_rpc_block_number_advances(self):
        self.assertGreater(self.rpc.eth_block_number(), 30_000_000)

    def test_factory_has_9_pairs_onchain(self):
        pairs = get_factory_pairs(self.rpc)
        self.assertEqual(len(pairs), 9)

    def test_subgraph_factory_agrees(self):
        factory = get_factory()
        self.assertEqual(int(factory["pairCount"]), 9)
        self.assertGreater(float(factory["totalLiquidityUSD"]), 0)

    def test_full_scan_is_real(self):
        scan = run_scan(save=False, with_risk=True)
        self.assertTrue(scan["onchain_subgraph_pair_set_match"])
        self.assertEqual(len(scan["pairs"]), 9)
        self.assertGreater(scan["stats"]["tvl_usd"], 0)
        self.assertGreater(scan["stats"]["volume_24h_usd"], 0)
        for p in scan["pairs"]:
            self.assertIn("score", p)
            self.assertIn("grade", p)
            self.assertIn("breakdown", p)
            self.assertIn("risk", p)
        # The biggest pair (USDA/WABEY) must be near the top.
        top = scan["pairs"][0]
        self.assertIn(top["symbol"], ("USDA/WABEY", "WABEY/USDA", "XT/USDA", "USDA/ITW"))

    def test_dashboard_builds_from_scan(self):
        from dashboard import build_dashboard

        scan = run_scan(save=False, with_risk=False)
        out = build_dashboard(scan, out=Path("/tmp/abey-dashboard-test.html"))
        self.assertTrue(out.exists())
        text = out.read_text()
        self.assertIn("Abey Analytics", text)
        self.assertIn("USDA", text)


if __name__ == "__main__":
    unittest.main()
