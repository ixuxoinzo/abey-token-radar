// Minimal JSON-RPC client for the public Abey endpoint + XSwap helpers.
// Port of src/abey.py. Live data only — no mocks, no keys, no paid services.
// Uses BigInt for all on-chain integers (reserves exceed Number precision).

export const RPC_URL = "https://rpc.abeychain.com";
export const SUBGRAPH_URL = "https://graph.abeychain.com/subgraphs/name/xswapv20";
export const CHAIN_ID_HEX = "0xb3";
export const FACTORY = "0x3c59d77536B00e753c81A710b395ba581Bc953e9";
export const WABEY = "0x820db320777A35f3b3FfF4Fc5B83aC36FD75A625";
export const USDA = "0x8191ddf513efa5817d637ec53327e60e75d022e4";
export const DEAD = "0x000000000000000000000000000000000000dEaD";
export const ZERO_ADDR = "0x0000000000000000000000000000000000000000";

// Function selectors (first 4 bytes of keccak(signature)).
export const SEL = {
  totalSupply: "18160ddd",
  decimals: "313ce567",
  symbol: "95d89b41",
  name: "06fdde03",
  balanceOf: "70a08231",
  getReserves: "0902f1ac",
  token0: "0dfe1681",
  token1: "d21220a7",
  factory: "c45a0155",
  allPairs: "1e3dd18b",
  allPairsLength: "574f2ba3",
  owner: "8da5cb5b",
  mint: "40c10f19",
  pause: "8456cb59",
  unpause: "3f4ba83a",
  blacklist: "5e2b3fbd",
};

export class AbeyError extends Error {}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function postJson(url, payload, timeoutMs = 60000, retries = 3) {
  let lastErr;
  for (let attempt = 0; attempt < retries; attempt++) {
    try {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), timeoutMs);
      const res = await fetch(url, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(payload),
        signal: ctrl.signal,
      });
      clearTimeout(timer);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return await res.json();
    } catch (err) {
      lastErr = err;
      await sleep(1500 * (attempt + 1));
    }
  }
  throw new AbeyError(`request failed after ${retries} attempts: ${lastErr}`);
}

export async function rpcCall(method, params = [], id = 1) {
  const data = await postJson(RPC_URL, { jsonrpc: "2.0", id, method, params });
  if (data && data.error) throw new AbeyError(`RPC ${method} error: ${JSON.stringify(data.error)}`);
  return data ? data.result : undefined;
}

export async function rpcBatch(calls) {
  const payload = calls.map(([m, p], i) => ({ jsonrpc: "2.0", id: i, method: m, params: p }));
  const data = await postJson(RPC_URL, payload);
  if (data && data.error) throw new AbeyError(`RPC batch error: ${JSON.stringify(data.error)}`);
  const out = new Array(calls.length).fill(null);
  for (const item of data) {
    const idx = item.id ?? 0;
    out[idx] = item.error ? { _error: item.error } : item.result;
  }
  return out;
}

/** Single eth_call. Returns raw hex result, or null on revert/error. */
export async function ethCall(to, data) {
  try {
    return await rpcCall("eth_call", [{ to, data }, "latest"]);
  } catch {
    return null;
  }
}

/** Batch eth_call. calls = [[to, data], ...]. Reverts yield null. */
export async function batchEthCalls(calls) {
  const raw = await rpcBatch(calls.map(([to, data]) => ["eth_call", [{ to, data }, "latest"]]));
  return raw.map((item) => (item && typeof item === "object" && "_error" in item ? null : item));
}

export async function ethChainId() {
  return rpcCall("eth_chainId", []);
}

export async function ethBlockNumber() {
  return parseInt(await rpcCall("eth_blockNumber", []), 16);
}

export async function ethGetCode(address) {
  return rpcCall("eth_getCode", [address, "latest"]);
}

// --- ABI decoders ---------------------------------------------------------

export function addrWord(addr) {
  return addr.toLowerCase().replace("0x", "").padStart(64, "0");
}

/** Last 40 hex chars of a 32-byte ABI word. Null when too short. */
export function decodeAddress(word) {
  if (!word) return null;
  const hex = word.replace("0x", "");
  if (hex.length < 40) return null;
  return "0x" + hex.slice(-40);
}

export function decodeUint(word) {
  return word ? BigInt(word) : null;
}

