// Full scan orchestration: subgraph + on-chain RPC -> scored pairs.
// Port of src/scan.py + compute_prices.py + the build_pages.py merge step.
// All live, no keys, no paid services. BigInt for on-chain integers.
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import path from "node:path";
import {
  AbeyError,
  CHAIN_ID_HEX,
  FACTORY,
  USDA,
  WABEY,
  ethBlockNumber,
  ethChainId,
  getFactoryPairs,
  getPairState,
  getTokenOnchain,
  sellQuote,
} from "./rpc.js";
import {
  getDayDatas,
  getFactory,
  getPairDayDatas,
  getPairs,
  getTokenDayDatas,
  getTokens,
} from "./subgraph.js";
import { scorePair } from "./scoring.js";
import { checkPair, checkToken } from "./risk.js";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const FALLBACK_SCAN = path.join(ROOT, "scans", "scan-20261205T063844Z.json");
const FALLBACK_COMPUTED = path.join(ROOT, "scans", "computed-prices-20261205.json");

function fnum(value, def = null) {
  if (value === null || value === undefined) return def;
  const out = Number(value);
  return Number.isNaN(out) ? def : out;
}

function pickBase(token0, token1) {
  const majors = new Set([WABEY.toLowerCase(), USDA.toLowerCase()]);
  if (!majors.has(token0.id.toLowerCase())) return [token0, token1];
  if (!majors.has(token1.id.toLowerCase())) return [token1, token0];
  return [token1, token0]; // USDA/WABEY -> WABEY base
}

/** tokenDayDatas rows for one token, newest first. Needs 2 days.
 * A zero priceUSD row is a subgraph placeholder, not a price. */
function priceChange24h(dayRows) {
  if (dayRows.length < 2) return null;
  const today = fnum(dayRows[0].priceUSD);
  const yesterday = fnum(dayRows[1].priceUSD);
  if (today === null || yesterday === null || today <= 0 || yesterday === 0) return null;
  return ((today - yesterday) / yesterday) * 100;
}

/** Reserve-based price for pairs where the subgraph returns no price. */
function reservePrice(baseAddr, baseDec, baseSupplyUnits, state, quoteAddr, quotePrice, quoteDec) {
  const t0 = (state.token0 || "").toLowerCase();
  const isT0Base = t0 === baseAddr.toLowerCase();
  const baseRes = isT0Base ? state.reserve0 : state.reserve1;
  const quoteRes = isT0Base ? state.reserve1 : state.reserve0;
  const baseUnits = Number(baseRes) / 10 ** baseDec;
  const quoteUnits = Number(quoteRes) / 10 ** quoteDec;
  if (baseUnits === 0) return null;
  const price = (quoteUnits / baseUnits) * quotePrice;
  return { price, marketCap: baseSupplyUnits * price, token0: state.token0, token1: state.token1 };
}

/**
 * Shared enrichment: fill computed prices, recompute skipped sell quotes,
 * build the flags display list, attach sparklines / volume bars.
 * computedByAddress: { pairAddressLower: { price, marketCap, token0, token1 } }
 * sparkByBase: { baseAddressLower: { prices: number[], changePct } }
 * barsByPair: { pairAddressLower: number[] } (7d daily volume)
 */
