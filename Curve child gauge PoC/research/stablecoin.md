# Curve Stablecoin attacker sweep - `stablecoin`

- Date: 2026-12-13
- Target: `/tmp/opencode/curve-repos/curve-stablecoin`, commit `7ac17529506b52ef9f4de8e045e3a54d8f788796` (2026-12-07)
- Scope: `AMM.vy`, `controller.vy`, `MintController.vy`, `stabilizer/PegKeeper*.vy`
  (`PegKeeper`, `PegKeeperV2`, `PegKeeperRegulator`, `PegKeeperOffboarding`), `price_oracles/**`,
  `lending/Vault.vy`. Supporting reads: `Stablecoin.vy`, `lending/LendController.vy`,
  `lending/LendFactory.vy`, `ControllerFactory.vy`, `lm_callback/LMCallback.vy`, `constants.vy`,
  interfaces, and the tests that state invariants.
- Method: manual source review (static only, no target execution, no network). Every in-scope file
  read in full.
- Skills: `web3-audit` is not installed; the closest installed instructions are
  `web2-security-audit` (used) and `cloudflare-security-audit` (used). `cdmx-security-audit` is
  scanner-driven and needs target execution/tooling, so it was not applied.

## Excluded as already known (read from `security-incident-reports/disclosures/`)
- Liquidity-gauge reward overflow locking staked LP (`2026-10-16.md`) - gauges, not these files.
- `CowSwapBurner` ERC-1271 order-confusion theft (`2026-11-10.md`) - burner, not these files.
- Old Pool Owner `set_fee_receiver` (`pool_owner_proxy_bug.md`) - old factory, not these files.

None of the three overlap the in-scope contracts.

## Verdict

**No new, unacknowledged candidate passes the bar** (substantial loss of funds, broken liveness,
irreversible loss, attacker-reachable, not already known).

One concrete defect exists and is real, but it is already acknowledged by the repository itself
(`tests/amm/test_dust_band.py`, `xfail(strict=True)`), so it cannot be a clean bounty candidate as-is.
It is written up first because it is the only thing in scope that is more than a hunch.

---

## C1 (borderline, known): dust band makes health/liquidation math revert

**Location**
- Root cause: `curve_stablecoin/AMM.vy:432-456` (`_get_y0`), truncation at `AMM.vy:456`
  (`return unsafe_div(b * 10**18, unsafe_mul(A, p_o))`).
- Sinks: `curve_stablecoin/AMM.vy:1429` (`get_xy_up`: `x_o = crv_math.sub_or_zero(Inv // (g + y_o), f)`)
  and `curve_stablecoin/AMM.vy:1583` (`get_amount_for_price`:
  `xnew = crv_math.sub_or_zero(Inv // (g + ynew), f)`).
- Impact chain: `controller.vy:1187` (`_health` calls `AMM.get_x_down`), `controller.vy:1275`
  (`liquidate` calls `_health` unconditionally), `ControllerView.vy:363` (`users_with_health`
  calls `health` per loan).

**Root cause.** For a band with `x > 0`, `y == 0`, `_get_y0` computes
`b = p_o_up * (A-1) * x // p_o` and `y0 = b*1e18 / (A*p_o)`. Once `x` is a few wei, `y0` floors to
0, so `f`, `g` and `Inv` are all 0; the next line does `Inv // (g + y_o)` = `0 // 0` and reverts.
The band must be below the active band (so `get_xy_up` sees `y == 0`) and the oracle price must sit
inside it - i.e. the AMM lagging an oracle that moved back up.

**How the state arises (not a direct attacker action).** `AMM.vy:752-759` in `withdraw`:
`dx = (x + 1) * ds / s` with `s = total_shares + DEAD_SHARES` leaves wei-level `x` behind whenever
shares remain. It was hit organically by the repo's LM-callback fuzz run (documented in the test:
`bands_x = {45: 1261113747837, 46: 1, 47: 4}`, `bands_y = {47: 20288}`).

**Impact.** `get_x_down` / `get_y_up` revert for that user, so:
- `liquidate(user)` always reverts (health is computed before any check) - an underwater position
  can never be liquidated, so its bad debt lands on the lenders (Vault depositors);
- `add_collateral`, `remove_collateral`, `borrow_more` and partial `repay` revert; only a full repay
  escapes;
- `users_to_liquidate` reverts for the whole market while any single loan is in this state, so
  liquidation bots scanning it go blind.

**Why it is not protected.** There is no `y0 == 0` guard before the division. The test's xfail
reason explicitly says the marker should be dropped "together with the `if y0 == 0` guards in
AMM.vy" - those guards are not in this commit.

**Why it does not pass as a bounty candidate.** It is documented in-repo as a known failing test,
the directly lost value is dust, and the loss is conditional bad debt rather than attacker profit.
Report only if the program accepts known/accepted-risk issues; otherwise it will be triaged as
already known.

---

## Killed leads

1. **`Vault.initialize` front-run** (`lending/Vault.vy:97-130`, `@reentrant`, guarded only by
   `_borrowed_token == 0`). Killed: the lender factory deploys and initializes the vault inside
   one external call (`lending/LendFactory.vy:158` create, `:205` initialize), and the vault address
   does not exist before that transaction, so there is no window to initialize it with attacker
   values. A vault deployed directly outside a factory would be at risk, but that is a deployment
   procedure, not a contract flaw.
2. **Vault share inflation / donation** (`Vault.vy:200-242`). Killed: `DEAD_SHARES=1000` plus the
   virtual asset (`+1`, `+DEAD_SHARES`) offset is the OpenZeppelin defence; `_total_assets` reads
   the controller's *tracked* `available_balance` and debt, so a direct token donation does not move
   the share price. All four rounding directions (deposit floor, mint ceil, withdraw shares ceil,
   redeem assets floor) favour the vault.