/** Decode an ABI-encoded string return, or a bytes32 string. */
export function decodeString(data) {
  if (!data) return null;
  let raw;
  try {
    raw = Buffer.from(data.replace("0x", ""), "hex");
  } catch {
    return null;
  }
  if (raw.length === 0) return null;
  if (raw.length === 32) {
    let end = raw.length;
    while (end > 0 && raw[end - 1] === 0) end--;
    const s = raw.subarray(0, end).toString("utf8");
    return s || null;
  }
  if (raw.length >= 64) {
    const length = Number(BigInt("0x" + raw.subarray(32, 64).toString("hex")));
    if (length > 0 && raw.length >= 64 + length) {
      return raw.subarray(64, 64 + length).toString("utf8");
    }
  }
  return null;
}

// --- Factory / pair / token reads ----------------------------------------

/** On-chain pair enumeration: allPairsLength + allPairs(i). */
export async function getFactoryPairs(factory = FACTORY) {
  const nRaw = await ethCall(factory, "0x" + SEL.allPairsLength);
  if (nRaw === null) throw new AbeyError("allPairsLength() reverted on factory");
  const n = Number(BigInt(nRaw));
  const calls = [];
  for (let i = 0; i < n; i++) calls.push([factory, "0x" + SEL.allPairs + i.toString(16).padStart(64, "0")]);
  const results = await batchEthCalls(calls);
  const pairs = [];
  for (let i = 0; i < results.length; i++) {
    if (results[i] === null) throw new AbeyError(`allPairs(${i}) reverted on factory`);
    const addr = decodeAddress(results[i]);
    if (addr === null) throw new AbeyError(`allPairs(${i}) returned short data: ${results[i]}`);
    pairs.push(addr);
  }
  return pairs;
}

/** Live pair state: reserves, token0/token1, LP supply, dead-address LP. */
export async function getPairState(pair) {
  const calls = [
    [pair, "0x" + SEL.getReserves],
    [pair, "0x" + SEL.token0],
    [pair, "0x" + SEL.token1],
    [pair, "0x" + SEL.totalSupply],
    [pair, "0x" + SEL.balanceOf + addrWord(DEAD)],
  ];
  const [reservesRaw, t0Raw, t1Raw, lpSupplyRaw, deadRaw] = await batchEthCalls(calls);
  if (reservesRaw === null) throw new AbeyError(`getReserves() reverted on pair ${pair}`);
  const hex = reservesRaw.replace("0x", "");
  return {
    pair,
    token0: t0Raw ? decodeAddress(t0Raw) : null,
    token1: t1Raw ? decodeAddress(t1Raw) : null,
    reserve0: BigInt("0x" + hex.slice(0, 64)),
    reserve1: BigInt("0x" + hex.slice(64, 128)),
    lpTotalSupply: lpSupplyRaw ? BigInt(lpSupplyRaw) : null,
    lpDeadBalance: deadRaw ? BigInt(deadRaw) : 0n,
  };
}

/** On-chain token metadata. totalSupply/decimals are authoritative. */
export async function getTokenOnchain(token) {
  const calls = [
    [token, "0x" + SEL.totalSupply],
    [token, "0x" + SEL.decimals],
    [token, "0x" + SEL.symbol],
    [token, "0x" + SEL.name],
  ];
  const [totalRaw, decRaw, symRaw, nameRaw] = await batchEthCalls(calls);
  return {
    address: token,
    totalSupply: totalRaw ? BigInt(totalRaw) : null,
    decimals: decRaw ? Number(BigInt(decRaw)) : null,
    symbol: symRaw ? decodeString(symRaw) : null,
    name: nameRaw ? decodeString(nameRaw) : null,
  };
}

/** owner() if the contract has it; null when it reverts, is empty, or is zero. */
export async function getTokenOwner(token) {
  const res = await ethCall(token, "0x" + SEL.owner);
  if (res === null) return null;
  const owner = decodeAddress(res);
  if (owner === null) return null;
  return owner.toLowerCase() === ZERO_ADDR ? null : owner;
}

/**
 * Uniswap-V2 constant-product quote (0.3% fee), router-free.
 * All amounts BigInt. Returns { amountOut (BigInt), priceImpactPct, reason }.
 */
export function sellQuote(reserveIn, reserveOut, amountIn) {
  if (reserveIn <= 0n || reserveOut <= 0n || amountIn <= 0n) {
    return { amountOut: 0n, priceImpactPct: null, reason: "zero reserve or zero amount" };
  }
  const amountInWithFee = amountIn * 997n;
  const numerator = amountInWithFee * reserveOut;
  const denominator = reserveIn * 1000n + amountInWithFee;
  const amountOut = numerator / denominator;
  const idealOut = (Number(amountIn) * Number(reserveOut)) / Number(reserveIn);
  const impact = idealOut > 0 ? (1 - Number(amountOut) / idealOut) * 100 : null;
  return { amountOut, priceImpactPct: impact, reason: null };
}
