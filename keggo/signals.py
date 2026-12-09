"""Collect on-chain metrics for a Solana token and score manipulation risk with explainable signals."""
import datetime as dt
import httpx
from . import cg

NET = "/onchain/networks/solana"


def _off(v):
    return v in (None, False, "", "no", "none", "null", "0", 0)


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _resolve(addr: str):
    """Accept a token address, or a pool address (resolved to its base token)."""
    try:
        return addr, cg.fetch(f"{NET}/tokens/{addr}/info")
    except httpx.HTTPStatusError as e:
        if e.response.status_code != 404:
            raise
    pool = cg.fetch(f"{NET}/pools/{addr}")
    bt = ((((pool["body"].get("data") or {}).get("relationships") or {}).get("base_token") or {}).get("data") or {}).get("id", "")
    if not bt.startswith("solana_"):
        raise ValueError("Address not found on Solana (expected a token or pool address)")
    return bt[7:], cg.fetch(f"{NET}/tokens/{bt[7:]}/info")


def collect(token: str):
    token, info = _resolve(token.strip())
    pools = cg.fetch(f"{NET}/tokens/{token}/pools", {"page": 1})
    a = (info["body"].get("data") or {}).get("attributes", {})
    plist = pools["body"].get("data") or []
    # use the pool with the most 24h volume, not whichever the API lists first
    vol24 = lambda x: _f(((x.get("attributes") or {}).get("volume_usd") or {}).get("h24")) or 0
    p = (max(plist, key=vol24) if plist else {}).get("attributes", {})
    tx = (p.get("transactions") or {}).get("h24") or {}
    created, age = p.get("pool_created_at"), None
    if created:
        t = dt.datetime.fromisoformat(created.replace("Z", "+00:00"))
        age = (dt.datetime.now(dt.timezone.utc) - t).total_seconds() / 3600
    m = {
        "liquidity_usd": _f(p.get("reserve_in_usd")),
        "volume_24h_usd": _f((p.get("volume_usd") or {}).get("h24")),
        "buys_24h": tx.get("buys"), "sells_24h": tx.get("sells"),
        "buyers_24h": tx.get("buyers"), "sellers_24h": tx.get("sellers"),
        "top10_holder_pct": _f(((a.get("holders") or {}).get("distribution_percentage") or {}).get("top_10")),
        "mint_authority_active": (not _off(a["mint_authority"])) if "mint_authority" in a else None,
        "freeze_authority_active": (not _off(a["freeze_authority"])) if "freeze_authority" in a else None,
        "gt_score": _f(a.get("gt_score")), "pool_age_hours": age,
        "token_address": token, "holder_count": (a.get("holders") or {}).get("count"), "gt_verified": a.get("gt_verified"),
    }
    return m, [info, pools]


def score(m: dict):
    sig = []

    def add(name, pts, detail):
        sig.append({"signal": name, "points": pts, "detail": detail})

    txs = (m.get("buys_24h") or 0) + (m.get("sells_24h") or 0)
    wallets = (m.get("buyers_24h") or 0) + (m.get("sellers_24h") or 0)
    if txs >= 200 and wallets and txs / wallets > 8:
        add("wash_trading_pattern", 25, f"{txs} trades from only {wallets} wallets ({txs/wallets:.0f} trades/wallet)")
    liq, vol = m.get("liquidity_usd"), m.get("volume_24h_usd")
    if liq and vol:
        r = vol / liq
        if r > 100: add("volume_vs_liquidity", 20, f"24h volume is {r:.0f}x pool liquidity")
        elif r > 30: add("volume_vs_liquidity", 10, f"24h volume is {r:.0f}x pool liquidity")
    t10 = m.get("top10_holder_pct")
    if t10 is not None and t10 > 30 and ((m.get("holder_count") or 0) >= 100000 or m.get("gt_verified")):
        add("holder_concentration", 5, f"top 10 holders own {t10:.1f}%, but the token is widely held/verified, so these are likely exchange or protocol wallets")
    elif t10 is not None and t10 > 50: add("holder_concentration", 25, f"top 10 holders own {t10:.1f}%")
    elif t10 is not None and t10 > 30: add("holder_concentration", 12, f"top 10 holders own {t10:.1f}%")
    if m.get("mint_authority_active"): add("mint_authority", 15, "mint authority still active: supply can be inflated")
    if m.get("freeze_authority_active"): add("freeze_authority", 10, "freeze authority active: wallets can be frozen")
    if (m.get("pool_age_hours") or 1e9) < 24: add("new_pool", 10, f"pool is {m['pool_age_hours']:.0f}h old")
    if m.get("gt_score") is not None and m["gt_score"] < 40: add("low_gt_score", 10, f"GT Score {m['gt_score']:.0f}/100")
    total = min(100, sum(s["points"] for s in sig))
    label = "LOW" if total < 25 else "ELEVATED" if total < 55 else "HIGH"
    return total, label, sig
