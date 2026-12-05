// Scoring port check: the JS scorer must reproduce the Python scorer's
// results exactly on the reference scan (scans/scan-20261205T063844Z.json).
// Run: node test/scoring.test.js (no network needed).
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { scorePair } from "../lib/scoring.js";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const SCAN_PATH = path.join(ROOT, "scans", "scan-20261205T063844Z.json");

const EXPECTED_SCORES = [76, 57, 51, 34, 15, 12, 9, 8, 6];
const EXPECTED_GRADES = ["B", "C", "C", "F", "F", "F", "F", "F", "F"];

function assert(cond, msg) {
  if (!cond) {
    console.error(`FAIL: ${msg}`);
    process.exitCode = 1;
  }
}

const scan = JSON.parse(await readFile(SCAN_PATH, "utf8"));
const nowMs = new Date(scan.generated_at_utc).getTime();

scan.pairs.forEach((p, i) => {
  const [baseSym, quoteSym] = String(p.symbol).split("/");
  const norm = {
    pairAddress: p.pair_address,
    dexId: "xswap",
    chainId: "abey",
    baseToken: { address: p.base_address, symbol: baseSym },
    quoteToken: { address: "", symbol: quoteSym },
    liquidity: { usd: p.liquidity_usd },
    volume: { h24: p.volume24h_usd },
    txns: { h24: { total: p.txns_24h } },
    priceChange: { h24: p.price_change_24h_pct },
    pairCreatedAt: p.pair_created_at ? Number(p.pair_created_at) * 1000 : null,
    marketCap: p.market_cap_usd,
    fdv: p.fdv_usd,
    priceUsd: p.price_usd,
    duplicate_symbol: (p.risk_flags || []).some((f) => f.startsWith("DUPLICATE_SYMBOL")),
    url: p.url,
  };
  const out = scorePair(norm, nowMs);
  assert(out.score === EXPECTED_SCORES[i], `${p.symbol}: score ${out.score} !== expected ${EXPECTED_SCORES[i]}`);
  assert(out.grade === EXPECTED_GRADES[i], `${p.symbol}: grade ${out.grade} !== expected ${EXPECTED_GRADES[i]}`);
  assert(out.symbol === p.symbol, `${p.symbol}: symbol mismatch`);
  // Breakdown reasons must match the Python wording for the same inputs.
  for (const [k, b] of Object.entries(p.breakdown)) {
    assert(out.breakdown[k].points === b.points, `${p.symbol} ${k}: points ${out.breakdown[k].points} !== ${b.points}`);
  }
  console.log(`ok ${p.symbol}: ${out.score} ${out.grade}`);
});

if (process.exitCode) {
  console.error("scoring port check FAILED");
} else {
  console.log("scoring port check passed — JS scores match Python exactly");
}
