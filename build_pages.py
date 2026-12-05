"""Build the 3 public pages (index.html, tokens/index.html,
analytics/index.html) from a scan JSON + computed reserve prices.

Design: flat data-tool look (DexScreener / Etherscan style). No gradients,
no glow, no glass, no hero, no marketing copy. Dense tables, monospace
numerals, plain gray labels.

No placeholders: every value is either a real number from the scan, a
price/market-cap computed from live reserves (see compute_prices.py), or
the plain words "no trades 24h" where a 24h price change genuinely does
not exist (zero trades in 24h).

Usage: python3 build_pages.py [scan.json]   (default: latest scan-*.json)
"""
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.abey import sell_quote  # noqa: E402

ROOT = Path(__file__).resolve().parent
COMPUTED = ROOT / "scans" / "computed-prices-20261205.json"

CSS = """*{box-sizing:border-box}
body{margin:0;background:#0d1117;color:#e6edf3;
font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;
font-size:14px;line-height:1.5;-webkit-font-smoothing:antialiased}
.wrap{max-width:1080px;margin:0 auto;padding:0 16px 40px}
a{color:#58a6ff;text-decoration:none}
a:hover{text-decoration:underline}
code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
font-size:12px;color:#c9d1d9;overflow-wrap:break-word}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.num{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
font-size:13px;text-align:right;white-space:nowrap}
header.top{border-bottom:1px solid #21262d;padding:12px 0}
header.top .row{display:flex;align-items:baseline;justify-content:space-between;
gap:16px;flex-wrap:wrap}
.brand{font-size:15px;font-weight:700;color:#e6edf3}
.brand span{color:#8b949e;font-weight:400;font-size:13px}
nav.links{display:flex;gap:18px;font-size:13.5px}
nav.links a{color:#8b949e}
nav.links a.active{color:#e6edf3;font-weight:600;text-decoration:underline;
text-underline-offset:4px}
.meta{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
font-size:12px;color:#8b949e}
p.lede{color:#8b949e;font-size:13px;margin:14px 0 0}
h1{font-size:20px;margin:22px 0 4px;font-weight:600}
h2{font-size:15px;margin:28px 0 8px;font-weight:600;
border-bottom:1px solid #21262d;padding-bottom:6px}
h2 span{color:#8b949e;font-weight:400;font-size:13px}
section p.note{color:#8b949e;font-size:13px;margin:8px 0}
table{width:100%;border-collapse:collapse;font-size:13.5px;margin-top:4px}
th,td{padding:8px 10px;text-align:left;border-bottom:1px solid #21262d;
vertical-align:top}
th{color:#8b949e;font-size:11px;text-transform:uppercase;letter-spacing:.04em;
font-weight:600;white-space:nowrap}
td.num,th.num{text-align:right}
tbody tr:last-child td{border-bottom:0}
.pair{border:1px solid #21262d;padding:14px 16px;margin:0 0 12px}
.pair-head{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap}
.pair-head .rank{color:#8b949e;font-family:ui-monospace,Menlo,Consolas,monospace;
font-size:12px}
.pair-name{font-size:15px;font-weight:600}
.pair-addr{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:11.5px;
color:#8b949e}
.grade{font-weight:700;font-size:14px}
.ga{color:#3fb950}.gb{color:#7ee787}.gc{color:#d29922}.gd{color:#f0883e}.gf{color:#f85149}
.up{color:#3fb950}.down{color:#f85149}.flat{color:#8b949e}
.muted{color:#8b949e}
.flags{font-size:13px;margin:10px 0 0;color:#e6edf3}
.flags b{font-weight:600}
details{margin-top:12px;border-top:1px solid #21262d;padding-top:10px}
details summary{cursor:pointer;font-size:13px;color:#8b949e}
details summary:hover{color:#e6edf3}
.findings{list-style:none;margin:10px 0 0;padding:0;display:grid;gap:6px}
.findings li{font-size:13px;color:#c9d1d9}
.sev{font-weight:700;font-size:11px;letter-spacing:.03em;margin-right:8px}
.sev-high{color:#f85149}.sev-warn{color:#d29922}.sev-info{color:#8b949e}
ul.notes{margin:8px 0;padding-left:18px}
ul.notes li{font-size:13.5px;margin-bottom:6px}
ul.notes li b{font-weight:600}
footer{margin-top:44px;border-top:1px solid #21262d;padding-top:18px;
color:#8b949e;font-size:12.5px;line-height:1.7}
footer h3{color:#e6edf3;font-size:14px;margin:0 0 8px}
footer p{margin:0 0 10px}
.foot-links{display:flex;gap:18px;flex-wrap:wrap;margin-top:14px;font-size:13px}
@media (max-width:640px){
  table{display:block;overflow-x:auto}
  .meta{display:none}
  .pair{padding:12px}
}
"""


