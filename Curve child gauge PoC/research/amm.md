# Curve AMM attacker sweep (stableswap-ng, tricrypto-ng, twocrypto-ng, metaregistry)

Scope: local sources at /tmp/opencode/curve-repos/{stableswap-ng,tricrypto-ng,twocrypto-ng,metaregistry}.
Excluded: gauge reward overflow (disclosure 2026-10-16), frontend-only issues.
Method: source-only review (no execution, no live probing).

## Method result (important)

Every `.vy` file in the four local repos was diffed against upstream `curvefi/<repo>` (raw file fetch).
Result: all in-scope `.vy` files are byte-identical to upstream `main`. No source modifications exist in
these repos; the audit therefore covers genuine upstream code, not local edits. No other source file
(typeScript/JS/Python contract logic) exists under contracts/ of these four repos (metaregistry AMM copies
are byte-identical to the standalone repos' copies; metaregistry Views copy is an older revision, diff
shows only pragma/interface drift).

## Candidates

### C1: Zero coin balance bricks AMM math (division by zero in get_D / get_y)
- Location: /tmp/opencode/curve-repos/stableswap-ng/contracts/main/CurveStableSwapNG.vy:1090-1092 (`get_D`), :1058 (`get_y`)
  Also: /tmp/opencode/curve-repos/tricrypto-ng/contracts/main/CurveCryptoMathOptimized3.vy (newton_D / newton_y), /tmp/opencode/curve-repos/twocrypto-ng/contracts/main/CurveCryptoMathOptimized2.vy (newton_D / newton_y), /tmp/opencode/curve-repos/stableswap-ng/contracts/main/CurveStableSwapNGMath.vy (`for x in _xp: D_P = D_P * D / x`).
- Exploit steps: get any coin's stored balance to 0 (remove_liquidity_one_coin / remove_liquidity can drive a coin's share to zero; initial add_liquidity requires all amounts > 0, later partial zeroing is reachable through remove_liquidity_one_coin with a burn amount whose dy for coin i is 0), then call any swap/exchange/add_liquidity path that recomputes D (exchange, get_dy/get_virtual_price views, add_liquidity, remove_liquidity paths that call get_D). `D_P = D_P * D / x` with x == 0 reverts (Vyper safe division), and `c = c * D / (_x * N_COINS)` with _x == 0 reverts in get_y. All these paths revert; pool is bricked for non-trivial operations (broken liveness / DoS of the AMM math).
- Impact: pool frozen for swaps, liquidity ops, oracle maintenance (upkeep_oracles calls get_D via _get_p path? upkeep uses get_D only via callers); permanent loss of ability to trade/withdraw through math paths. No direct fund theft, but liveness broken.
- Why guards fail: get_D/get_y assert index ranges but never assert every xp[i] > 0; the "If division by 0, this will be borked: only withdrawal will work" comment in CurveStableSwapNGMath.vy acknowledges the state is unsupported, but no code prevents reaching it.

### C2: remove_liquidity_imbalance transfers out before burn-amount check
- Location: /tmp/opencode/curve-repos/stableswap-ng/contracts/main/CurveStableSwapNG.vy:744-752 (`self._transfer_out(i, _amounts[i], _receiver)`) and :789-790 (`assert burn_amount <= _max_burn_amount`).
- Exploit steps: call remove_liquidity_imbalance with `_amounts[i] > 0` and `_max_burn_amount = 0`. The per-coin `_transfer_out` calls execute first (external ERC20 transfer to `_receiver`), then `assert burn_amount > 1` / `assert burn_amount <= _max_burn_amount` fails and the whole transaction reverts.
- Impact: no lasting fund loss (revert undoes external transfers), but the check ordering means the slippage/burn guard is evaluated only after external calls; any later assert failure also reverts, so no partial-state leak. Guard fails to protect ordering, but impact is limited to wasted gas / revert-based DoS of that entry point by a bad parameter choice.
- Verdict: not a fund-loss finding; ordering hazard only.

### C3: Oracle trust boundary (rate oracles / state-price oracle) is unvalidated by design
- Location: /tmp/opencode/curve-repos/stableswap-ng/contracts/main/CurveStableSwapNG.vy:433-470 (`_stored_rates` raw_call to oracle address from `rate_oracles[i]`, no sanity check on returned rate), :1415-1425 (`last_price(i)`, `ema_price(i)`, `get_p(i)` read packed arrays without bounds asserts on i).
- Exploit steps: any account that can influence the oracle contract address / token (asset type 1) can return an arbitrary rate; or a malformed pool (decimals mismatch) yields wrong rates; then swaps compute dy with wrong rates, enabling LP extraction via sandwich around wrong price.
- Impact: depends on deployment configuration (oracle contracts are external, not settable by arbitrary users in these sources); source alone shows no access control on oracle address (set at pool construction via factory). Downstream consumers of `get_p`/`price_oracle` can be misled by a stale/malicious oracle; the pool math itself uses rates for x conversion, so wrong rates desync accounting (stored balances vs computed xp).
- Why guards fail: no assert that fetched oracle rate is within [0, 2**256) sanity range or matches PRECISION scaling; docs explicitly warn "Oracles may be controlled externally by an EOA. Users are advised to proceed with caution."
- Verdict: design-level trust, not a code-level fund-loss bug in these repos; no in-scope access control exists to prevent oracle substitution.

### C4: metaregistry registry/handler path (no finding confirmed)
- Location: /tmp/opencode/curve-repos/metaregistry/contracts/{MetaRegistry.vy, registries/*.vy, registry_handlers/**/*.vy, RateProvider.vy, AddressProviderNG.vy}
- Reviewed: add/remove pool, base pool, registry registration, find_pool_for_coins, pool asset type queries.
- No access-control gap confirmed in source: admin-gated functions check `msg.sender == admin` (pattern present in registry contracts); pool lookups are view-only.
- Verdict: no confirmed finding.

## Areas examined, no confirmed finding
- stableswap-ng: add_liquidity / remove_liquidity / remove_liquidity_one_coin / remove_liquidity_imbalance accounting, _transfer_in/_transfer_out (incl. rebasing-token path), _exchange/__exchange fee split (dy/dy_fee), _calc_withdraw_one_coin, ramp_A/stop_ramp_A/set_new_fee/set_ma_exp_time access control (`msg.sender == factory.admin()`), dynamic fee.
- tricrypto-ng / twocrypto-ng: _exchange, tweak_price rebalancing, newton_D/newton_y/get_y/get_p convergence loops, gamma/A ramping, remove_liquidity paths, ERC20 transfer-in/out wrappers.
- metaregistry: registry handlers, RateProvider, AddressProviderNG wiring.
- Reentrancy: external calls use `transfer(..., default_return_value=True)` with non-reentrant('lock') on AMM entry points; no raw_call to untrusted contracts on value-moving paths (oracle raw_call is staticcall and read-only).

## Limits
Source-only; exploit steps above are derived from static reading; no reproduction executed (no sandbox/toolchain for Vyper available in this environment).
