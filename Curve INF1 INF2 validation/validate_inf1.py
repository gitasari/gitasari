import json
import urllib.request

from keccak256 import keccak256

RPC = "https://rpc.gnosischain.com"
REL = "0x22089A449ABdAd415d3B8476A501BFe70870C1a7"
VAULT = "0x0B8c6A25904a1b8A0712Bc857390130a438c52AA"


def sel(sig: str) -> str:
    return "0x" + keccak256(sig.encode())[:4].hex()


def rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(RPC, data=body, headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def ec(to, sig):
    r = rpc("eth_call", [{"to": to, "data": sel(sig)}, "latest"])
    if "result" not in r:
        return "ERR:" + str(r.get("error"))
    return "0x" + r["result"][-40:]


for name, sig in [
    ("MESSENGER", "MESSENGER()"),
    ("OWNERSHIP_AGENT", "OWNERSHIP_AGENT()"),
    ("PARAMETER_AGENT", "PARAMETER_AGENT()"),
    ("EMERGENCY_AGENT", "EMERGENCY_AGENT()"),
]:
    print(name, ec(REL, sig))

print("Vault owner", ec(VAULT, "owner()"))
print("Vault native balance", int(rpc("eth_getBalance", [VAULT, "latest"])["result"], 16))

code = rpc("eth_getCode", [REL, "latest"])["result"][2:]
print("relayer code bytes", len(code) // 2)
for sig in [
    "relay(uint256,(address,bytes)[])",
    "MESSENGER()",
    "OWNERSHIP_AGENT()",
    "messageSender()",
]:
    s = sel(sig)[2:]
    print("selector", sig, sel(sig), "present", s in code)

bn = int(rpc("eth_blockNumber", [])["result"], 16)
print("current block", bn)
topic = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
vault_topic = "0x" + "0" * 24 + VAULT[2:]
try:
    logs = rpc("eth_getLogs", [{
        "fromBlock": hex(bn - 100000),
        "toBlock": "latest",
        "topics": [topic, None, vault_topic],
    }])
    if "error" in logs:
        print("recent ERC20 Transfer logs ERR", str(logs["error"])[:160])
    else:
        print("recent ERC20 Transfer logs to vault", len(logs["result"]))
except Exception as e:
    print("recent ERC20 Transfer logs EXC", type(e).__name__, str(e)[:120])
