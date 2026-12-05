// Smoke test: boot the real server, hit all routes against LIVE data.
// Run: node test/smoke.js (takes ~30-90s: one full live scan on first hit).
import { createServer } from "../server.js";

const TIMEOUT_MS = 180_000;

function assert(cond, msg) {
  if (!cond) throw new Error(`FAIL: ${msg}`);
  console.log(`ok ${msg}`);
}

const server = createServer();
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const port = server.address().port;
console.log(`smoke server on 127.0.0.1:${port}`);

async function get(pathname) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(`http://127.0.0.1:${port}${pathname}`, { signal: ctrl.signal });
    return { status: res.status, body: await res.text(), headers: res.headers };
  } finally {
    clearTimeout(timer);
  }
}

try {
  const started = Date.now();
  const home = await get("/");
  console.log(`GET / took ${((Date.now() - started) / 1000).toFixed(1)}s`);
  assert(home.status === 200, "GET / returns 200");
  assert(!home.body.includes("—"), "overview has zero em-dash placeholders");
  assert(home.body.includes("WABEY/USDA"), "overview lists WABEY/USDA");
  assert(home.body.includes("Abey Radar"), "overview has the brand");
  assert(home.body.includes("16c784") || home.body.includes('class="up"'), "overview has CoinGecko green");
  assert(home.body.includes("Last 7 Days"), "overview has the sparkline column");

  const tokens = await get("/tokens");
  assert(tokens.status === 200, "GET /tokens returns 200");
  assert(!tokens.body.includes("—"), "tokens page has zero em-dash placeholders");
  assert(tokens.body.includes("Score breakdown"), "tokens page has pair breakdowns");
  assert(tokens.body.includes("LP_NOT_BURNED"), "tokens page shows the WABEY/USDA LP flag");

  const analytics = await get("/analytics");
  assert(analytics.status === 200, "GET /analytics returns 200");
  assert(!analytics.body.includes("—"), "analytics page has zero em-dash placeholders");
  assert(analytics.body.includes("Risk findings"), "analytics page has risk findings");

  const css = await get("/style.css");
  assert(css.status === 200, "GET /style.css returns 200");
  assert(css.headers.get("content-type")?.includes("text/css"), "style.css served as CSS");

  const api = await get("/api/scan");
  assert(api.status === 200, "GET /api/scan returns 200");
  const scan = JSON.parse(api.body).scan;
  assert(scan.pairs.length === 9, `api scan has 9 pairs (got ${scan.pairs.length})`);
  assert(scan.onchain_subgraph_pair_set_match === true, "api scan: on-chain pair set matches subgraph");
  assert(typeof scan.stats.tvl_usd === "number" && scan.stats.tvl_usd > 0, `api scan TVL is a real number ($${Math.round(scan.stats.tvl_usd).toLocaleString()})`);
  const top = scan.pairs[0];
  console.log(`top pair: ${top.symbol} score ${top.score} ${top.grade} · TVL $${Math.round(scan.stats.tvl_usd).toLocaleString()} · block ${scan.block_number}`);

  const health = await get("/health");
  assert(health.status === 200, "GET /health returns 200");
  console.log("smoke test passed");
} finally {
  server.close();
}
