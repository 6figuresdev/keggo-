"""Promise vs Reality tracker: record a project's verifiable promise, re-check it over time, keep the history."""
import hashlib, json, datetime as dt
from . import verify, signals, ai


def _today():
    return dt.datetime.now(dt.timezone.utc).date()


def add(token, text, metric, op, value, deadline):
    if metric not in ai.METRICS or op not in verify.OPS:
        raise ValueError("unsupported metric or operator")
    dt.date.fromisoformat(deadline)
    with verify._db() as c:
        cur = c.execute("INSERT INTO promises(ts,token,text,metric,op,value,deadline,status) VALUES(?,?,?,?,?,?,?,?)",
                        (dt.datetime.now(dt.timezone.utc).isoformat(), token.strip(), text, metric, op, json.dumps(value), deadline, "PENDING"))
    return {"id": cur.lastrowid, "status": "PENDING"}


def check(pid: int):
    with verify._db() as c:
        p = c.execute("SELECT * FROM promises WHERE id=?", (pid,)).fetchone()
        if not p:
            raise KeyError(pid)
        prior_ok = c.execute("SELECT COUNT(*) FROM promise_checks WHERE promise_id=? AND status IN ('ON_TRACK','KEPT')", (pid,)).fetchone()[0]
    m, ev = signals.collect(p["token"])
    m["integrity_risk_score"] = signals.score(m)[0]
    obs, past = m.get(p["metric"]), _today() > dt.date.fromisoformat(p["deadline"])
    if obs is None:
        status = "UNKNOWN"
    else:
        met = verify.OPS[p["op"]](obs, json.loads(p["value"]))
        status = ("KEPT" if past else "ON_TRACK") if met else ("BROKEN" if past else "REGRESSED" if prior_ok else "PENDING")
    sha = hashlib.sha256("".join(e["sha256"] for e in ev).encode()).hexdigest()
    with verify._db() as c:
        c.execute("INSERT INTO promise_checks(promise_id,ts,observed,status,evidence_sha) VALUES(?,?,?,?,?)",
                  (pid, dt.datetime.now(dt.timezone.utc).isoformat(), json.dumps(obs), status, sha))
        c.execute("UPDATE promises SET status=? WHERE id=?", (status, pid))
    return {"id": pid, "status": status, "observed": obs, "evidence_sha256": sha}


def listing():
    with verify._db() as c:
        rows = c.execute("SELECT p.*, (SELECT COUNT(*) FROM promise_checks k WHERE k.promise_id=p.id) checks, (SELECT observed FROM promise_checks k WHERE k.promise_id=p.id ORDER BY k.id DESC LIMIT 1) last_observed FROM promises p ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


def history(pid: int):
    with verify._db() as c:
        return [dict(r) for r in c.execute("SELECT ts,observed,status,evidence_sha FROM promise_checks WHERE promise_id=? ORDER BY id", (pid,))]
