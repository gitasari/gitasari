import boa

ROOT = "/home/garapan/reports/Curve child gauge PoC/sources"
POOL_SRC = f"{ROOT}/CurveStableSwapNG.vy"
ERC20_SRC = f"{ROOT}/ERC20Mock.vy"

factory_src = """
# pragma version 0.3.10

admin: public(address)
fee_receiver: public(address)
views_implementation: public(address)

@external
def __init__():
    self.admin = msg.sender
    self.fee_receiver = msg.sender
    self.views_implementation = empty(address)
"""

def try_call(label, fn):
    try:
        out = fn()
        print(label, "SUCCEEDED", out)
        return out
    except Exception as e:
        print(label, "reverted:", type(e).__name__, str(e).splitlines()[0][:120])
        return None

admin = boa.env.eoa
factory = boa.loads(factory_src)
coin0 = boa.load(ERC20_SRC, "USD0", "USD0", 18)
coin1 = boa.load(ERC20_SRC, "USD1", "USD1", 18)
coins = [coin0.address, coin1.address]

with boa.env.prank(factory.address):
    pool = boa.load(
        POOL_SRC,
        "Test Pool",
        "TP",
        100,
        10000000,
        20000000000,
        866,
        coins,
        [10**18, 10**18],
        [0, 0],
        [b"\x00\x00\x00\x00", b"\x00\x00\x00\x00"],
        ["0x0000000000000000000000000000000000000000"] * 2,
    )

print("pool", pool.address)

def fund(amount):
    for c in [coin0, coin1]:
        c._mint_for_testing(admin, amount)
        c.approve(pool.address, amount, sender=admin)

amount = 10**24
fund(amount)
pool.add_liquidity([amount, amount], 0, sender=admin)
print("initial LP", pool.balanceOf(admin), "coin0", coin0.balanceOf(pool.address), "coin1", coin1.balanceOf(pool.address))

# A: attempt to drain one coin with imbalanced withdrawal.
bal0 = coin0.balanceOf(pool.address)
try_call("A imbalanced drain", lambda: pool.remove_liquidity_imbalance([bal0, 0], 2**256 - 1, sender=admin))
print("A after coin0", coin0.balanceOf(pool.address), "LP", pool.balanceOf(admin))

# B: full single-coin withdrawal of all LP.
lp = pool.balanceOf(admin)
try_call("B full one-coin", lambda: pool.remove_liquidity_one_coin(lp, 0, 0, sender=admin))
print("B after coin0", coin0.balanceOf(pool.address), "LP", pool.balanceOf(admin))

# C: withdraw all but 1 wei LP in coin 0, then inspect residual.
lp = pool.balanceOf(admin)
try_call("C one-coin lp-1", lambda: pool.remove_liquidity_one_coin(lp - 1, 0, 0, sender=admin))
print("C after coin0", coin0.balanceOf(pool.address), "LP", pool.balanceOf(admin))
fund(10**21)
try_call("C exchange", lambda: pool.exchange(0, 1, 10**21, 0, sender=admin))

# D: withdraw the last 1 wei LP in coin 0.
lp = pool.balanceOf(admin)
if lp > 0:
    try_call("D last wei one-coin", lambda: pool.remove_liquidity_one_coin(lp, 0, 0, sender=admin))
print("D after coin0", coin0.balanceOf(pool.address), "LP", pool.balanceOf(admin))
fund(10**21)
try_call("D exchange", lambda: pool.exchange(0, 1, 10**21, 0, sender=admin))

# E: full balanced withdrawal => all balances zero, supply zero.
fund(10**24)
pool.add_liquidity([10**24, 10**24], 0, sender=admin)
lp = pool.balanceOf(admin)
try_call("E full balanced", lambda: pool.remove_liquidity(lp, [0, 0], sender=admin))
print("E after coin0", coin0.balanceOf(pool.address), "coin1", coin1.balanceOf(pool.address), "LP", pool.balanceOf(admin))
try_call("E exchange", lambda: pool.exchange(0, 1, 10**21, 0, sender=admin))
print("E admin_balances", [pool.admin_balances(i) for i in range(2)])
try_call("E withdraw_admin_fees", lambda: pool.withdraw_admin_fees(sender=admin))
print("E admin_balances after claim", [pool.admin_balances(i) for i in range(2)])
fund(10**22)
try_call("E recovery add after claim", lambda: pool.add_liquidity([10**22, 10**22], 0, sender=admin))
