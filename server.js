// Abey Token Radar — local Node.js server.
// Thin wrapper: all request handling lives in lib/handler.js, which is
// shared with the Vercel Serverless Function (api/index.js) so local and
// deployed behavior stay identical. Zero dependencies.
import http from "node:http";
import { fileURLToPath } from "node:url";
import { handleRequest, warmCache } from "./lib/handler.js";

const PORT = Number(process.env.PORT || 3000);
const HOST = process.env.HOST || "0.0.0.0";

// Vercel bundles server.js as the function entrypoint (server.mjs) and
// requires its default export to be a function or a server: without one
// every request fails with "Invalid export found in module server.mjs"
// (FUNCTION_INVOCATION_FAILED). Export the request handler itself so the
// entrypoint is valid; api/index.js exports the same handler.
export default handleRequest;

export function createServer() {
  return http.createServer((req, res) => {
    handleRequest(req, res).catch((err) => {
      console.error("[server] request failed:", err);
      try {
        if (!res.headersSent) res.writeHead(500, { "content-type": "text/plain; charset=utf-8" });
        res.end("Internal error - data source unreachable. Try again in a minute.");
      } catch { /* response already gone */ }
    });
  });
}

const isMain = process.argv[1] === fileURLToPath(import.meta.url);
if (isMain && !process.env.VERCEL) {
  const server = createServer();
  server.listen(PORT, HOST, () => {
    console.log(`Abey Radar listening on http://${HOST}:${PORT} (PORT=${PORT})`);
    // Warm the cache in the background so the first visitor is fast.
    warmCache().catch((err) => console.error("[scan] warm-up failed:", err.message));
  });
}
