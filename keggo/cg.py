"""CoinGecko API client. Every call returns an evidence record (endpoint, params, time, sha256)."""
import os, json, hashlib, datetime as dt
import httpx

BASE = "https://pro-api.coingecko.com/api/v3"


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _sha(body) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _demo(path: str) -> dict:
    rug = "DemoRug" in path
    ago = lambda h: (_now() - dt.timedelta(hours=h)).isoformat()
    if "trending_pools" in path:
        return {"data": [{"relationships": {"base_token": {"data": {"id": f"solana_{n}"}}}} for n in ("DemoRug1", "DemoSafe1")]}
    if "/ohlcv/" in path:
        t = int(_now().timestamp()) - 6 * 3600
        c = ([[t, .0001, .0004, .0001, .0003, 900000], [t + 3600, .0003, .0010, .0003, .0007, 1200000],
              [t + 7200, .0007, .0008, .0002, .0003, 700000], [t + 10800, .0003, .0003, .0001, .00012, 400000]] if rug else
             [[t + 3600 * i, 1.0, 1.02, .98, 1.0, 150000] for i in range(4)])
        return {"data": {"attributes": {"ohlcv_list": c[::-1]}}}
    if path.endswith("/info"):
        a = ({"gt_score": 12, "mint_authority": "yes", "freeze_authority": "yes",
              "holders": {"count": 310, "distribution_percentage": {"top_10": "81.5"}}} if rug else
             {"gt_score": 88, "mint_authority": "no", "freeze_authority": "no",
              "holders": {"count": 50000, "distribution_percentage": {"top_10": "18.2"}}})
        return {"data": {"attributes": a}}
    p = ({"address": "DemoRugPool", "base_token_price_usd": "0.00012", "fdv_usd": "9000000", "reserve_in_usd": "40000", "volume_usd": {"h24": "2400000"}, "pool_created_at": ago(5),
          "transactions": {"h24": {"buys": 6000, "sells": 5900, "buyers": 90, "sellers": 85}}} if rug else
         {"address": "DemoSafePool", "base_token_price_usd": "1.0", "fdv_usd": "900000000", "reserve_in_usd": "12000000", "volume_usd": {"h24": "3500000"}, "pool_created_at": ago(9600),
          "transactions": {"h24": {"buys": 9000, "sells": 8800, "buyers": 4100, "sellers": 3900}}})
    return {"data": [{"attributes": p}]}


def fetch(path: str, params: dict | None = None) -> dict:
    if os.getenv("KEGGO_DEMO") == "1":
        body = _demo(path)
    else:
        key = os.getenv("COINGECKO_API_KEY")
        if not key:
            raise RuntimeError("COINGECKO_API_KEY not set (or set KEGGO_DEMO=1)")
        r = httpx.get(BASE + path, params=params, headers={"x-cg-pro-api-key": key}, timeout=20)
        r.raise_for_status()
        body = r.json()
    return {"endpoint": path, "params": params or {}, "fetched_at": _now().isoformat(),
            "sha256": _sha(body), "body": body}
