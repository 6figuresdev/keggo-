"""Evidence Passport: a timestamped, hashed, optionally on-chain-anchored report explaining a risk assessment."""
import json, hashlib, datetime as dt
from . import verify, launch

VERSION = "keggo-passport/1"
HOW = "passport_sha256 = SHA-256 of the canonical JSON (sorted keys, no spaces) of the report body (version, generated_at, token, scan, launch)."


def _canon(o) -> str:
    return json.dumps(o, sort_keys=True, separators=(",", ":"), default=str)


def create(token: str, sale_price=None):
    scan = verify.scan(token)
    la = launch.analyze(scan["token"], sale_price)
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    body = {"version": VERSION, "generated_at": now, "token": scan["token"], "scan": scan, "launch": la}
    text = _canon(body)
    sha = hashlib.sha256(text.encode()).hexdigest()
    with verify._db() as c:
        cur = c.execute("INSERT INTO passports(ts,token,sha,body) VALUES(?,?,?,?)", (now, scan["token"], sha, text))
    return {"id": cur.lastrowid, "passport_sha256": sha, "how_to_verify": HOW, "body": body}


def get(pid: int):
    with verify._db() as c:
        row = c.execute("SELECT * FROM passports WHERE id=?", (pid,)).fetchone()
    if not row:
        raise KeyError(pid)
    return {"id": pid, "passport_sha256": row["sha"], "integrity_ok": hashlib.sha256(row["body"].encode()).hexdigest() == row["sha"],
            "tx_sig": row["tx_sig"], "how_to_verify": HOW, "body": json.loads(row["body"])}


def anchor_passport(pid: int):
    from . import anchor as A
    verify.check_anchor_cap()
    p = get(pid)
    if p["tx_sig"]:
        raise ValueError("already anchored: " + p["tx_sig"])
    res = A.send_memo(f"keggo:passport:v1:{p['passport_sha256']}:{pid}")
    with verify._db() as c:
        c.execute("UPDATE passports SET tx_sig=? WHERE id=?", (res["tx_sig"], pid))
    return res
