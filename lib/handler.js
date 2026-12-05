// Shared request handler for the Abey Token Radar.
// Used by BOTH the long-running local server (server.js -> http.createServer)
// and the Vercel Serverless Function (api/index.js). Zero dependencies.
// The handler only uses req.url, res.writeHead and res.end, so it works
// unchanged on a plain Node http server and on Vercel's Node runtime.
import { readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadFallbackScan, runScan } from "./scan.js";
import { renderAnalytics, renderOverview, renderTokens } from "./views.js";

const CACHE_TTL_MS = 60_000;

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const STYLE_PATH = path.join(ROOT, "..", "public", "style.css");

let cache = null; // { scan, fetchedAt, stale, refreshing, error }
let inflight = null; // local mode: live scan currently awaited by a request
let refreshing = null; // vercel mode: background live refresh in flight

/** True on Vercel (VERCEL=1 is set by the platform) or when forced locally
 * with ABEY_RADAR_VERCEL_MODE=1 (used by test/vercel.test.js). Read lazily
 * so tests can toggle it at runtime. */
export function isVercelMode() {
  return process.env.VERCEL === "1" || process.env.ABEY_RADAR_VERCEL_MODE === "1";
}

async function loadFallbackIntoCache() {
  // On Vercel the sparkline subgraph fetch is skipped: the cold-start
  // response must be fast, and a hung subgraph must never delay it.
  // The disk scan still renders fully (price/volume/score tables); the
  // live refresh brings sparklines back on the next request.
  const fb = await loadFallbackScan({ skipSparklines: isVercelMode() });
  cache = { scan: fb.scan, fetchedAt: Date.now(), stale: true, refreshing: false, error: null, fallbackNote: fb.note };
  console.log(`[scan] serving disk fallback (${fb.note})`);
  return cache;
}

/** Run one live scan and replace the cache. Never throws. */
async function doLiveRefresh() {
  try {
    const scan = await runScan();
    cache = { scan, fetchedAt: Date.now(), stale: false, refreshing: false, error: null };
    console.log(`[scan] live OK - TVL $${Math.round(scan.stats.tvl_usd).toLocaleString()} · block ${scan.block_number} · ${scan.pairs.length} pairs`);
  } catch (err) {
    console.error(`[scan] live scan failed: ${err.message}`);
    if (!cache) {
      await loadFallbackIntoCache();
      cache.error = err.message;
    } else {
      cache = { ...cache, stale: true, refreshing: false, error: err.message };
    }
  } finally {
    refreshing = null;
  }
  return cache;
}

/** Fire-and-forget background refresh (Vercel mode only). Only one runs
 * at a time. In a serverless function the instance may freeze after the
 * response is sent, so the refresh is best-effort: if it does not finish,
 * the next invocation retries. Every response is still real data. */
function triggerBackgroundRefresh() {
  if (refreshing) return;
  refreshing = doLiveRefresh();
  // Do not let an unhandled rejection crash the process.
  refreshing.catch((err) => console.error("[scan] background refresh failed:", err.message));
}

/**
 * Get the scan to render.
 * Local mode (long-running server): await a fresh live scan, exactly as
 * before - a request may take ~9s on a cold cache, the warm-up covers it.
 * Vercel mode (10s function limit): NEVER await a live scan before
 * responding. Serve the last good scan (or the bundled disk scan on a
 * cold start) immediately with a truthful timestamp, and refresh in the
 * background. The page always says what the data is and when it is from.
 */
export async function getScan() {
  const now = Date.now();
  if (cache && now - cache.fetchedAt < CACHE_TTL_MS) {
    // Local mode: serve as before. Vercel mode: a stale cache still gets
    // a background refresh attempt, but the response is immediate.
    if (isVercelMode() && cache.stale) triggerBackgroundRefresh();
    return cache;
  }

  if (!isVercelMode()) {
    if (inflight) return inflight;
    inflight = (async () => {
      try {
        const scan = await runScan();
        cache = { scan, fetchedAt: Date.now(), stale: false, refreshing: false, error: null };
        console.log(`[scan] live OK - TVL $${Math.round(scan.stats.tvl_usd).toLocaleString()} · block ${scan.block_number} · ${scan.pairs.length} pairs`);
      } catch (err) {
        console.error(`[scan] live scan failed: ${err.message}`);
        if (!cache) {
          await loadFallbackIntoCache();
          cache.error = err.message;
        } else {
          cache = { ...cache, stale: true, refreshing: false, error: err.message };
        }
      } finally {
        inflight = null;
      }
      return cache;
    })();
    return inflight;
  }

  // --- Vercel mode: serve immediately, refresh in background. ---
  if (!cache) await loadFallbackIntoCache();
  cache = { ...cache, refreshing: true };
  triggerBackgroundRefresh();
  return cache;
}

/** Warm the cache (local server start-up only). */
export function warmCache() {
  return getScan();
}

function send(res, status, body, type = "text/html; charset=utf-8") {
  res.writeHead(status, { "content-type": type });
  res.end(body);
}

export async function handleRequest(req, res) {
  try {
    const url = new URL(req.url, "http://localhost");
    if (url.pathname === "/style.css") {
      const css = await readFile(STYLE_PATH, "utf8");
      return send(res, 200, css, "text/css; charset=utf-8");
    }
    if (url.pathname === "/health") {
      const c = cache;
      return send(res, 200, JSON.stringify({ ok: true, cached: !!c, stale: c?.stale ?? null, refreshing: c?.refreshing ?? null, block: c?.scan?.block_number ?? null, generated_at_utc: c?.scan?.generated_at_utc ?? null }), "application/json");
    }
    if (url.pathname === "/api/scan") {
      const c = await getScan();
      return send(res, 200, JSON.stringify({ stale: c.stale, refreshing: c.refreshing, error: c.error, scan: c.scan }), "application/json");
    }
    if (url.pathname === "/" || url.pathname === "/tokens" || url.pathname === "/analytics") {
      const c = await getScan();
      const opts = { stale: c.stale, refreshing: c.refreshing, error: c.error, scan: c.scan };
      const html =
        url.pathname === "/tokens" ? renderTokens(c.scan, opts)
        : url.pathname === "/analytics" ? renderAnalytics(c.scan, opts)
        : renderOverview(c.scan, opts);
      return send(res, 200, html);
    }
    return send(res, 404, "Not found", "text/plain; charset=utf-8");
  } catch (err) {
    console.error("[server] request failed:", err);
    if (!res.headersSent) res.writeHead(500, { "content-type": "text/plain; charset=utf-8" });
    return res.end("Internal error - data source unreachable. Try again in a minute.");
  }
}
