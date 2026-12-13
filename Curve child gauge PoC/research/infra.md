# Curve infrastructure attacker sweep (burners, xgov, fast-bridge, xchain-factory, curve-std)

Subagent notes, 2026-12-13. Scope: substantial fund loss, broken liveness, irreversible loss.
Sources (only): `/tmp/opencode/curve-repos/{curve-burners,curve-xgov,fast-bridge,curve-xchain-factory,curve-std}`.
Excluded known issues read in `security-incident-reports/disclosures/`: CowSwapBurner ERC-1271
(2026-11-10), old Pool Owner proxy (2022), gauge reward overflow (2026-10-16, same class still present
in ChildGauge, see Excluded). The previously rejected DutchAuctionBurner reentrancy lead is not
restated.
Method: source-first static trace; no execution, no live probe. Skills used: `web3-audit` (under
`awarex-bug-bounty/skills/web3-audit`) and `cloudflare-security-audit`.

Status legend: `confirmed-source` = the code path is fully read and the defect is in the source;
`needs-validation` = a decisive fact (another contract / deployed config) is missing; `gap` = could
not verify, no claim.

## Summary

| ID | Status | Location | Class | Severity |
|----|--------|----------|-------|----------|
| INF-1 | confirmed-source | curve-xgov/contracts/gnosis/GnosisRelayer.vy:59 | bridge message forgery / access control | critical |
| INF-2 | confirmed-source | curve-xchain-factory/contracts/ChildGaugeFactory.vy:132 | accounting / state corruption | medium |
| INF-3 | confirmed-source | curve-xchain-factory/contracts/ChildGaugeFactory.vy:162-165 | liveness | low |
| INF-4 | needs-validation | curve-xgov/contracts/xyz/XYZRelayer.vy:72 | bridge message forgery / trust | high only if messenger is a generic bridge |
| INF-5 | needs-PoC | curve-burners/contracts/burners/DutchAuctionBurner.vy:346, :356 | accounting / pricing | medium if true |
| INF-6 | confirmed-source | curve-xchain-factory/contracts/implementations/ChildGauge.vy:283-284 | accounting (known class) | low-medium |
| INF-7 | gap | fast-bridge/contracts/messengers/*.vy | bridge origin check unverifiable | n/a |
| INF-8 | draft | curve-xgov/contracts/zksync/*.vy | liveness (not deployed) | info |

---

## INF-1: Gnosis relayer accepts any AMB message (missing origin sender check)

- Location: `/tmp/opencode/curve-repos/curve-xgov/contracts/gnosis/GnosisRelayer.vy:52-61`,
  decisive line `:59  assert msg.sender == MESSENGER`.
- No `BROADCASTER` immutable exists in this contract at all (contrast siblings:
  `optimism/OptimismRelayer.vy:40` + `:72-73` checks `xDomainMessageSender() == BROADCASTER`;
  `arbitrum/ArbitrumRelayer.vy:42` + `:74-75` checks de-aliased caller;
  `polygon_zkevm/PolygonzkEVMRelayer.vy:51` + `:88-90` checks origin address and network).

Evidence chain:

1. L1 sender: `gnosis/GnosisBroadcaster.vy:82-90` calls
   `bridge.requireToPassMessage(self, relay(agent, messages), gas_limit)` on the Foreign AMB
   `0x4C36d2919e407f0Cc2Ee3c993ccF8ac26d9CE64e` (`scripts/gnosis.py:32`).
2. L2 receiver: relayer `MESSENGER = 0x75Df5AF045d91108662D8080fD1FEFAd6aA0bb59` (Home AMB,
   `scripts/gnosis.py:16`); broadcaster and relayer are the same address `0x22089A...` on both
   chains (`README.md:118-119`).
3. AMB is permissionless: `MessageDelivery.requireToPassMessage(address,bytes,uint256)` is
   `public` and unrestricted (dependency source, gnosischain/tokenbridge-contracts). The AMB
   header records `caller` as the message sender.
4. Delivery: `MessageProcessor._passMessage` does `setMessageSender(_sender)` then
   `_contract.call.gas(_gas)(_data)` from the AMB itself, then clears it. The receiver sees
   `msg.sender == AMB` and can read the origin through `messageSender()`. Gnosis docs state the
   receiver must authorize with `messageSender()`. No Curve contract in this repo calls it.

Exploit path (no privileged position needed):

1. On Ethereum, attacker calls `ForeignAMB.requireToPassMessage(relayer, data, gas)` with
   `data = abi_encode(relay(0 /*OWNERSHIP*/, [(vault, transfer(token, attacker, max_value))]))`
   (selector of `relay` is not in the AMB's blocked-selector list; the AMB only inspects the outer
   selector).
2. Bridge validators relay the event; Gnosis Home AMB executes `relayer.relay(...)`.
3. `:59` passes because the caller is the AMB. `Agent.execute` (`Agent.vy:26-34`) then
   `raw_call`s any target with any data as the ownership agent.
4. Ownership agent is the owner of the Gnosis Vault (`scripts/gnosis.py:21-23` deploys
   `Vault(OWNERSHIP_AGENT)`; Vault at `0x0B8c6A...` per `README.md:123`). `Vault.transfer`
   (`Vault.vy:31-44`) is owner-only, so the attacker drains any native/ERC20 balance, and can
   `commit_transfer_ownership`/admin calls on any other Gnosis contract owned by the agent.

Impact: theft of all assets held by the Gnosis-side Vault and irreversible takeover of every
contract administered by the Gnosis agents (ownership, parameter, emergency). Critical.

Missing guard: `assert IMessenger(MESSENGER).messageSender() == BROADCASTER` (and store the
broadcaster as immutable). The address check is sufficient because the broadcaster and relayer share
one address on both chains.

Validation: source trace complete. Deployed-code equality and Vault holdings are on-chain facts not
checked here (no RPC). No execution was performed.

---

## INF-2: `block.timestamp << 2 + 3` parses as `<< 5`, corrupting gauge_data

- Location: `/tmp/opencode/curve-repos/curve-xchain-factory/contracts/ChildGaugeFactory.vy:132`
  `self.gauge_data[_gauge] = block.timestamp << 2 + 3`, inside the mirrored-request branch
  (`:124 if gauge_data & 2 != 0 and (gauge_data >> 2) / WEEK != block.timestamp / WEEK:`).
- Layout documented at `:81-82`: `[last_request][has_counterpart][is_valid_gauge]`, i.e. bits
  0 = valid, 1 = mirrored, 2.. = last_request seconds.

Precedence fact: in Vyper `<<` binds looser than `+` (verified locally with Vyper 0.3.10 AST:
`1000 << 2 + 3` parses as `1000 << (2 + 3)` = 32000). So the line stores `block.timestamp << 5`
instead of `(block.timestamp << 2) + 3`.

Consequences:

- bit 1 (mirrored) is cleared, so `is_mirrored()` (`:350-357`) returns false forever after the
  first request, and the `gauge_data & 2 != 0` condition can never fire again;
- `last_request()` (`:360-367`) returns `timestamp << 3`, 8x the real time;
- even if the owner calls `set_mirrored(True)` (`:277-293`), the weekly comparison stays false for
  years because last_request is 8x.

Impact: automatic root-gauge emission requests for every mirrored gauge stop permanently after the
first one; the public views lie. Emissions can still be pushed manually via
`RootGaugeFactory.transmit_emissions` (permissionless when `bridger.check` returns true), so this is
broken liveness plus corrupted accounting, not direct fund loss. Medium.

Missing guard: none; correct expression is `(block.timestamp << 2) + 3`.

---

## INF-3: `mint_many` uses `pass` instead of `continue`

- Location: `/tmp/opencode/curve-repos/curve-xchain-factory/contracts/ChildGaugeFactory.vy:162-165`:
  `for i in range(32): if _gauges[i] == empty(address): pass; self._psuedo_mint(_gauges[i], msg.sender)`
  (the call is outside the `if`).
- `_psuedo_mint` starts with `assert gauge_data != 0` (`:121`), so any empty slot reverts the whole
  call. The fixed-size `address[32]` argument means callers must fill all 32 slots with valid gauges.

Impact: `mint_many` is unusable for anyone with fewer than 32 gauges (revert, no state change).
Liveness/UX only. Low. Fix: `continue`.

---

## INF-4: XYZ relayer trusts its messenger only; L1 nonce/digest/deadline are never checked on L2

- Location: `/tmp/opencode/curve-repos/curve-xgov/contracts/xyz/XYZRelayer.vy:72`
  `assert msg.sender == self.messenger`; messenger is set by the ownership agent (`:79-90`).
- The matching `xyz/XYZBroadcaster.vy:104-111` records `digest`, increments `nonce`, and stores
  `deadline` on L1 and emits them. The L2 relayer stores none of these and verifies nothing: replay,
  expiry and content binding rely entirely on the messenger contract.
- `scripts/xyz.py:14-20` deploys the relayer with `messenger = account` (the deploying EOA), so in
  that setup the trusted messenger is an off-chain relayer key, not a bridge: arbitrary users cannot
  call `relay`, but the operator can execute anything as the agents, and the on-chain
  digest/nonce/deadline protection is unused. If any deployment instead uses a generic message
  bridge as messenger (same shape as the Gnosis AMB in INF-1), messages become forgeable by
  anyone.

Impact: depends on the messenger. With an EOA messenger it is a centralization/trust observation,
not a user-triggerable takeover. With a generic bridge it is full agent takeover, same as INF-1.
Needs validation: the messenger address/contract for each XYZ deployment (Avalanche,
`README.md:132-140`). Missing guard: origin sender check plus on-chain nonce/deadline verification.

---

## INF-5: Dutch auction prices the executed sale differently from its own quote; balances underflow

- Location: `/tmp/opencode/curve-repos/curve-burners/contracts/burners/DutchAuctionBurner.vy`
  - quote: `:298-315` `price()` computes `_low(_coin.balanceOf(fee_collector), ...)` (`:309`);
  - execution: `:341-357`, pricing at `:346` uses `self._low(new_balance + transfer.amount, ...)`
    where `new_balance = self.balances[transfer.coin]` (`:342`), then `:356`
    `self.balances[transfer.coin] = new_balance - transfer.amount`.

Facts:

- `balances[coin]` is the tracked fee-collector balance, set to the actual balance in `burn()`
  (`:158`) and decremented by sales at `:356`.
- After a collect burn (balances == actual), `exchange` prices with `balances + amount`, i.e. the
  denominator is inflated by the sale amount: the executed unit price is below the `price()`
  quote (about half for a whole-lot sale). The `target_amount >= target_threshold` assert
  (`:350`) caps the total, so the result is either a revert or a below-quote sale.
- When `balances[coin] < transfer.amount` (coin never recorded, or the same coin twice), `:356`
  underflows and reverts (Vyper 0.3.10 checked arithmetic). During EXCHANGE the sync path
  `burn(..., _just_revise=True)` is blocked (`:155`), so the coin cannot be exchanged that week.

Impact: DAO fee proceeds can be sold below the quoted auction price, or the auction path is
bricked for unrecorded coins. Not proven; needs a Boa/fork PoC. The repo's own
`tests/burners/test_dutch_auction.py::test_exchange` does not match this source (with
`balances == 0` the first sale would underflow at `:356`, and it asserts the exchange price equals
`price()`), so the tests cannot be used as ground truth.

Missing guard: price with the same input as `price()` and update/clamp `balances` before
subtracting.

---

## INF-6: zero-supply reward gap is captured by the first staker (same class as core_dao C1)

- Location: `/tmp/opencode/curve-repos/curve-xchain-factory/contracts/implementations/ChildGauge.vy`
  - `:280-293`: `last_update` advances only inside `if duration != 0 and _total_supply != 0`;
  - `:651-678`: `deposit_reward_token` sets `rate`, `period_finish = now + _epoch`,
    `last_update = now`;
  - `:683-697`: `recover_remaining` requires `last_update >= period_finish`, so it deadlocks while
    totalSupply is 0.
- Scenario: rewards are funded while totalSupply == 0; nobody stakes for T seconds; the first
  staker deposits and claims, and the whole gap T is integrated over their balance only. The
  distributor's rewards for the empty period are captured by that staker. `excess` (`:287`) makes
  the capture complete.
- Impact: reward misdistribution/theft from the distributor (no other stakers exist at that
  moment), plus distributor recovery deadlock. Low-medium. Same root cause as the curve-core child
  gauge issue recorded in the sibling notes (`core_dao.md` C1); listed here because this repo copy
  is in scope.
- Missing guard: at zero supply, advance `last_update` and deduct/burn `duration * rate` from
  `reward_remaining`.

---

## INF-7 (gap): fast bridge origin checks cannot be verified

`fast-bridge/contracts/modules/oapp_vyper` is an empty submodule directory; `OApp` (LayerZero)
source is not in the checkout. `VaultMessengerLZ.vy:66-92` (`OApp._lzReceive` before
`vault.mint`) and `L2MessengerLZ.vy:13-26` depend on its peer/EID/nonce checks. No claim is made
either way. Everything else in fast-bridge was reviewed:

- `FastBridgeVault.mint` (`:137-165`): partial-mint accounting is consistent
  (`balanceOf = amount - available`, fee credited to the fee receiver), nonreentrant, role-gated
  for the amount increase.
- `FastBridgeL2.bridge` (`:124-165`): canonical deposit and fast message are sent in one tx; the
  interval limit is updated before external calls; no path found that mints on L1 without
  escrowing on L2.
- `_get_balance`/`schedule_rug` (`:101-134`): permissionless rug trigger is bounded by the
  ControllerFactory state; failure mode is a temporary mint block.
- Bridgers (`bridgers/*.vy`): pull from `msg.sender`, notify the canonical bridge; no resident
  funds.

## INF-8 (draft, not deployed): zkSync relayer/broadcaster

- `curve-xgov/contracts/zksync/ZkSyncRelayer.vy:27` declares
  `BRIDGE: public(constant(IBridge)) = IBridge()` (address 0) and `:44` asserts
  `msg.sender == BRIDGE.address`, so `onMessageInvocation` can never succeed.
- `curve-xgov/contracts/zksync/ZkSyncBroadcaster.vy` references undefined identifiers
  (`:83 data.bridge`, `:138-139 _token/amount`) and does not compile.
- `README.md` lists zkSync as TBD. Informational only.

---

## Checked and found no reportable defect

- curve-xgov relayers for Optimism, Arbitrum, Polygon zkEVM: origin checks are correct
  (`xDomainMessageSender`, address de-aliasing, origin address + network).
- curve-xgov `Vault.vy` / `Agent.vy`: owner-gated transfers; agent executes only from its relayer.
- curve-burners `FeeCollector.vy`: epoch windows (`:187-252`) and kill-mask checks are correct;
  `in` for flags is bitwise `AND != 0` (verified in Vyper 0.3.10 IR). Burner has custody by design
  (`:262`), so the burner is the trust boundary.
- curve-burners `Hooker.vy`: permissionless `act` is bounded per hook by compensation
  cooldown/limit and by the weekly approval buffer; hook targets are owner-configured
  (`:282-308`).
- Hooks CCTP/CCTPv2/LZOFT/LZOFTGasToken/LZWrapped/Taiko/Gnosis/xDai: stateless, pull from
  `msg.sender`, donation sweeps are documented by design; receiver parameters are hook-config
  dependent, not a code defect.
- curve-xchain-factory `ChildGauge.vy`: implementation init is guarded
  (`lp_token == 0xdEaD` at `:160`, `assert lp_token == empty` at `:173`); EIP-2612
  (`:503-553`) binds nonce, chain id, verifying contract and deadline; reward-transfer flows are
  nonreentrant.
- curve-xchain-factory `RootGauge.vy`: proxy init guarded (`factory == empty`, `:204`);
  admin setters are factory-owner gated; `transmit_emissions` is only callable through the
  factory (`:83`).
- curve-xchain-factory `ProxyAdmin.vy`, `RewardForwarder.vy`, `RootGaugeFactoryProxy.vy`:
  role checks are consistent; forwarding functions are bounded to the roles described.
- curve-std (`ema.vy`, `lp_oracle_2.vy`, `crv_math.vy`, `token.vy`): pure/stateless math;
  inputs are bounded by asserts; no fund-holding state.

## Excluded (known)

- CowSwapBurner ERC-1271 `_hash` ignored (disclosure 2026-11-10).
- Old Pool Owner proxy unguarded `set_fee_receiver` (disclosure 2022-11-20).
- Gauge reward-deposit overflow / no selective claim (disclosure 2026-10-16): the same pattern is
  still in `ChildGauge.vy:651-678` (`rate = total_amount / _epoch`, no 2^96 cap), a known class.
- DutchAuctionBurner reentrancy (rejected earlier; not restated).
