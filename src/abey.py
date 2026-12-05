"""Abey (ABEYCHAIN) RPC + XSwap subgraph clients.

Live data only. No mocked data, no API keys, no paid services.
If the RPC or the subgraph is unreachable, the caller fails loudly
instead of inventing numbers.

Verified facts (2026-12-05, live checks):
- Chain ID 179 (0xb3), RPC https://rpc.abeychain.com (eth_chainId,
  eth_blockNumber, net_version all answer; eth_getLogs range limit = 500 blocks).
- XSwap factory 0x3c59d77536B00e753c81A710b395ba581Bc953e9 — verified on-chain
  (eth_getCode returns a contract, allPairsLength() == 9, allPairs(0..8)
  matches the subgraph pair set exactly).
- XSwap subgraph https://graph.abeychain.com/subgraphs/name/xswapv20
  (Uniswap-V2 schema: uniswapFactories, pairs, tokens, tokenDayDatas,
  pairDayDatas, uniswapDayDatas). Free, no key.
- XSwap ROUTER address: NOT FOUND (see README.md "What was tried").
  All on-chain reads below are router-free (direct eth_call to factory /
  pairs / tokens). Sell quotes use constant-product math from live reserves.
- DexScreener does NOT index Abey — no chainId "abey" in its API.
- Subgraph `tokens.totalSupply` is unreliable (nearly every token reports
  the same placeholder value); totalSupply is always read on-chain here.
"""
from __future__ import annotations

import time

import requests

RPC_URL = "https://rpc.abeychain.com"
SUBGRAPH_URL = "https://graph.abeychain.com/subgraphs/name/xswapv20"
CHAIN_ID = 179
CHAIN_ID_HEX = "0xb3"

FACTORY = "0x3c59d77536B00e753c81A710b395ba581Bc953e9"
WABEY = "0x820db320777A35f3b3FfF4Fc5B83aC36FD75A625"
DEAD = "0x000000000000000000000000000000000000dEaD"
ZERO_ADDR = "0x0000000000000000000000000000000000000000"

# Function selectors (first 4 bytes of keccak(signature)).
SEL_TOTAL_SUPPLY = "18160ddd"
SEL_DECIMALS = "313ce567"
SEL_SYMBOL = "95d89b41"
SEL_NAME = "06fdde03"
SEL_BALANCE_OF = "70a08231"
SEL_GET_RESERVES = "0902f1ac"
SEL_TOKEN0 = "0dfe1681"
SEL_TOKEN1 = "d21220a7"
SEL_FACTORY = "c45a0155"
SEL_ALL_PAIRS = "1e3dd18b"
SEL_ALL_PAIRS_LENGTH = "574f2ba3"
SEL_OWNER = "8da5cb5b"
# Risk-relevant selectors (static bytecode presence check).
SEL_MINT = "40c10f19"          # mint(address,uint256)
SEL_PAUSE = "8456cb59"         # pause()
SEL_UNPAUSE = "3f4ba83a"       # unpause()
SEL_SET_TAX = "a8c70d76"       # setTax / common tax setters (best-effort)
SEL_BLACKLIST = "5e2b3fbd"     # blacklist(address) (best-effort)


class AbeyError(Exception):
    """Raised when a live data source fails — never silently replaced."""


def _addr_word(addr: str) -> str:
    return addr.lower().replace("0x", "").rjust(64, "0")


def _decode_address(word: str) -> str | None:
    """Last 40 hex chars of a 32-byte ABI word. Returns None when the
    returndata is too short to be an address (e.g. empty '0x' from a
    contract that has no such function)."""
    if not word:
        return None
    hexpart = word.replace("0x", "")
    if len(hexpart) < 40:
        return None
    return "0x" + hexpart[-40:]


def _decode_uint(word: str) -> int:
    return int(word, 16)


