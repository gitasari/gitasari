# Curve core/DAO — attacker sweep notes

Scope: substantial fund loss, broken liveness, irreversible loss only.
Sources (only): `/tmp/opencode/curve-repos/curve-core` @ `4e4b53fbfba5209db4b5f13f71e3b8c7a3f8c5e4`,
`/tmp/opencode/curve-repos/curve-dao-contracts` @ `fa127b1cb7bf83e4f3d605f7244b7b4ed5ebe053`.
Known exclusions read in `security-incident-reports/disclosures/`, see below.
Method: source-first static trace, no code execution, no live probe (skill safety).
`web3-audit` skill: not installed / failed to load in this environment; used installed
`cloudflare-security-audit` (evidence/boundary discipline) plus `web2-security-audit` gates
adapted to Vyper/EVM. Result: no candidate is execution-confirmed; all candidates below need a
local PoC (`boa`/fork fixture) before any submission.

## Verdict

No candidate passes an execution-confirmed gate yet. One strong static candidate (C1) has a
complete source trace and a clear fix inversion; C2/C3 are liveness bugs with workarounds;
C4 is a related variant of C1; C5 is deployment-dependent.

## Known issues excluded (do not report)

- 2026-10-16 gauge-manager reward overflow: uncapped `deposit_reward_token` lets a manager/
  distributor brick deposits/withdrawals/transfers permanently. Note: local child gauge
  v100/v110 (`implementation_v_110.vy:651-678`, `rate = total_amount / _epoch`, no `2**96` cap)
  and DAO V4/V5 (`LiquidityGaugeV5.vy:700-727`, `rate = _amount / WEEK`) still lack the cap /
  `set_reward_invalidated` / selective claim described in the disclosure. That fix was applied
  in other repos (pool gauges v6.2.0, child v1.2.0). Excluded as known class.
- 2026-11-10 CowSwapBurner ERC-1271 `_hash` ignored. Burners out of focus; excluded.
- 2022 pool owner proxy unguarded `set_fee_receiver`. Current `PoolProxy.vy` setters are
  admin-gated (e.g. `set_burner` :176, `kill_me` :268). Excluded.

## C1 — Child gauge: zero-supply reward epoch captured by first staker (strongest)

Affected: `curve-core/contracts/gauge/child_gauge/implementation/implementation_v_110.vy`
(same pattern v100 `:259`), factory-deployed gauges.
Local deployment manifests reference these versions, e.g.
`curve-core/deployments/prod/plasma.yaml:211-212` (v110), `deployments/prod/taiko.yaml:208-209` (v100).
On-chain version after the v1.2.0 fix must be re-checked before reporting.

Evidence:

- `_checkpoint_rewards`, `implementation_v_110.vy:283-293`: both `last_update` advance and
  integral accrual sit inside `if duration != 0 and _total_supply != 0`. At zero supply,
  `last_update` never advances.
- `deposit_reward_token`, `:651-678`: distributor funds epoch, sets `last_update = now`,
  `period_finish = now + epoch`, `rate = total_amount / _epoch` (`:673-678`).
- `deposit`, `:372-394`: rewards checkpoint runs at `:387` with pre-credit supply; if supply
  was 0 it is skipped by the guard above; balance credited at `:390-392`.
- `claim_rewards`, `:435-445`: next checkpoint computes `duration` from the stale
  `last_update`, so the whole empty-supply interval is integrated over current supply.
- `recover_remaining`, `:683-697`: requires `last_update >= period_finish` (`:692-693`);
  at zero supply the checkpoint at `:689` cannot advance it, so distributor recovery also
  deadlocks while supply is 0.

Contrast (correct pattern): `implementation_v_020.vy:234-238` and DAO
`LiquidityGaugeV5.vy:243-247` advance `last_update` unconditionally and only skip integral
accrual at zero supply (gap rewards burn / stay for distributor redistribution). CRV accrual
in the same child gauge also advances `period_timestamp` regardless of supply, so only
external rewards have the hole. Note a naive fix (advance `last_update` only) is insufficient
in v110: the `excess` term at `:287` would re-credit the gap. Correct fix: at zero supply,
advance `last_update` **and** deduct `duration * rate` from `reward_remaining` (burn gap),
or snapshot on the 0→positive supply transition in `deposit`.

