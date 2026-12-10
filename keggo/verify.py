"""Verify AI agents' market claims against fresh evidence and track their reliability."""
import os, json, hashlib, sqlite3, datetime as dt
from . import signals

OPS = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b,
       "<=": lambda a, b: a <= b, "==": lambda a, b: a == b}


def _db():
    c = sqlite3.connect(os.getenv("KEGGO_DB", "/tmp/keggo.db" if os.getenv("VERCEL") else "keggo.db"))
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS claims(id INTEGER PRIMARY KEY, agent TEXT, ts TEXT,
        token TEXT, metric TEXT, op TEXT, value TEXT, observed TEXT, verdict TEXT,
        evidence_sha TEXT, evidence TEXT, tx_sig TEXT)""")
    c.executescript("""CREATE TABLE IF NOT EXISTS passports(id INTEGER PRIMARY KEY, ts TEXT, token TEXT, sha TEXT, body TEXT, tx_sig TEXT);
        CREATE TABLE IF NOT EXISTS promises(id INTEGER PRIMARY KEY, ts TEXT, token TEXT, text TEXT, metric TEXT, op TEXT, value TEXT, deadline TEXT, status TEXT);
        CREATE TABLE IF NOT EXISTS promise_checks(id INTEGER PRIMARY KEY, promise_id INTEGER, ts TEXT, observed TEXT, status TEXT, evidence_sha TEXT);""")
    try:
        c.execute("ALTER TABLE claims ADD COLUMN tx_sig TEXT")
    except sqlite3.OperationalError:
        pass
    return c


def scan(token: str):
    m, ev = signals.collect(token)
    total, label, sig = signals.score(m)
    return {"token": m["token_address"], "risk_score": total, "risk_label": label, "signals": sig,
            "metrics": m, "evidence": [{k: e[k] for k in ("endpoint", "params", "fetched_at", "sha256")} for e in ev]}


def verify(agent: str, token: str, metric: str, op: str, value):
    m, ev = signals.collect(token)
    m["integrity_risk_score"] = signals.score(m)[0]
    obs = m.get(metric)
    if obs is None or op not in OPS:
        verdict = "INCONCLUSIVE"
    else:
        verdict = "VERIFIED" if OPS[op](obs, value) else "REFUTED"
    meta = [{k: e[k] for k in ("endpoint", "params", "fetched_at", "sha256")} for e in ev]
    sha = hashlib.sha256("".join(e["sha256"] for e in ev).encode()).hexdigest()
    ts = dt.datetime.now(dt.timezone.utc).isoformat()
    with _db() as c:
        cur = c.execute("INSERT INTO claims(agent,ts,token,metric,op,value,observed,verdict,evidence_sha,evidence) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (agent, ts, token, metric, op, json.dumps(value), json.dumps(obs), verdict, sha, json.dumps(meta)))
    return {"id": cur.lastrowid, "agent": agent, "token": token, "claim": f"{metric} {op} {value}", "observed": obs,
            "verdict": verdict, "evidence_sha256": sha, "evidence": meta}


def _rel(v, r):  # Bayesian mean with a uniform prior: new agents start at 0.5, not 100%
    return round((v + 1) / (v + r + 2), 3)


def leaderboard():
    with _db() as c:
        rows = c.execute("""SELECT agent,
            SUM(verdict='VERIFIED') v, SUM(verdict='REFUTED') r, SUM(verdict='INCONCLUSIVE') i
            FROM claims GROUP BY agent""").fetchall()
    out = [{"agent": x["agent"], "verified": x["v"], "refuted": x["r"], "inconclusive": x["i"],
            "reliability": _rel(x["v"], x["r"])} for x in rows]
    return sorted(out, key=lambda a: -a["reliability"])


def history(agent: str):
    with _db() as c:
        rows = c.execute("SELECT ts,verdict FROM claims WHERE agent=? ORDER BY id", (agent,)).fetchall()
    v = r = 0
    out = []
    for x in rows:
        v += x["verdict"] == "VERIFIED"; r += x["verdict"] == "REFUTED"
        out.append({"ts": x["ts"], "verdict": x["verdict"], "reliability": _rel(v, r)})
    return out


def check_anchor_cap():
    """Hard daily ceiling on on-chain writes so a public deployment cannot drain the attestor wallet."""
    cap, today = int(os.getenv("KEGGO_ANCHOR_DAILY_CAP", "200")), dt.datetime.now(dt.timezone.utc).date().isoformat()
    with _db() as c:
        n = c.execute("SELECT (SELECT COUNT(*) FROM claims WHERE tx_sig IS NOT NULL AND ts>=?)+"
                      "(SELECT COUNT(*) FROM passports WHERE tx_sig IS NOT NULL AND ts>=?)", (today, today)).fetchone()[0]
    if n >= cap:
        raise ValueError(f"daily anchoring cap reached ({cap}); try again tomorrow")


def anchor_claim(claim_id: int):
    from . import anchor as A
    check_anchor_cap()
    with _db() as c:
        row = c.execute("SELECT verdict,evidence_sha,tx_sig FROM claims WHERE id=?", (claim_id,)).fetchone()
        if not row:
            raise KeyError(claim_id)
        if row["tx_sig"]:
            raise ValueError("already anchored: " + row["tx_sig"])
        res = A.anchor(claim_id, row["verdict"], row["evidence_sha"])
        c.execute("UPDATE claims SET tx_sig=? WHERE id=?", (res["tx_sig"], claim_id))
    return res