function enrichScan(scan, computedByAddress, sparkByBase, barsByPair) {
  const pairs = scan.pairs.map((p) => {
    const d = { ...p };
    const c = computedByAddress[(p.pair_address || "").toLowerCase()];
    if (c && !(d.price_usd > 0)) {
      d.price_usd = c.price;
      d.market_cap_usd = c.marketCap;
      d.fdv_usd = c.marketCap;
      d.price_computed = true;
    } else {
      d.price_computed = false;
    }
    // Sell quote: recompute from reserves when the scanner skipped it
    // (it only skipped for lack of a price — now we have one).
    const findings = [...(d.risk?.findings || [])];
    if (d.risk?.pair?.sell_quote === null && (d.price_usd ?? 0) > 0 && c) {
      const baseDec = d.risk.token.decimals;
      const st = d.risk.pair;
      const baseAddr = d.base_address.toLowerCase();
      const isT0Base = (c.token0 || "").toLowerCase() === baseAddr;
      const rIn = BigInt(isT0Base ? st.reserve0 : st.reserve1);
      const rOut = BigInt(isT0Base ? st.reserve1 : st.reserve0);
      const amountIn = BigInt(Math.floor((100 / d.price_usd) * 10 ** baseDec));
      const q = sellQuote(rIn, rOut, amountIn);
      const impact = q.priceImpactPct;
      let nf;
      if (impact === null) nf = { code: "SELL_QUOTE_FAILED", severity: "warn", detail: q.reason || "could not quote the sell" };
      else if (impact > 25) nf = { code: "SELL_IMPACT_HIGH", severity: "high", detail: `selling $100 moves the price ${impact.toFixed(1)}% - thin exit` };
      else if (impact > 10) nf = { code: "SELL_IMPACT_MEDIUM", severity: "warn", detail: `selling $100 moves the price ${impact.toFixed(1)}%` };
      else nf = { code: "SELL_QUOTE_OK", severity: "info", detail: `selling $100 moves the price ${impact.toFixed(1)}% (quote assumes no transfer tax)` };
      const idx = findings.findIndex((x) => x.code === "SELL_QUOTE_SKIPPED");
      if (idx >= 0) findings[idx] = nf;
      else findings.push(nf);
      d.risk = { ...d.risk, pair: { ...st, sell_quote: { ...q, amountOut: q.amountOut.toString() } } };
    }
    d.findings = findings;
    // Flags: risk_flags plus any warn/high finding code not already listed.
    const flags = [...(p.risk_flags || [])];
    const seen = new Set(flags.map((x) => x.split(" (")[0]));
    for (const x of findings) {
      if ((x.severity === "warn" || x.severity === "high") && !seen.has(x.code)) {
        flags.push(`${x.code} (${x.detail})`);
        seen.add(x.code);
      }
    }
    d.flags_display = flags;
    // Sparkline (7d base-token price) + 7d volume bars fallback.
    d.sparkline = sparkByBase[(d.base_address || "").toLowerCase()] || null;
    d.volume_bars = barsByPair[(d.pair_address || "").toLowerCase()] || null;
    return d;
  });
  return { ...scan, pairs };
}

/** Group tokenDayDatas rows by token; newest first. */
function groupTokenDays(rows) {
  const by = {};
  for (const r of [...rows].sort((a, b) => b.date - a.date)) {
    const key = (r.token?.id || "").toLowerCase();
    (by[key] = by[key] || []).push(r);
  }
  return by;
}

function buildSparkline(rows) {
  const days = [...rows]
    .filter((r) => (fnum(r.priceUSD) ?? 0) > 0)
    .sort((a, b) => a.date - b.date)
    .slice(-7);
  if (days.length < 2) return null;
  const prices = days.map((r) => fnum(r.priceUSD));
  const first = prices[0];
  const last = prices[prices.length - 1];
  return { prices, changePct: first ? ((last - first) / first) * 100 : null };
}

function groupPairDays(rows) {
  const by = {};
  for (const r of [...rows].sort((a, b) => b.date - a.date)) {
    const key = (r.pairAddress || "").toLowerCase();
    (by[key] = by[key] || []).push(r);
  }
  return by;
}