Exploit path (unprivileged attacker):

1. Monitor gauges where `totalSupply == 0` and a distributor-funded epoch is running
   (`reward_remaining > 0`, `period_finish` in future); or wait for supply to drain to 0
   mid-epoch (last withdrawer checkpoints with supply>0, advancing `last_update` only to
   withdraw time).
2. Deposit a minimal LP amount (even 1 wei base unit) shortly before `period_finish`.
   Deposit-time rewards checkpoint is skipped (pre-credit supply 0); `reward_integral_for`
   is set to the unchanged integral.
3. After (or at) `period_finish`, call `claim_rewards`. `duration = period_finish -
   last_update` spans the full empty interval; as sole staker,
   `claimable ≈ duration * rate + excess`, i.e. up to the full epoch amount, for seconds
   of stake. Withdraw LP afterwards.

Impact: theft of distributor-funded rewards for the empty interval — up to one full epoch
per affected gauge; bounded by `reward_remaining` accrued before first stake. Legitimate
first stakers and later stakers lose that epoch; distributor cannot recover it via
`recover_remaining` while supply is 0 (C1 also bricks that path).
Preconditions: epoch funded while supply 0, or supply hits 0 mid-epoch, and no distributor
top-up (`deposit_reward_token` resets `last_update`, closing the window) before attacker acts.
Missing guard: zero-supply advancement/burning above.
Validation plan (local only): boa fixture — fund epoch on empty gauge, warp to
`period_finish - 1`, deposit 1 wei LP, warp past finish, `claim_rewards`, assert ≈ full amount;
assert `recover_remaining` reverts at supply 0. Also verify current on-chain implementation
version/source for a deployed child gauge.

## C2 — Child gauge factory `mint_many` permanently reverts on zero-padded arrays

Affected: `curve-core/contracts/gauge/child_gauge/factory/factory_v_201.vy:168-176`
(same in v100, `factory_v_100.vy:144ff`).

```python
for i in range(32):
    if _gauges[i] == empty(address):
        pass
    self._psuedo_mint(_gauges[i], msg.sender)
```

`pass` does not skip; `_psuedo_mint` asserts `gauge_data != 0` (`:132`), so any array with a
zero slot (normal padding for <32 gauges) reverts entirely. DAO `Minter.vy:74-77` correctly
uses `break`. Impact: batch CRV minting on child chains is broken for integrators; single
`mint(gauge)` (`:158-163`) works, so funds are delayed, not lost. Missing guard: `break`/
`continue` on empty address (Vyper: restructure loop). Confidence: high (code fact), severity
low-medium liveness.

## C3 — FeeDistributor `claim` bricks after a >20-week supply-checkpoint gap

Affected: `curve-dao-contracts/contracts/FeeDistributor.vy`.

- `_checkpoint_total_supply` (`:193-213`) fills `ve_supply` for at most 20 weeks per call
  (`for i in range(20)`, `:199`) and sets `time_cursor` even if still behind now.
- `claim` (`:298-328`) calls it once (`:311-312`), then `_claim` (`:228-293`) iterates user
  weeks up to `last_token_time` and divides by `ve_supply[week_cursor]` (`:283`).
  Weeks beyond the 20 filled have `ve_supply == 0` → division-by-zero revert.
- The revert rolls back the 20-week fill made in the same call, so repeated `claim`/
  `claim_many` attempts fail identically forever. Workaround: anyone must call permissionless
  `checkpoint_total_supply()` (`:217-224`) repeatedly (once per 20 weeks) before claiming.

