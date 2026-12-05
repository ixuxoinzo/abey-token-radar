// XSwap V2 subgraph client (The Graph hosted service run by Abey).
// Port of src/subgraph.py. Endpoint is free, no API key. Uniswap-V2 schema.
import { SUBGRAPH_URL, AbeyError } from "./rpc.js";

async function gql(query, timeoutMs = 60000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  let res;
  try {
    res = await fetch(SUBGRAPH_URL, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ query }),
      signal: ctrl.signal,
    });
  } finally {
    clearTimeout(timer);
  }
  if (!res.ok) throw new AbeyError(`subgraph HTTP ${res.status}`);
  const data = await res.json();
  if (data.errors) throw new AbeyError(`subgraph query error: ${JSON.stringify(data.errors)}`);
  return data.data || {};
}

export async function getFactory() {
  const data = await gql("{ uniswapFactories { id pairCount totalVolumeUSD totalLiquidityUSD txCount } }");
  const factories = data.uniswapFactories || [];
  if (!factories.length) throw new AbeyError("subgraph returned no uniswapFactories");
  return factories[0];
}

export async function getDayDatas(limit = 3) {
  const data = await gql(
    `{ uniswapDayDatas(first: ${limit}, orderBy: date, orderDirection: desc) { date dailyVolumeUSD totalLiquidityUSD } }`
  );
  return data.uniswapDayDatas || [];
}

export async function getPairs() {
  const data = await gql(
    "{ pairs(first: 100, orderBy: reserveUSD, orderDirection: desc) { " +
      "id token0 { id symbol name decimals } " +
      "token1 { id symbol name decimals } " +
      "reserveUSD volumeUSD txCount createdAtTimestamp } }"
  );
  return data.pairs || [];
}

export async function getTokens() {
  const data = await gql(
    "{ tokens(first: 100, orderBy: tradeVolumeUSD, orderDirection: desc) { " +
      "id symbol name decimals tradeVolumeUSD txCount } }"
  );
  return data.tokens || [];
}

/** priceUSD per token per day, newest first. Used for 24h momentum + 7d sparklines. */
export async function getTokenDayDatas(first = 200) {
  const data = await gql(
    `{ tokenDayDatas(first: ${first}, orderBy: date, orderDirection: desc) { ` +
      "token { id symbol } date priceUSD dailyVolumeUSD } }"
  );
  return data.tokenDayDatas || [];
}

/** Latest-day volume + txns per pair, plus 7d history for volume bars. */
export async function getPairDayDatas(first = 200) {
  const data = await gql(
    `{ pairDayDatas(first: ${first}, orderBy: date, orderDirection: desc) { ` +
      "pairAddress date dailyVolumeUSD dailyTxns reserveUSD } }"
  );
  return data.pairDayDatas || [];
}