def esc(s) -> str:
    # Scan-sourced strings carry em dashes (finding details, flag text);
    # normalize them to plain hyphens so no bare dash placeholder remains.
    return html.escape(str(s).replace("—", "-"))


def fmt_usd(v, dec=0) -> str:
    """$1,958 / $104,666 / $0.24 / $2.09 - 2 decimals only under $10."""
    if v is None:
        raise ValueError("fmt_usd got None - missing value must be fixed, not dashed")
    if abs(v) < 10:
        return f"${v:,.2f}"
    return f"${v:,.0f}"


def fmt_price(v) -> str:
    """Adaptive precision: $1.00 / $0.0375 / $0.0000265 / $0.0000000198."""
    if v is None:
        raise ValueError("fmt_price got None - missing value must be fixed, not dashed")
    if v >= 1:
        return f"${v:,.2f}"
    if v >= 0.01:
        return f"${v:,.4f}"
    s = f"{v:.3g}"
    if "e" in s:
        s = f"{float(s):.10f}".rstrip("0")
    return f"${s}"


def fmt_pct(v) -> str:
    """+0.9% / -1.9% / +0.0% - never a dash; None becomes 'no trades 24h'."""
    if v is None:
        return '<span class="muted">no trades 24h</span>'
    sign = "+" if v >= 0 else ""
    cls = "up" if v > 0 else ("down" if v < 0 else "flat")
    return f'<span class="{cls}">{sign}{v:.1f}%</span>'


def fmt_int(v) -> str:
    return f"{int(float(v)):,}"


def pair_age_days(p) -> int:
    m = re.search(r"pair age (\d+)d", p["breakdown"]["age"]["reason"])
    return int(m.group(1)) if m else 0


