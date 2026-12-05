"""Unit tests for router-free risk checks (pure functions only)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.abey import sell_quote  # noqa: E402
from src.risk import selectors_present  # noqa: E402


class TestSelectorsPresent(unittest.TestCase):
    def test_mint_detected(self):
        code = "0x608060405234801561001057600080fd5b50" + "40c10f19" + "00" * 100
        self.assertIn("MINTABLE", selectors_present(code))

    def test_pause_and_blacklist_detected(self):
        code = "0x" + "8456cb59" + "00" * 50 + "5e2b3fbd" + "00" * 50
        found = selectors_present(code)
        self.assertIn("PAUSABLE", found)
        self.assertIn("BLACKLISTABLE", found)

    def test_clean_code(self):
        code = "0x608060405234801561001057600080fd5b50" + "00" * 200
        self.assertEqual(selectors_present(code), [])

    def test_empty_code(self):
        self.assertEqual(selectors_present("0x"), [])
        self.assertEqual(selectors_present(""), [])


class TestSellQuote(unittest.TestCase):
    E = 10 ** 18  # amounts are in wei-scale units, like real reserves

    def test_equal_reserves_small_sell(self):
        # reserves 1000/1000, sell 100 -> out ~90.66, impact ~9.34%
        q = sell_quote(1000 * self.E, 1000 * self.E, 100 * self.E)
        self.assertAlmostEqual(q["amount_out"] / self.E, 90.66, delta=0.05)
        self.assertAlmostEqual(q["price_impact_pct"], 9.34, delta=0.1)

    def test_tiny_sell_negligible_impact(self):
        # Deep pool: impact is just the 0.3% fee plus ~0.01% slippage.
        q = sell_quote(1_000_000 * self.E, 1_000_000 * self.E, 100 * self.E)
        self.assertLess(q["price_impact_pct"], 0.5)
        self.assertGreater(q["price_impact_pct"], 0.2)

    def test_zero_reserve(self):
        q = sell_quote(0, 1000, 100)
        self.assertEqual(q["amount_out"], 0)
        self.assertIsNone(q["price_impact_pct"])
        self.assertIsNotNone(q["reason"])

    def test_asymmetric_reserves(self):
        # 10x more reserve_out than reserve_in: $100 of token buys ~10x units
        q = sell_quote(1000, 10_000, 100)
        self.assertGreater(q["amount_out"], 800)


if __name__ == "__main__":
    unittest.main()
