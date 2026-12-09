import os
os.environ["KEGGO_DEMO"] = "1"
os.environ["KEGGO_DB"] = ":memory:" if False else "/tmp/keggo_test.db"
if os.path.exists("/tmp/keggo_test.db"): os.remove("/tmp/keggo_test.db")
from fastapi.testclient import TestClient
from keggo.app import app
c = TestClient(app)

def test_scan_flags_rug():
    d = c.get("/api/scan/DemoRug1").json()
    assert d["risk_label"] == "HIGH" and d["evidence"][0]["sha256"]

def test_scan_safe():
    assert c.get("/api/scan/DemoSafe1").json()["risk_label"] == "LOW"

def test_claims_and_ledger():
    ok = c.post("/api/claims", json={"agent": "a", "token": "DemoSafe1", "metric": "liquidity_usd", "op": ">", "value": 1e6}).json()
    bad = c.post("/api/claims", json={"agent": "a", "token": "DemoRug1", "metric": "top10_holder_pct", "op": "<", "value": 20}).json()
    assert ok["verdict"] == "VERIFIED" and bad["verdict"] == "REFUTED"
    assert c.get("/api/agents").json()[0]["reliability"] == 0.5
    assert len(c.get("/api/agents/a/history").json()) == 2
