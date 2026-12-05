// Transparent 0–100 scoring engine for XSwap (Abey) pairs.
// Port of src/scoring.py — same tiers, same reasons, same grades.
//   TOTAL = Liquidity (25) + Volume 24h (20) + Momentum (15)
//         + Activity (15) + Pair Age (10) + Market-Cap sanity (15) = 100
// A missing field scores 0 for that factor and is noted in the reason.
// Risk flags are informational only; they do NOT change the score.

export const WEIGHTS = {
  liquidity: 25,
  volume24h: 20,
  momentum: 15,
  activity: 15,
  age: 10,
  market_cap: 15,
};
export const MAX_SCORE = 100;

function num(value, def = null) {
  if (value === null || value === undefined) return def;
  const out = Number(value);
  if (Number.isNaN(out) || !Number.isFinite(out)) return def;
  return out;
}

function fmt0(v) {
  return Number(v).toLocaleString("en-US", { maximumFractionDigits: 0 });
}

/** Tiered points: tiers = [[minValue, points], ...] descending by value. */
function tier(value, tiers, missingReason) {
  if (value === null || value === undefined) return [0.0, missingReason];
  for (const [threshold, points] of tiers) {
    if (value >= threshold) return [points, `${fmt0(value)} >= ${fmt0(threshold)} -> ${points} pts`];
  }
  return [0.0, `${fmt0(value)} below lowest tier -> 0 pts`];
}

function scoreLiquidity(pair) {
  const liq = num(pair.liquidity && pair.liquidity.usd);
  return tier(
    liq,
    [[100000, 25], [50000, 21], [25000, 16], [10000, 11], [2500, 6], [500, 3]],
    "no liquidity data -> 0 pts"
  );
}

function scoreVolume(pair) {
  const vol = num(pair.volume && pair.volume.h24);
  return tier(
    vol,
    [[10000, 20], [5000, 17], [1000, 13], [500, 9], [100, 5], [10, 2]],
    "no volume24h data -> 0 pts"
  );
}

function scoreMomentum(pair) {
  const h24 = num(pair.priceChange && pair.priceChange.h24);
  if (h24 === null) return [0.0, "no price-change data -> 0 pts"];
  const change = h24;
  if (change >= 500) return [2.0, `h24 +${change.toFixed(0)}% parabolic spike, likely pump -> 2 pts`];
  if (change >= 100) return [6.0, `h24 +${change.toFixed(0)}% very hot -> 6 pts`];
  if (change >= 20) return [13.0, `h24 +${change.toFixed(1)}% strong rise -> 13 pts`];
  if (change >= 5) return [15.0, `h24 +${change.toFixed(1)}% healthy rise -> 15 pts`];
  if (change >= -5) return [11.0, `h24 ${change >= 0 ? "+" : ""}${change.toFixed(1)}% flat/stable -> 11 pts`];
  if (change >= -20) return [7.0, `h24 ${change.toFixed(1)}% dipping -> 7 pts`];
  if (change >= -50) return [3.0, `h24 ${change.toFixed(1)}% falling -> 3 pts`];
  return [0.0, `h24 ${change.toFixed(1)}% crashing -> 0 pts`];
}

function scoreActivity(pair) {
  const txns = (pair.txns && pair.txns.h24) || {};
  const total = num(txns.total);
  if (total === null) return [0.0, "no txns data -> 0 pts"];
  if (total === 0) return [0.0, "0 trades in 24h -> 0 pts"];
  return tier(
    total,
    [[200, 15], [100, 13], [50, 11], [20, 9], [5, 6], [1, 3]],
    "no txns data -> 0 pts"
  );
}

function scoreAge(pair, nowMs = Date.now()) {
  const createdMs = num(pair.pairCreatedAt);
  if (createdMs === null) return [0.0, "no pairCreatedAt -> 0 pts"];
  const ageDays = Math.floor((nowMs - createdMs) / 86400000);
  if (ageDays < 0) return [0.0, "pairCreatedAt in the future -> 0 pts"];
  let pts = 0;
  if (ageDays >= 365) pts = 10;
  else if (ageDays >= 180) pts = 9;
  else if (ageDays >= 30) pts = 8;
  else if (ageDays >= 7) pts = 6;
  else if (ageDays >= 1) pts = 4;
  else pts = 2.0;
  return [pts, `pair age ${ageDays}d -> ${pts} pts`];
}

