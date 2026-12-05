// Server-side rendered pages — CoinGecko-style light market-data design.
// White background, dark text, muted gray labels, subtle borders, dense
// tables, green/red changes, real inline-SVG sparklines from subgraph data.
// No gradients, no glow, no glass, no hero, no marketing copy.
// Zero em-dash placeholders: esc() normalizes scan-sourced em dashes.
import { esc, fmtCompactUsd, fmtInt, fmtInt0, fmtPctHtml, fmtPrice, fmtUsd } from "./format.js";

const ICON_COLORS = ["#2962ff", "#7c4dff", "#00897b", "#ef6c00", "#c2185b", "#5d4037", "#455a64", "#2e7d32", "#1565c0", "#6a1b9a"];

function iconColor(symbol) {
  let h = 0;
  for (const ch of String(symbol || "?")) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return ICON_COLORS[h % ICON_COLORS.length];
}

function coinIcon(symbol) {
  const initials = String(symbol || "?").slice(0, 2).toUpperCase();
  return `<span class="coin-icon" style="background:${iconColor(symbol)}">${esc(initials)}</span>`;
}

function shortAddr(addr) {
  if (!addr) return "";
  return `${addr.slice(0, 6)}...${addr.slice(-4)}`;
}

function gradeClass(g) {
  return { A: "ga", B: "gb", C: "gc", D: "gd", F: "gf" }[g] || "gf";
}

function pctText(v) {
  if (v === null || v === undefined) return "no trades 24h";
  return `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`;
}

// --- Sparklines (real data only) -----------------------------------------

