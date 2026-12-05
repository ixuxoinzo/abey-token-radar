"""Compute missing price_usd / market_cap_usd for pairs where the subgraph
returns null, from on-chain reserves.

price(base) = (reserve_quote / 10^dec_quote) / (reserve_base / 10^dec_base)
              x price_quote_usd
market_cap  = totalSupply_onchain / 10^dec_base x price(base)

Quote prices come from the scan's top_tokens (USDA = $1.00, WABEY from
the scan). token0/token1 order is read live from each pair contract via
RPC getReserves/token0/token1 — never guessed.

Sanity check per pair: subgraph reserveUSD should be close to
reserve0_usd + reserve1_usd (balanced AMM pair), i.e. close to
2 x sqrt(reserve0_usd x reserve1_usd). Prints the ratio; anything far
from 1.0 means the token order or quote price is wrong.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.abey import AbeyRPC, get_pair_state  # noqa: E402

SCAN = Path("scans/scan-20261205T063844Z.json")

# Quote prices from the scan's top_tokens (USDA pegged $1.00).
QUOTE_PRICE = {
    "0x8191ddf513efa5817d637ec53327e60e75d022e4": 1.0,            # USDA
    "0x820db320777a35f3b3fff4fc5b83ac36fd75a625": 0.03751997945157776,  # WABEY
}

NEED = ["VOXL/WABEY", "NOS/USDA", "st/WABEY", "XT/WABEY"]  # null price_usd


def main() -> int:
    scan = json.loads(SCAN.read_text())
    top = {t["address"].lower(): t for t in scan["top_tokens"]}
    rpc = AbeyRPC()
    out = {}
    for p in scan["pairs"]:
        if p["price_usd"] is not None:
            continue
        pair_addr = p["pair_address"]
        base_addr = p["base_address"].lower()
        base_dec = p["risk"]["token"]["decimals"]
        base_supply = p["risk"]["token"]["total_supply"] / 10 ** base_dec
        st = get_pair_state(rpc, pair_addr)
        t0, t1 = st["token0"].lower(), st["token1"].lower()
        r0, r1 = st["reserve0"], st["reserve1"]
        # Which reserve is the base token?
        if t0 == base_addr:
            base_res, quote_res, quote_addr = r0, r1, t1
        elif t1 == base_addr:
            base_res, quote_res, quote_addr = r1, r0, t0
        else:
            print(f"{p['symbol']}: base {base_addr} is neither token0 nor token1!")
            return 1
        # Quote token decimals: USDA/WABEY both 18 on Abey.
        quote_dec = 18
        quote_price = QUOTE_PRICE[quote_addr]
        base_units = base_res / 10 ** base_dec
        quote_units = quote_res / 10 ** quote_dec
        if base_units == 0:
            print(f"{p['symbol']}: base reserve is 0 — no price computable")
            out[p["symbol"]] = {"price_usd": None, "market_cap_usd": None,
                                "note": "base reserve 0, no price"}
            continue
        price = (quote_units / base_units) * quote_price
        mcap = base_supply * price
        # Sanity: subgraph reserveUSD vs reserve0_usd + reserve1_usd.
        r_base_usd = base_units * price
        r_quote_usd = quote_units * quote_price
        liq_sum = r_base_usd + r_quote_usd
        liq_geo = 2 * (r_base_usd * r_quote_usd) ** 0.5
        ratio = (p["liquidity_usd"] or 0) / liq_sum if liq_sum else 0
        print(f"{p['symbol']} ({pair_addr})")
        print(f"  token0={t0[:10]}.. token1={t1[:10]}.. base_res={base_units:,.4f} "
              f"quote_res={quote_units:,.4f} quote=${quote_price}")
        print(f"  price=${price:.10g}  mcap=${mcap:,.2f}  supply={base_supply:,.0f}")
        print(f"  reserveUSD subgraph=${p['liquidity_usd']:,.2f} "
              f"sum=${liq_sum:,.2f} 2xsqrt=${liq_geo:,.2f} ratio={ratio:.4f}")
        out[p["symbol"]] = {
            "pair_address": pair_addr,
            "token0": t0, "token1": t1,
            "base_reserve_units": base_units,
            "quote_reserve_units": quote_units,
            "quote_price_usd": quote_price,
            "price_usd": price,
            "market_cap_usd": mcap,
            "total_supply_units": base_supply,
            "liquidity_subgraph_usd": p["liquidity_usd"],
            "liquidity_reserve_sum_usd": liq_sum,
            "sanity_ratio_subgraph_vs_reserve_sum": ratio,
        }
    Path("scans/computed-prices-20261205.json").write_text(json.dumps(out, indent=2))
    print("\nSaved: scans/computed-prices-20261205.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
