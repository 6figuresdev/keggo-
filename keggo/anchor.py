"""Anchor verdict proofs on Solana: one Memo transaction per verdict, signed by Keggo's attestor wallet."""
import os, sys, json, base64
import httpx
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.instruction import Instruction, AccountMeta
from solders.message import Message
from solders.transaction import Transaction
from solders.hash import Hash

MEMO_PROGRAM = Pubkey.from_string("MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr")


def _rpc(method: str, params: list):
    url = os.getenv("SOLANA_RPC_URL", "https://api.devnet.solana.com")
    r = httpx.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=30)
    r.raise_for_status()
    d = r.json()
    if "error" in d:
        raise RuntimeError(d["error"].get("message", str(d["error"])))
    return d["result"]


def _wallet_path():
    return os.path.expanduser(os.getenv("KEGGO_WALLET", "keggo-wallet.json"))


def load_wallet() -> Keypair:
    secret = os.getenv("KEGGO_WALLET_SECRET")  # hosted deployments: JSON array of 64 ints
    if secret:
        return Keypair.from_bytes(bytes(json.loads(secret)))
    p = _wallet_path()
    if not os.path.exists(p):
        raise RuntimeError("No attestor wallet yet. Run: python -m keggo.anchor new-wallet")
    return Keypair.from_bytes(bytes(json.load(open(p))))


def memo_text(claim_id: int, verdict: str, evidence_sha: str) -> str:
    return f"keggo:v1:{verdict}:{evidence_sha}:{claim_id}"  # well under the 566-byte memo limit


def build_tx(kp: Keypair, memo: str, blockhash: str) -> Transaction:
    bh = Hash.from_string(blockhash)
    ix = Instruction(MEMO_PROGRAM, memo.encode(), [AccountMeta(kp.pubkey(), True, False)])
    return Transaction([kp], Message.new_with_blockhash([ix], kp.pubkey(), bh), bh)


def send_memo(memo: str) -> dict:
    kp = load_wallet()
    bh = _rpc("getLatestBlockhash", [{"commitment": "finalized"}])["value"]["blockhash"]
    tx = build_tx(kp, memo, bh)
    sig = _rpc("sendTransaction", [base64.b64encode(bytes(tx)).decode(), {"encoding": "base64"}])
    cluster = os.getenv("SOLANA_CLUSTER", "devnet")
    q = "" if cluster == "mainnet-beta" else f"?cluster={cluster}"
    return {"tx_sig": sig, "memo": memo, "attestor": str(kp.pubkey()), "cluster": cluster,
            "explorer_url": f"https://explorer.solana.com/tx/{sig}{q}"}


def anchor(claim_id: int, verdict: str, evidence_sha: str) -> dict:
    return send_memo(memo_text(claim_id, verdict, evidence_sha))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "new-wallet":
        p = _wallet_path()
        if os.path.exists(p):
            sys.exit(f"{p} already exists; refusing to overwrite")
        kp = Keypair()
        json.dump(list(bytes(kp)), open(p, "w"))
        os.chmod(p, 0o600)
        print(f"Wallet saved to {p} (keep it private)\nAddress: {kp.pubkey()}\nFund it with devnet SOL at https://faucet.solana.com")
    elif cmd == "balance":
        kp = load_wallet()
        print(f"{kp.pubkey()}: {_rpc('getBalance', [str(kp.pubkey())])['value'] / 1e9} SOL")
    else:
        print("usage: python -m keggo.anchor [new-wallet|balance]")
