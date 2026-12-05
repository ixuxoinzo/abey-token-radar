"""Abey Analytics & Token Radar — CLI.

Usage:
    python3 radar.py scan [--no-risk] [--save/--no-save]
        Score every XSwap pair from live subgraph + RPC data.
    python3 radar.py check <token-address> [--no-risk]
        Full report for one token: every XSwap pair it is in, scored.
    python3 radar.py dashboard [scan.json]
        Build dashboard.html from the latest scan (or a given file).

Live data only. No mocked data, no API keys, no paid services.
If the RPC or subgraph is unreachable the command fails loudly.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.abey import AbeyError  # noqa: E402
from src.scan import SCANS_DIR, print_table, run_scan  # noqa: E402


def _latest_scan() -> Path | None:
    files = sorted(SCANS_DIR.glob("scan-*.json"))
    return files[-1] if files else None


def cmd_scan(args) -> int:
    scan = run_scan(save=not args.no_save, with_risk=not args.no_risk)
    print_table(scan)
    if scan.get("scan_file"):
        print(f"\nSaved: {scan['scan_file']}")
    return 0


def cmd_check(args) -> int:
    token = args.token.lower()
    if not token.startswith("0x") or len(token) != 42:
        print(f"not an address: {args.token}", file=sys.stderr)
        return 2
    scan = run_scan(save=False, with_risk=not args.no_risk)
    hits = [p for p in scan["pairs"] if (p.get("base_address") or "").lower() == token]
    if not hits:
        print(f"no XSwap pair found for token {args.token}")
        print(f"known tokens: {', '.join(t['symbol'] + ' ' + t['address'][:10] for t in scan['top_tokens'])}")
        return 1
    print(f"Token {hits[0]['base_symbol']} ({args.token}) — {len(hits)} pair(s) on XSwap")
    print_table({**scan, "pairs": hits})
    for p in hits:
        risk = p.get("risk") or {}
        print(f"\n--- {p['symbol']} ({p['pair_address']}) ---")
        for f in risk.get("findings", []):
            print(f"  [{f['severity'].upper()}] {f['code']}: {f['detail']}")
        bd = p["breakdown"]
        for name, b in bd.items():
            print(f"  {name}: {b['points']}/{b['max']} — {b['reason']}")
    ts = scan["generated_at_utc"].replace(":", "-").replace("T", "T")
    out = SCANS_DIR / f"check-{token[:10]}-{ts}.json"
    out.write_text(json.dumps({"token": args.token, "pairs": hits}, indent=2))
    print(f"\nSaved: {out}")
    return 0


def cmd_dashboard(args) -> int:
    from dashboard import build_dashboard

    src = Path(args.scan) if args.scan else _latest_scan()
    if src is None or not src.exists():
        print("no scan found — run `python3 radar.py scan` first", file=sys.stderr)
        return 1
    scan = json.loads(src.read_text())
    out = build_dashboard(scan)
    print(f"Dashboard built: {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Abey Analytics & Token Radar (XSwap, chain 179).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="score every XSwap pair from live data")
    p_scan.add_argument("--no-risk", action="store_true", help="skip on-chain risk checks")
    p_scan.add_argument("--no-save", action="store_true", help="do not save the scan JSON")
    p_scan.set_defaults(fn=cmd_scan)

    p_check = sub.add_parser("check", help="full report for one token address")
    p_check.add_argument("token", help="token contract address on Abey (0x...)")
    p_check.add_argument("--no-risk", action="store_true", help="skip on-chain risk checks")
    p_check.set_defaults(fn=cmd_check)

    p_dash = sub.add_parser("dashboard", help="build dashboard.html from a scan")
    p_dash.add_argument("scan", nargs="?", help="scan JSON file (default: latest in scans/)")
    p_dash.set_defaults(fn=cmd_dashboard)

    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except AbeyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
