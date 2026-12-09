"""Autonomous monitor: scans trending Solana pools and raises alerts with explanations."""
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
    res = []
    for a in trending(n):
        try:
            s = verify.scan(a)
            s["summary"] = ai.explain(s)
            res.append(s)
        except Exception as e:
            res.append({"token": a, "error": str(e)})
    res.sort(key=lambda s: -s.get("risk_score", 0))
    return {"scanned": len(res), "alerts": [r for r in res if r.get("risk_label") in ("ELEVATED", "HIGH")], "all": res}
