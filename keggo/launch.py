"""Launch Integrity Engine: compares sale price, listing price, liquidity, early trading and valuation."""
import datetime as dt
from . import cg, signals as S

META = ("endpoint", "params", "fetched_at", "sha256")


def analyze(token: str, sale_price=None):
    token, info = S._resolve(token.strip())
    pools = cg.fetch(f"{S.NET}/tokens/{token}/pools", {"page": 1})
    plist = pools["body"].get("data") or []
    if not plist:
        raise ValueError("No pools found for this token")
    top = max(plist, key=lambda x: S._f(((x.get("attributes") or {}).get("volume_usd") or {}).get("h24")) or 0)
    a = top["attributes"]
    pool = a.get("address") or top["id"].replace("solana_", "")
    created, age, params = a.get("pool_created_at"), None, {"aggregate": 1, "limit": 24, "currency": "usd"}
    if created:
        t = dt.datetime.fromisoformat(created.replace("Z", "+00:00"))
        age = (dt.datetime.now(dt.timezone.utc) - t).total_seconds() / 3600
        params["before_timestamp"] = int(t.timestamp() + 24 * 3600)  # first 24h of trading
    oh = cg.fetch(f"{S.NET}/pools/{pool}/ohlcv/hour", params)
    rows = sorted((((oh["body"].get("data") or {}).get("attributes") or {}).get("ohlcv_list")) or [], key=lambda r: r[0])
    first = next((r for r in rows if r[1]), None)
    launch_p = first[1] if first else None
    peak = max((r[2] for r in rows), default=None)
    early_vol = sum(r[5] for r in rows) if rows else None
    now_p, liq, fdv = S._f(a.get("base_token_price_usd")), S._f(a.get("reserve_in_usd")), S._f(a.get("fdv_usd"))
    sale = S._f(sale_price)
    m = {"pool": pool, "pool_age_hours": age, "sale_price_usd": sale, "launch_price_usd": launch_p,
         "listing_vs_sale_multiple": launch_p / sale if launch_p and sale else None,
         "peak_price_24h_usd": peak, "peak_multiple": peak / launch_p if peak and launch_p else None,
         "price_now_usd": now_p, "drawdown_from_peak_pct": (1 - now_p / peak) * 100 if now_p and peak else None,
         "early_volume_usd": early_vol, "liquidity_usd": liq,
         "early_volume_to_liquidity": early_vol / liq if early_vol and liq else None,
         "first_hour_volume_share": rows[0][5] / early_vol if rows and early_vol else None,
         "fdv_usd": fdv, "fdv_to_liquidity": fdv / liq if fdv and liq else None}
    sig = []
    add = lambda n, pts, d: sig.append({"signal": n, "points": pts, "detail": d})
    x = m["listing_vs_sale_multiple"]
    if x and x > 10: add("listing_far_above_sale", 25, f"listed at {x:.1f}x the public-sale price: early buyers hold huge gains (dump pressure)")
    elif x and x > 3: add("listing_above_sale", 12, f"listed at {x:.1f}x the public-sale price")
    elif x and x < 0.5: add("listing_below_sale", 15, f"listed at {x:.2f}x the public-sale price: sale buyers underwater")
    if m["peak_multiple"] and m["peak_multiple"] >= 5 and m["drawdown_from_peak_pct"] and m["drawdown_from_peak_pct"] >= 70:
        add("pump_and_collapse", 25, f"price spiked {m['peak_multiple']:.1f}x in the first 24h and is now {m['drawdown_from_peak_pct']:.0f}% below peak")
    r = m["early_volume_to_liquidity"]
    if r and r > 50: add("early_volume_vs_liquidity", 15, f"first-24h volume was {r:.0f}x current liquidity")
    h = m["first_hour_volume_share"]
    if h and h > 0.6: add("first_hour_spike", 10, f"{h*100:.0f}% of early volume came in the first hour (sniper-style launch)")
    f = m["fdv_to_liquidity"]
    if f and f > 500: add("valuation_vs_liquidity", 20, f"valuation is {f:.0f}x pool liquidity: price is easy to move")
    elif f and f > 100: add("valuation_vs_liquidity", 10, f"valuation is {f:.0f}x pool liquidity")
    total = min(100, sum(x["points"] for x in sig))
    return {"token": token, "risk_score": total, "risk_label": "LOW" if total < 25 else "ELEVATED" if total < 55 else "HIGH",
            "signals": sig, "metrics": m, "evidence": [{k: e[k] for k in META} for e in (info, pools, oh)]}