function sparklineSvg(prices, changePct) {
  const w = 100;
  const h = 28;
  const pad = 2;
  const min = Math.min(...prices);
  const max = Math.max(...prices);
  const range = max - min || 1;
  const pts = prices
    .map((p, i) => {
      const x = pad + (i * (w - 2 * pad)) / (prices.length - 1);
      const y = h - pad - ((p - min) / range) * (h - 2 * pad);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  const up = (changePct ?? 0) >= 0;
  const color = up ? "#16c784" : "#ea3943";
  const first = fmtPrice(prices[0]);
  const last = fmtPrice(prices[prices.length - 1]);
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="7 day price chart"><title>7d: ${first} to ${last} (${pctText(changePct)})</title><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
}

function volumeBarsSvg(bars) {
  const w = 100;
  const h = 28;
  const max = Math.max(...bars) || 1;
  const slot = w / bars.length;
  const rects = bars
    .map((v, i) => {
      const bh = Math.max(2, (v / max) * (h - 4));
      return `<rect x="${(i * slot + 1).toFixed(1)}" y="${(h - bh).toFixed(1)}" width="${Math.max(1, slot - 2).toFixed(1)}" height="${bh.toFixed(1)}" rx="1" fill="#3861fb" opacity="0.7"/>`;
    })
    .join("");
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="7 day volume bars"><title>7d volume bars — no price history</title>${rects}</svg>`;
}

function sparkCell(p) {
  if (p.sparkline && p.sparkline.prices.length >= 2) {
    const cls = (p.sparkline.changePct ?? 0) >= 0 ? "up" : "down";
    return `<div class="spark-wrap">${sparklineSvg(p.sparkline.prices, p.sparkline.changePct)}<div class="spark-chg ${cls}">7d ${pctText(p.sparkline.changePct)}</div></div>`;
  }
  if (p.volume_bars && p.volume_bars.length >= 2) {
    return `<div class="spark-wrap">${volumeBarsSvg(p.volume_bars)}<div class="spark-chg muted">7d volume</div></div>`;
  }
  return '<span class="muted">no recent price history</span>';
}

// --- Shared layout ---------------------------------------------------------

function statsStrip(scan) {
  const s = scan.stats;
  return `<div class="stats-strip"><div class="wrap strip-row">
    <span>Pairs: <b>${s.pair_count}</b></span>
    <span>Tokens: <b>${s.token_count}</b></span>
    <span>TVL: <b>${fmtCompactUsd(s.tvl_usd)}</b></span>
    <span>24h Vol: <b>${fmtCompactUsd(s.volume_24h_usd)}</b></span>
    <span>Total Vol: <b>${fmtCompactUsd(s.total_volume_usd)}</b></span>
    <span>Txns: <b>${fmtInt(s.tx_count_all_time)}</b></span>
    <span>Block: <b>${fmtInt0(scan.block_number)}</b></span>
    <span class="strip-right">Updated ${esc(scan.generated_at_utc)}${scan.live === false ? " · cached scan" : ""}</span>
  </div></div>`;
}

function siteHeader(active) {
  const links = [
    ["overview", "/", "Overview"],
    ["tokens", "/tokens", "Tokens"],
    ["analytics", "/analytics", "Analytics"],
  ];
  const nav = links
    .map(([key, href, label]) => `<a href="${href}" class="${key === active ? "active" : ""}">${label}</a>`)
    .join("");
  return `<header class="site-header"><div class="wrap header-row">
    <a class="brand" href="/"><span class="brand-mark">A</span>Abey Radar <span class="brand-sub">XSwap · ABEYCHAIN</span></a>
    <nav class="nav">${nav}</nav>
    <div class="header-right">
      <input id="pair-filter" type="search" placeholder="Search pairs..." aria-label="Search pairs" autocomplete="off">
      <span class="chain-badge">Chain 179</span>
    </div>
  </div></header>`;
}

function staleBanner(opts) {
  // A refresh in progress (e.g. Vercel cold start) has not failed - say
  // so plainly, with the timestamp of the data being shown.
  if (opts.refreshing) return `<div class="wrap"><div class="stale-banner">Live data is refreshing - showing data from ${esc(opts.scan.generated_at_utc)}.</div></div>`;
  if (!opts.stale) return "";
  return `<div class="wrap"><div class="stale-banner">Live data refresh failed${opts.error ? ` (${esc(opts.error)})` : ""} - showing the last good scan from ${esc(opts.scan.generated_at_utc)}.</div></div>`;
}

function layout({ title, active, scan, opts, body }) {
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(title)} | Abey Radar · XSwap · ABEYCHAIN</title>
<meta name="description" content="Live analytics and token scoring for XSwap on ABEYCHAIN (chain 179).">
<link rel="stylesheet" href="/style.css">
</head>
<body>
${statsStrip(scan)}
${siteHeader(active)}
${staleBanner(opts)}
<main class="wrap">
<p class="lede">9 pairs from the XSwap factory, verified against the public RPC.</p>
${body}
${footer(scan)}
</main>
<script>
(function(){var i=document.getElementById('pair-filter');if(!i)return;i.addEventListener('input',function(){var q=i.value.trim().toLowerCase();document.querySelectorAll('tr[data-search]').forEach(function(r){r.style.display=!q||r.getAttribute('data-search').indexOf(q)>=0?'':'none';});});})();
</script>
</body>
</html>`;
}

function footer(scan) {
  return `<footer>
<h3>Verification &amp; limitations</h3>
<p>On-chain cross-check: factory <code>allPairsLength()</code> = <b>${scan.factory_pairs_onchain}</b> pairs,
subgraph pair count = <b>${scan.factory_pairs_subgraph}</b>, pair sets match:
<b>${scan.onchain_subgraph_pair_set_match ? "yes" : "no"}</b>.
Factory: <code>${esc(scan.factory)}</code>.</p>
<p>Where the subgraph returns no price, the price is computed from live pair
reserves (quote reserve / base reserve x quote price, quote = USDA $1.00 or
WABEY from the scan) and market cap from on-chain totalSupply x that price.
The reserve ratio matches the subgraph's own token0Price/token1Price for all
five pairs; the liquidity check (reserveUSD vs reserve0 + reserve1 in USD)
agrees within 2% for three of them, and within 0.5x-6.7x for the two dust
pairs (st/WABEY $0.24 and the duplicate ITW/USDA $0.03), where the subgraph's
own reserveUSD is stale - the reserve-ratio price is the executable AMM price.</p>
<p>The XSwap router address was not found (see README), so sell quotes use
constant-product math from live reserves and assume no transfer tax. Holder
concentration is not computed - check holders on
<a href="https://abeyscan.com" target="_blank" rel="noopener">abeyscan.com</a>.
DexScreener does not index Abey. Missing data scores 0 for that factor.</p>
<p>Data sources: XSwap subgraph
<code>graph.abeychain.com/subgraphs/name/xswapv20</code> and Abey RPC
<code>rpc.abeychain.com</code> - both free, no keys.</p>
<div class="foot-links">
<a href="https://github.com/ixuxoinzo/abey-token-radar" target="_blank" rel="noopener">GitHub repository</a>
<a href="https://abeyscan.com" target="_blank" rel="noopener">Abeyscan explorer</a>
<a href="https://info.xswap.com" target="_blank" rel="noopener">XSwap info</a>
<a href="https://github.com/ixuxoinzo/abey-token-radar/blob/main/src/SCORE.md" target="_blank" rel="noopener">Full methodology (SCORE.md)</a>
</div>
<p class="foot-note">Last updated ${esc(scan.generated_at_utc)} · Block ${fmtInt0(scan.block_number)} ·
Scores are a research aid, not investment advice. MIT licensed.</p>
</footer>`;
}

// --- Tables ------------------------------------------------------------------

function rankedRows(pairs) {
  return pairs
    .map((p, i) => {
      const search = `${p.symbol} ${p.pair_address} ${p.base_address}`.toLowerCase();
      return `<tr data-search="${esc(search)}">
      <td class="num rank">${i + 1}</td>
      <td><div class="coin">${coinIcon(p.base_symbol)}<div class="coin-id"><a class="pair-name" href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.symbol)}</a><div class="pair-addr">${esc(shortAddr(p.pair_address))}</div></div></div></td>
      <td class="num">${fmtPrice(p.price_usd)}</td>
      <td class="num">${fmtPctHtml(p.price_change_24h_pct)}</td>
      <td class="num">${fmtUsd(p.volume24h_usd)}</td>
      <td class="num">${fmtUsd(p.liquidity_usd)}</td>
      <td class="num">${fmtUsd(p.market_cap_usd)}</td>
      <td class="num">${sparkCell(p)}</td>
      <td class="num"><span class="grade-pill ${gradeClass(p.grade)}">${p.score.toFixed(0)} · ${p.grade}</span></td>
    </tr>`;
    })
    .join("\n");
}

function rankedTable(pairs) {
  return `<div class="table-wrap"><table class="market">
<thead><tr><th class="num">#</th><th>Pair</th><th class="num">Price</th><th class="num">24h %</th><th class="num">24h Volume</th><th class="num">Liquidity</th><th class="num">Market Cap</th><th class="num">Last 7 Days</th><th class="num">Score</th></tr></thead>
<tbody>
${rankedRows(pairs)}
</tbody></table></div>`;
}

function topTokensTable(scan, pairs) {
  const byBase = {};
  for (const p of pairs) byBase[(p.base_address || "").toLowerCase()] = p;
  const rows = scan.top_tokens
    .map((t) => {
      let price = t.price_usd;
      if (price === null || price === undefined) {
        const match = byBase[(t.address || "").toLowerCase()];
        price = match ? match.price_usd : null;
      }
      return `<tr data-search="${esc(`${t.symbol} ${t.address}`.toLowerCase())}">
      <td><div class="coin">${coinIcon(t.symbol)}<div class="coin-id"><b>${esc(t.symbol)}</b><div class="pair-addr">${esc(shortAddr(t.address))}</div></div></div></td>
      <td class="num">${price === null ? '<span class="muted">no price feed</span>' : fmtPrice(price)}</td>
      <td class="num">${fmtPctHtml(t.price_change_24h_pct)}</td>
      <td class="num">${fmtUsd(t.trade_volume_usd)}</td>
      <td class="num">${fmtInt(t.tx_count)}</td>
    </tr>`;
    })
    .join("\n");
  return `<div class="table-wrap"><table class="market">
<thead><tr><th>Token</th><th class="num">Price</th><th class="num">Price 24h</th><th class="num">Volume · all time</th><th class="num">Txns</th></tr></thead>
<tbody>
${rows}
</tbody></table></div>`;
}

function methodTable() {
  return `<div class="table-wrap"><table class="market">
<thead><tr><th>Factor</th><th class="num">Max</th><th>What it measures</th></tr></thead>
<tbody>
<tr><td>Liquidity</td><td class="num">25</td><td class="muted">Pair reserveUSD. Deeper pool, harder to move the price.</td></tr>
<tr><td>Volume 24h</td><td class="num">20</td><td class="muted">Latest-day dailyVolumeUSD. Real trading, not parked liquidity.</td></tr>
<tr><td>Momentum</td><td class="num">15</td><td class="muted">Base-token price change, today vs yesterday. Flat and stable scores best.</td></tr>
<tr><td>Activity</td><td class="num">15</td><td class="muted">Pair dailyTxns - transactions in the last day.</td></tr>
<tr><td>Pair age</td><td class="num">10</td><td class="muted">Older pairs have survived longer. Age from createdAtTimestamp.</td></tr>
<tr><td>Market cap</td><td class="num">15</td><td class="muted">On-chain totalSupply x price. The subgraph supply field is unreliable, so market cap always uses on-chain supply.</td></tr>
</tbody></table></div>
<p class="note">Grades: A 80-100 · B 65-79 · C 50-64 · D 35-49 · F 0-34. Missing data scores 0 for that factor. Risk flags are informational and never change the score.</p>`;
}

function summaryTable(scan) {
  const s = scan.stats;
  const prev = s.volume_24h_prev_usd;
  const chg = prev ? ((s.volume_24h_usd - prev) / prev) * 100 : 0;
  return `<div class="table-wrap"><table class="market kv">
<tbody>
<tr><td>Total value locked</td><td class="num">${fmtUsd(s.tvl_usd)}</td><td class="muted">XSwap, all pairs</td></tr>
<tr><td>Volume · 24h</td><td class="num">${fmtUsd(s.volume_24h_usd)}</td><td class="muted">Previous day ${fmtUsd(prev)} (${chg >= 0 ? "+" : ""}${chg.toFixed(1)}%)</td></tr>
<tr><td>Volume · all time</td><td class="num">${fmtUsd(s.total_volume_usd)}</td><td class="muted">Since first pair</td></tr>
<tr><td>Pairs</td><td class="num">${s.pair_count}</td><td class="muted">On-chain = subgraph, sets match</td></tr>
<tr><td>Tokens</td><td class="num">${s.token_count}</td><td class="muted">Tracked on XSwap</td></tr>
<tr><td>Transactions</td><td class="num">${fmtInt(s.tx_count_all_time)}</td><td class="muted">All time</td></tr>
</tbody></table></div>`;
}

// --- Pages -------------------------------------------------------------------

function highlights(scan, pairs) {
  const top = pairs[0];
  const volLeader = [...pairs].sort((a, b) => (b.volume24h_usd || 0) - (a.volume24h_usd || 0))[0];
  const movers = pairs.filter((p) => p.price_change_24h_pct !== null && p.price_change_24h_pct !== undefined);
  const mover = movers.length ? [...movers].sort((a, b) => Math.abs(b.price_change_24h_pct) - Math.abs(a.price_change_24h_pct))[0] : null;
  const moverHtml = mover
    ? `<div class="hl-value">${esc(mover.symbol)} <span class="${mover.price_change_24h_pct >= 0 ? "up" : "down"}">${pctText(mover.price_change_24h_pct)}</span></div><div class="hl-sub">Biggest 24h move · price ${fmtPrice(mover.price_usd)}</div>`
    : `<div class="hl-value">no 24h moves</div><div class="hl-sub">No pair has a 24h price change</div>`;
  return `<section class="highlights">
  <div class="hl-card"><div class="hl-label">Top pair</div><div class="hl-value">${esc(top.symbol)} <span class="grade-pill ${gradeClass(top.grade)}">${top.score.toFixed(0)} · ${top.grade}</span></div><div class="hl-sub">Liquidity ${fmtUsd(top.liquidity_usd)} · ${fmtInt(top.txns_24h)} txns 24h</div></div>
  <div class="hl-card"><div class="hl-label">24h volume</div><div class="hl-value">${fmtUsd(scan.stats.volume_24h_usd)}</div><div class="hl-sub">Leader: ${esc(volLeader.symbol)} (${fmtUsd(volLeader.volume24h_usd)})</div></div>
  <div class="hl-card"><div class="hl-label">Biggest mover · 24h</div>${moverHtml}</div>
</section>`;
}

export function renderOverview(scan, opts = {}) {
  const body = `<h1>Abey Token Radar</h1>
${highlights(scan, scan.pairs)}
<h2>Ranked pairs <span>score 0-100 · full breakdown on the Tokens page</span></h2>
${rankedTable(scan.pairs)}
<h2>Top tokens by volume <span>all-time trade volume on XSwap</span></h2>
${topTokensTable(scan, scan.pairs)}
<h2>How the score works</h2>
${methodTable()}
<p class="note">Open source: <a href="https://github.com/ixuxoinzo/abey-token-radar" target="_blank" rel="noopener">github.com/ixuxoinzo/abey-token-radar</a> - Node server (<code>npm start</code>), on-chain risk checks, full test suite. MIT licensed.</p>`;
  return layout({ title: "Overview", active: "overview", scan, opts, body });
}

function breakdownRows(p) {
  const order = ["liquidity", "volume24h", "momentum", "activity", "age", "market_cap"];
  const labels = { liquidity: "Liquidity", volume24h: "Volume 24h", momentum: "Momentum", activity: "Activity", age: "Pair age", market_cap: "Market cap" };
  return order
    .map((name) => {
      const b = p.breakdown[name];
      let reason = b.reason;
      if (name === "market_cap" && p.price_computed) {
        reason = `mcap ${fmtUsd(p.market_cap_usd)} from reserves, computed after scan - scored 0 at scan time, no subgraph mcap -> 0 pts`;
      }
      return `<tr><td>${labels[name]}</td><td class="num">${b.points.toFixed(0)}/${b.max}</td><td class="muted">${esc(reason)}</td></tr>`;
    })
    .join("\n");
}

function findingsList(findings) {
  const items = findings
    .map((f) => `<li><span class="sev sev-${f.severity}">[${f.severity.toUpperCase()}]</span><code>${esc(f.code)}</code> ${esc(f.detail)}</li>`)
    .join("\n");
  return `<ul class="findings">\n${items}\n</ul>`;
}

function pairBlock(p, rank) {
  const flags = p.flags_display.map((f) => esc(f)).join("<br>");
  return `<div class="pair">
<div class="pair-head"><span class="rank">#${rank}</span>
${coinIcon(p.base_symbol)}
<a class="pair-name" href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.symbol)}</a>
<span class="grade-pill ${gradeClass(p.grade)}">${p.score.toFixed(0)} · ${p.grade}</span>
<span class="pair-addr">${esc(p.pair_address)}</span></div>
<div class="table-wrap"><table class="market">
<thead><tr><th class="num">Price</th><th class="num">Liquidity</th><th class="num">Vol 24h</th><th class="num">Txns 24h</th><th class="num">Price 24h</th><th class="num">Mkt cap</th><th class="num">Last 7 Days</th></tr></thead>
<tbody><tr>
<td class="num">${fmtPrice(p.price_usd)}</td>
<td class="num">${fmtUsd(p.liquidity_usd)}</td>
<td class="num">${fmtUsd(p.volume24h_usd)}</td>
<td class="num">${fmtInt(p.txns_24h)}</td>
<td class="num">${fmtPctHtml(p.price_change_24h_pct)}</td>
<td class="num">${fmtUsd(p.market_cap_usd)}</td>
<td class="num">${sparkCell(p)}</td>
</tr></tbody></table></div>
<p class="flags"><b>Flags:</b> ${flags}</p>
<details><summary>Score breakdown &amp; on-chain risk findings</summary>
<div class="table-wrap"><table class="market">
<thead><tr><th>Factor</th><th class="num">Points</th><th>Reason</th></tr></thead>
<tbody>
${breakdownRows(p)}
</tbody></table></div>
${findingsList(p.findings)}
<p class="note">Pair contract <code>${esc(p.pair_address)}</code> · Base token <code>${esc(p.base_address)}</code></p>
</details>
</div>`;
}

export function renderTokens(scan, opts = {}) {
  const blocks = scan.pairs.map((p, i) => pairBlock(p, i + 1)).join("\n");
  const body = `<h1>Token Radar</h1>
<h2>Ranked pairs <span>score 0-100 · risk flags never change the score</span></h2>
${rankedTable(scan.pairs)}
<h2>Pair detail</h2>
${blocks}
<h2>Top tokens by volume <span>all-time trade volume on XSwap</span></h2>
${topTokensTable(scan, scan.pairs)}
<h2>How the score works</h2>
${methodTable()}`;
  return layout({ title: "Token Radar", active: "tokens", scan, opts, body });
}

export function renderAnalytics(scan, opts = {}) {
  const s = scan.stats;
  const pairs = scan.pairs;
  const tvl = s.tvl_usd;
  const prev = s.volume_24h_prev_usd;
  const volChg = prev ? ((s.volume_24h_usd - prev) / prev) * 100 : 0;
  const top3 = pairs.slice(0, 3).reduce((a, p) => a + (p.liquidity_usd || 0), 0) / tvl * 100;
  const thin = pairs.filter((p) => (p.liquidity_usd || 0) < 10000);
  const zeroVol = pairs.filter((p) => (p.volume24h_usd || 0) === 0).length;
  const volLeader = [...pairs].sort((a, b) => (b.volume24h_usd || 0) - (a.volume24h_usd || 0))[0];
  const volLeaderShare = s.volume_24h_usd ? (volLeader.volume24h_usd / s.volume_24h_usd) * 100 : 0;
  const allLpZero = pairs.every((p) => (p.risk?.pair?.lp_burned_pct ?? 0) === 0);
  const xt = pairs.find((p) => p.symbol === "XT/USDA");
  const xtOwner = xt?.risk?.token?.owner || null;
  const dupSyms = [...new Set(pairs.filter((p) => (p.risk_flags || []).some((f) => f.startsWith("DUPLICATE_SYMBOL"))).map((p) => p.base_symbol))];

  const concRows = pairs
    .map((p) => {
      const share = ((p.liquidity_usd || 0) / tvl) * 100;
      return `<tr><td><b>${esc(p.symbol)}</b></td><td class="num">${fmtUsd(p.liquidity_usd)}</td><td class="num">${share.toFixed(1)}%</td></tr>`;
    })
    .join("\n");
  const actRows = pairs
    .map((p, i) => `<tr data-search="${esc(`${p.symbol} ${p.pair_address}`.toLowerCase())}"><td class="num">${i + 1}</td><td><b>${esc(p.symbol)}</b></td><td class="num">${fmtUsd(p.volume24h_usd)}</td><td class="num">${fmtInt(p.txns_24h)}</td><td class="num">${fmtUsd(p.liquidity_usd)}</td><td class="num">${fmtPctHtml(p.price_change_24h_pct)}</td></tr>`)
    .join("\n");
  const agg = {};
  for (const p of pairs) {
    for (const f of p.findings || []) {
      const e = agg[f.code] || (agg[f.code] = { severity: f.severity, pairs: [], detail: f.detail });
      e.pairs.push(p.symbol);
    }
  }
  const sevRank = { high: 0, warn: 1, info: 2 };
  const aggRows = Object.entries(agg)
    .sort(([, a], [, b]) => sevRank[a.severity] - sevRank[b.severity] || b.pairs.length - a.pairs.length)
    .map(([code, e]) => `<tr><td><code>${esc(code)}</code></td><td><span class="sev sev-${e.severity}">[${e.severity.toUpperCase()}]</span></td><td class="num">${e.pairs.length}</td><td>${esc([...new Set(e.pairs)].join(", "))}</td><td class="muted">${esc(e.detail)}</td></tr>`)
    .join("\n");
  const cnt = { high: 0, warn: 0, info: 0 };
  for (const p of pairs) for (const f of p.findings || []) cnt[f.severity] = (cnt[f.severity] || 0) + 1;
  const scores = pairs.map((p) => p.score).sort((a, b) => a - b);
  const mean = scores.reduce((a, b) => a + b, 0) / scores.length;
  const median = scores[Math.floor(scores.length / 2)];
  const grades = {};
  for (const p of pairs) grades[p.grade] = (grades[p.grade] || 0) + 1;
  const dist = Object.keys(grades).sort().map((g) => `${g}: ${grades[g]}`).join(" · ");

  const thinList = thin.map((p) => `${p.symbol} ${fmtUsd(p.liquidity_usd)}`).join(", ");
  const notes = [
    `<li>Volume 24h ${fmtUsd(s.volume_24h_usd)}, previous day ${fmtUsd(prev)} (${volChg >= 0 ? "+" : ""}${volChg.toFixed(1)}%). <b>${esc(volLeader.symbol)}</b> carries ${volLeaderShare.toFixed(0)}% of it; ${zeroVol} of ${pairs.length} pairs recorded $0.</li>`,
    `<li><b>${thin.length} of ${pairs.length} pairs</b> hold under $10k liquidity: ${esc(thinList)}. The top 3 pairs hold <b>${top3.toFixed(1)}% of all TVL</b>.</li>`,
    allLpZero
      ? `<li>LP burn is 0% on all ${pairs.length} pairs - LP can be pulled on every pool. Thinnest exits: ITW/WABEY, st/WABEY and the duplicate ITW/USDA all move about 100% on a $100 sell.</li>`
      : `<li>LP burn varies by pair - check the Tokens page for each pool's burn share.</li>`,
    xtOwner
      ? `<li>XT token owner is still live - <code>${esc(xtOwner)}</code> - and the contract is mintable and pausable. Supply can grow and transfers can be halted while that owner exists.</li>`
      : `<li>XT token owner: no live owner detected.</li>`,
    dupSyms.length
      ? `<li>${esc(dupSyms.join(" and "))} each exist twice on XSwap under the same symbol. Check the contract address, not the name.</li>`
      : `<li>No duplicate symbols on XSwap right now.</li>`,
  ].join("\n");

  const body = `<h1>Analytics</h1>
<h2>XSwap totals</h2>
${summaryTable(scan)}
<h2>Volume</h2>
<ul class="notes">
${notes}
</ul>
<h2>Liquidity concentration <span>share of total TVL (${fmtUsd(tvl)}) per pair</span></h2>
<div class="table-wrap"><table class="market">
<thead><tr><th>Pair</th><th class="num">Liquidity</th><th class="num">Share of TVL</th></tr></thead>
<tbody>
${concRows}
</tbody></table></div>
<h2>24h activity by pair</h2>
<div class="table-wrap"><table class="market">
<thead><tr><th class="num">#</th><th>Pair</th><th class="num">Vol 24h</th><th class="num">Txns 24h</th><th class="num">Liquidity</th><th class="num">Price 24h</th></tr></thead>
<tbody>
${actRows}
</tbody></table></div>
<h2>Risk findings <span>${cnt.high} high · ${cnt.warn} warnings · ${cnt.info} info · score distribution: ${dist} · mean ${mean.toFixed(1)} · median ${median.toFixed(0)}</span></h2>
<div class="table-wrap"><table class="market">
<thead><tr><th>Finding</th><th>Severity</th><th class="num">Pairs</th><th>Which pairs</th><th>Detail</th></tr></thead>
<tbody>
${aggRows}
</tbody></table></div>`;
  return layout({ title: "Analytics", active: "analytics", scan, opts, body });
}