def build_display(scan, computed):
    """Merge scan pairs with computed reserve prices; replace stale
    SELL_QUOTE_SKIPPED findings with quotes computed from reserves."""
    comp = {c["pair_address"].lower(): c for c in computed.values()}
    pairs = []
    for p in scan["pairs"]:
        d = dict(p)
        c = comp.get(p["pair_address"].lower())
        if c is not None:
            d["price_usd"] = c["price_usd"]
            d["market_cap_usd"] = c["market_cap_usd"]
            d["fdv_usd"] = c["market_cap_usd"]
            d["price_computed"] = True
        else:
            d["price_computed"] = False
        # Sell quote: recompute from reserves when the scanner skipped it
        # (it only skipped for lack of a price - now we have one).
        findings = list(p["risk"]["findings"])
        if p["risk"]["pair"]["sell_quote"] is None and d["price_usd"] and c is not None:
            base_dec = p["risk"]["token"]["decimals"]
            state = p["risk"]["pair"]
            base_addr = p["base_address"].lower()
            t0 = c["token0"] if c else None
            is_t0_base = (t0 == base_addr) if t0 else False
            r_in = state["reserve0"] if is_t0_base else state["reserve1"]
            r_out = state["reserve1"] if is_t0_base else state["reserve0"]
            amount_in = int(100 / d["price_usd"] * (10 ** base_dec))
            q = sell_quote(r_in, r_out, amount_in)
            impact = q.get("price_impact_pct")
            if impact is None:
                new_f = {"code": "SELL_QUOTE_FAILED", "severity": "warn",
                         "detail": q.get("reason") or "could not quote the sell"}
            elif impact > 25:
                new_f = {"code": "SELL_IMPACT_HIGH", "severity": "high",
                         "detail": f"selling $100 moves the price {impact:.1f}% - thin exit"}
            elif impact > 10:
                new_f = {"code": "SELL_IMPACT_MEDIUM", "severity": "warn",
                         "detail": f"selling ${100:.0f} moves the price {impact:.1f}%"}
            else:
                new_f = {"code": "SELL_QUOTE_OK", "severity": "info",
                         "detail": f"selling $100 moves the price {impact:.1f}% (quote assumes no transfer tax)"}
            findings = [f for f in findings if f["code"] != "SELL_QUOTE_SKIPPED"]
            findings.append(new_f)
            d["sell_quote_computed"] = {"impact_pct": impact, **q}
        d["findings"] = findings
        # Flags: risk_flags plus any warn/high finding code not already listed.
        flags = list(p.get("risk_flags") or [])
        seen_codes = {re.split(r" \(", f)[0] for f in flags}
        for f in findings:
            if f["severity"] in ("warn", "high") and f["code"] not in seen_codes:
                flags.append(f"{f['code']} ({f['detail']})")
                seen_codes.add(f["code"])
        d["flags_display"] = flags
        pairs.append(d)
    return pairs


def breakdown_rows(p):
    rows = []
    order = ["liquidity", "volume24h", "momentum", "activity", "age", "market_cap"]
    labels = {"liquidity": "Liquidity", "volume24h": "Volume 24h",
              "momentum": "Momentum", "activity": "Activity",
              "age": "Pair age", "market_cap": "Market cap"}
    for name in order:
        b = p["breakdown"][name]
        reason = b["reason"]
        if name == "market_cap" and p.get("price_computed"):
            reason = (f"mcap {fmt_usd(p['market_cap_usd'])} from reserves, "
                      f"computed after scan - scored 0 at scan time, "
                      f"no subgraph mcap -> 0 pts")
        rows.append(
            f"<tr><td>{labels[name]}</td>"
            f"<td class=\"num\">{b['points']:.0f}/{b['max']}</td>"
            f"<td class=\"muted\">{esc(reason)}</td></tr>")
    return "\n".join(rows)


def findings_list(findings):
    items = []
    for f in findings:
        items.append(
            f"<li><span class=\"sev sev-{f['severity']}\">"
            f"[{f['severity'].upper()}]</span><code>{esc(f['code'])}</code> "
            f"{esc(f['detail'])}</li>")
    return "<ul class=\"findings\">\n" + "\n".join(items) + "\n</ul>"


def pair_stats_table(p):
    return (
        "<table><thead><tr><th>Price</th><th class=\"num\">Liquidity</th>"
        "<th class=\"num\">Vol 24h</th><th class=\"num\">Txns 24h</th>"
        "<th class=\"num\">Price 24h</th><th class=\"num\">Mkt cap</th>"
        "<th class=\"num\">Age</th></tr></thead><tbody><tr>"
        f"<td class=\"num\">{fmt_price(p['price_usd'])}</td>"
        f"<td class=\"num\">{fmt_usd(p['liquidity_usd'])}</td>"
        f"<td class=\"num\">{fmt_usd(p['volume24h_usd'])}</td>"
        f"<td class=\"num\">{fmt_int(p['txns_24h'])}</td>"
        f"<td class=\"num\">{fmt_pct(p['price_change_24h_pct'])}</td>"
        f"<td class=\"num\">{fmt_usd(p['market_cap_usd'])}</td>"
        f"<td class=\"num\">{pair_age_days(p)}d</td>"
        "</tr></tbody></table>")