Impact: fee claims liveness-bricked for affected users until manual multi-call recovery;
not attacker-triggered (requires >20 weeks without supply checkpoint while claimant has ve
balance in unfilled weeks). Missing guard: cap `_claim` weeks to the checkpointed
`time_cursor`, or on `ve_supply[week] == 0` break without advancing user cursor, or persist
supply checkpoint independently of claim success.
Related observation (same file): `_checkpoint_token` (`:99-126`) sets
`last_token_time = block.timestamp` (`:106`) then allocates balance delta over at most 20
weeks (`:110-124`); after a >20-week gap the excess weeks' allocation is never credited
(`token_last_balance` already updated, `:102`) and is recoverable only by admin `kill_me`
sweep to `emergency_return` (`:428-439`). Operational/admin-inactivity precondition.

## C4 — DAO LiquidityGaugeV2: same zero-supply skip (variant, lower confidence)

Affected: `curve-dao-contracts/contracts/gauges/LiquidityGaugeV2.vy`.

- `_checkpoint_rewards` early-returns at `_total_supply == 0` (`:209-210`) before updating
  `reward_integral_for`.
- `deposit` (`:449-465`) checkpoints before credit only when a reward contract is set;
  first deposit after zero supply therefore never snapshots `reward_integral_for`.
- `claim_historic_rewards` (`:388-413`) pays `balanceOf * (integral - integral_for)` from
  gauge token balance; normal `_checkpoint_rewards` on later interactions does the same.

Preconditions are heavier than C1: value must sit in gauge balance while supply is 0
(leftover historic balance, direct donation, or claim-only external streamer accruing to the
gauge by time), and an attacker must become staker before any supply>0 checkpoint snapshots
their integral. Impact bounded by that stranded balance. Missing guard: as C1 — do not skip
user integral snapshot at zero supply. Treat as supporting evidence for the class, not a
standalone submission without a concrete deployed-gauge scenario.

## C5 — not_rollup relayer trusts messenger key entirely (deployment-dependent)

Affected: `curve-core/contracts/governance/relayer/not_rollup/relayer_v_100.vy:58-67`
(`relay` asserts only `msg.sender == self.messenger`) → `governance/agent/agent_v_101.vy:40-48`
(`execute` raw-calls arbitrary target/data from RELAYER). Differentially, other relayers bind
origin: arb_orbit `:69-70`, op_stack `:68-69`, polygon_cdk `:88-90`, taiko `:59-62`.
Deploy script sets messenger to a temporary EOA: `scripts/deploy/governance/xgov.py:45-47`
("Currently temporary admin"). If that key is compromised, or messenger is replaced
(`set_messenger`, `:71-78`, ownership-agent only) with a generic forwarder, attacker executes
arbitrary calls as ownership/emergency agent (e.g. `governance/vault/vault_v_100.vy:61`
transfer). No unprivileged path in source; needs production messenger-holder verification.
Not a standalone candidate.

## Checked and rejected (no substantial-loss path found)

- Core governance relayers (arb/op/polygon/taiko) and `Agent.execute`: origin + caller bound;
  agents immutable-created by relayer (`create_from_blueprint`, code_offset 3).
  Polygon CDK `relay` self-call (`:79`, dispatch at `:92`) exposes no other useful externals.
  Taiko bridge address derivation verified for chain 167000 (`0x167000…0001`).
- Vault (`vault_v_100.vy`): owner-gated transfer; `apply_future_owner` can set zero owner
  (`:78-82`, no nonzero assert) — owner-only self-brick, rejected.
- Child gauge claim redirect: `claim_rewards` asserts `_addr == msg.sender` when receiver set
  (`implementation_v_110.vy:443-445`); DAO V5 same (`:424-425`). Deposit-for-other forcing
  liquidity-limit update (`:372`) is kick-equivalent by design.
- Child gauge `initialize` (`:166-180`): factory creates proxy and initializes atomically
  (`factory_v_201.vy:194-229`); implementation itself blocked by dead-address `lp_token` in
  `__init__` (`:160`). Permissionless `deploy_gauge` squatting is mitigated by owner-overwrite
  of LP mapping (`factory_v_201.vy:187-189`); canonical-salt front-run is operational.
