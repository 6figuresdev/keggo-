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

def test_text_claim_rules_parser():
    d = c.post("/api/claims/text", json={"agent": "b", "text": "DemoRug1 has top 10 holders below 20%"}).json()
    assert d["parser"] == "rules" and d["verdict"] == "REFUTED"
    d = c.post("/api/claims/text", json={"agent": "b", "text": "DemoSafe1 has no mint authority"}).json()
    assert d["verdict"] == "VERIFIED"
    d = c.post("/api/claims/text", json={"agent": "b", "text": "DemoSafe1 liquidity over $1m"}).json()
    assert d["verdict"] == "VERIFIED"

def test_monitor_alerts():
    d = c.post("/api/monitor/run").json()
    assert d["scanned"] == 2 and d["alerts"][0]["token"] == "DemoRug1" and d["alerts"][0]["summary"]
