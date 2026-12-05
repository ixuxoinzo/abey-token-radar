# Abey Foundation Grant — Application Draft

> DRAFT — not submitted. Personal data is intentionally left blank.
> Fill every `[ISI MANUAL]` field by hand before submitting.
> Do NOT submit this file as-is.

## Applicant

- Name: `[ISI MANUAL]`
- Email: `[ISI MANUAL]`
- Website / GitHub: `[ISI MANUAL]` (project repo:
  `https://github.com/ixuxoinzo/abey-token-radar` — goes live with first push)
- Wallet (ABEY/EVM, for disbursement): `[ISI MANUAL]`
- X / Twitter: `[ISI MANUAL]`
- Telegram / Discord: `[ISI MANUAL]`

## Project

**Abey Analytics & Token Radar** — the missing analytics layer for
ABEYCHAIN: a live dashboard (TVL, 24h volume, pairs, tokens) plus a
transparent 0–100 token scoring engine with on-chain risk checks for
every pair on XSwap, the chain's main DEX.

## Problem

Abey has no analytics standard. DexScreener does not index the chain,
DefiLlama does not track its TVL, and the only pair data lives inside
the XSwap app itself. A user cannot answer basic questions — "what is
the TVL?", "which pair is actually trading?", "is this token's owner
still live?" — without digging through a block explorer. That is why
the ecosystem looks dead even when it is not: on 5 Dec 2026 XSwap had
$192k TVL and $3.9k daily volume, but no public page showed it.

## Solution

A free, open-source, no-API-key tool that:

1. Reads XSwap data from the public subgraph
   (`graph.abeychain.com/subgraphs/name/xswapv20`) and verifies it
   against the public RPC (`rpc.abeychain.com`) — factory enumeration
   on-chain matches the subgraph pair set exactly (9 pairs).
2. Scores every pair 0–100 (liquidity, 24h volume, momentum, activity,
   pair age, market cap) with a published, reproducible formula.
3. Runs on-chain risk checks: token owner, mint/pause/blacklist
   selectors in bytecode, LP burn share, and a $100 sell quote against
   live reserves (router-free constant-product math).
4. Publishes a self-contained dashboard (no external JS/CSS) that opens
   from disk or GitHub Pages.

Real findings from the live build: XT's owner is still live and the
token is mintable + pausable; XT and ITW each exist twice on XSwap
under the same symbol (address verification matters); the top pair's
LP is 0% burned.

## Architecture

```
XSwap subgraph (GraphQL, free) ─┐
                                 ├─> scan.py ─> score (0-100) + risk ─> scans/*.json
Abey RPC (eth_call, free) ──────┘                                        │
                                                                         └─> dashboard.py ─> dashboard.html
```

- Python 3, stdlib + `requests` only. No wallet, no funds, no keys.
- `radar.py scan` — full scan (~25s). `radar.py check <token>` —
  per-token report. `radar.py dashboard` — static dashboard.
- Tests: 25/25 passing (19 unit + 6 live against RPC/subgraph).
- License: MIT, fully open source.

## Milestones

### M1 — Dashboard analytics live (DELIVERED with this application)

- Live dashboard: TVL, 24h volume, pair/token counts, top tokens.
- On-chain verification: factory `allPairsLength()` + `allPairs(i)`
  vs subgraph (9/9 match).
- Public repo + README + scoring methodology.
- Demo: `dashboard.html` in the repo (built from a real scan).

### M2 — Token Radar + risk scoring (DELIVERED with this application)

- 0–100 scoring for all 9 pairs, Abey-tuned thresholds, published formula.
- On-chain risk checks (owner / mint / pause / LP burn / sell quote).
- CLI `check` command + 25/25 tests (unit + live).

### M3 — Operations: daily scans, monitoring, docs (4 weeks after approval)

- Scheduled daily scan (public, committed to the repo) so the
  dashboard never goes stale.
- Pair/token watchlist + change log (new pairs, big TVL moves).
- Docs polish + short demo video.
- Final report to the Foundation.

## Budget (PROPOSAL)

The program publishes no fixed amounts; the figures below are a
proposal, open to negotiation. Milestone-gated (25–30% on onboarding,
rest on delivery, per the program's model).

| Milestone | Amount (USD) | Status |
|---|---|---|
| M1 — Dashboard analytics live | $750 | Delivered (demo attached) |
| M2 — Token Radar + risk scoring | $1,000 | Delivered (tests passing) |
| M3 — Daily scans, monitoring, docs | $1,250 | To be done after approval |
| **Total** | **$3,000** | |

No funds are requested for infrastructure: the RPC, subgraph, hosting
(GitHub Pages) and tooling are all free. The budget is builder time only.

## Team

- `[ISI MANUAL]` — solo developer. Prior work: AVAX Token Radar
  (Avalanche Team1 Mini Grant, submitted 30 Nov 2026; same scoring
  pattern, re-tuned for Abey), x402-guard, agent-identity-kit.
  Repos: `https://github.com/ixuxoinzo`.

## Open-source commitment

All code is MIT-licensed and public. No part is closed-source.

## Links

- Repo: `https://github.com/ixuxoinzo/abey-token-radar`
  (live after first push; local build verified 5 Dec 2026)
- Live demo: `dashboard.html` in the repo (GitHub Pages URL to be added
  after Pages is enabled)
- XSwap subgraph: `https://graph.abeychain.com/subgraphs/name/xswapv20`
- Abey RPC: `https://rpc.abeychain.com` (chain 179)