/** Run a full live scan: subgraph + RPC -> scored, risk-checked pairs. */
export async function runScan() {
  const started = new Date();
  const [factory, dayDatas, pairsSg, tokensSg, tokenDays, pairDays] = await Promise.all([
    getFactory(),
    getDayDatas(3),
    getPairs(),
    getTokens(),
    getTokenDayDatas(200),
    getPairDayDatas(200),
  ]);

  // On-chain verification.
  const chainId = await ethChainId();
  if ((chainId || "").toLowerCase() !== CHAIN_ID_HEX) {
    throw new AbeyError(`unexpected chainId ${chainId}, expected 0xb3 (179)`);
  }
  const block = await ethBlockNumber();
  const factoryPairs = await getFactoryPairs();
  const sgPairIds = new Set(pairsSg.map((p) => p.id.toLowerCase()));
  const onchainPairIds = new Set(factoryPairs.map((p) => p.toLowerCase()));
  const pairsMatch = sgPairIds.size === onchainPairIds.size && [...sgPairIds].every((x) => onchainPairIds.has(x));

  // On-chain pair state + token metadata.
  const pairStates = {};
  for (const p of pairsSg) pairStates[p.id.toLowerCase()] = await getPairState(p.id);
  const tokenMeta = {};
  for (const t of tokensSg) tokenMeta[t.id.toLowerCase()] = await getTokenOnchain(t.id);

  const byTokenDays = groupTokenDays(tokenDays);
  const priceUsd = {};
  const priceChange = {};
  for (const [addr, rows] of Object.entries(byTokenDays)) {
    // Newest row with a real (non-zero) price; zero rows are placeholders.
    const valid = rows.filter((r) => (fnum(r.priceUSD) ?? 0) > 0);
    priceUsd[addr] = valid.length ? fnum(valid[0].priceUSD) : null;
    priceChange[addr] = priceChange24h(valid);
  }
  const pairDayByAddr = {};
  for (const [addr, rows] of Object.entries(groupPairDays(pairDays))) pairDayByAddr[addr] = rows[0];

  const symCount = {};
  for (const t of tokensSg) symCount[t.symbol || "?"] = (symCount[t.symbol || "?"] || 0) + 1;
  const duplicateSymbols = new Set(Object.entries(symCount).filter(([, c]) => c > 1).map(([s]) => s));

  // Normalize + score + risk.
  const scored = [];
  for (const p of pairsSg) {
    const [base, quote] = pickBase(p.token0, p.token1);
    const baseAddr = base.id.toLowerCase();
    const day = pairDayByAddr[p.id.toLowerCase()];
    const meta = tokenMeta[baseAddr] || {};
    const totalSupply = meta.totalSupply === null || meta.totalSupply === undefined ? null : Number(meta.totalSupply) / 10 ** (meta.decimals ?? 18);
    const decimals = meta.decimals;
    const price = priceUsd[baseAddr] ?? null;
    let mcap = null;
    if (totalSupply !== null && decimals !== null && decimals !== undefined && price) mcap = totalSupply * price;
    const norm = {
      pairAddress: p.id,
      dexId: "xswap",
      chainId: "abey",
      baseToken: { address: base.id, symbol: base.symbol },
      quoteToken: { address: quote.id, symbol: quote.symbol },
      liquidity: { usd: fnum(p.reserveUSD) },
      volume: { h24: day ? fnum(day.dailyVolumeUSD) : 0.0 },
      txns: { h24: { total: day ? fnum(day.dailyTxns) : 0.0 } },
      priceChange: { h24: priceChange[baseAddr] ?? null },
      pairCreatedAt: p.createdAtTimestamp ? Number(p.createdAtTimestamp) * 1000 : null,
      marketCap: mcap,
      fdv: mcap,
      priceUsd: price,
      duplicate_symbol: duplicateSymbols.has(base.symbol),
      url: `https://info.xswap.com/pair/${p.id}`,
    };
    const result = scorePair(norm);
    result.pair_created_at = p.createdAtTimestamp;
    result.txns_24h = day ? fnum(day.dailyTxns) : 0.0;
    result.volume_all_time_usd = fnum(p.volumeUSD);
    result.tx_count_all_time = p.txCount;
    const tokenRisk = await checkToken(base.id);
    const pairRisk = await checkPair(p.id, base.id, decimals, price, 100.0, pairStates[p.id.toLowerCase()]);
    result.risk = { token: tokenRisk, pair: pairRisk, findings: [...tokenRisk.findings, ...pairRisk.findings] };
    scored.push(result);
  }
  scored.sort((a, b) => b.score - a.score);

  // Reserve-based prices for pairs with no subgraph price.
  const wabeyPrice = priceUsd[WABEY.toLowerCase()] ?? null;
  const computedByAddress = {};
  for (const p of scored) {
    if (p.price_usd !== null) continue;
    // Quote is the other token of the pair: find it from the subgraph pair.
    const sg = pairsSg.find((x) => x.id.toLowerCase() === p.pair_address.toLowerCase());
    const quoteTok = sg.token0.id.toLowerCase() === p.base_address.toLowerCase() ? sg.token1 : sg.token0;
    const quoteAddr = quoteTok.id.toLowerCase();
    const quotePrice = quoteAddr === USDA.toLowerCase() ? 1.0 : quoteAddr === WABEY.toLowerCase() ? wabeyPrice : null;
    if (quotePrice === null) continue;
    const meta = tokenMeta[p.base_address.toLowerCase()] || {};
    const quoteMeta = tokenMeta[quoteAddr] || {};
    const baseSupplyUnits = meta.totalSupply !== null && meta.totalSupply !== undefined && meta.decimals !== null
      ? Number(meta.totalSupply) / 10 ** meta.decimals
      : null;
    if (baseSupplyUnits === null || meta.decimals === null) continue;
    const rp = reservePrice(
      p.base_address, meta.decimals, baseSupplyUnits,
      pairStates[p.pair_address.toLowerCase()],
      quoteAddr, quotePrice, quoteMeta.decimals ?? 18
    );
    if (rp) computedByAddress[p.pair_address.toLowerCase()] = rp;
  }

  // Sparklines (7d base-token price) + 7d volume bars.
  const sparkByBase = {};
  for (const [addr, rows] of Object.entries(byTokenDays)) {
    const sp = buildSparkline(rows);
    if (sp) sparkByBase[addr] = sp;
  }
  const barsByPair = {};
  for (const [addr, rows] of Object.entries(groupPairDays(pairDays))) {
    const bars = [...rows].sort((a, b) => a.date - b.date).slice(-7).map((r) => fnum(r.dailyVolumeUSD) ?? 0);
    if (bars.length >= 2) barsByPair[addr] = bars;
  }

  const topTokens = [];
  for (const t of tokensSg.slice(0, 5)) {
    const addr = t.id.toLowerCase();
    topTokens.push({
      symbol: t.symbol,
      address: t.id,
      name: t.name,
      trade_volume_usd: fnum(t.tradeVolumeUSD),
      tx_count: t.txCount,
      price_usd: priceUsd[addr] ?? null,
      price_change_24h_pct: priceChange[addr] ?? null,
    });
  }

  const scan = {
    generated_at_utc: started.toISOString().replace(/\.\d{3}Z$/, "Z"),
    chain: "abey",
    chain_id: 179,
    block_number: block,
    dex: "xswap",
    factory: FACTORY,
    factory_pairs_onchain: factoryPairs.length,
    factory_pairs_subgraph: pairsSg.length,
    onchain_subgraph_pair_set_match: pairsMatch,
    stats: {
      tvl_usd: fnum(factory.totalLiquidityUSD),
      volume_24h_usd: dayDatas.length ? fnum(dayDatas[0].dailyVolumeUSD) : null,
      volume_24h_prev_usd: dayDatas.length > 1 ? fnum(dayDatas[1].dailyVolumeUSD) : null,
      total_volume_usd: fnum(factory.totalVolumeUSD),
      pair_count: pairsSg.length,
      token_count: tokensSg.length,
      tx_count_all_time: factory.txCount,
    },
    top_tokens: topTokens,
    pairs: scored,
    live: true,
  };
  return enrichScan(scan, computedByAddress, sparkByBase, barsByPair);
}