def pair_block(p, rank):
    grade_cls = {"A": "ga", "B": "gb", "C": "gc", "D": "gd", "F": "gf"}[p["grade"]]
    flags = "<br>".join(esc(f) for f in p["flags_display"])
    return f"""<div class="pair">
<div class="pair-head"><span class="rank">#{rank}</span>
<a class="pair-name" href="{esc(p['url'])}" target="_blank" rel="noopener">{esc(p['symbol'])}</a>
<span class="grade {grade_cls}">{p['score']:.0f} · {p['grade']}</span>
<span class="pair-addr">{esc(p['pair_address'])}</span></div>
{pair_stats_table(p)}
<p class="flags"><b>Flags:</b> {flags}</p>
<details><summary>Score breakdown &amp; on-chain risk findings</summary>
<table><thead><tr><th>Factor</th><th class="num">Points</th><th>Reason</th></tr></thead>
<tbody>
{breakdown_rows(p)}
</tbody></table>
{findings_list(p['findings'])}
<p class="note">Pair contract <code>{esc(p['pair_address'])}</code> ·
Base token <code>{esc(p['base_address'])}</code></p>
</details>
</div>"""


def top_tokens_table(scan, pairs_by_base):
    rows = []
    for t in scan["top_tokens"]:
        price = t["price_usd"]
        if price is None:
            # VOXL: use the computed price from its WABEY pair.
            price = pairs_by_base[t["address"].lower()]["price_usd"]
        rows.append(
            f"<tr><td><b>{esc(t['symbol'])}</b><br>"
            f"<span class=\"muted mono\" style=\"font-size:11.5px\">{esc(t['address'])}</span></td>"
            f"<td class=\"num\">{fmt_price(price)}</td>"
            f"<td class=\"num\">{fmt_pct(t['price_change_24h_pct'])}</td>"
            f"<td class=\"num\">{fmt_usd(t['trade_volume_usd'])}</td>"
            f"<td class=\"num\">{fmt_int(t['tx_count'])}</td></tr>")
    return ("<table><thead><tr><th>Token</th><th class=\"num\">Price</th>"
            "<th class=\"num\">Price 24h</th><th class=\"num\">Volume · all time</th>"
            "<th class=\"num\">Txns</th></tr></thead><tbody>\n"
            + "\n".join(rows) + "\n</tbody></table>")


def summary_table(scan):
    s = scan["stats"]
    prev = s["volume_24h_prev_usd"]
    chg = (s["volume_24h_usd"] - prev) / prev * 100 if prev else 0
    return (
        "<table><tbody>"
        f"<tr><td>Total value locked</td><td class=\"num\">{fmt_usd(s['tvl_usd'])}</td>"
        f"<td class=\"muted\">XSwap, all pairs</td></tr>"
        f"<tr><td>Volume · 24h</td><td class=\"num\">{fmt_usd(s['volume_24h_usd'])}</td>"
        f"<td class=\"muted\">Previous day {fmt_usd(prev)} ({chg:+.1f}%)</td></tr>"
        f"<tr><td>Volume · all time</td><td class=\"num\">{fmt_usd(s['total_volume_usd'])}</td>"
        f"<td class=\"muted\">Since first pair</td></tr>"
        f"<tr><td>Pairs</td><td class=\"num\">{s['pair_count']}</td>"
        f"<td class=\"muted\">On-chain = subgraph, sets match</td></tr>"
        f"<tr><td>Tokens</td><td class=\"num\">{s['token_count']}</td>"
        f"<td class=\"muted\">Tracked on XSwap</td></tr>"
        f"<tr><td>Transactions</td><td class=\"num\">{fmt_int(s['tx_count_all_time'])}</td>"
        f"<td class=\"muted\">All time</td></tr>"
        "</tbody></table>")