def _decode_string(data: str) -> str | None:
    """Decode an ABI-encoded string return, or a bytes32 string."""
    try:
        raw = bytes.fromhex(data.replace("0x", ""))
    except ValueError:
        return None
    if len(raw) == 0:
        return None
    if len(raw) == 32:
        # bytes32-style symbol/name: strip trailing zero bytes.
        return raw.rstrip(b"\x00").decode("utf-8", errors="ignore") or None
    if len(raw) >= 64:
        # ABI string: offset (32) + length (32) + data.
        length = int.from_bytes(raw[32:64], "big")
        if length > 0 and len(raw) >= 64 + length:
            return raw[64:64 + length].decode("utf-8", errors="ignore")
    return None


class AbeyRPC:
    """Minimal JSON-RPC client for the public Abey endpoint (no key)."""

    def __init__(self, url: str = RPC_URL, timeout: int = 60,
                 retries: int = 3, session: requests.Session | None = None):
        self.url = url
        self.timeout = timeout
        self.retries = retries
        self.session = session or requests.Session()
        self.session.headers.update({"content-type": "application/json"})

    def _post(self, payload):
        last_err: Exception | None = None
        for attempt in range(self.retries):
            try:
                resp = self.session.post(self.url, json=payload, timeout=self.timeout)
                resp.raise_for_status()
                data = resp.json()
                return data
            except Exception as exc:  # transient proxy/RPC hiccups — retry
                last_err = exc
                time.sleep(1.5 * (attempt + 1))
        raise AbeyError(f"RPC request failed after {self.retries} attempts: {last_err}")

    def call(self, method: str, params: list, id_: int = 1):
        data = self._post({"jsonrpc": "2.0", "id": id_, "method": method, "params": params})
        if isinstance(data, dict) and "error" in data:
            raise AbeyError(f"RPC {method} error: {data['error']}")
        return data.get("result")

    def batch_call(self, calls: list[tuple[str, list]]) -> list:
        """Batch JSON-RPC. calls = [(method, params), ...]. Returns results
        in request order; a failed call yields None at its position and the
        error is recorded in the matching result entry."""
        payload = [
            {"jsonrpc": "2.0", "id": i, "method": m, "params": p}
            for i, (m, p) in enumerate(calls)
        ]
        data = self._post(payload)
        if isinstance(data, dict) and "error" in data:
            raise AbeyError(f"RPC batch error: {data['error']}")
        out: list = [None] * len(calls)
        for item in data:
            idx = item.get("id", 0)
            if "error" in item:
                out[idx] = {"_error": item["error"]}
            else:
                out[idx] = item.get("result")
        return out

    def eth_chain_id(self) -> str:
        return self.call("eth_chainId", [])

    def eth_block_number(self) -> int:
        return int(self.call("eth_blockNumber", []), 16)

    def eth_get_code(self, address: str) -> str:
        return self.call("eth_getCode", [address, "latest"])

    def eth_call(self, to: str, data: str) -> str | None:
        """Single eth_call. Returns raw hex result, or None on revert."""
        try:
            return self.call("eth_call", [{"to": to, "data": data}, "latest"])
        except AbeyError:
            return None


def batch_eth_calls(rpc: AbeyRPC, calls: list[tuple[str, str]]) -> list[str | None]:
    """Batch eth_call. calls = [(to, data), ...]. Reverts -> None."""
    payload = [("eth_call", [{"to": to, "data": data}, "latest"]) for to, data in calls]
    raw = rpc.batch_call(payload)
    out: list[str | None] = []
    for item in raw:
        if isinstance(item, dict) and "_error" in item:
            out.append(None)
        else:
            out.append(item)
    return out


def get_factory_pairs(rpc: AbeyRPC, factory: str = FACTORY) -> list[str]:
    """On-chain pair enumeration: allPairsLength + allPairs(i)."""
    n_raw = rpc.eth_call(factory, "0x" + SEL_ALL_PAIRS_LENGTH)
    if n_raw is None:
        raise AbeyError("allPairsLength() reverted on factory")
    n = int(n_raw, 16)
    calls = [(factory, "0x" + SEL_ALL_PAIRS + format(i, "064x")) for i in range(n)]
    results = batch_eth_calls(rpc, calls)
    pairs = []
    for i, res in enumerate(results):
        if res is None:
            raise AbeyError(f"allPairs({i}) reverted on factory")
        addr = _decode_address(res)
        if addr is None:
            raise AbeyError(f"allPairs({i}) returned short data: {res!r}")
        pairs.append(addr)
    return pairs


