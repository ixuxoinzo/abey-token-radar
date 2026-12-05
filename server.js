// Abey Token Radar — Node.js server.
// Serves CoinGecko-style market-data pages rendered from LIVE subgraph +
// Abey RPC data on each request (60s in-memory cache). Zero dependencies.
import http from "node:http";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { loadFallbackScan, runScan } from "./lib/scan.js";
import { renderAnalytics, renderOverview, renderTokens } from "./lib/views.js";

const PORT = Number(process.env.PORT || 3000);
const HOST = process.env.HOST || "0.0.0.0";
const CACHE_TTL_MS = 60_000;

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const STYLE_PATH = path.join(ROOT, "public", "style.css");

let cache = null; // { scan, fetchedAt, stale, error }
let inflight = null;

async function getScan() {
  const now = Date.now();
  if (cache && now - cache.fetchedAt < CACHE_TTL_MS) return cache;
  if (inflight) return inflight;
  inflight = (async () => {
    try {
      const scan = await runScan();
      cache = { scan, fetchedAt: Date.now(), stale: false, error: null };
      console.log(`[scan] live OK — TVL $${Math.round(scan.stats.tvl_usd).toLocaleString()} · block ${scan.block_number} · ${scan.pairs.length} pairs`);
    } catch (err) {
      console.error(`[scan] live scan failed: ${err.message}`);
      if (!cache) {
        const fb = await loadFallbackScan();
        cache = { scan: fb.scan, fetchedAt: Date.now(), stale: true, error: err.message };
        console.log(`[scan] serving disk fallback (${fb.note})`);
      } else {
        cache = { ...cache, stale: true, error: err.message };
      }
    } finally {
      inflight = null;
    }
    return cache;
  })();
  return inflight;
}

function send(res, status, body, type = "text/html; charset=utf-8") {
  res.writeHead(status, { "content-type": type });
  res.end(body);
}

export function createServer() {
  return http.createServer(async (req, res) => {
    try {
      const url = new URL(req.url, "http://localhost");
      if (url.pathname === "/style.css") {
        const css = await readFile(STYLE_PATH, "utf8");
        return send(res, 200, css, "text/css; charset=utf-8");
      }
      if (url.pathname === "/health") {
        const c = cache;
        return send(res, 200, JSON.stringify({ ok: true, cached: !!c, stale: c?.stale ?? null, block: c?.scan?.block_number ?? null }), "application/json");
      }
      if (url.pathname === "/api/scan") {
        const c = await getScan();
        return send(res, 200, JSON.stringify({ stale: c.stale, error: c.error, scan: c.scan }), "application/json");
      }
      if (url.pathname === "/" || url.pathname === "/tokens" || url.pathname === "/analytics") {
        const c = await getScan();
        const opts = { stale: c.stale, error: c.error, scan: c.scan };
        const html =
          url.pathname === "/tokens" ? renderTokens(c.scan, opts)
          : url.pathname === "/analytics" ? renderAnalytics(c.scan, opts)
          : renderOverview(c.scan, opts);
        return send(res, 200, html);
      }
      return send(res, 404, "Not found", "text/plain; charset=utf-8");
    } catch (err) {
      console.error("[server] request failed:", err);
      return send(res, 500, "Internal error — data source unreachable. Try again in a minute.", "text/plain; charset=utf-8");
    }
  });
}

const isMain = process.argv[1] === fileURLToPath(import.meta.url);
if (isMain) {
  const server = createServer();
  server.listen(PORT, HOST, () => {
    console.log(`Abey Radar listening on http://${HOST}:${PORT} (PORT=${PORT})`);
    // Warm the cache in the background so the first visitor is fast.
    getScan().catch((err) => console.error("[scan] warm-up failed:", err.message));
  });
}