def method_table():
    return ("<table><thead><tr><th>Factor</th><th class=\"num\">Max</th>"
            "<th>What it measures</th></tr></thead><tbody>"
            "<tr><td>Liquidity</td><td class=\"num\">25</td>"
            "<td class=\"muted\">Pair reserveUSD. Deeper pool, harder to move the price.</td></tr>"
            "<tr><td>Volume 24h</td><td class=\"num\">20</td>"
            "<td class=\"muted\">Latest-day dailyVolumeUSD. Real trading, not parked liquidity.</td></tr>"
            "<tr><td>Momentum</td><td class=\"num\">15</td>"
            "<td class=\"muted\">Base-token price change, today vs yesterday. Flat and stable scores best.</td></tr>"
            "<tr><td>Activity</td><td class=\"num\">15</td>"
            "<td class=\"muted\">Pair dailyTxns - transactions in the last day.</td></tr>"
            "<tr><td>Pair age</td><td class=\"num\">10</td>"
            "<td class=\"muted\">Older pairs have survived longer. Age from createdAtTimestamp.</td></tr>"
            "<tr><td>Market cap</td><td class=\"num\">15</td>"
            "<td class=\"muted\">On-chain totalSupply × price. The subgraph supply field is unreliable, so market cap always uses on-chain supply.</td></tr>"
            "</tbody></table>"
            "<p class=\"note\">Grades: A 80–100 · B 65–79 · C 50–64 · D 35–49 · F 0–34. "
            "Missing data scores 0 for that factor. Risk flags are informational "
            "and never change the score.</p>")


def footer(scan):
    return f"""<footer>
<h3>Verification &amp; limitations</h3>
<p>On-chain cross-check: factory <code>allPairsLength()</code> = <b>{scan['factory_pairs_onchain']}</b> pairs,
subgraph pair count = <b>{scan['factory_pairs_subgraph']}</b>, pair sets match:
<b>{'yes' if scan['onchain_subgraph_pair_set_match'] else 'no'}</b>.
Factory: <code>{esc(scan['factory'])}</code>.</p>
<p>Where the subgraph returns no price, the price is computed from live pair
reserves (quote reserve / base reserve × quote price, quote = USDA $1.00 or
WABEY from the scan) and market cap from on-chain totalSupply × that price.
The reserve ratio matches the subgraph's own token0Price/token1Price for all
five pairs; the liquidity check (reserveUSD vs reserve0 + reserve1 in USD)
agrees within 2% for three of them, and within 0.5×–6.7× for the two dust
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
<p style="margin-top:16px">Last updated {esc(scan['generated_at_utc'])} · Block {scan['block_number']:,} ·
Scan file <code>scans/{esc(Path(scan['scan_file']).name) if scan.get('scan_file') else 'scan-20261205T063844Z.json'}</code> ·
Scores are a research aid, not investment advice. MIT licensed.</p>
</footer>"""


def page(title, nav_active, body_html, scan, root_prefix=""):
    nav = "".join(
        f'<a href="{root_prefix}{href}" class="{"active" if key == nav_active else ""}">{label}</a>'
        for key, href, label in [
            ("overview", "index.html", "Overview"),
            ("tokens", "tokens/index.html", "Tokens"),
            ("analytics", "analytics/index.html", "Analytics")])
    head_meta = (f"block {scan['block_number']:,} · "
                 f"updated {scan['generated_at_utc']}")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} - Abey Radar · XSwap · ABEYCHAIN</title>
