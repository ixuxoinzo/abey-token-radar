"""Build a self-contained dashboard.html from a scan JSON.

No external JS/CSS — opens from disk (file://) or from GitHub Pages.
All numbers come from the scan file (live subgraph + RPC data);
nothing here is estimated or mocked.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _fmt_usd(value) -> str:
    if value is None:
        return "—"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "—"
    if abs(v) >= 1_000_000:
        return f"${v / 1_000_000:,.2f}M"
    if abs(v) >= 1_000:
        return f"${v:,.0f}"
    return f"${v:,.2f}"


def _fmt_pct(value) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):+.1f}%"
    except (TypeError, ValueError):
        return "—"


def _esc(value) -> str:
    return html.escape(str(value) if value is not None else "—")


def _grade_class(grade: str) -> str:
    return {"A": "grade-a", "B": "grade-b", "C": "grade-c", "D": "grade-d"}.get(grade, "grade-f")


def build_dashboard(scan: dict, out: Path | None = None) -> Path:
    out = out or (ROOT / "dashboard.html")
    stats = scan["stats"]
    pairs = scan["pairs"]
    top_tokens = scan.get("top_tokens", [])

    rows = []
    for i, p in enumerate(pairs, 1):
        bd = p["breakdown"]
        breakdown = "<br>".join(
            f"{name}: {b['points']}/{b['max']} — {_esc(b['reason'])}"
            for name, b in bd.items()
        )
        flags = "<br>".join(_esc(f) for f in p["risk_flags"]) or "—"
        risk = p.get("risk") or {}
        findings = "<br>".join(
            f"[{f['severity'].upper()}] {_esc(f['code'])}: {_esc(f['detail'])}"
            for f in risk.get("findings", [])
        ) or "—"
        rows.append(
            "<tr>"
            f"<td>{i}</td>"
            f"<td><b>{_esc(p['symbol'])}</b><br><small>{_esc(p['pair_address'])}</small></td>"
            f"<td class='{_grade_class(p['grade'])}'><b>{p['score']:.1f}</b> {p['grade']}</td>"
            f"<td>{_fmt_usd(p['liquidity_usd'])}</td>"
            f"<td>{_fmt_usd(p['volume24h_usd'])}</td>"
            f"<td>{(p.get('txns_24h') or 0):,.0f}</td>"
            f"<td>{_fmt_pct(p.get('price_change_24h_pct'))}</td>"
            f"<td>{_fmt_usd(p.get('market_cap_usd'))}</td>"
            f"<td><small>{flags}</small></td>"
            "</tr>"
            f"<tr class='detail'><td></td><td colspan='8'><small>{breakdown}<br>{findings}</small></td></tr>"
        )

    token_rows = []
    for t in top_tokens:
        token_rows.append(
            "<tr>"
            f"<td><b>{_esc(t['symbol'])}</b><br><small>{_esc(t['address'])}</small></td>"
            f"<td>{_fmt_usd(t.get('price_usd'))}</td>"
            f"<td>{_fmt_pct(t.get('price_change_24h_pct'))}</td>"
            f"<td>{_fmt_usd(t.get('trade_volume_usd'))}</td>"
            f"<td>{(t.get('tx_count') or 0)}</td>"
            "</tr>"
        )

    generated = scan["generated_at_utc"]
    block = scan["block_number"]
    match = "yes" if scan.get("onchain_subgraph_pair_set_match") else "NO — MISMATCH"
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Abey Analytics &amp; Token Radar — XSwap (chain 179)</title>
<style>
body{{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;background:#0f1115;color:#e8eaf0}}
header{{padding:28px 20px 8px;max-width:1100px;margin:auto}}
h1{{margin:0 0 4px;font-size:26px}}h2{{margin:28px 0 8px;font-size:18px}}
p.sub{{color:#9aa3b2;margin:4px 0 0}}
main{{max-width:1100px;margin:auto;padding:0 20px 40px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:20px 0}}
.card{{background:#1a1e27;border:1px solid #2a2f3a;border-radius:10px;padding:14px}}
.card b{{font-size:22px;display:block}}.card span{{color:#9aa3b2;font-size:13px}}
table{{width:100%;border-collapse:collapse;background:#1a1e27;border-radius:10px;overflow:hidden;font-size:14px}}
th,td{{padding:9px 10px;text-align:left;border-bottom:1px solid #2a2f3a;vertical-align:top}}
th{{color:#9aa3b2;font-size:12px;text-transform:uppercase;letter-spacing:.04em}}
tr.detail td{{background:#14171d;color:#b9c0cc}}
.grade-a{{color:#4ade80}}.grade-b{{color:#a3e635}}.grade-c{{color:#facc15}}.grade-d{{color:#fb923c}}.grade-f{{color:#f87171}}
small{{color:#9aa3b2}}footer{{color:#9aa3b2;font-size:13px;line-height:1.6}}
a{{color:#7dd3fc}}code{{background:#22262f;padding:1px 5px;border-radius:4px}}
</style>
</head>
<body>
<header>
<h1>Abey Analytics &amp; Token Radar</h1>
<p class="sub">XSwap DEX on ABEYCHAIN (chain 179) — live data from the XSwap subgraph
+ the public Abey RPC. Generated {generated} (block {block}).</p>
</header>
<main>
<div class="cards">
<div class="card"><b>{_fmt_usd(stats.get('tvl_usd'))}</b><span>Total value locked (XSwap)</span></div>
<div class="card"><b>{_fmt_usd(stats.get('volume_24h_usd'))}</b><span>Volume, last 24h</span></div>
<div class="card"><b>{stats.get('pair_count')}</b><span>Pairs</span></div>
<div class="card"><b>{stats.get('token_count')}</b><span>Tokens</span></div>
<div class="card"><b>{_fmt_usd(stats.get('total_volume_usd'))}</b><span>Total volume (all time)</span></div>
<div class="card"><b>{_fmt_usd(stats.get('volume_24h_prev_usd'))}</b><span>Volume, previous day</span></div>
</div>

<h2>Ranked pairs</h2>
<table>
<tr><th>#</th><th>Pair</th><th>Score</th><th>Liquidity</th><th>Vol 24h</th><th>Txns 24h</th><th>Price 24h</th><th>Mkt cap</th><th>Risk flags</th></tr>
{''.join(rows)}
</table>

<h2>Top tokens by volume</h2>
<table>
<tr><th>Token</th><th>Price</th><th>Price 24h</th><th>Volume (all time)</th><th>Txns</th></tr>
{''.join(token_rows)}
</table>

<h2>How to read this</h2>
<footer>
<p>Score 0–100, six factors: liquidity 25, volume 24h 20, momentum 15,
activity 15, pair age 10, market cap 15. Grades: A 80–100, B 65–79,
C 50–64, D 35–49, F 0–34. A missing field scores 0 for that factor —
nothing is estimated. Risk flags are informational and do not change
the score. Full methodology: <code>src/SCORE.md</code>.</p>
<p>On-chain cross-check: factory <code>allPairsLength()</code> =
{scan.get('factory_pairs_onchain')} pairs, subgraph pair count =
{scan.get('factory_pairs_subgraph')}, pair sets match: <b>{match}</b>.
Factory: <code>{_esc(scan.get('factory'))}</code>.</p>
<p>Limitations, stated plainly: the XSwap router address was not found
(see README), so sell quotes use constant-product math from live
reserves and assume no transfer tax. Holder concentration is not
computed (needs a full-history log scan); check holders on
<a href="https://abeyscan.com">abeyscan.com</a>. DexScreener does not
index Abey. The subgraph's <code>tokens.totalSupply</code> is unreliable,
so market cap uses on-chain totalSupply instead.</p>
<p>Scores are a research aid, not investment advice. Data sources:
XSwap subgraph <code>graph.abeychain.com/subgraphs/name/xswapv20</code>
and Abey RPC <code>rpc.abeychain.com</code> — both free, no keys.</p>
</footer>
</main>
</body>
</html>
"""
    out.write_text(page)
    return out


if __name__ == "__main__":
    import sys

    src = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if src is None:
        scans = sorted((ROOT / "scans").glob("scan-*.json"))
        if not scans:
            print("no scan found — run `python3 radar.py scan` first")
            raise SystemExit(1)
        src = scans[-1]
    scan = json.loads(src.read_text())
    print(f"Dashboard built: {build_dashboard(scan)}")
