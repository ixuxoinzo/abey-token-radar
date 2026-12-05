// Vercel Serverless Function entrypoint.
// Reuses the exact same zero-dependency request handler as the local
// server (lib/handler.js) — same routes, same pages, same data.
// Vercel's Node runtime calls this with standard Node req/res objects.
// The handler runs in Vercel mode (process.env.VERCEL === "1"): it never
// awaits a live scan before responding, so the 10s Hobby function limit
// is never hit — a cold start serves the bundled disk scan immediately
// (with a truthful timestamp) and refreshes in the background.
import { handleRequest } from "../lib/handler.js";

export default function handler(req, res) {
  return handleRequest(req, res).catch((err) => {
    console.error("[vercel] handler failed:", err);
    try {
      if (!res.headersSent) res.writeHead(500, { "content-type": "text/plain; charset=utf-8" });
      res.end("Internal error - data source unreachable. Try again in a minute.");
    } catch { /* response already gone */ }
  });
}
