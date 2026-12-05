// On-chain risk checks for Abey / XSwap — router-free.
// Port of src/risk.py. Read-only eth_call against the public Abey RPC
// plus static bytecode inspection. No transactions, no wallet, no funds.

import {
  SEL,
  ethGetCode,
  getPairState,
  getTokenOnchain,
  getTokenOwner,
  sellQuote,
} from "./rpc.js";

const SELECTORS = {
  MINTABLE: SEL.mint,
  PAUSABLE: SEL.pause,
  UNPAUSABLE: SEL.unpause,
  BLACKLISTABLE: SEL.blacklist,
};

/** Pure function: which risk-relevant selectors appear in bytecode. */
export function selectorsPresent(code) {
  if (!code || code === "0x") return [];
  const lowered = code.toLowerCase();
  return Object.entries(SELECTORS)
    .filter(([, sel]) => lowered.includes("0x" + sel) || lowered.includes(sel))
    .map(([name]) => name);
}

export async function checkToken(token) {
  const meta = await getTokenOnchain(token);
  const code = await ethGetCode(token);
  const present = selectorsPresent(code);
  const owner = await getTokenOwner(token);
  const findings = [];
  if (owner) {
    findings.push({
      code: "OWNER_NOT_RENOUNCED",
      severity: "warn",
      detail: `owner() returns ${owner} - an owner can still change the contract`,
    });
  } else {
    findings.push({
      code: "OWNER_UNKNOWN_OR_RENOUNCED",
      severity: "info",
      detail: "owner() call reverted or returned the zero address - no active owner detected",
    });
  }
  if (present.includes("MINTABLE")) {
    findings.push({
      code: "MINTABLE",
      severity: "warn",
      detail: "mint(address,uint256) selector present in bytecode - supply can grow if the minter is live",
    });
  }
  if (present.includes("PAUSABLE")) {
    findings.push({
      code: "PAUSABLE",
      severity: "warn",
      detail: "pause() selector present in bytecode - transfers can be halted",
    });
  }
  if (present.includes("BLACKLISTABLE")) {
    findings.push({
      code: "BLACKLISTABLE",
      severity: "warn",
      detail: "blacklist selector present in bytecode - addresses can be blocked",
    });
  }
  if (!code || code === "0x") {
    findings.push({
      code: "NO_CODE",
      severity: "high",
      detail: "address has no contract code on Abey mainnet",
    });
  }
  return {
    token,
    symbol: meta.symbol,
    name: meta.name,
    decimals: meta.decimals,
    total_supply: meta.totalSupply === null ? null : meta.totalSupply.toString(),
    owner,
    risk_selectors: present,
    findings,
  };
}

/**
 * Live pair risk report: LP burn + $100 sell quote vs live reserves.
 * Pass the already-fetched pair state to avoid a second RPC round-trip.
 */
export async function checkPair(pair, baseAddress, baseDecimals, basePriceUsd, sellUsd = 100.0, state = null) {
  const st = state || (await getPairState(pair));
  const findings = [];
  const lpTotal = st.lpTotalSupply || 0n;
  const lpDead = st.lpDeadBalance || 0n;
  const burnedPct = lpTotal > 0n ? (Number(lpDead) / Number(lpTotal)) * 100 : 0.0;
  if (burnedPct >= 90) {
    findings.push({ code: "LP_MOSTLY_BURNED", severity: "info", detail: `${burnedPct.toFixed(1)}% of LP tokens held by the dead address` });
  } else if (burnedPct >= 10) {
    findings.push({ code: "LP_PARTLY_BURNED", severity: "info", detail: `only ${burnedPct.toFixed(1)}% of LP tokens held by the dead address` });
  } else {
    findings.push({ code: "LP_NOT_BURNED", severity: "warn", detail: `only ${burnedPct.toFixed(2)}% of LP tokens are burned - LP can be pulled` });
  }
  let quote = null;
  if (basePriceUsd && basePriceUsd > 0 && baseDecimals !== null && baseDecimals !== undefined) {
    const token0 = (st.token0 || "").toLowerCase();
    const isToken0Base = token0 === baseAddress.toLowerCase();
    const reserveIn = isToken0Base ? st.reserve0 : st.reserve1;
    const reserveOut = isToken0Base ? st.reserve1 : st.reserve0;
    // amountIn in raw units: sellUsd / price tokens, scaled by decimals.
    // Computed via float then BigInt — relative error ~1e-16, irrelevant for impact %.
    const amountIn = BigInt(Math.floor((sellUsd / basePriceUsd) * 10 ** baseDecimals));
    quote = sellQuote(reserveIn, reserveOut, amountIn);
    quote = { ...quote, amountOut: quote.amountOut.toString(), sell_usd: sellUsd, amount_in_tokens: Number(amountIn) / 10 ** baseDecimals };
    const impact = quote.priceImpactPct;
    if (impact === null) {
      findings.push({ code: "SELL_QUOTE_FAILED", severity: "warn", detail: quote.reason || "could not quote the sell" });
    } else if (impact > 25) {
      findings.push({ code: "SELL_IMPACT_HIGH", severity: "high", detail: `selling $${sellUsd.toFixed(0)} moves the price ${impact.toFixed(1)}% - thin exit` });
    } else if (impact > 10) {
      findings.push({ code: "SELL_IMPACT_MEDIUM", severity: "warn", detail: `selling $${sellUsd.toFixed(0)} moves the price ${impact.toFixed(1)}%` });
    } else {
      findings.push({ code: "SELL_QUOTE_OK", severity: "info", detail: `selling $${sellUsd.toFixed(0)} moves the price ${impact.toFixed(1)}% (quote assumes no transfer tax)` });
    }
  } else {
    findings.push({ code: "SELL_QUOTE_SKIPPED", severity: "info", detail: "no base price or decimals - sell quote skipped" });
  }
  return {
    pair,
    reserve0: st.reserve0.toString(),
    reserve1: st.reserve1.toString(),
    lp_total_supply: lpTotal.toString(),
    lp_dead_balance: lpDead.toString(),
    lp_burned_pct: Math.round(burnedPct * 100) / 100,
    sell_quote: quote,
    findings,
  };
}
