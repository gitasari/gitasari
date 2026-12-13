import json
import urllib.request

from keccak256 import keccak256

TARGETS = [
    ("plasma", "https://rpc.plasma.to", "0x41D2c5128A7241EC1f7CE346B162C347C19548B7"),
    ("unichain", "https://mainnet.unichain.org", "0x8b3EFBEfa6eD222077455d6f0DCdA3bF4f3F57A6"),
    ("sonic", "https://rpc.soniclabs.com", "0xf3A431008396df8A8b2DF492C913706BDB0874ef"),
    ("ink", "https://rpc-gel.inkonchain.com", "0xe61Fb97Ef6eBFBa12B36Ffd7be785c1F5A2DE66b"),
    ("etherlink", "https://node.mainnet.etherlink.com/", "0x41D2c5128A7241EC1f7CE346B162C347C19548B7"),
]
VERSION_SEL = "0x" + keccak256(b"version()")[:4].hex()


def rpc(rpc_url, method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(rpc_url, data=body, headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=20))


def decode_string(res):
    raw = bytes.fromhex(res[2:])
    n = int.from_bytes(raw[32:64], "big")
    return raw[64:64 + n].decode(errors="replace")


for name, rpc_url, addr in TARGETS:
    try:
        r = rpc(rpc_url, "eth_call", [{"to": addr, "data": VERSION_SEL}, "latest"])
        ver = decode_string(r["result"]) if "result" in r else "ERR:" + str(r.get("error"))[:60]
        code = rpc(rpc_url, "eth_getCode", [addr, "latest"])["result"][2:]
        buggy = "4260051b" in code          # TIMESTAMP, PUSH1 05, SHL
        fixed = "4260021b600301" in code    # TIMESTAMP, PUSH1 02, SHL, PUSH1 03, ADD
        print(name, "version", repr(ver), "buggy_shift5", buggy, "fixed_shift2_add3", fixed, "bytes", len(code) // 2)
    except Exception as e:
        print(name, "FAIL", type(e).__name__, str(e)[:100])
