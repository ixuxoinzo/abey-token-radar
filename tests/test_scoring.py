"""Unit tests for the Abey scoring engine (no network).

Fixtures use realistic Abey-scale numbers (whole-DEX TVL ~$192k,
best pair ~$3.8k/day) — the Avalanche tiers would score all of these F.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.scoring import risk_flags, score_pair  # noqa: E402


def _pair(**over):
    base = {
        "pairAddress": "0x" + "ab" * 20,
        "dexId": "xswap",
        "chainId": "abey",
        "baseToken": {"address": "0x" + "11" * 20, "symbol": "XT"},
        "quoteToken": {"address": "0x" + "22" * 20, "symbol": "USDA"},
        "liquidity": {"usd": 104_785.0},
        "volume": {"h24": 3_802.0},
        "txns": {"h24": {"total": 81}},
        "priceChange": {"h24": 2.0},
        "pairCreatedAt": 1_766_973_769_000,  # ~340 days before Dec 2026
        "marketCap": 5_000_000.0,
        "fdv": 5_000_000.0,
        "priceUsd": 0.0376,
    }
    base.update(over)
    return base


class TestScorePair(unittest.TestCase):
    def test_top_pair_scores_a(self):
        r = score_pair(_pair())
        # 25 liq + 13 vol + 11 momentum + 11 activity + 9 age + 15 mcap = 84
        self.assertEqual(r["score"], 84.0)
        self.assertEqual(r["grade"], "A")

    def test_thin_dead_pair_scores_f(self):
        r = score_pair(_pair(
            liquidity={"usd": 2.09}, volume={"h24": 0.0},
            txns={"h24": {"total": 0}}, priceChange={"h24": None},
            marketCap=500.0, fdv=500.0,
        ))
        self.assertLess(r["score"], 35)
        self.assertEqual(r["grade"], "F")
        self.assertIn("LOW_LIQUIDITY", " ".join(r["risk_flags"]))
        self.assertIn("ZERO_VOLUME_24H", " ".join(r["risk_flags"]))

    def test_missing_data_scores_zero_per_factor(self):
        r = score_pair(_pair(
            liquidity={}, volume={}, txns={}, priceChange={},
            pairCreatedAt=None, marketCap=None, fdv=None,
        ))
        self.assertEqual(r["score"], 0.0)
        self.assertEqual(r["grade"], "F")
        self.assertTrue(any("NO_DATA" in f for f in r["risk_flags"]))

    def test_parabolic_momentum_scores_low(self):
        r = score_pair(_pair(priceChange={"h24": 250.0}))
        self.assertEqual(r["breakdown"]["momentum"]["points"], 6.0)

    def test_crashing_momentum_scores_zero(self):
        r = score_pair(_pair(priceChange={"h24": -60.0}))
        self.assertEqual(r["breakdown"]["momentum"]["points"], 0.0)

    def test_volume_spike_flag(self):
        r = score_pair(_pair(liquidity={"usd": 1_000.0}, volume={"h24": 6_000.0}))
        self.assertTrue(any("VOLUME_SPIKE" in f for f in r["risk_flags"]))

    def test_duplicate_symbol_flag(self):
        r = score_pair(_pair(duplicate_symbol=True))
        self.assertTrue(any("DUPLICATE_SYMBOL" in f for f in r["risk_flags"]))

    def test_score_is_capped_at_100(self):
        r = score_pair(_pair(
            liquidity={"usd": 10_000_000.0}, volume={"h24": 10_000_000.0},
            priceChange={"h24": 10.0}, txns={"h24": {"total": 10_000}},
            marketCap=5_000_000.0,
        ))
        self.assertLessEqual(r["score"], 100.0)

    def test_grade_boundaries(self):
        # B: 65-79 — craft a mid pair: 21+13+11+9+8+9 = 71
        r = score_pair(_pair(
            liquidity={"usd": 60_000.0}, volume={"h24": 2_000.0},
            txns={"h24": {"total": 30}}, priceChange={"h24": 0.0},
            marketCap=50_000.0,
        ))
        self.assertEqual(r["grade"], "B")


class TestRiskFlags(unittest.TestCase):
    def test_very_new_flag(self):
        import time
        now_ms = int(time.time() * 1000)
        r = score_pair(_pair(pairCreatedAt=now_ms))
        self.assertTrue(any("VERY_NEW" in f for f in r["risk_flags"]))

    def test_sell_pressure_flag_absent_without_split(self):
        # No buy/sell split exists in the Abey data — SELL_PRESSURE
        # must never fire from the Abey scorer.
        r = score_pair(_pair())
        self.assertFalse(any("SELL_PRESSURE" in f for f in r["risk_flags"]))


if __name__ == "__main__":
    unittest.main()
