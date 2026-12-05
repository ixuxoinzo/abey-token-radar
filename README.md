# Abey Analytics & Token Radar

Dashboard analytics + token scoring for **XSwap on ABEYCHAIN**
(chain 179). It fetches live DEX data from the XSwap subgraph,
verifies it against the public Abey RPC, scores each pair 0–100 with
a transparent, reproducible formula, flags common risks, and runs
on-chain risk checks — all without a wallet, API key, or any capital.

**Live data only. No mocked data, no API keys, no paid services.**
If the RPC or the subgraph is unreachable, the tool fails loudly
instead of inventing numbers.

> Scores are a research aid, not investment advice. A high score means
> the pair is liquid, active and stable *right now* — it does not mean
> the token is safe. Always read the risk findings (see
> [Limitations](#limitations)).

## Node.js app (the live website)

The website is a Node.js server (zero dependencies, Node 18+) that
renders CoinGecko-style market-data pages from **live** subgraph + RPC
data on every request (60-second in-memory cache). No static HTML is
the product anymore — `index.html`, `tokens/` and `analytics/` in this
repo are the old static build, kept for reference only.

```bash
npm install   # no dependencies — verifies package.json only
npm start     # serves http://localhost:3000 (override with PORT=8080)
npm test      # scoring port check (JS == Python) + live smoke test
```

Routes: `/` (Overview) · `/tokens` (ranked pairs + breakdowns) ·
`/analytics` (TVL/volume/concentration/risk) · `/api/scan` (raw scan
JSON) · `/health`.

How it works: `server.js` serves the pages; `lib/scan.js` runs the full
scan (subgraph + on-chain verification + scoring + risk, ported from
`src/`); `lib/views.js` renders the pages; `public/style.css` is the
light CoinGecko-style theme. If a live scan fails, the server keeps
serving the last good scan (or the bundled fallback scan) and says so
on the page — it never invents numbers.

### Deploying (hosting is the only missing piece)

The app is a standard Node server — no build step, no database, no
secrets. Any of these works; pick one and set the start command to
`npm start` (the host provides `PORT`):

- **Render** — New Web Service → connect this repo → Runtime Node →
  Start Command `npm start` (free tier sleeps when idle; first load
  after sleep takes ~10s while the scan runs).
- **Railway** — New Project → deploy from GitHub → it detects Node
  and runs `npm start`; `PORT` is provided automatically.
- **Vercel** — ready: `api/index.js` is a zero-dependency Serverless
  Function that reuses the same handler as `server.js`, and `vercel.json`
  routes every path to it. Import this repo in Vercel (Hobby, no card),
  no build step, no env vars (`PORT` is automatic). Cold-start note:
  a full live scan takes ~9s but a Hobby function is limited to 10s,
  so the first hit serves the bundled last-good scan immediately
  (with a truthful "Live data is refreshing" banner + timestamp) and
  refreshes in the background; later hits serve live data from the
  60s cache. It never answers with an error page or a fake timestamp.
  Prefer Vercel for zero changes.
- **Fly.io / VPS** — `npm start` behind any reverse proxy; set
  `PORT` and keep the process alive with systemd/pm2.

## Python CLI (scan tooling)

The Python code in `src/` is the original scanner the Node server was
ported from, and still works standalone:

| Command | What it does |
|---|---|
| `python3 radar.py scan` | Scores all 9 XSwap pairs; prints a ranked table, saves JSON to `scans/<timestamp>.json` |
| `python3 radar.py check <token-address>` | Full report for one token: every XSwap pair it is in, scored + risk findings; saves JSON to `scans/check-<address>-<timestamp>.json` |
| `python3 radar.py dashboard [scan.json]` | Builds a self-contained `dashboard.html` from a scan — no external JS/CSS, opens from disk (`file://`) or GitHub Pages |
| `python3 tests/run_tests.py` | Full test suite (unit + live); `--no-live` skips the live RPC/subgraph tests |

## Verified live state (5 Dec 2026)

| Fact | Value | How verified |
|---|---|---|
| Chain | ABEYCHAIN mainnet, chain ID 179 (0xb3) | `eth_chainId` + `net_version` on `https://rpc.abeychain.com` |
| Current block | ~35,313,598 | `eth_blockNumber` |
| XSwap factory | `0x3c59d77536B00e753c81A710b395ba581Bc953e9` | `eth_getCode` returns a contract; `allPairsLength()` == 9; `allPairs(0..8)` matches the subgraph pair set exactly |
| XSwap subgraph | `graph.abeychain.com/subgraphs/name/xswapv20` | live GraphQL: factory `pairCount` 9, TVL, pairs, tokens |
| TVL / volume 24h | ~$192k / ~$2.0k | subgraph `uniswapFactories` + `uniswapDayDatas` |
| Pairs / tokens | 9 / 9 | subgraph + on-chain enumeration agree |
| Top pair | WABEY/USDA, ~$105k liquidity, score 76 (B) | live scan |
| WABEY (wrapped ABEY) | `0x820db320777A35f3b3FfF4Fc5B83aC36FD75A625` | XSwap app bundle + on-chain |
| XSwap router | **NOT FOUND** | see below |

## XSwap router — not found (what was tried)

The router address could not be located from any public source.
Attempts, all documented so nobody repeats them blindly:

1. Web search for "XSwap Abey factory router contract address" — only
   2021 launch press releases, no addresses.
2. `xswap.com` landing page — marketing site, no contract addresses.
3. `app.xswap.com` JS bundle (1.6 MB) — token addresses found (WABEY,
   USDA, XT, ITW, NOS, VOXL), but no router/factory constants.
4. `abeyscan.com` Blockscout API — `/api/v2/search`, `/api/v2/stats`,
   `/api?module=stats` all return 404 on this instance.
5. GitHub orgs `AbeyFoundation` / `abeychain` — no DEX core repo;
   `xswap-mining-contract` holds only XT staking/mining contracts.
6. XSwap whitepaper PDF — no contract addresses.

Consequence: all on-chain reads are router-free. Sell quotes use
constant-product math from live pair reserves (see `src/abey.py`
`sell_quote`). If the router address surfaces later, add it to
`src/abey.py` and extend the sell check with a real router quote.

## Requirements

- Python 3.10+ (developed on 3.12)
- `requests` (`pip install requests`) — the only third-party dependency
- Internet access. No API keys, no accounts, no paid services.

```bash
git clone https://github.com/ixuxoinzo/abey-token-radar.git
cd abey-token-radar
pip install requests
python3 radar.py scan
python3 radar.py dashboard   # opens dashboard.html
```

## How the score works

Full methodology: [`src/SCORE.md`](src/SCORE.md). Summary — six factors,
each capped at its max, total capped at 100 (thresholds re-tuned for
Abey's tiny scale — whole-DEX TVL ~$192k):

| Factor | Max | What it measures |
|---|---|---|
| Liquidity | 25 | Pair `reserveUSD` |
| Volume 24h | 20 | Pair `dailyVolumeUSD` (latest day) |
| Momentum | 15 | Base-token `priceUSD` change, today vs yesterday |
| Activity | 15 | Pair `dailyTxns` (total; no buy/sell split in the subgraph) |
| Pair age | 10 | `createdAtTimestamp` |
| Market cap | 15 | On-chain `totalSupply` × `priceUSD` |

Grades: **A** 80–100 (strong) · **B** 65–79 (solid) · **C** 50–64 (mixed) ·
**D** 35–49 (weak) · **F** 0–34 (avoid).

**Missing data scores 0 for that factor** and the breakdown reason says so.
Nothing is estimated or filled in.

**Risk flags are informational — they do NOT change the score**, so the
number stays reproducible from the breakdown alone. Abey-specific flags:
`DUPLICATE_SYMBOL` (XT and ITW each exist twice on XSwap — always verify
the contract address, not the symbol) and `ZERO_VOLUME_24H`.

## On-chain risk checks (`src/risk.py`)

Read-only `eth_call` against the public RPC — no wallet, no funds:

- Token `owner()` — warns when a live owner exists (XT's owner is live:
  `0x73a56f58cb7db5bde277c75c8b82d4ba9bb5e82c`).
- Bytecode selectors: `mint` / `pause` / `blacklist` presence (XT is
  mintable + pausable — verified on-chain).
- LP burn: share of the pair's LP tokens held by the dead address
  (top pair: 0% burned — LP can be pulled).
- $100 sell quote vs live reserves (constant-product, 0.3% fee).

## Data sources

- XSwap subgraph: `https://graph.abeychain.com/subgraphs/name/xswapv20`
  (pairs, tokens, day data — free, no key)
- Abey RPC: `https://rpc.abeychain.com` (chain 179 — factory/pair/token
  reads, verification)
- XSwap app token list: `https://app.xswap.com/token_list.json`

## Limitations (stated plainly)

- **DexScreener does not index Abey** — there is no `chainId: "abey"`
  in its API, so all data comes from the subgraph + RPC instead.
- **Subgraph `tokens.totalSupply` is unreliable** (nearly every token
  reports the same placeholder value). Market cap always uses on-chain
  `totalSupply()` instead.
- **Holder concentration is not computed.** It needs a full-history
  Transfer-log scan (35M+ blocks, 500-block RPC range limit) or an
  indexer. Check holders on
  [abeyscan.com](https://abeyscan.com).
- **Sell quotes assume no transfer tax.** A taxed token can still
  honeypot; the quote is a liquidity check, not a swap test.
- **The subgraph's `dailyVolumeUSD` can be $0 for pairs that still show
  transactions** (seen on XT/USDA, USDA/ITW) — reported as-is and flagged
  `ZERO_VOLUME_24H`; the cause (pricing vs. mint/burn txns) is not
  established.
- **No buy/sell split** exists in the subgraph, so Activity scores on
  total transactions only.
- Market cap == FDV here (no circulating-supply data), so no dilution
  penalty is applied.

## Grant

Built for the Abey Foundation Grants Program (rolling, milestone-based).
Application draft (applicant details filled in, not yet submitted):
[`GRANT-DRAFT.md`](GRANT-DRAFT.md).

## License

MIT — see [`LICENSE`](LICENSE).
