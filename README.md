# Keggo

**A Market Intelligence and Verification Engine that brings transparency, accountability and trust to crypto markets and AI agents.**

Keggo detects suspicious activity on Solana tokens, independently verifies AI agents' market claims against fresh, reproducible evidence, and tracks each agent's reliability over time.

*Hackathon: Long Tail (Solana x CoinGecko API) · Track: Analytics*

## What it does
1. **Integrity scan** – scores a Solana token 0-100 for manipulation risk with explainable signals (wash-trading pattern, volume vs liquidity, holder concentration, mint/freeze authority, pool age, GT Score).
2. **Agent claim verification** – an agent submits a claim (e.g. `liquidity_usd > 1000000`). Keggo re-fetches the data and returns VERIFIED / REFUTED / INCONCLUSIVE plus an evidence bundle (endpoint, params, timestamp, SHA-256 of the response).
3. **Reliability ledger** – per-agent Bayesian reliability score and history. New agents start at 50%, not 100%.

## Setup
```bash
git clone https://github.com/6figuresdev/keggo-.git && cd keggo-
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add your COINGECKO_API_KEY
set -a && source .env && set +a
uvicorn keggo.app:app --reload   # open http://127.0.0.1:8000
```
No key yet? Run on sample data: `KEGGO_DEMO=1 uvicorn keggo.app:app` and scan `DemoRug1` vs `DemoSafe1`.
Tests: `pytest -q`

## How Coingecko API is used
Core to every feature. Calls to `https://pro-api.coingecko.com/api/v3` with `x-cg-pro-api-key`:
- `/onchain/networks/solana/tokens/{address}/info` – GT Score, holder distribution, mint/freeze authority
- `/onchain/networks/solana/tokens/{address}/pools` – liquidity, 24h volume, buys/sells, unique buyers/sellers, pool age

Each response is hashed and stored as evidence so any verdict can be re-checked. Data by Coingecko API (attributed in the UI).

## How Solana is used
All analysis is on Solana on-chain data (pools, holders, token authorities). Verdicts are structured so their evidence hash can be anchored on-chain (roadmap).

## Roadmap
Anchor verdict hashes on Solana via Memo, OHLCV pump-and-dump detection, top-trader/wallet PnL checks, free-text claim parsing with an LLM, signed agent identities.
