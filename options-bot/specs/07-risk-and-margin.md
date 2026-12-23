# 07 — Risk and margin

Risk is enforced in three independent layers: inside the optimizer (constraints), at the risk gate
(every order), and by the watchdog (a separate process reading the exchange). A breach caught by a later
layer is a bug in an earlier one and is logged as an incident.

## 1. Margin model

Formulas from `03` §1.1, per unit, `unit` = contract unit:

```
OTM_i   = max(K − Index, 0) for calls,  max(Index − K, 0) for puts
IM_i    = max(10%·Index, 15%·Index − OTM_i)·unit + Mark_i
MM_i    = max( 5%·Index, 7.5%·Index − OTM_i)·unit + Mark_i
IM      = Σ_i short_i · IM_i          MM = Σ_i short_i · MM_i          (long options: zero)
AdjEq   = wallet balance + Σ_i long_i · Mark_i
ratio   = MM / AdjEq                  margin call ≥ 0.80, forced liquidation ≥ 0.95
```

- REQ-RSK-001: `risk.margin` shall compute IM, MM, adjusted equity and ratio for any hypothetical
  portfolio, index and mark vector.
- REQ-RSK-002: At every reconcile the model is compared with the exchange's reported margin.
  Relative difference > 2% ⇒ alert; > 5% ⇒ no risk-opening orders until resolved (C-6, C-11).
- REQ-RSK-003: Order-level initial margin for a sell-to-open follows the exchange formula
  `{max[0, IM_i-without-mark + Mark − OrderPrice] + fee} × opening quantity`; an order is sent only if
  wallet balance exceeds order IM plus position IM with a 20% buffer.

Golden values, Index 46,835, unit 1: short 0.1 call K = 50,000, mark 900 → IM 558.35, MM 324.175.
Short 0.1 put K = 46,000, mark 1,500 → IM 769.025, MM 417.7625.

## 2. Stress tests

- REQ-RSK-010: Instantaneous stress grid: index shocks {−30, −20, −10, −5, +5, +10, +20, +30}% crossed
  with implied-vol shocks {0, +50% relative, +100% relative}; option marks recomputed with Black-76 at
  shocked index and vol; perpetual marked linearly.
- REQ-RSK-011: For every stress point the bot computes equity change, MM, adjusted equity and ratio.
- REQ-RSK-012: Hard limits: ratio ≤ 0.60 at every point with |shock| ≤ 10% and vol +50%; ratio ≤ 0.85 at
  every point with |shock| ≤ 20% and vol +100%; equity loss ≤ `limits.stress_loss_frac` (default 8%) at
  every point of the grid. These are passed to the optimizer as linear rows
  `Σ short_i·MM_i^j ≤ ρ_j · (cash′ + Σ long_i·Mark_i^j)` (`05` REQ-OPT-007).
