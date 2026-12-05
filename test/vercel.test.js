// Vercel-mode test: invoke the real serverless entrypoint (api/index.js)
// with mock req/res, exactly as Vercel's Node runtime would.
// Run: node test/vercel.test.js
// Verifies the cold-start contract: a first request in Vercel mode must
// answer FAST with real (disk fallback) data and a truthful timestamp -
// never wait ~9s for a live scan and never hit the 10s Hobby limit.
// Then polls until the background refresh lands and checks live serving.
process.env.ABEY_RADAR_VERCEL_MODE = "1";

const { default: vercelHandler } = await import("../api/index.js");

const FALLBACK_BLOCK = 35313598; // scans/scan-20261205T063844Z.json
const POLL_TIMEOUT_MS = 120_000;

function assert(cond, msg) {
  if (!cond) throw new Error(`FAIL: ${msg}`);
  console.log(`ok ${msg}`);
}

function mockCall(pathname) {
  return new Promise((resolve, reject) => {
    const req = { url: pathname, method: "GET", headers: {} };
    let status = null;
    const headers = {};
    let body = "";
    const res = {
      headersSent: false,
      writeHead(s, h) { status = s; Object.assign(headers, h || {}); this.headersSent = true; },
      end(chunk) { if (chunk) body += chunk; resolve({ status, headers, body }); },
    };
    const timer = setTimeout(() => reject(new Error(`mock call ${pathname} timed out`)), 30_000);
    try {
      const out = vercelHandler(req, res);
      if (out && typeof out.catch === "function") out.catch((err) => { clearTimeout(timer); reject(err); });
    } catch (err) {
      clearTimeout(timer);
      reject(err);
    }
  });
}

const started = Date.now();
const home = await mockCall("/");
const coldMs = Date.now() - started;
console.log(`cold-start GET / took ${(coldMs / 1000).toFixed(2)}s`);
assert(home.status === 200, "Vercel handler: GET / returns 200");
assert(coldMs < 8000, `Vercel handler: cold start answers in <8s (took ${(coldMs / 1000).toFixed(2)}s)`);
assert(!home.body.includes("—"), "Vercel handler: cold-start overview has zero em-dash placeholders");
assert(home.body.includes("Abey Radar"), "Vercel handler: cold-start overview has the brand");
assert(home.body.includes("WABEY/USDA"), "Vercel handler: cold-start overview lists WABEY/USDA");
assert(home.body.includes("Live data is refreshing"), "Vercel handler: cold-start page says live data is refreshing");
assert(home.body.includes("2026-12-05T06:38:44Z"), "Vercel handler: cold-start page shows the fallback scan timestamp");
assert(home.body.includes("cached scan"), "Vercel handler: cold-start page marks the data as a cached scan");

for (const p of ["/tokens", "/analytics"]) {
  const r = await mockCall(p);
  assert(r.status === 200, `Vercel handler: GET ${p} returns 200`);
  assert(!r.body.includes("—"), `Vercel handler: ${p} has zero em-dash placeholders`);
  assert(r.body.includes("Live data is refreshing"), `Vercel handler: ${p} says live data is refreshing`);
}

const api = await mockCall("/api/scan");
assert(api.status === 200, "Vercel handler: GET /api/scan returns 200");
const apiJson = JSON.parse(api.body);
assert(apiJson.stale === true, "Vercel handler: /api/scan reports stale=true on cold start");
assert(apiJson.scan.pairs.length === 9, `Vercel handler: /api/scan has 9 pairs (got ${apiJson.scan.pairs.length})`);
assert(apiJson.scan.block_number === FALLBACK_BLOCK, `Vercel handler: /api/scan serves the fallback block ${FALLBACK_BLOCK}`);

const health = await mockCall("/health");
assert(health.status === 200, "Vercel handler: GET /health returns 200");
assert(JSON.parse(health.body).refreshing === true, "Vercel handler: /health reports refreshing=true on cold start");

// The background refresh runs while this process is alive. Poll until the
// live scan lands (block newer than the fallback), then confirm the next
// request serves live data with no refreshing banner.
let liveBlock = null;
const pollStart = Date.now();
while (Date.now() - pollStart < POLL_TIMEOUT_MS) {
  await new Promise((r) => setTimeout(r, 3000));
  const h = await mockCall("/health");
  const j = JSON.parse(h.body);
  if (j.block !== null && j.block !== FALLBACK_BLOCK) { liveBlock = j.block; break; }
  if (j.refreshing === false && j.stale === true) throw new Error("FAIL: background refresh failed and gave up - check the live scan");
}
assert(liveBlock !== null, `Vercel handler: background refresh landed a live scan (block ${liveBlock}) within ${POLL_TIMEOUT_MS / 1000}s`);
console.log(`background refresh landed live block ${liveBlock} after ${((Date.now() - pollStart) / 1000).toFixed(1)}s`);

const homeLive = await mockCall("/");
assert(homeLive.status === 200, "Vercel handler: GET / after refresh returns 200");
assert(!homeLive.body.includes("Live data is refreshing"), "Vercel handler: live page has no refreshing banner");
assert(!homeLive.body.includes("cached scan"), "Vercel handler: live page is not marked cached scan");
assert(homeLive.body.includes("Last 7 Days"), "Vercel handler: live page has the sparkline column");

const notFound = await mockCall("/nope");
assert(notFound.status === 404, "Vercel handler: unknown path returns 404");

console.log("vercel test passed");
