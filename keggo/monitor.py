"""Autonomous monitor: scans trending Solana pools and raises alerts with explanations."""
from concurrent.futures import ThreadPoolExecutor
from . import cg, verify, ai


def trending(n=5):
    ev = cg.fetch("/onchain/networks/solana/trending_pools")
    out = []
    for p in ev["body"].get("data") or []:
        bt = (((p.get("relationships") or {}).get("base_token") or {}).get("data") or {}).get("id", "")
        addr = bt[7:] if bt.startswith("solana_") else ""
        if addr and addr not in out:
            out.append(addr)
    return out[:n]


def run(n=5):
    def one(a):
        try:
            s = verify.scan(a)
            s["summary"] = ai.explain(s)
            return s
        except Exception as e:
            return {"token": a, "error": str(e)}

    with ThreadPoolExecutor(max_workers=5) as ex:
        res = list(ex.map(one, trending(n)))
    res.sort(key=lambda s: -s.get("risk_score", 0))
    return {"scanned": len(res), "alerts": [r for r in res if r.get("risk_label") in ("ELEVATED", "HIGH")], "all": res}
