import os, time, collections
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from . import verify as V, ai, monitor, launch, passport, promises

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


class LaunchReq(BaseModel):
    token: str = Field(min_length=3)
    sale_price_usd: float | None = None


class PromiseReq(BaseModel):
    token: str = Field(min_length=3)
    text: str = Field(min_length=3)
    metric: str
    op: str
    value: float | bool
    deadline: str  # YYYY-MM-DD


def _guard(fn, *a):
    try:
        return fn(*a)
    except KeyError:
        raise HTTPException(404, "not found")
    except Exception as e:
        raise HTTPException(400, f"{e}")


@app.post("/api/launch")
def launch_ep(r: LaunchReq):
    return _guard(launch.analyze, r.token, r.sale_price_usd)


@app.post("/api/passports")
def passport_new(r: LaunchReq):
    return _guard(passport.create, r.token, r.sale_price_usd)


@app.get("/api/passports/{pid}")
def passport_get(pid: int):
    return _guard(passport.get, pid)


@app.post("/api/passports/{pid}/anchor")
def passport_anchor(pid: int):
    return _guard(passport.anchor_passport, pid)


@app.post("/api/promises")
def promise_add(r: PromiseReq):
    return _guard(promises.add, r.token, r.text, r.metric, r.op, r.value, r.deadline)


@app.get("/api/promises")
def promise_list():
    return promises.listing()


@app.post("/api/promises/{pid}/check")
def promise_check(pid: int):
    return _guard(promises.check, pid)


@app.get("/api/promises/{pid}/history")
def promise_hist(pid: int):
    return promises.history(pid)
