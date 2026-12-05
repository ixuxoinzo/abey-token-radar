"""XSwap V2 subgraph client (The Graph hosted service run by Abey).

Endpoint: https://graph.abeychain.com/subgraphs/name/xswapv20
Free, no API key. Uniswap-V2 schema.

Verified 2026-12-05: factory pairCount == 9 and the pair set matches
the on-chain factory enumeration exactly.

CAVEAT (verified): `tokens.totalSupply` in this subgraph is unreliable
(nearly every token reports the same placeholder value). Total supply
is therefore always read on-chain (src/abey.py) and the subgraph value
is never used for market-cap math.
"""
from __future__ import annotations

import requests

from .abey import SUBGRAPH_URL, AbeyError


def _gql(query: str, timeout: int = 60) -> dict:
    try:
        resp = requests.post(SUBGRAPH_URL, json={"query": query}, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        raise AbeyError(f"subgraph request failed: {exc}")
    if "errors" in data:
        raise AbeyError(f"subgraph query error: {data['errors']}")
    return data.get("data", {})


def get_factory() -> dict:
    data = _gql(
        "{ uniswapFactories { id pairCount totalVolumeUSD "
        "totalLiquidityUSD txCount } }"
    )
    factories = data.get("uniswapFactories") or []
    if not factories:
        raise AbeyError("subgraph returned no uniswapFactories")
    return factories[0]


def get_day_datas(limit: int = 3) -> list[dict]:
    data = _gql(
        "{ uniswapDayDatas(first: %d, orderBy: date, orderDirection: desc) "
        "{ date dailyVolumeUSD totalLiquidityUSD } }" % limit
    )
    return data.get("uniswapDayDatas") or []


def get_pairs() -> list[dict]:
    data = _gql(
        "{ pairs(first: 100, orderBy: reserveUSD, orderDirection: desc) { "
        "id token0 { id symbol name decimals } "
        "token1 { id symbol name decimals } "
        "reserveUSD volumeUSD txCount createdAtTimestamp } }"
    )
    return data.get("pairs") or []


def get_tokens() -> list[dict]:
    data = _gql(
        "{ tokens(first: 100, orderBy: tradeVolumeUSD, orderDirection: desc) { "
        "id symbol name decimals tradeVolumeUSD txCount } }"
    )
    return data.get("tokens") or []


def get_token_day_datas(days: int = 2) -> list[dict]:
    """priceUSD per token per day, newest first. Used for 24h momentum."""
    data = _gql(
        "{ tokenDayDatas(first: 100, orderBy: date, orderDirection: desc) { "
        "token { id symbol } date priceUSD dailyVolumeUSD } }"
    )
    rows = data.get("tokenDayDatas") or []
    # Keep only the newest `days` distinct dates.
    dates = sorted({r["date"] for r in rows}, reverse=True)[:days]
    return [r for r in rows if r["date"] in dates]


def get_pair_day_datas() -> list[dict]:
    """Latest-day volume + txns per pair (dailyVolumeUSD, dailyTxns)."""
    data = _gql(
        "{ pairDayDatas(first: 100, orderBy: date, orderDirection: desc) { "
        "pairAddress date dailyVolumeUSD dailyTxns reserveUSD } }"
    )
    rows = data.get("pairDayDatas") or []
    if not rows:
        return []
    latest = max(r["date"] for r in rows)
    return [r for r in rows if r["date"] == latest]
