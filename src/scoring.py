"""Transparent 0–100 scoring engine for XSwap (Abey) pairs.

Formula (see also src/SCORE.md):
    TOTAL = Liquidity (25) + Volume 24h (20) + Momentum (15)
          + Activity (15) + Pair Age (10) + Market-Cap sanity (15)  = 100

Each factor is capped at its max. A missing field scores 0 for that
factor and is noted in the breakdown reason — never guessed.
Risk flags are informational only; they do NOT change the numeric score,
so the score stays reproducible from the breakdown alone.

Thresholds are calibrated for ABEYCHAIN — a tiny chain: whole-DEX TVL
is ~$192k and the best pair does ~$3.8k/day. The Avalanche thresholds
($1M liquidity = full marks) would score every Abey pair F, so the
tiers are re-tuned down by roughly 10x. Re-tune again if the chain grows.

Data notes:
- Volume 24h and txns come from the XSwap subgraph pairDayDatas.
- Momentum comes from tokenDayDatas priceUSD (base token, today vs yesterday).
- Market cap = on-chain totalSupply x priceUSD (subgraph totalSupply is
  unreliable — see src/subgraph.py). No circulating-supply data exists,
  so market cap == FDV here and there is no dilution penalty.
- The subgraph has no buy/sell split, so Activity scores on total
  24h transactions only (no buy-dominance bonus).
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

WEIGHTS = {
    "liquidity": 25,
    "volume24h": 20,
    "momentum": 15,
    "activity": 15,
    "age": 10,
    "market_cap": 15,
}
MAX_SCORE = 100


def _num(value, default=None):
    """Coerce to float, or return default for None / non-numeric / NaN."""
    if value is None:
        return default
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(out) or math.isinf(out):
        return default
    return out


def _tier(value: float | None, tiers: list[tuple[float, float]], missing_reason: str) -> tuple[float, str]:
    """Tiered points: tiers = [(min_value, points), ...] descending by value.

    Returns (points, reason). Missing value -> 0 points + missing_reason.
    """
    if value is None:
        return 0.0, missing_reason
    for threshold, points in tiers:
        if value >= threshold:
            return points, f"{value:,.0f} >= {threshold:,.0f} -> {points:g} pts"
    return 0.0, f"{value:,.0f} below lowest tier -> 0 pts"


def _score_liquidity(pair: dict) -> tuple[float, str]:
    liq = _num((pair.get("liquidity") or {}).get("usd"))
    return _tier(
        liq,
        [(100_000, 25), (50_000, 21), (25_000, 16), (10_000, 11), (2_500, 6), (500, 3)],
        "no liquidity data -> 0 pts",
    )


def _score_volume(pair: dict) -> tuple[float, str]:
    vol = _num((pair.get("volume") or {}).get("h24"))
    return _tier(
        vol,
        [(10_000, 20), (5_000, 17), (1_000, 13), (500, 9), (100, 5), (10, 2)],
        "no volume24h data -> 0 pts",
    )


def _score_momentum(pair: dict) -> tuple[float, str]:
    """Price momentum: healthy rise scores best; flat is neutral;
    a crash or a parabolic spike scores low (spike = likely pump)."""
    pc = pair.get("priceChange") or {}
    h24 = _num(pc.get("h24"))
    if h24 is None:
        return 0.0, "no price-change data -> 0 pts"
    change = h24
    if change >= 500:
        return 2.0, f"h24 +{change:.0f}% parabolic spike, likely pump -> 2 pts"
    if change >= 100:
        return 6.0, f"h24 +{change:.0f}% very hot -> 6 pts"
    if change >= 20:
        return 13.0, f"h24 +{change:.1f}% strong rise -> 13 pts"
    if change >= 5:
        return 15.0, f"h24 +{change:.1f}% healthy rise -> 15 pts"
    if change >= -5:
        return 11.0, f"h24 {change:+.1f}% flat/stable -> 11 pts"
    if change >= -20:
        return 7.0, f"h24 {change:+.1f}% dipping -> 7 pts"
    if change >= -50:
        return 3.0, f"h24 {change:+.1f}% falling -> 3 pts"
    return 0.0, f"h24 {change:+.1f}% crashing -> 0 pts"


def _score_activity(pair: dict) -> tuple[float, str]:
    """24h transactions (total only — the subgraph has no buy/sell split)."""
    txns = (pair.get("txns") or {}).get("h24") or {}
    total = _num(txns.get("total"))
    if total is None:
        return 0.0, "no txns data -> 0 pts"
    if total == 0:
        return 0.0, "0 trades in 24h -> 0 pts"
    return _tier(
        total,
        [(200, 15), (100, 13), (50, 11), (20, 9), (5, 6), (1, 3)],
        "no txns data -> 0 pts",
    )


def _score_age(pair: dict) -> tuple[float, str]:
    created_ms = _num(pair.get("pairCreatedAt"))
    if created_ms is None:
        return 0.0, "no pairCreatedAt -> 0 pts"
    age_days = (datetime.now(timezone.utc) - datetime.fromtimestamp(created_ms / 1000, tz=timezone.utc)).days
    if age_days < 0:
        return 0.0, "pairCreatedAt in the future -> 0 pts"
    pts, _ = _tier(
        float(age_days),
        [(365, 10), (180, 9), (30, 8), (7, 6), (1, 4)],
        "",
    )
    if age_days == 0:
        pts = 2.0
    return pts, f"pair age {age_days}d -> {pts:g} pts"


def _score_market_cap(pair: dict) -> tuple[float, str]:
    """Sweet spot $100k–$10M on this chain. Tiny = fragile, huge = little
    upside. Market cap == FDV here (no circulating-supply data), so no
    dilution penalty is applied — see module docstring."""
    mcap = _num(pair.get("marketCap"))
    fdv = _num(pair.get("fdv"))
    if mcap is None and fdv is None:
        return 0.0, "no marketCap/FDV data -> 0 pts"
    value = mcap if mcap is not None else fdv
    if value is None or value <= 0:
        return 0.0, "marketCap/FDV is 0 or invalid -> 0 pts"
    if value < 10_000:
        base, note = 4.0, "micro-cap (<$10k), fragile"
    elif value < 100_000:
        base, note = 9.0, "small-cap, early"
    elif value <= 10_000_000:
        base, note = 15.0, "sweet spot $100k–$10M"
    elif value <= 100_000_000:
        base, note = 11.0, "large-cap, established"
    else:
        base, note = 7.0, "mega-cap, limited upside"
    return base, f"mcap ${value:,.0f} ({note}) -> {base:g} pts"


def risk_flags(pair: dict) -> list[str]:
    """Informational flags — do not change the score."""
    flags: list[str] = []
    liq = _num((pair.get("liquidity") or {}).get("usd"))
    if liq is not None and liq < 10_000:
        flags.append(f"LOW_LIQUIDITY (${liq:,.0f} < $10k — easy to move / rug risk)")
    vol = _num((pair.get("volume") or {}).get("h24"))
    if vol is not None and vol == 0:
        flags.append("ZERO_VOLUME_24H (no trades with USD value in the last day)")
    if liq and vol is not None and liq > 0 and vol / liq > 5:
        flags.append(f"VOLUME_SPIKE (vol24h ${vol:,.0f} is {vol / liq:.1f}x liquidity)")
    pc = pair.get("priceChange") or {}
    h24 = _num(pc.get("h24"))
    if h24 is not None and h24 >= 200:
        flags.append(f"PARABOLIC (+{h24:.0f}% in 24h — pump / top risk)")
    if h24 is not None and h24 <= -50:
        flags.append(f"CRASHING ({h24:.0f}% in 24h)")
    created_ms = _num(pair.get("pairCreatedAt"))
    if created_ms is not None:
        age_days = (datetime.now(timezone.utc) - datetime.fromtimestamp(created_ms / 1000, tz=timezone.utc)).days
        if age_days < 1:
            flags.append("VERY_NEW (pair < 1 day old)")
    if pair.get("duplicate_symbol"):
        sym = (pair.get("baseToken") or {}).get("symbol") or pair.get("base_symbol")
        flags.append(
            f"DUPLICATE_SYMBOL (another token on XSwap shares the symbol "
            f"'{sym}' — verify the contract address)"
        )
    if liq is None and vol is None:
        flags.append("NO_DATA (liquidity + volume missing)")
    return flags


def score_pair(pair: dict) -> dict:
    """Score one normalized pair dict. Returns a JSON-serialisable dict."""
    scorers = {
        "liquidity": _score_liquidity,
        "volume24h": _score_volume,
        "momentum": _score_momentum,
        "activity": _score_activity,
        "age": _score_age,
        "market_cap": _score_market_cap,
    }
    breakdown: dict[str, dict] = {}
    total = 0.0
    for name, fn in scorers.items():
        pts, reason = fn(pair)
        pts = max(0.0, min(float(WEIGHTS[name]), pts))
        breakdown[name] = {"points": round(pts, 1), "max": WEIGHTS[name], "reason": reason}
        total += pts
    total = round(min(MAX_SCORE, total), 1)
    grade = "A" if total >= 80 else "B" if total >= 65 else "C" if total >= 50 else "D" if total >= 35 else "F"
    base = pair.get("baseToken") or {}
    quote = pair.get("quoteToken") or {}
    return {
        "score": total,
        "grade": grade,
        "breakdown": breakdown,
        "risk_flags": risk_flags(pair),
        "pair_address": pair.get("pairAddress"),
        "dex": pair.get("dexId"),
        "chain": pair.get("chainId"),
        "symbol": f"{base.get('symbol', '?')}/{quote.get('symbol', '?')}",
        "base_symbol": base.get("symbol"),
        "base_address": base.get("address"),
        "price_usd": _num(pair.get("priceUsd")),
        "liquidity_usd": _num((pair.get("liquidity") or {}).get("usd")),
        "volume24h_usd": _num((pair.get("volume") or {}).get("h24")),
        "market_cap_usd": _num(pair.get("marketCap")),
        "fdv_usd": _num(pair.get("fdv")),
        "price_change_24h_pct": _num((pair.get("priceChange") or {}).get("h24")),
        "url": pair.get("url"),
    }
