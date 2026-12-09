import os, time, collections
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from . import verify as V, ai, monitor

app = FastAPI(title="Keggo", description="Market integrity & agent verification. Data by CoinGecko API.")
STATIC = Path(__file__).parent.parent / "static"
_hits = collections.defaultdict(list)


@app.middleware("http")
async def rate_limit(request, call_next):
    """Protects the shared CoinGecko quota and attestor wallet on a public deployment (per instance)."""
    if request.url.path.startswith("/api/"):
        ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
        now, limit = time.time(), int(os.getenv("KEGGO_RATE_LIMIT", "30"))
        hits = [t for t in _hits[ip] if now - t < 60]
        if len(hits) >= limit:
            return JSONResponse({"detail": f"Rate limit: max {limit} requests/minute"}, status_code=429)
        _hits[ip] = hits + [now]
    return await call_next(request)


class Claim(BaseModel):
    agent: str
    token: str = Field(min_length=3)
    metric: str  # liquidity_usd | volume_24h_usd | top10_holder_pct | mint_authority_active | freeze_authority_active | gt_score | integrity_risk_score
    op: str
    value: float | bool


@app.get("/api/scan/{token}")
def scan(token: str):
    try:
        d = V.scan(token)
        d["summary"] = ai.explain(d)
        return d
    except Exception as e:
        raise HTTPException(502, f"upstream error: {e}")


@app.post("/api/claims")
def claim(c: Claim):
    try:
        return V.verify(c.agent, c.token, c.metric, c.op, c.value)
    except Exception as e:
        raise HTTPException(502, f"upstream error: {e}")


@app.get("/api/agents")
def agents():
    return V.leaderboard()


@app.get("/api/agents/{name}/history")
def hist(name: str):
    return V.history(name)


@app.get("/")
def landing():
    return FileResponse(STATIC / "landing.html")


@app.get("/app")
def product():
    return FileResponse(STATIC / "index.html")


class TextClaim(BaseModel):
    agent: str
    text: str


@app.post("/api/claims/text")
def claim_text(c: TextClaim):
    parsed, parser = ai.parse_claim(c.text)
    if not parsed:
        raise HTTPException(422, "Could not turn that into a verifiable claim (need a token address + a metric)")
    try:
        r = V.verify(c.agent, parsed["token"], parsed["metric"], parsed["op"], parsed["value"])
    except Exception as e:
        raise HTTPException(502, f"upstream error: {e}")
    return {**r, "parsed": parsed, "parser": parser}


@app.post("/api/monitor/run")
def monitor_run(n: int = 5):
    try:
        return monitor.run(min(n, 10))
    except Exception as e:
        raise HTTPException(502, f"upstream error: {e}")


@app.post("/api/claims/{claim_id}/anchor")
def anchor_claim(claim_id: int):
    try:
        return V.anchor_claim(claim_id)
    except KeyError:
        raise HTTPException(404, "claim not found")
    except Exception as e:
        raise HTTPException(400, f"{e}")
