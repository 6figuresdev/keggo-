import os
os.environ["KEGGO_DEMO"] = "1"
os.environ["KEGGO_RATE_LIMIT"] = "1000"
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

def test_pool_address_resolves_to_token(monkeypatch):
    import httpx
    from keggo import cg, signals
    real = cg.fetch
    def fake(path, params=None):
        if path.endswith("/tokens/POOLX/info"):
            raise httpx.HTTPStatusError("404", request=httpx.Request("GET", "http://x"), response=httpx.Response(404))
        if path.endswith("/pools/POOLX"):
            return {"endpoint": path, "params": {}, "fetched_at": "", "sha256": "x",
                    "body": {"data": {"relationships": {"base_token": {"data": {"id": "solana_DemoSafe1"}}}}}}
        return real(path, params)
    monkeypatch.setattr(cg, "fetch", fake)
    assert c.get("/api/scan/POOLX").json()["token"] == "DemoSafe1"

def test_empty_token_rejected():
    assert c.post("/api/claims", json={"agent": "a", "token": "", "metric": "gt_score", "op": ">", "value": 1}).status_code == 422

def test_anchor_builds_signed_memo_tx(monkeypatch, tmp_path):
    import json
    from solders.keypair import Keypair
    from keggo import anchor as A
    kp = Keypair()
    w = tmp_path / "w.json"; w.write_text(json.dumps(list(bytes(kp))))
    monkeypatch.setenv("KEGGO_WALLET", str(w))
    sent = {}
    def fake_rpc(method, params):
        if method == "getLatestBlockhash": return {"value": {"blockhash": "11111111111111111111111111111111"}}
        sent["tx"] = params[0]; return "FAKESIG123"
    monkeypatch.setattr(A, "_rpc", fake_rpc)
    claim = c.post("/api/claims", json={"agent": "z", "token": "DemoRug1", "metric": "gt_score", "op": ">", "value": 50}).json()
    r = c.post(f"/api/claims/{claim['id']}/anchor").json()
    assert r["tx_sig"] == "FAKESIG123" and r["memo"].startswith("keggo:v1:REFUTED:") and sent["tx"]
    assert c.post(f"/api/claims/{claim['id']}/anchor").status_code == 400  # no double anchoring


def test_rate_limit(monkeypatch):
    monkeypatch.setenv("KEGGO_RATE_LIMIT", "2")
    from keggo import app as appmod
    appmod._hits.clear()
    codes = [c.get("/api/agents").status_code for _ in range(4)]
    assert codes[:2] == [200, 200] and codes[-1] == 429
    appmod._hits.clear()