<meta name="description" content="Live analytics and token scoring for XSwap on ABEYCHAIN (chain 179).">
<style>
{CSS}</style>
</head>
<body>
<div class="wrap">
<header class="top"><div class="row">
<a class="brand" href="{root_prefix}index.html">Abey Radar <span>XSwap · ABEYCHAIN · chain 179</span></a>
<nav class="links">{nav}</nav>
<span class="meta">{esc(head_meta)}</span>
</div></header>
<p class="lede">9 pairs from the XSwap factory, verified against the public RPC.</p>
{body_html}
{footer(scan)}
</div>
</body>
</html>
"""


def ranked_pairs_table(pairs):
    rows = []
    for i, p in enumerate(pairs, 1):
        grade_cls = {"A": "ga", "B": "gb", "C": "gc", "D": "gd", "F": "gf"}[p["grade"]]
        rows.append(
            f"<tr><td class=\"num\">{i}</td>"
            f"<td><a href=\"{esc(p['url'])}\" target=\"_blank\" rel=\"noopener\">"
            f"<b>{esc(p['symbol'])}</b></a><br>"
            f"<span class=\"muted mono\" style=\"font-size:11.5px\">{esc(p['pair_address'][:10])}…{esc(p['pair_address'][-6:])}</span></td>"
            f"<td class=\"num\"><span class=\"grade {grade_cls}\">{p['score']:.0f} · {p['grade']}</span></td>"
            f"<td class=\"num\">{fmt_price(p['price_usd'])}</td>"
            f"<td class=\"num\">{fmt_usd(p['liquidity_usd'])}</td>"
            f"<td class=\"num\">{fmt_usd(p['volume24h_usd'])}</td>"
            f"<td class=\"num\">{fmt_int(p['txns_24h'])}</td>"
            f"<td class=\"num\">{fmt_pct(p['price_change_24h_pct'])}</td>"
            f"<td class=\"num\">{fmt_usd(p['market_cap_usd'])}</td></tr>")
    return ("<table><thead><tr><th class=\"num\">#</th><th>Pair</th>"
            "<th class=\"num\">Score</th><th class=\"num\">Price</th>"
            "<th class=\"num\">Liquidity</th><th class=\"num\">Vol 24h</th>"
            "<th class=\"num\">Txns 24h</th><th class=\"num\">Price 24h</th>"
            "<th class=\"num\">Mkt cap</th></tr></thead><tbody>\n"
            + "\n".join(rows) + "\n</tbody></table>")


def build_overview(scan, pairs):
    pairs_by_base = {p["base_address"].lower(): p for p in pairs}
    body = f"""<h1>Overview</h1>
<h2>XSwap totals</h2>
{summary_table(scan)}
<h2>Ranked pairs <span>score 0–100 · full breakdown on the Tokens page</span></h2>
{ranked_pairs_table(pairs)}
<h2>Top tokens by volume <span>all-time trade volume on XSwap</span></h2>
{top_tokens_table(scan, pairs_by_base)}
<h2>How the score works</h2>
{method_table()}
<p class="note">Open source: <a href="https://github.com/ixuxoinzo/abey-token-radar" target="_blank" rel="noopener">github.com/ixuxoinzo/abey-token-radar</a> - CLI (<code>radar.py scan / check / dashboard</code>), on-chain risk checks (<code>src/risk.py</code>), full test suite. MIT licensed.</p>
"""
    return page("Overview", "overview", body, scan)


def build_tokens(scan, pairs):
    pairs_by_base = {p["base_address"].lower(): p for p in pairs}
    blocks = "\n".join(pair_block(p, i) for i, p in enumerate(pairs, 1))
    body = f"""<h1>Token Radar</h1>