function scoreMarketCap(pair) {
  const mcap = num(pair.marketCap);
  const fdv = num(pair.fdv);
  if (mcap === null && fdv === null) return [0.0, "no marketCap/FDV data -> 0 pts"];
  const value = mcap !== null ? mcap : fdv;
  if (value === null || value <= 0) return [0.0, "marketCap/FDV is 0 or invalid -> 0 pts"];
  let base;
  let note;
  if (value < 10000) { base = 4.0; note = "micro-cap (<$10k), fragile"; }
  else if (value < 100000) { base = 9.0; note = "small-cap, early"; }
  else if (value <= 10000000) { base = 15.0; note = "sweet spot $100k-$10M"; }
  else if (value <= 100000000) { base = 11.0; note = "large-cap, established"; }
  else { base = 7.0; note = "mega-cap, limited upside"; }
  return [base, `mcap $${fmt0(value)} (${note}) -> ${base} pts`];
}

/** Informational flags — do not change the score. */
export function riskFlags(pair, nowMs = Date.now()) {
  const flags = [];
  const liq = num(pair.liquidity && pair.liquidity.usd);
  if (liq !== null && liq < 10000) flags.push(`LOW_LIQUIDITY ($${fmt0(liq)} < $10k - easy to move / rug risk)`);
  const vol = num(pair.volume && pair.volume.h24);
  if (vol !== null && vol === 0) flags.push("ZERO_VOLUME_24H (no trades with USD value in the last day)");
  if (liq && vol !== null && liq > 0 && vol / liq > 5) {
    flags.push(`VOLUME_SPIKE (vol24h $${fmt0(vol)} is ${(vol / liq).toFixed(1)}x liquidity)`);
  }
  const h24 = num(pair.priceChange && pair.priceChange.h24);
  if (h24 !== null && h24 >= 200) flags.push(`PARABOLIC (+${h24.toFixed(0)}% in 24h - pump / top risk)`);
  if (h24 !== null && h24 <= -50) flags.push(`CRASHING (${h24.toFixed(0)}% in 24h)`);
  const createdMs = num(pair.pairCreatedAt);
  if (createdMs !== null) {
    const ageDays = Math.floor((nowMs - createdMs) / 86400000);
    if (ageDays < 1) flags.push("VERY_NEW (pair < 1 day old)");
  }
  if (pair.duplicate_symbol) {
    const sym = (pair.baseToken && pair.baseToken.symbol) || pair.base_symbol;
    flags.push(`DUPLICATE_SYMBOL (another token on XSwap shares the symbol '${sym}' - verify the contract address)`);
  }
  if (liq === null && vol === null) flags.push("NO_DATA (liquidity + volume missing)");
  return flags;
}

/** Score one normalized pair dict. Returns a JSON-serialisable dict. */
export function scorePair(pair, nowMs = Date.now()) {
  const scorers = {
    liquidity: (p) => scoreLiquidity(p),
    volume24h: (p) => scoreVolume(p),
    momentum: (p) => scoreMomentum(p),
    activity: (p) => scoreActivity(p),
    age: (p) => scoreAge(p, nowMs),
    market_cap: (p) => scoreMarketCap(p),
  };
  const breakdown = {};
  let total = 0;
  for (const [name, fn] of Object.entries(scorers)) {
    const [pts, reason] = fn(pair);
    const clamped = Math.max(0, Math.min(WEIGHTS[name], pts));
    breakdown[name] = { points: Math.round(clamped * 10) / 10, max: WEIGHTS[name], reason };
    total += clamped;
  }
  total = Math.round(Math.min(MAX_SCORE, total) * 10) / 10;
  const grade = total >= 80 ? "A" : total >= 65 ? "B" : total >= 50 ? "C" : total >= 35 ? "D" : "F";
  const base = pair.baseToken || {};
  const quote = pair.quoteToken || {};
  return {
    score: total,
    grade,
    breakdown,
    risk_flags: riskFlags(pair, nowMs),
    pair_address: pair.pairAddress,
    dex: pair.dexId,
    chain: pair.chainId,
    symbol: `${base.symbol || "?"}/${quote.symbol || "?"}`,
    base_symbol: base.symbol,
    base_address: base.address,
    price_usd: num(pair.priceUsd),
    liquidity_usd: num(pair.liquidity && pair.liquidity.usd),
    volume24h_usd: num(pair.volume && pair.volume.h24),
    market_cap_usd: num(pair.marketCap),
    fdv_usd: num(pair.fdv),
    price_change_24h_pct: num(pair.priceChange && pair.priceChange.h24),
    url: pair.url,
  };
}
