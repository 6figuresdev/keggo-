"""Claude layer: plain-English claim parsing + grounded scan explanations. Falls back to rules if no key."""
import os, re, json
import httpx

METRICS = ["liquidity_usd", "volume_24h_usd", "top10_holder_pct", "mint_authority_active",
           "freeze_authority_active", "gt_score", "integrity_risk_score"]
OPS = [">", ">=", "<", "<=", "=="]
ADDR = re.compile(r"\b(Demo\w+|[1-9A-HJ-NP-Za-km-z]{32,44})\b")


def _claude(system: str, user: str, max_tokens: int = 400):
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key:
        return None
    try:
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=30,
                       headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                       json={"model": os.getenv("KEGGO_MODEL", "claude-sonnet-5-5"), "max_tokens": max_tokens,
                             "system": system, "messages": [{"role": "user", "content": user}]})
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"] if b.get("type") == "text")
    except Exception:
        return None


def _valid(c):
    return (isinstance(c, dict) and c.get("token") and c.get("metric") in METRICS and c.get("op") in OPS
            and isinstance(c.get("value"), (int, float, bool)))


def _rules(text: str):
    m = ADDR.search(text)
    if not m:
        return None
    token = m.group(1)
    low = re.sub(r"top\s*10|24\s*-?\s*h(ours?)?", " ", text.replace(token, " ").lower())
    for kw, metric in [("mint", "mint_authority_active"), ("freeze", "freeze_authority_active"),
                       ("liquid", "liquidity_usd"), ("volume", "volume_24h_usd"), ("holder", "top10_holder_pct"),
                       ("concentrat", "top10_holder_pct"), ("gt score", "gt_score"), ("risk", "integrity_risk_score")]:
        if kw in low:
            break
    else:
        return None
    if metric.endswith("_active"):
        return {"token": token, "metric": metric, "op": "==",
                "value": not re.search(r"\b(no|not|without|revoked|disabled|renounced)\b", low)}
    n = re.search(r"(\d[\d,]*\.?\d*)\s*([kmb])?\b", low)
    if not n:
        return None
    v = float(n.group(1).replace(",", "")) * {"k": 1e3, "m": 1e6, "b": 1e9}.get(n.group(2), 1)
    op = "<" if re.search(r"below|under|less than|<|at most|lower", low) else ">"
    return {"token": token, "metric": metric, "op": op, "value": v}


def parse_claim(text: str):
    """Return (claim_dict, parser_name) or (None, None)."""
    sys = ("Convert an AI agent's market claim about a Solana token into JSON only, no prose: "
           f'{{"token": <address>, "metric": one of {METRICS}, "op": one of {OPS}, "value": <number or boolean>}}. '
           'Percentages as numbers (20 for 20%). USD amounts as plain numbers. For authority claims use op "==" '
           'and a boolean (e.g. "no mint authority" -> mint_authority_active == false). '
           'If the claim cannot be expressed, return {"error": "reason"}.')
    out = _claude(sys, text)
    if out:
        try:
            c = json.loads(re.sub(r"```(json)?", "", out).strip())
            if _valid(c):
                return c, "claude"
        except ValueError:
            pass
    c = _rules(text)
    return (c, "rules") if _valid(c) else (None, None)


def explain(scan: dict) -> str:
    facts = {k: scan[k] for k in ("risk_score", "risk_label", "signals", "metrics")}
    out = _claude("You are Keggo, a market integrity analyst. In 2 sentences, plain English, explain this token's "
                  "manipulation risk using ONLY the data given. Never invent facts or give investment advice.",
                  json.dumps(facts, default=str), 200)
    if out:
        return out.strip()
    s = "; ".join(x["detail"] for x in scan["signals"]) or "no red flags detected"
    return f"{scan['risk_label']} risk ({scan['risk_score']}/100): {s}."
