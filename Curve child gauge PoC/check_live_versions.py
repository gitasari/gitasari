import json, re, sys, urllib.request
sys.path.insert(0, '/tmp/opencode')
from keccak256 import keccak256

sel_impl = '0x' + keccak256(b'get_implementation()')[:4].hex()
sel_ver = '0x' + keccak256(b'version()')[:4].hex()
base = '/tmp/opencode/curve-repos/curve-core/deployments/prod'
files = ['plasma', 'xdc', 'unichain', 'sonic', 'ink', 'arc', 'stable', 'etherlink', 'robinhood', 'tac', 'plume']

def call(rpc, to, data):
    body = json.dumps({'jsonrpc':'2.0','id':1,'method':'eth_call','params':[{'to':to,'data':data},'latest']}).encode()
    req = urllib.request.Request(rpc, data=body, headers={'Content-Type':'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=20))

def addr_from_result(res):
    if isinstance(res, str) and len(res) >= 42:
        return '0x' + res[-40:]
    return res

def decode_string(res):
    if not isinstance(res, str) or len(res) < 130:
        return None
    raw = bytes.fromhex(res[2:])
    length = int.from_bytes(raw[32:64], 'big')
    return raw[64:64+length].decode(errors='replace')

for name in files:
    text = open(f'{base}/{name}.yaml').read()
    rpc_m = re.search(r'public_rpc_url:\s*(\S+)', text)
    fac_m = re.search(r'child_gauge:\s*\n\s*factory:\s*\n\s*address:\s*[\'"]?(0x[0-9a-fA-F]{40})', text)
    impl_m = re.search(r'child_gauge:.*?implementation:\s*\n\s*address:\s*[\'"]?(0x[0-9a-fA-F]{40})', text, re.S)
    ver_m = re.search(r'child_gauge:.*?implementation:\s*\n(?:.*\n){0,12}?\s*contract_version:\s*([\d.]+)', text, re.S)
    if not (rpc_m and fac_m and impl_m):
        print(name, 'parse FAIL', bool(rpc_m), bool(fac_m), bool(impl_m))
        continue
    rpc = rpc_m.group(1)
    fac = fac_m.group(1)
    manifest_impl = impl_m.group(1)
    manifest_ver = ver_m.group(1) if ver_m else '?'
    try:
        r = call(rpc, fac, sel_impl)
        if 'error' in r:
            print(name, 'impl call ERR', str(r['error'])[:100])
            continue
        impl = addr_from_result(r['result'])
        r2 = call(rpc, impl, sel_ver)
        ver = decode_string(r2.get('result')) if 'result' in r2 else 'ERR:'+str(r2.get('error'))[:60]
        print(name, 'manifest', manifest_ver, 'onchain_impl', impl, 'onchain_version', ver, 'manifest_impl', manifest_impl, 'rpc', rpc)
    except Exception as e:
        print(name, 'RPC FAIL', type(e).__name__, str(e)[:100])