- REQ-RSK-013: Expiry-scenario loss (the optimizer's floor) and instantaneous stress loss are both
  reported per book and in aggregate; the aggregate over books of one underlying is computed on a common
  grid of relative moves, and across underlyings by summing worst cases (no diversification credit).

## 3. Limits

`live-min` values are fixed by this spec; `live-scaled` values are ceilings that gate G4 (`08`) approaches
by doubling at most monthly. All are fractions of account equity unless stated.

| Limit | live-min | live-scaled ceiling | Reaction on breach |
|---|---|---|---|
| Worst-case loss per book at expiry (`max_loss_frac`) | 1% | 2% | optimizer constraint; gate veto |
| Aggregate worst-case loss, all books | 3% | 6% | stop opening |
| Stress loss (REQ-RSK-012) | 5% | 8% | stop opening |
| Initial margin used (`im_frac`) | 30% | 50% | optimizer constraint |
| Margin ratio, normal operation | ≤ 0.35 | ≤ 0.35 | stop opening above |
| Margin ratio, auto-reduce (`auto_reduce_ratio`) | 0.60 | 0.60 | reduce shorts (`06` REQ-KS-003) |
| Net vega per underlying (P&L per vol point) | 0.25% | 0.5% | stop adding in that direction |
| Net short gamma (loss on a 1% move, unhedged) | 0.15% | 0.3% | stop adding short gamma |
| Net delta per underlying after hedging (`max_delta`, as notional) | 10% | 25% | hedge; stop opening |
| Order size | 3 × min lot | 10% of touch size bucket median | gate veto |
| Books with open risk | 2 | 6 | stop opening |
| Daily loss (UTC day, realised + marked at `q_fair`) | −1.5% | −3% | halt opening until next day and human ack |
| Drawdown from equity high-water mark | −10% | −10% | hard halt (C-12) |
| Kelly fraction | 0.10 | 0.25 | — |
| Share of a series' daily volume | — | 10% | cap quote size |

- REQ-RSK-020: The risk gate evaluates every limit on the *post-trade* portfolio assuming every resting
  quote on the same side fills; it may shrink or veto a decision, never enlarge it.
- REQ-RSK-021: Limits live in config with these values as defaults; raising any limit above its
  `live-scaled` ceiling requires a spec change (C-9).

## 4. Circuit breakers (all fail closed, C-6)

| Trigger | Threshold | Action |
|---|---|---|
| Stale market data | `03` REQ-MD-011 | cancel quotes for affected books |
| Clock offset | > 500 ms | suspend trading |
| Order rejects | > 5 in 60 s | suspend new orders 5 min, alert |
| Unknown order | > 5 s | fail closed for the underlying |
| Reconciliation mismatch | any | halt opening, alert |
| Margin-model drift | > 5% | halt opening |
| Index jump | > 4 forecast σ in 1 h, or > 3% in 1 min | cancel quotes, invalidate beliefs (`04` REQ-BEL-025) |
| Exchange status | maintenance, ADL event, short-selling paused, 418/451 | cancel quotes; halt per `03` |
| Mark/fair divergence | exchange mark differs from `q_fair` by > 3 × half-spread on > 20% of a book | no shorts in that book (liquidation risk from mark) |
| Funding spike | \|funding\| > 0.1% per 8 h | hedger alert; perp excluded from new structures |
| Disk, memory, event-loop lag | lag > 250 ms for 5 s | cancel quotes |

## 5. Watchdog

- REQ-WD-001: The watchdog is a separate OS process with its own exchange connection and no dependency
  on strategy code. Every 5 s it reads account, positions and open orders and recomputes margin ratio,
  aggregate worst-case loss, daily P&L and drawdown using `risk` only.
- REQ-WD-002: It cancels all orders when: the trader heartbeat is older than 5 s, any hard limit of §3
  is breached, or `HALTED` is set and orders exist.
- REQ-WD-003: It sends reduce-only orders only under `06` REQ-KS-003, and alerts on every action.
- REQ-WD-004: The watchdog's own heartbeat is monitored by the trader; WHEN it is missing for 15 s THEN
  the trader cancels its quotes and stops opening risk.

## 6. Settlement

- REQ-RSK-030: Before each expiry the bot verifies that wallet cash covers the worst settlement outflow
  of that book plus exercise fees; otherwise it reduces before `expiry.no_open_min`.
- REQ-RSK-031: After each expiry the realised settlement cash flow per position is compared with the
  model (`exerciseHistory` price × position − fees); a difference above 1 USDT or 0.1% is an incident,
  because it means the settlement rule or fee model is wrong.

## 7. Acceptance tests

- AT-RSK-001 (REQ-RSK-001): the two golden values of §1 to 1e-6; a long position adds zero margin and
  adds its mark value to adjusted equity.
- AT-RSK-002 (REQ-RSK-002): a 6% discrepancy against a simulated account report blocks opening orders.
- AT-RSK-003 (REQ-RSK-012): the AT-OPT-002 iron butterfly at `im_frac` 0.5 is rejected by the `live-min`
  profile (IM 48.5% > 30%) and accepted after the optimizer re-solves under `live-min` limits.
- AT-RSK-004 (REQ-RSK-020): a decision that would breach the vega limit only if two resting quotes fill
  is shrunk by the gate.
- AT-RSK-005 (§4): each circuit breaker, triggered in the simulator, produces its action within one loop tick.
- AT-WD-001 (REQ-WD-002): with the trader frozen (SIGSTOP), all resting orders on the simulated exchange
  are cancelled within 10 s.
- AT-RSK-006 (REQ-RSK-031): a settlement fixture with a wrong fee triggers an incident.
- AT-RSK-007 (property): for any portfolio accepted by the gate, no point of the stress grid has margin
  ratio ≥ 0.95 (no modelled path to liquidation inside the grid).