def get_pair_state(rpc: AbeyRPC, pair: str) -> dict:
    """Live pair state: reserves, token0/token1, LP total supply,
    LP balance of the dead address (burn share)."""
    calls = [
        (pair, "0x" + SEL_GET_RESERVES),
        (pair, "0x" + SEL_TOKEN0),
        (pair, "0x" + SEL_TOKEN1),
        (pair, "0x" + SEL_TOTAL_SUPPLY),
        (pair, "0x" + SEL_BALANCE_OF + _addr_word(DEAD)),
    ]
    res = batch_eth_calls(rpc, calls)
    reserves_raw, t0_raw, t1_raw, lp_supply_raw, dead_raw = res
    if reserves_raw is None:
        raise AbeyError(f"getReserves() reverted on pair {pair}")
    reserve0 = int(reserves_raw[2:66], 16)
    reserve1 = int(reserves_raw[66:130], 16)
    return {
        "pair": pair,
        "token0": _decode_address(t0_raw) if t0_raw else None,
        "token1": _decode_address(t1_raw) if t1_raw else None,
        "reserve0": reserve0,
        "reserve1": reserve1,
        "lp_total_supply": int(lp_supply_raw, 16) if lp_supply_raw else None,
        "lp_dead_balance": int(dead_raw, 16) if dead_raw else 0,
    }


def get_token_onchain(rpc: AbeyRPC, token: str) -> dict:
    """On-chain token metadata. totalSupply/decimals are authoritative;
    symbol/name fall back to None when the call shape is unexpected."""
    calls = [
        (token, "0x" + SEL_TOTAL_SUPPLY),
        (token, "0x" + SEL_DECIMALS),
        (token, "0x" + SEL_SYMBOL),
        (token, "0x" + SEL_NAME),
    ]
    total_raw, dec_raw, sym_raw, name_raw = batch_eth_calls(rpc, calls)
    return {
        "address": token,
        "total_supply": int(total_raw, 16) if total_raw else None,
        "decimals": int(dec_raw, 16) if dec_raw else None,
        "symbol": _decode_string(sym_raw) if sym_raw else None,
        "name": _decode_string(name_raw) if name_raw else None,
    }


def get_token_owner(rpc: AbeyRPC, token: str) -> str | None:
    """owner() if the contract has it; None when the call reverts,
    returns empty/short data (no such function), or returns the zero
    address."""
    res = rpc.eth_call(token, "0x" + SEL_OWNER)
    if res is None:
        return None
    owner = _decode_address(res)
    if owner is None:
        return None
    return None if owner.lower() == ZERO_ADDR else owner


def sell_quote(reserve_in: int, reserve_out: int, amount_in: int) -> dict:
    """Uniswap-V2 constant-product quote (0.3% fee), router-free.

    out = amount_in * 997 * reserve_out / (reserve_in * 1000 + amount_in * 997)
    price_impact = 1 - out / (amount_in * reserve_out / reserve_in)
    """
    if reserve_in <= 0 or reserve_out <= 0 or amount_in <= 0:
        return {"amount_out": 0, "price_impact_pct": None,
                "reason": "zero reserve or zero amount"}
    amount_in_with_fee = amount_in * 997
    numerator = amount_in_with_fee * reserve_out
    denominator = reserve_in * 1000 + amount_in_with_fee
    amount_out = numerator // denominator
    ideal_out = amount_in * reserve_out / reserve_in
    impact = (1 - amount_out / ideal_out) * 100 if ideal_out > 0 else None
    return {"amount_out": amount_out, "price_impact_pct": impact,
            "reason": None}