3. **`Vault.withdraw` does not cap at available liquidity** (`Vault.vy:429-453`). Killed: the
   controller hook (`LendController.vy:200-212`) and the token transfer both revert if
   `_assets > available_balance - admin_fees`; a revert is a liveness limit, not a loss.
4. **`MintController.configure()` is unreachable** (`MintController.vy:50` passes
   `IConfigurator(empty(address))`; `controller.vy:1502` asserts `msg.sender == CONFIGURATOR`).
   Killed: it makes the market immutable by construction; no attacker path and no loss.
5. **`PegKeeperRegulator.provide_allowed` underflow** (`PegKeeperRegulator.vy:217`,
   `_get_max_ratio(...) * total / ONE - debt`). Killed: when the keeper is over its ratio the call
   reverts instead of returning 0, which temporarily blocks `update()`. No funds move; ratios change
   with repayments.
6. **PegKeeper / PegKeeperV2 caller-share MEV** (`PegKeeper.vy:277-312`, `PegKeeperV2.vy:319-351`).
   Killed: `update()` is permissionless by design, `_calc_profit()` must not decrease
   (`assert new_profit > initial_profit`), and the caller reward is the intended incentive. A
   sandwich on `provide` is unprofitable because the exit is in the now-more-abundant stablecoin.
7. **`Salvation.buy_out` accepts an arbitrary `_pool` and `_pk`** (`Salvation.vy:44-102`). Killed:
   the only real value that can be routed to the caller is `_pk.update()`'s caller profit, which the
   caller could earn by calling `update()` directly; the ransom is returned by `_transfer_back`,
   and the fake-pool path cannot reach the PegKeeper's own LP beyond that share. No extra
   extraction shown.
8. **`AggregateStablePrice3` weights legacy pools by `totalSupply * 1e18 / virtual_price`**
   (`AggregateStablePrice3.vy:181-182`), the inverse of v1/v4
   (`AggregateStablePrice4.vy:141-153`). Killed: it skews an admin-configured aggregate price used
   by the monetary policy / PegKeeper regulator; no concrete loss path and v3 is an older deployed
   version.
9. **`AggregateStablePrice` v1/v2/v3 compute `e_min` over zero-weight (inactive) sources**
   (`AggregateStablePrice.vy:173-174`; fixed in v4, `weighted_price.vy:80-85`). Killed: with normal
   active prices `e_min` comes from an active source; the effect is a small weighting error at
   worst, not a manipulable fund loss.
10. **`ChainlinkEMA` stores `latestResponse` even when the EMA walk did not consume it**
    (`ChainlinkEMA.sol:81-82`, `:136`). Killed: at most one interval of EMA skew with a trusted
    feed; no attacker control.
11. **`PegKeeperV2` NG detection by raw-call success** (`PegKeeperV2.vy:122-125`) and the same
    pattern in `PegKeeperRegulator.add_peg_keepers` (`:254-263`). Killed: a misclassified pool
    makes the keeper revert, and registration is admin-only with a pool address the admin chooses.
    Deployment validation issue.
12. **`limit_p_o` stops limiting after 2 minutes without an exchange** (`AMM.vy:232-262`,
    `dt == 0` -> unlimited `p_new` and zero dynamic fee). Killed: this is the v1 behaviour, the
    oracle is an EMA designed to resist instantaneous manipulation, and the borrower-side health
    uses the same price, so no inconsistency between borrow and liquidation prices is created.
13. **ERC4626 "downside snap" ratchets the EMA down** (`ERC4626EMAOracle.vy:93-117`,
    `ERC4626EMAWrapper.vy:82-105`). Killed: no path was found to push `convertToAssets(1e18)` down
    on the LlamaLend Vault temporarily (withdraw/deposit rounding moves it up; donations do not
    count; interest raises it), and any such push costs the attacker the value removed. Needs a
    vault whose spot share price is cheap to push down; not shown for these deployments.
14. **Repay/liquidate callback reentrancy** (`controller.vy:558-592`, `:1126-1131`, `:1316-1333`).
    Killed: the controller's `nonreentrant` lock blocks every state-changing entry except the
    `@reentrant` hooks, which assert `msg.sender == VAULT or self`; the post-callback check pins
    `active_band` and that band's `bands_x`/`bands_y`. The Vault is also blocked during a callback
    because both vault entry points end in `controller.save_rate()`, which needs the lock.
15. **`liquidation_discounts` not cleared on full repay/liquidation**
    (`controller.vy:967-975`, `:1355-1359`). Killed: it is overwritten on the next loan creation
    (`controller.vy:596-610`) and a zero-debt loan has nothing to liquidate.
16. **`AMM.deposit_range` / `_exchange` can zero a band's `y` when `y0 == 0` skips a band**
    (`AMM.vy:870-892`, `:1163-1184`, `:1077-1078`). Killed: `g == 0` with `y > 0` needs
    `y * A * p_o^2 / p_o_up < 1e18`, which only happens with dust `y` or extreme price ratios; the
    same `y0` truncation as C1, so it is covered by C1's known status.

## Notes for the next pass
- The two largest contracts are mature and internally consistent; the highest-yield direction left
  is the `y0` truncation family (C1) and ERC4626 spot-price manipulation in the `v2` oracles
  (lead 13), both of which need a runnable harness to prove.
- No candidate was produced by a `grep` hit alone; every killed lead was read to a dead end.
