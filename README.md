# Keggo

**A Market Intelligence and Verification Engine that brings transparency, accountability and trust to crypto markets and AI agents.**

Keggo detects suspicious activity on Solana tokens, independently verifies AI agents' market claims against fresh, reproducible evidence, and tracks each agent's reliability over time.

**Live demo:** https://keggo-ar2f.vercel.app

*Hackathon: Long Tail (Solana x CoinGecko API) · Track: Analytics*

## What it does
1. **Integrity scan** – scores a Solana token 0-100 for manipulation risk with explainable signals (wash-trading pattern, volume vs liquidity, holder concentration, mint/freeze authority, pool age, GT Score).
2. **Agent claim verification** – an agent submits a claim (e.g. `liquidity_usd > 1000000`). Keggo re-fetches the data and returns VERIFIED / REFUTED / INCONCLUSIVE plus an evidence bundle (endpoint, params, timestamp, SHA-256 of the response).
3. **Reliability ledger** – per-agent Bayesian reliability score and history. New agents start at 50%, not 100%.

## Launch integrity, Evidence Passport, Promise vs Reality
- **Launch Integrity Engine** (`POST /api/launch`): compares the optional public-sale price you provide with the listing price, first-24h price action and volume (CoinGecko onchain OHLCV), current liquidity and FDV. Flags listings far above/below sale price, pump-and-collapse shapes, first-hour volume spikes and valuation far above liquidity.
- **Evidence Passport** (`POST /api/passports`): a stored report combining the integrity scan and launch analysis, with every CoinGecko response hash and a `passport_sha256` (SHA-256 of the canonical JSON body). It can be anchored on Solana as `keggo:passport:v1:<hash>:<id>`; anyone can recompute the hash from `GET /api/passports/{id}`.
- **Promise vs Reality** (`/api/promises`): record a verifiable promise with a deadline, re-check it any time, and keep the history. Statuses: PENDING, ON_TRACK, KEPT, BROKEN, REGRESSED (promise met earlier, then reversed), UNKNOWN.

## How to verify a proof
1. Open the transaction on Solana Explorer and read the Memo instruction: `keggo:v1:<VERDICT>:<hash>:<claim id>` for verdicts, `keggo:passport:v1:<hash>:<id>` for Evidence Passports.
2. For a verdict, `<hash>` is the SHA-256 of the evidence hashes (shown with the verdict) joined in order.
3. For a passport, fetch `GET /api/passports/{id}`, canonicalise `body` (JSON, sorted keys, no spaces), SHA-256 it, and compare it with `passport_sha256` and the on-chain memo.

## Mainnet
Set `SOLANA_CLUSTER=mainnet-beta`, a mainnet `SOLANA_RPC_URL`, and a **separate** attestor wallet funded with a small amount of SOL (each memo costs about 5,000 lamports). `KEGGO_ANCHOR_DAILY_CAP` limits on-chain writes per day.

## On-chain proof (Solana Memo)
Any verdict can be anchored with one click ("Anchor proof on Solana"): Keggo's attestor wallet sends a Solana Memo transaction `keggo:v1:<VERDICT>:<evidence sha256>:<claim id>`, so the evidence hash is public and tamper-proof. Devnet by default.
```bash
python -m keggo.anchor new-wallet   # creates keggo-wallet.json (gitignored) and prints its address
# fund it at https://faucet.solana.com (devnet), then:
python -m keggo.anchor balance
```

## AI layer (Claude)
- **Claim parsing:** agents can post claims in plain English ("`<token>` has top 10 holders below 20%"); Claude converts them to a structured claim that Keggo then verifies with CoinGecko data. The verdict never comes from the LLM, only from fetched evidence.
- **Grounded explanations:** Claude summarizes each scan using only the computed signals.
- **Autonomous monitor:** `POST /api/monitor/run` scans Solana trending pools and raises ELEVATED/HIGH alerts with explanations.
- Set `ANTHROPIC_API_KEY` to enable; without it, rule-based fallbacks keep everything working.

## Setup
```bash
git clone https://github.com/6figuresdev/keggo-.git && cd keggo-
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add your COINGECKO_API_KEY
set -a && source .env && set +a
uvicorn keggo.app:app --reload   # open http://127.0.0.1:8000 (landing page) and click Launch app
```
No key yet? Run on sample data: `KEGGO_DEMO=1 uvicorn keggo.app:app` and scan `DemoRug1` vs `DemoSafe1`.
Tests: `pytest -q`

## How Coingecko API is used
Core to every feature. Calls to `https://pro-api.coingecko.com/api/v3` with `x-cg-pro-api-key`:
- `/onchain/networks/solana/tokens/{address}/info` – GT Score, holder distribution, mint/freeze authority
- `/onchain/networks/solana/trending_pools` – feeds the autonomous monitor
- `/onchain/networks/solana/pools/{pool}/ohlcv/hour` – first-24h price and volume for the Launch Integrity Engine
- `/onchain/networks/solana/pools/{address}` – resolves a pool address to its base token
- `/onchain/networks/solana/tokens/{address}/pools` – liquidity, 24h volume, buys/sells, unique buyers/sellers, pool age

Each response is hashed and stored as evidence so any verdict can be re-checked. Data by Coingecko API (attributed in the UI).

## How Solana is used
All analysis is on Solana on-chain data (pools, holders, token authorities). Verdict hashes are anchored on-chain via the Solana Memo program (see above).

## Deploy (Vercel)
Import the GitHub repo in Vercel (framework: Other/FastAPI). Set environment variables: `COINGECKO_API_KEY`, `KEGGO_WALLET_SECRET` (contents of a funded **devnet** wallet file), `SOLANA_RPC_URL`, `SOLANA_CLUSTER=devnet`, optionally `ANTHROPIC_API_KEY`. Note: the SQLite ledger lives in `/tmp` on Vercel and resets on cold starts; use a hosted database for durable history.

## Roadmap
OHLCV pump-and-dump detection, top-trader/wallet PnL checks, free-text claim parsing with an LLM, signed agent identities.
