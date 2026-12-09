from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from . import verify as V

app = FastAPI(title="Keggo", description="Market integrity & agent verification. Data by CoinGecko API.")
STATIC = Path(__file__).parent.parent / "static"


class Claim(BaseModel):
    agent: str
    token: str
    metric: str  # liquidity_usd | volume_24h_usd | top10_holder_pct | mint_authority_active | freeze_authority_active | gt_score | integrity_risk_score
    op: str
    value: float | bool


@app.get("/api/scan/{token}")
def scan(token: str):
    try:
        return V.scan(token)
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
def index():
    return FileResponse(STATIC / "index.html")