/**
 * Disk fallback: the last verified scan + computed reserve prices.
 * Used only when a live scan fails and no cached scan exists.
 * Sparklines are still attempted from the subgraph alone (best effort).
 */
export async function loadFallbackScan(options = {}) {
  const { skipSparklines = false } = options;
  const scan = JSON.parse(await readFile(FALLBACK_SCAN, "utf8"));
  const computedRaw = JSON.parse(await readFile(FALLBACK_COMPUTED, "utf8"));
  const computedByAddress = {};
  for (const c of Object.values(computedRaw)) {
    computedByAddress[(c.pair_address || "").toLowerCase()] = {
      price: c.price_usd,
      marketCap: c.market_cap_usd,
      token0: c.token0,
      token1: c.token1,
    };
  }
  let sparkByBase = {};
  let barsByPair = {};
  // Sparklines are a bonus on the fallback path; the scan still renders.
  // skipSparklines (Vercel cold start): the subgraph fetch must never
  // delay the first response — sparklines return with the live refresh.
  if (!skipSparklines) {
    try {
      const [tokenDays, pairDays] = await Promise.all([getTokenDayDatas(200), getPairDayDatas(200)]);
      for (const [addr, rows] of Object.entries(groupTokenDays(tokenDays))) {
        const sp = buildSparkline(rows);
        if (sp) sparkByBase[addr] = sp;
      }
      for (const [addr, rows] of Object.entries(groupPairDays(pairDays))) {
        const bars = [...rows].sort((a, b) => a.date - b.date).slice(-7).map((r) => fnum(r.dailyVolumeUSD) ?? 0);
        if (bars.length >= 2) barsByPair[addr] = bars;
      }
    } catch {
      // Sparklines are a bonus on the fallback path; the scan still renders.
    }
  }
  const enriched = enrichScan({ ...scan, live: false }, computedByAddress, sparkByBase, barsByPair);
  return { scan: enriched, note: `fallback scan file ${FALLBACK_SCAN.split("/").pop()}` };
}