- DAO gauges V3/V4/V5 reward schedules: checkpoint-before-credit ordering blocks classic
  just-in-time deposit capture; V4/V5 advance `last_update` at zero supply (contrast C1).
  V5 `deposit_reward_token` uses `_amount` not received amount (`:718-724`) — fee-on-transfer
  reward token chosen by distributor; claims fail bounded to that token, withdraw without
  claim still works. RewardsOnly/V2 balance-delta JIT blocked by pre-credit checkpoints
  except C4 zero-supply case.
- GaugeController (`GaugeController.vy`): all weight/admin setters admin-gated
  (`add_gauge :297`, `change_gauge_weight :480`, `commit_transfer_ownership :134`);
  `apply_transfer_ownership` callable only by current admin (`:144`) — future must wait for
  admin, quirk not attacker path. 500-week fill loops (`_get_weight :269` etc.) degrade under
  long inactivity but `checkpoint()`/gauge checkpoints are permissionless.
- VotingEscrow: `withdraw` zero-state before transfer (`:478-490`), deposit flows
  nonreentrant; 255-week `_checkpoint` loop (`:283-306`) acknowledged in-source (`:284-285`),
  anyone can `checkpoint()` (`:384`). `deposit_for` pulls from `_addr` via allowance
  (`:377`) — credited to `_addr`, no theft.
- Root gauges (Arbitrum `:127-206`, Polygon/Anyswap/Xdai/Harmony same pattern):
  `checkpoint` gated by `checkpoint_admin in [0, sender]` (`:135`); `integrate_fraction`
  self-only (`:224`). Rejected notes: (a) killed periods still advance `period`/`emissions`
  (`:174-175`, mint/bridge gated `:176`) so unkill later bridges cumulative emissions —
  admin-intent issue only; (b) 255-period loop cap (`:148`) with `period = current` (`:174`)
  permanently skips emission weeks after >255 weeks without checkpoint — permissionless
  weekly checkpoint prevents unless `checkpoint_admin` is bricked.
- ChildChainStreamer `notify_reward_amount` (`streamers/ChildChainStreamer.vy:140-179`):
  distributor check missing in finished-period branch (`:166-169`); anyone can reset period
  with dust balance above expected, but receiver is fixed and distributor recovers by
  topping up — grief only, rejected.
- FeeDistributor `claim(_addr)` pays `_addr` fixed (`:322-325`); `burn` pulls caller's whole
  balance by design (`:384-386`); `kill_me`/`recover_balance` admin-only (`:434`, `:450`).
- Ownership two-step patterns sampled across GaugeController, VotingEscrow, FeeDistributor,
  gauges V2-V5, RewardsOnly, streamers, vesting, Pool/CryptoPool/GaugeProxy: commits and
  applies admin/future-bound; `PoolProxy.apply_new_parameters` EOA-only (`PoolProxy.vy:366`)
  relies on pool-side timelock (pool impl outside the two repos) — intended permissionless apply.
- Wrappers: `claim_tokens` credits `addr` fixed; non-unit wrapper transfers before zeroing
  claimable (`LiquidityGaugeWrapper.vy:160-162`) but CRV has no callback and entry is
  nonreentrant — rejected.
- ERC20CRV/Minter: mint capped by available supply (`ERC20CRV.vy:339-340`), minter-only
  (`:333`); `mint_for` requires user toggle (`Minter.vy:89-90`).

## Coverage / limits

Read fully: child gauge impl v110, factory v201, all relayers, agents, vault; DAO V5 gauge,
VotingEscrow, GaugeController, FeeDistributor, Minter, streamers (ChildChain/Reward/RewardClaimer),
RootGaugeArbitrum, ERC20CRV mining sections. Diff-grep reviewed: child v100/v020, DAO gauges
V2/V3/V4/RewardsOnly relevant sections, other root gauges, wrappers, Pool/CryptoPool/GaugeProxy
admin sections, VestingEscrow, bridging contracts, core registries setters.
Not read in depth: `burners/` (known-issue area, out of focus), core AMM pool implementations/
factories beyond gauge deployment, tests, deployment scripts beyond xgov/child_gauge/constants.
No execution performed; C1 needs local PoC + on-chain implementation check (post-v1.2.0) before
any bounty submission.