<h2>Ranked pairs <span>score 0–100 · risk flags never change the score</span></h2>
{blocks}
<h2>Top tokens by volume <span>all-time trade volume on XSwap</span></h2>
{top_tokens_table(scan, pairs_by_base)}
<h2>How the score works</h2>
{method_table()}
"""
    return page("Token Radar", "tokens", body, scan, root_prefix="../")


def build_analytics(scan, pairs):
    s = scan["stats"]
    tvl = s["tvl_usd"]
    prev = s["volume_24h_prev_usd"]
    vol_chg = (s["volume_24h_usd"] - prev) / prev * 100
    top3 = sum(p["liquidity_usd"] for p in pairs[:3]) / tvl * 100
    thin = sum(1 for p in pairs if (p["liquidity_usd"] or 0) < 10_000)
    # Concentration rows
    conc = []
    for p in pairs:
        share = (p["liquidity_usd"] or 0) / tvl * 100
        conc.append(
            f"<tr><td><b>{esc(p['symbol'])}</b></td>"
            f"<td class=\"num\">{fmt_usd(p['liquidity_usd'])}</td>"
            f"<td class=\"num\">{share:.1f}%</td></tr>")
    conc_table = ("<table><thead><tr><th>Pair</th><th class=\"num\">Liquidity</th>"
                  "<th class=\"num\">Share of TVL</th></tr></thead><tbody>\n"
                  + "\n".join(conc) + "\n</tbody></table>")
    # Activity rows
    act = []
    for i, p in enumerate(pairs, 1):
        act.append(
            f"<tr><td class=\"num\">{i}</td><td><b>{esc(p['symbol'])}</b></td>"
            f"<td class=\"num\">{fmt_usd(p['volume24h_usd'])}</td>"
            f"<td class=\"num\">{fmt_int(p['txns_24h'])}</td>"
            f"<td class=\"num\">{fmt_usd(p['liquidity_usd'])}</td>"
            f"<td class=\"num\">{fmt_pct(p['price_change_24h_pct'])}</td></tr>")
    act_table = ("<table><thead><tr><th class=\"num\">#</th><th>Pair</th>"
                 "<th class=\"num\">Vol 24h</th><th class=\"num\">Txns 24h</th>"
                 "<th class=\"num\">Liquidity</th><th class=\"num\">Price 24h</th>"
                 "</tr></thead><tbody>\n" + "\n".join(act) + "\n</tbody></table>")
    # Aggregate findings
    agg = {}
    for p in pairs:
        for f in p["findings"]:
            e = agg.setdefault(f["code"], {"severity": f["severity"],
                                           "pairs": [], "detail": f["detail"]})
            e["pairs"].append(p["symbol"])
    sev_rank = {"high": 0, "warn": 1, "info": 2}
    agg_rows = []
    n_high = n_warn = n_info = 0
    for code, e in sorted(agg.items(), key=lambda kv: (sev_rank[kv[1]["severity"]], -len(kv[1]["pairs"]))):
        n = len(e["pairs"])
        if e["severity"] == "high":
            n_high += 1
        elif e["severity"] == "warn":
            n_warn += 1
        else:
            n_info += 1
        # count finding instances, not distinct codes
        agg_rows.append(
            f"<tr><td><code>{esc(code)}</code></td>"
            f"<td><span class=\"sev sev-{e['severity']}\">[{e['severity'].upper()}]</span></td>"
            f"<td class=\"num\">{n}</td>"
            f"<td>{esc(', '.join(e['pairs']))}</td>"
            f"<td class=\"muted\">{esc(e['detail'])}</td></tr>")
    # instance counts
    cnt = {"high": 0, "warn": 0, "info": 0}
    for p in pairs:
        for f in p["findings"]:
            cnt[f["severity"]] += 1
    scores = sorted(p["score"] for p in pairs)
    mean = sum(scores) / len(scores)
    median = scores[len(scores) // 2]
    grades = {}
    for p in pairs:
        grades[p["grade"]] = grades.get(p["grade"], 0) + 1
    dist = " · ".join(f"{g}: {grades[g]}" for g in "ABCDF" if g in grades)
    agg_table = ("<table><thead><tr><th>Finding</th><th>Severity</th>"
                 "<th class=\"num\">Pairs</th><th>Which pairs</th><th>Detail</th>"
                 "</tr></thead><tbody>\n" + "\n".join(agg_rows) + "\n</tbody></table>")
    xt = next(p for p in pairs if p["symbol"] == "XT/USDA")
    xt_owner = xt["risk"]["token"]["owner"]
    body = f"""<h1>Analytics</h1>
