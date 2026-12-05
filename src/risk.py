"""On-chain risk checks for Abey / XSwap — router-free.

Everything here is a read-only eth_call against the public Abey RPC
plus static bytecode inspection. No transactions, no wallet, no funds.

Checks:
- Token metadata on-chain (totalSupply, decimals, symbol, name).
- owner(): returns a non-zero address -> OWNER_NOT_RENOUNCED;
  call reverts -> no Ownable owner (reported as unknown, not renounced).
- Bytecode contains mint / pause / blacklist selectors -> MINTABLE,
  PAUSABLE, BLACKLISTABLE (static presence only — the function may be
  access-controlled; presence alone is a warning, not proof of abuse).
- LP burn: share of the pair's LP tokens held by the dead address.
- Sell quote: constant-product quote for selling $100 of the base token
  against live reserves (no router needed). High price impact means a
  seller cannot exit cleanly. The quote assumes no transfer tax — a
  taxed token can still honeypot; this is a quote check, not a swap test.

Holder concentration is NOT computed here: it needs a full-history
Transfer-log scan (35M+ blocks, 500-block RPC range limit) or an
indexer. The Blockscout token page (abeyscan.com) shows holders.
This limitation is stated in the README and the dashboard.
"""
from __future__ import annotations

from .abey import (
    DEAD,
    SEL_BLACKLIST,
    SEL_MINT,
    SEL_PAUSE,
    SEL_UNPAUSE,
    AbeyError,
    batch_eth_calls,
    get_pair_state,
    get_token_onchain,
    get_token_owner,
    sell_quote,
)

SELECTORS = {
    "MINTABLE": SEL_MINT,
    "PAUSABLE": SEL_PAUSE,
    "UNPAUSABLE": SEL_UNPAUSE,
    "BLACKLISTABLE": SEL_BLACKLIST,
}


def selectors_present(code: str) -> list[str]:
    """Pure function: which risk-relevant selectors appear in bytecode."""
    if not code or code == "0x":
        return []
    lowered = code.lower()
    return [name for name, sel in SELECTORS.items() if ("0x" + sel) in lowered or sel in lowered]


def check_token(rpc, token: str) -> dict:
    """On-chain token risk report. `rpc` is an AbeyRPC instance."""
    meta = get_token_onchain(rpc, token)
    code = rpc.eth_get_code(token)
    present = selectors_present(code)
    owner = get_token_owner(rpc, token)
    findings: list[dict] = []
    if owner:
        findings.append({
            "code": "OWNER_NOT_RENOUNCED",
            "severity": "warn",
            "detail": f"owner() returns {owner} — an owner can still change the contract",
        })
    else:
        findings.append({
            "code": "OWNER_UNKNOWN_OR_RENOUNCED",
            "severity": "info",
            "detail": "owner() call reverted or returned the zero address — no active owner detected",
        })
    if "MINTABLE" in present:
        findings.append({
            "code": "MINTABLE",
            "severity": "warn",
            "detail": "mint(address,uint256) selector present in bytecode — supply can grow if the minter is live",
        })
    if "PAUSABLE" in present:
        findings.append({
            "code": "PAUSABLE",
            "severity": "warn",
            "detail": "pause() selector present in bytecode — transfers can be halted",
        })
    if "BLACKLISTABLE" in present:
        findings.append({
            "code": "BLACKLISTABLE",
            "severity": "warn",
            "detail": "blacklist selector present in bytecode — addresses can be blocked",
        })
    if not code or code == "0x":
        findings.append({
            "code": "NO_CODE",
            "severity": "high",
            "detail": "address has no contract code on Abey mainnet",
        })
    return {
        "token": token,
        "symbol": meta.get("symbol"),
        "name": meta.get("name"),
        "decimals": meta.get("decimals"),
        "total_supply": meta.get("total_supply"),
        "owner": owner,
        "risk_selectors": present,
        "findings": findings,
    }


def check_pair(rpc, pair: str, base_address: str, base_decimals: int | None,
               base_price_usd: float | None, sell_usd: float = 100.0) -> dict:
    """Live pair risk report: LP burn + $100 sell quote vs live reserves."""
    state = get_pair_state(rpc, pair)
    findings: list[dict] = []
    lp_total = state.get("lp_total_supply") or 0
    lp_dead = state.get("lp_dead_balance") or 0
    burned_pct = (lp_dead / lp_total * 100) if lp_total > 0 else 0.0
    if burned_pct >= 90:
        findings.append({
            "code": "LP_MOSTLY_BURNED",
            "severity": "info",
            "detail": f"{burned_pct:.1f}% of LP tokens held by the dead address",
        })
    elif burned_pct >= 10:
        findings.append({
            "code": "LP_PARTLY_BURNED",
            "severity": "info",
            "detail": f"only {burned_pct:.1f}% of LP tokens held by the dead address",
        })
    else:
        findings.append({
            "code": "LP_NOT_BURNED",
            "severity": "warn",
            "detail": f"only {burned_pct:.2f}% of LP tokens are burned — LP can be pulled",
        })
    quote: dict | None = None
    if base_price_usd and base_price_usd > 0 and base_decimals is not None:
        token0 = (state.get("token0") or "").lower()
        is_token0_base = token0 == base_address.lower()
        reserve_in = state["reserve0"] if is_token0_base else state["reserve1"]
        reserve_out = state["reserve1"] if is_token0_base else state["reserve0"]
        amount_in = int(sell_usd / base_price_usd * (10 ** base_decimals))
        quote = sell_quote(reserve_in, reserve_out, amount_in)
        quote["sell_usd"] = sell_usd
        quote["amount_in_tokens"] = amount_in / (10 ** base_decimals)
        impact = quote.get("price_impact_pct")
        if impact is None:
            findings.append({
                "code": "SELL_QUOTE_FAILED",
                "severity": "warn",
                "detail": quote.get("reason") or "could not quote the sell",
            })
        elif impact > 25:
            findings.append({
                "code": "SELL_IMPACT_HIGH",
                "severity": "high",
                "detail": f"selling ${sell_usd:.0f} moves the price {impact:.1f}% — thin exit",
            })
        elif impact > 10:
            findings.append({
                "code": "SELL_IMPACT_MEDIUM",
                "severity": "warn",
                "detail": f"selling ${sell_usd:.0f} moves the price {impact:.1f}%",
            })
        else:
            findings.append({
                "code": "SELL_QUOTE_OK",
                "severity": "info",
                "detail": f"selling ${sell_usd:.0f} moves the price {impact:.1f}% (quote assumes no transfer tax)",
            })
    else:
        findings.append({
            "code": "SELL_QUOTE_SKIPPED",
            "severity": "info",
            "detail": "no base price or decimals — sell quote skipped",
        })
    return {
        "pair": pair,
        "reserve0": state["reserve0"],
        "reserve1": state["reserve1"],
        "lp_total_supply": lp_total,
        "lp_dead_balance": lp_dead,
        "lp_burned_pct": round(burned_pct, 2),
        "sell_quote": quote,
        "findings": findings,
    }
