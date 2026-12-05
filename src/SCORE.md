# Abey Analytics & Token Radar — Scoring Methodology

Transparent, reproducible 0–100 score for an XSwap pair on ABEYCHAIN,
computed only from live data (XSwap subgraph + public Abey RPC).
No mocked data, no hidden inputs.

## Formula

| Factor | Max | What it measures | Key thresholds (Abey scale) |
|---|---|---|---|
| Liquidity | 25 | `reserveUSD` — can you exit without huge slippage? | ≥$100k → 25 · ≥$50k → 21 · ≥$25k → 16 · ≥$10k → 11 · ≥$2.5k → 6 · ≥$500 → 3 |
| Volume 24h | 20 | `pairDayData.dailyVolumeUSD` — is anyone actually trading it? | ≥$10k → 20 · ≥$5k → 17 · ≥$1k → 13 · ≥$500 → 9 · ≥$100 → 5 · ≥$10 → 2 |
| Momentum | 15 | Base-token `priceUSD` change, today vs yesterday | +5–20% → 15 (best) · +20–100% → 13 · flat ±5% → 11 · +100–500% → 6 · ≥+500% → 2 · −20–−50% → 3 · <−50% → 0 |
| Activity | 15 | `pairDayData.dailyTxns` — 24h transactions (total only) | ≥200 → 15 · ≥100 → 13 · ≥50 → 11 · ≥20 → 9 · ≥5 → 6 · ≥1 → 3 |
| Pair age | 10 | `createdAtTimestamp` — older pairs have survived longer | ≥365d → 10 · ≥180d → 9 · ≥30d → 8 · ≥7d → 6 · ≥1d → 4 · <1d → 2 |
| Market cap | 15 | On-chain `totalSupply` × `priceUSD` — size sanity | $100k–$10M → 15 (sweet spot) · $10k–$100k → 9 · $10M–$100M → 11 · >$100M → 7 · <$10k → 4 |

**Total = sum of the six factors, capped at 100.**

## Grades

| Score | Grade | Meaning |
|---|---|---|
| 80–100 | A | Strong across the board |
| 65–79 | B | Solid, one weak spot |
| 50–64 | C | Mixed — check the breakdown |
| 35–49 | D | Weak — thin, quiet or falling |
| 0–34 | F | Avoid on these numbers |

## Missing data

A missing field scores **0 for that factor** and the breakdown reason says
so (e.g. `"no liquidity data -> 0 pts"`). Nothing is estimated or filled in.

## Risk flags (informational — they do NOT change the score)

- `LOW_LIQUIDITY` — liquidity < $10k
- `ZERO_VOLUME_24H` — $0 of USD volume in the last day
- `VOLUME_SPIKE` — vol24h > 5× liquidity
- `PARABOLIC` — +200% or more in 24h
- `CRASHING` — −50% or more in 24h
- `VERY_NEW` — pair created < 1 day ago
- `DUPLICATE_SYMBOL` — another token on XSwap shares the base symbol
  (verified on Abey: XT exists twice, ITW exists twice — always check
  the contract address, not the symbol)
- `NO_DATA` — liquidity and volume both missing

Flags are kept separate from the score on purpose: the number stays
reproducible from the breakdown alone, and a human can weigh the flags.

## On-chain risk findings (separate from the score)

From `src/risk.py`, all read-only `eth_call` against the public RPC:

- `OWNER_NOT_RENOUNCED` — `owner()` returns a live address.
- `MINTABLE` / `PAUSABLE` / `BLACKLISTABLE` — the selector is present
  in the token bytecode (presence only — the function may be
  access-controlled; a warning, not proof of abuse).
- `LP_NOT_BURNED` / `LP_PARTLY_BURNED` / `LP_MOSTLY_BURNED` — share of
  the pair's LP tokens held by the dead address.
- `SELL_QUOTE_OK` / `SELL_IMPACT_MEDIUM` / `SELL_IMPACT_HIGH` — a $100
  sell quoted against live reserves with constant-product math
  (0.3% fee). Assumes no transfer tax — a taxed token can still
  honeypot; this is a quote check, not a swap test.

## Calibration note

Thresholds are tuned for ABEYCHAIN, a tiny chain: whole-DEX TVL is
~$192k and the best pair does ~$3.8k/day (Dec 2026). The Avalanche
thresholds ($1M liquidity = full marks) would score every Abey pair F,
so the tiers are re-tuned down by roughly 10x. Re-tune if the chain grows.

## Worked example (real data)

WABEY/USDA (0xb67019…), 5 Dec 2026: liquidity $104,953 → 25 pts;
volume24h $3,886 → 13; h24 +1.6% flat → 11; 82 txns → 11; pair age
340d → 9; mcap ~$54k (on-chain WABEY supply × price) → 9.
**Total = 78 → grade B.** (Run `python3 radar.py check
0x820db320777A35f3b3FfF4Fc5B83aC36FD75A625` to reproduce the WABEY side.)