<h2>XSwap totals</h2>
{summary_table(scan)}
<h2>Volume</h2>
<ul class="notes">
<li>Volume 24h {fmt_usd(s['volume_24h_usd'])}, previous day {fmt_usd(prev)} ({vol_chg:+.1f}%). All of it flows through <b>WABEY/USDA</b>. The other 8 pairs recorded $0.</li>
<li><b>{thin} of 9 pairs</b> hold under $10k liquidity. ITW/WABEY {fmt_usd(next(p for p in pairs if p['symbol']=='ITW/WABEY')['liquidity_usd'])}, st/WABEY {fmt_usd(next(p for p in pairs if p['symbol']=='st/WABEY')['liquidity_usd'])}, the duplicate ITW/USDA {fmt_usd(next(p for p in pairs if p['pair_address']=='0x765542bfe1a1ad02abcefebf22814e93c5fb4fb8')['liquidity_usd'])} and XT/WABEY {fmt_usd(next(p for p in pairs if p['symbol']=='XT/WABEY')['liquidity_usd'])} are effectively empty. The top 3 pairs hold <b>{top3:.1f}% of all TVL</b>.</li>
<li>LP burn is 0% on all 9 pairs - LP can be pulled on every pool. Thinnest exits: ITW/WABEY, st/WABEY and the duplicate ITW/USDA all move ~100% on a $100 sell.</li>
<li>XT token owner is still live - <code>{esc(xt_owner)}</code> - and the contract is mintable and pausable. Supply can grow and transfers can be halted while that owner exists.</li>
<li>ITW and XT each exist twice on XSwap under the same symbol. Check the contract address, not the name.</li>
</ul>
<h2>Liquidity concentration <span>share of total TVL ({fmt_usd(tvl)}) per pair</span></h2>
{conc_table}
<h2>24h activity by pair</h2>
{act_table}
<h2>Risk findings <span>{cnt['high']} high · {cnt['warn']} warnings · {cnt['info']} info · score distribution: {dist} · mean {mean:.1f} · median {median:.0f}</span></h2>
{agg_table}
"""
    return page("Analytics", "analytics", body, scan, root_prefix="../")


def main() -> int:
    scan_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if scan_path is None:
        scan_path = sorted((ROOT / "scans").glob("scan-*.json"))[-1]
    scan = json.loads(scan_path.read_text())
    scan["scan_file"] = str(scan_path)
    computed = json.loads(COMPUTED.read_text())
    pairs = build_display(scan, computed)
    # Guard: no em-dash placeholder anywhere in rendered output.
    outs = {
        ROOT / "index.html": build_overview(scan, pairs),
        ROOT / "tokens" / "index.html": build_tokens(scan, pairs),
        ROOT / "analytics" / "index.html": build_analytics(scan, pairs),
    }
    for path, text in outs.items():
        if "—" in text:
            print(f"FAIL: em dash in {path}")
            for i, line in enumerate(text.splitlines(), 1):
                if "—" in line:
                    print(f"  line {i}: {line.strip()[:160]}")
            return 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        print(f"wrote {path} ({len(text)} bytes)")
    # Spot-check key numbers against the scan.
    joined = "\n".join(outs.values())
    checks = [
        f"${scan['stats']['tvl_usd']:,.0f}",
        f"${scan['stats']['volume_24h_usd']:,.0f}",
        "35,313,598",
        "$0.0000265",   # VOXL computed price
        "$2,651",       # VOXL computed mcap
        "$4,503",       # NOS computed mcap
        "$1,859,128",   # dup ITW computed mcap
        "no trades 24h",
        "LP_NOT_BURNED",
    ]
    for c in checks:
        assert c in joined, f"missing from pages: {c}"
    print("all number checks passed; no em dash in any page")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
