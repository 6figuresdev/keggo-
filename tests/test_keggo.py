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

def test_launch_engine_demo():
    rug = c.post("/api/launch", json={"token": "DemoRug1", "sale_price_usd": 0.000005}).json()
    safe = c.post("/api/launch", json={"token": "DemoSafe1"}).json()
    assert rug["risk_label"] != "LOW" and {s["signal"] for s in rug["signals"]} >= {"pump_and_collapse", "listing_far_above_sale"}
    assert safe["risk_label"] == "LOW"

def test_passport_hash_and_anchor(monkeypatch, tmp_path):
    import json, hashlib
    from solders.keypair import Keypair
    from keggo import anchor as A, passport as P
    w = tmp_path / "w.json"; w.write_text(json.dumps(list(bytes(Keypair()))))
    monkeypatch.setenv("KEGGO_WALLET", str(w))
    monkeypatch.setattr(A, "_rpc", lambda m, p: {"value": {"blockhash": "11111111111111111111111111111111"}} if m == "getLatestBlockhash" else "SIG9")
    d = c.post("/api/passports", json={"token": "DemoRug1"}).json()
    assert hashlib.sha256(P._canon(d["body"]).encode()).hexdigest() == d["passport_sha256"]
    assert c.get(f"/api/passports/{d['id']}").json()["integrity_ok"] is True
    r = c.post(f"/api/passports/{d['id']}/anchor").json()
    assert r["memo"].startswith("keggo:passport:v1:" + d["passport_sha256"])

def test_promise_lifecycle():
    pid = c.post("/api/promises", json={"token": "DemoSafe1", "text": "liquidity above $1M", "metric": "liquidity_usd", "op": ">", "value": 1e6, "deadline": "2099-01-01"}).json()["id"]
    assert c.post(f"/api/promises/{pid}/check").json()["status"] == "ON_TRACK"
    pid2 = c.post("/api/promises", json={"token": "DemoRug1", "text": "top10 under 20%", "metric": "top10_holder_pct", "op": "<", "value": 20, "deadline": "2020-01-01"}).json()["id"]
    assert c.post(f"/api/promises/{pid2}/check").json()["status"] == "BROKEN"
    assert len(c.get(f"/api/promises/{pid}/history").json()) == 1
    assert any(x["id"] == pid and x["last_observed"] for x in c.get("/api/promises").json())

def test_anchor_cap(monkeypatch):
    from keggo import verify as V
    monkeypatch.setenv("KEGGO_ANCHOR_DAILY_CAP", "0")
    import pytest
    with pytest.raises(ValueError): V.check_anchor_cap()
