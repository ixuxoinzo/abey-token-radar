"""Full scan orchestration: subgraph + on-chain RPC -> scored pairs.

Data flow (all live, no keys, no paid services):
1. XSwap subgraph: factory stats, day data, pairs, tokens,
   tokenDayDatas (2 days, for 24h momentum), pairDayDatas (latest day).
2. Abey RPC: verify the factory on-chain (allPairsLength + allPairs
   must match the subgraph pair set), then per-pair live reserves and
   per-token on-chain totalSupply/decimals.
3. Normalize -> score (src/scoring.py) -> risk (src/risk.py).
4. Save scans/<UTC-timestamp>.json; return the scan dict.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .abey import (
    WABEY,
    AbeyError,
    AbeyRPC,
    get_factory_pairs,
    get_pair_state,
    get_token_onchain,
)
from .risk import check_pair, check_token
from .scoring import score_pair
from .subgraph import (
    get_day_datas,
    get_factory,
    get_pair_day_datas,
    get_pairs,
    get_token_day_datas,
    get_tokens,
)

USDA = "0x8191ddf513efa5817d637ec53327e60e75d022e4"

ROOT = Path(__file__).resolve().parent.parent
SCANS_DIR = ROOT / "scans"


def _f(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _pick_base(token0: dict, token1: dict) -> tuple[dict, dict]:
    """The researched token is the one that is neither WABEY nor USDA.
    For the USDA/WABEY pair itself, WABEY is the base."""
    majors = {WABEY.lower(), USDA.lower()}
    if token0["id"].lower() not in majors:
        return token0, token1
    if token1["id"].lower() not in majors:
        return token1, token0
    return token1, token0  # USDA/WABEY -> WABEY base


def _price_change_24h(day_rows: list[dict]) -> float | None:
    """tokenDayDatas rows for one token, newest first. Needs 2 days."""
    if len(day_rows) < 2:
        return None
    today = _f(day_rows[0].get("priceUSD"))
    yesterday = _f(day_rows[1].get("priceUSD"))
    if today is None or yesterday is None or yesterday == 0:
        return None
    return (today - yesterday) / yesterday * 100


def run_scan(rpc: AbeyRPC | None = None, save: bool = True,
             with_risk: bool = True) -> dict:
    started = datetime.now(timezone.utc)
    rpc = rpc or AbeyRPC()

    # --- 1. Subgraph ---------------------------------------------------
    factory = get_factory()
    day_datas = get_day_datas(3)
    pairs_sg = get_pairs()
    tokens_sg = get_tokens()
    token_days = get_token_day_datas(days=2)
    pair_days = get_pair_day_datas()

    # --- 2. On-chain verification --------------------------------------
    chain_id = rpc.eth_chain_id()
    if chain_id.lower() != "0xb3":
        raise AbeyError(f"unexpected chainId {chain_id}, expected 0xb3 (179)")
    block = rpc.eth_block_number()
    factory_pairs = get_factory_pairs(rpc)
    sg_pair_ids = {p["id"].lower() for p in pairs_sg}
    onchain_pair_ids = {p.lower() for p in factory_pairs}
    pairs_match = sg_pair_ids == onchain_pair_ids

    # --- 3. On-chain pair state + token metadata (batched) -------------
    pair_states = {}
    for p in pairs_sg:
        pair_states[p["id"].lower()] = get_pair_state(rpc, p["id"])
    token_addrs = {t["id"].lower(): t for t in tokens_sg}
    token_meta: dict[str, dict] = {}
    for addr in token_addrs:
        token_meta[addr] = get_token_onchain(rpc, addr)

    # Latest price per token + 24h change, from tokenDayDatas.
    by_token_days: dict[str, list[dict]] = {}
    for row in sorted(token_days, key=lambda r: r["date"], reverse=True):
        by_token_days.setdefault(row["token"]["id"].lower(), []).append(row)
    price_usd: dict[str, float | None] = {}
    price_change: dict[str, float | None] = {}
    for addr, rows in by_token_days.items():
        price_usd[addr] = _f(rows[0].get("priceUSD"))
        price_change[addr] = _price_change_24h(rows)
    pair_day_by_addr = {r["pairAddress"].lower(): r for r in pair_days}

    # Duplicate symbols (verified Abey quirk: XT x2, ITW x2).
    from collections import Counter
    sym_count = Counter((t.get("symbol") or "?") for t in tokens_sg)
    duplicate_symbols = {s for s, c in sym_count.items() if c > 1}

    # --- 4. Normalize + score + risk -----------------------------------
    scored: list[dict] = []
    for p in pairs_sg:
        base, quote = _pick_base(p["token0"], p["token1"])
        base_addr = base["id"].lower()
        day = pair_day_by_addr.get(p["id"].lower())
        meta = token_meta.get(base_addr, {})
        total_supply = meta.get("total_supply")
        decimals = meta.get("decimals")
        price = price_usd.get(base_addr)
        mcap = None
        if total_supply is not None and decimals is not None and price:
            mcap = total_supply / (10 ** decimals) * price
        norm = {
            "pairAddress": p["id"],
            "dexId": "xswap",
            "chainId": "abey",
            "baseToken": {"address": base["id"], "symbol": base.get("symbol")},
            "quoteToken": {"address": quote["id"], "symbol": quote.get("symbol")},
            "liquidity": {"usd": _f(p.get("reserveUSD"))},
            "volume": {"h24": _f(day.get("dailyVolumeUSD")) if day else 0.0},
            "txns": {"h24": {"total": _f(day.get("dailyTxns")) if day else 0.0}},
            "priceChange": {"h24": price_change.get(base_addr)},
            "pairCreatedAt": int(p["createdAtTimestamp"]) * 1000 if p.get("createdAtTimestamp") else None,
            "marketCap": mcap,
            "fdv": mcap,
            "priceUsd": price,
            "duplicate_symbol": (base.get("symbol") in duplicate_symbols),
            "url": f"https://info.xswap.com/pair/{p['id']}",
        }
        result = score_pair(norm)
        result["pair_created_at"] = p.get("createdAtTimestamp")
        result["txns_24h"] = _f(day.get("dailyTxns")) if day else 0.0
        result["volume_all_time_usd"] = _f(p.get("volumeUSD"))
        result["tx_count_all_time"] = p.get("txCount")
        if with_risk:
            token_risk = check_token(rpc, base["id"])
            pair_risk = check_pair(
                rpc, p["id"], base["id"], decimals, price, sell_usd=100.0
            )
            result["risk"] = {
                "token": token_risk,
                "pair": pair_risk,
                "findings": token_risk["findings"] + pair_risk["findings"],
            }
        scored.append(result)

    scored.sort(key=lambda r: r["score"], reverse=True)

    top_tokens = []
    for t in tokens_sg[:5]:
        addr = t["id"].lower()
        top_tokens.append({
            "symbol": t.get("symbol"),
            "address": t["id"],
            "name": t.get("name"),
            "trade_volume_usd": _f(t.get("tradeVolumeUSD")),
            "tx_count": t.get("txCount"),
            "price_usd": price_usd.get(addr),
            "price_change_24h_pct": price_change.get(addr),
        })

    scan = {
        "generated_at_utc": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "chain": "abey",
        "chain_id": 179,
        "block_number": block,
        "dex": "xswap",
        "factory": "0x3c59d77536B00e753c81A710b395ba581Bc953e9",
        "factory_pairs_onchain": len(factory_pairs),
        "factory_pairs_subgraph": len(pairs_sg),
        "onchain_subgraph_pair_set_match": pairs_match,
        "stats": {
            "tvl_usd": _f(factory.get("totalLiquidityUSD")),
            "volume_24h_usd": _f(day_datas[0].get("dailyVolumeUSD")) if day_datas else None,
            "volume_24h_prev_usd": _f(day_datas[1].get("dailyVolumeUSD")) if len(day_datas) > 1 else None,
            "total_volume_usd": _f(factory.get("totalVolumeUSD")),
            "pair_count": len(pairs_sg),
            "token_count": len(tokens_sg),
            "tx_count_all_time": factory.get("txCount"),
        },
        "top_tokens": top_tokens,
        "pairs": scored,
    }
    if save:
        SCANS_DIR.mkdir(parents=True, exist_ok=True)
        ts = started.strftime("%Y%m%dT%H%M%SZ")
        path = SCANS_DIR / f"scan-{ts}.json"
        path.write_text(json.dumps(scan, indent=2))
        scan["scan_file"] = str(path)
    return scan


def print_table(scan: dict) -> None:
    stats = scan["stats"]
    print(f"Abey / XSwap — {scan['generated_at_utc']} (block {scan['block_number']})")
    print(f"TVL ${stats['tvl_usd']:,.0f}  |  Vol 24h ${stats['volume_24h_usd']:,.0f}  |  "
          f"Pairs {stats['pair_count']}  |  Tokens {stats['token_count']}")
    print(f"On-chain factory pairs: {scan['factory_pairs_onchain']} | "
          f"subgraph pairs: {scan['factory_pairs_subgraph']} | "
          f"sets match: {scan['onchain_subgraph_pair_set_match']}")
    print()
    print(f"{'#':>2}  {'Pair':<16} {'Score':>5}  {'Grade':<5}  {'Liq USD':>12}  {'Vol24h':>10}  {'Flags'}")
    print("-" * 110)
    for i, p in enumerate(scan["pairs"], 1):
        flags = "; ".join(p["risk_flags"]) if p["risk_flags"] else "-"
        print(f"{i:>2}  {p['symbol']:<16} {p['score']:>5.1f}  {p['grade']:<5}  "
              f"${(p['liquidity_usd'] or 0):>11,.0f}  ${(p['volume24h_usd'] or 0):>9,.0f}  {flags}")
