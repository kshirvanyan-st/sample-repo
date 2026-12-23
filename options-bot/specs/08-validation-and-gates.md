# 08 — Validation and promotion gates

How the bot earns the right to trade. `01` B11 shows that P&L alone cannot confirm an edge in less than
one to three years, so the gates test components that produce many observations: forecasts (log score),
execution (per-fill markouts), costs (realised versus modelled) and risk (no floor breaches).

## 1. Simulated exchange (shared by `replay` and `shadow`)

- REQ-VAL-001 (taker fills): an IOC order fills at the recorded touch price, up to
  `sim.touch_haircut` (default 0.5) of the displayed size, using the book as it stood
  `sim.latency_ms` (default 300) *after* the decision; if the price is gone there is no fill.
- REQ-VAL-002 (maker fills): a resting order fills only when a recorded trade prints **through** its
  price (strictly better for the aggressor), or at its price for the volume exceeding the size displayed
  at that price when the order was placed (queue-last assumption). Quote moves without trades never fill.
- REQ-VAL-003: Fees use the live schedule read from the API; exercise and settlement follow the verified
  rule (`03` REQ-MD-021); perpetual fills use recorded futures books with the same latency; funding uses
  recorded rates.
- REQ-VAL-004: The simulator applies the margin model of `07` at every step. A simulated margin ratio
  ≥ 0.80 or any loss beyond a book's floor fails the run (it indicates a design bug, not bad luck).
- REQ-VAL-005: Replay is deterministic: same recorded data, config and seed ⇒ identical ledger.
- REQ-VAL-006: Statistics are never computed across a recorder gap (`03` REQ-REC-003).

## 2. Research protocol (C-4)

- REQ-VAL-010 (pre-registration): Before a hypothesis is tested on new data, its metric, selection rule,
  thresholds and kill criterion are committed in `research/hypotheses/<id>.md`. `01` Part C is the initial set.
- REQ-VAL-011 (trial registry): Every evaluated variant — parameters, data range, code revision, result —
  is appended to the registry. Reports state the number of trials behind any selected variant.
- REQ-VAL-012 (walk-forward): No parameter may depend on data later than the decision it is used in.
  Training windows are purged by the label horizon; tests enforce this with a synthetic look-ahead trap
  (a feature that leaks the future must be rejected by the harness).
- REQ-VAL-013 (uncertainty): Confidence intervals use the stationary block bootstrap with block length
  equal to the horizon; Sharpe ratios are reported with the deflated Sharpe ratio for the registry's
  trial count; when more than 10 variants were compared, the probability of backtest overfitting (CSCV)
  is reported.
- REQ-VAL-014 (report contents): net P&L and growth rate; per-trade and annualised Sharpe with intervals;
  maximum drawdown; worst book loss versus its floor; cost breakdown (fees, spread, slippage, hedging,
  funding, exercise); turnover; fills per day; capacity curve (result versus size multiplier);
  CVaR 95%; per-belief expected versus realised P&L.

## 3. Component metrics

| Component | Metric | Definition |
|---|---|---|
| Forecast | mean `LLR`, vol-equivalent edge `ε̂`, net growth | `04` §5 |
| Forecast calibration | PIT uniformity (KS p-value), coverage of the 50/80/95% intervals | `04` REQ-SCR-002 |
| Execution (maker) | net markout per fill | `side × (q_fair at t+Δ − fill price) − fee − allocated hedge cost`, Δ ∈ {1 min, 1 h, expiry} |
| Execution (taker) | slippage | fill price versus decision price, plus unfilled-leg cost |
| Cost model | realised ÷ modelled cost | per bucket, weekly |
| Risk model | floor breaches; stress coverage | count; share of days whose loss exceeded the predicted 95% loss |
| Fill model | live ÷ shadow fill rate and markout | per bucket, once live |

## 4. Cost and intensity calibration

- REQ-VAL-020: Weekly, per underlying × tenor × moneyness bucket (the buckets of `01` A4), the recorder
  data yields: median half-spread, fee and room in vol points and bp of spot; trade count and volume;
  from the bot's shadow/live quotes: fill intensity versus distance from `q_fair` (fit `A·e^{−kδ}`) and
  adverse selection `α` (mean 1-minute markout before fees). These feed `η` in `05` REQ-OPT-041 and
  `κ` in `04` REQ-SCR-004.
- REQ-VAL-021: Buckets with fewer than 300 observations use the conservative defaults of `06` REQ-EXE-015.

## 5. Gates

A gate is passed when `research gate-report Gn` produces a report in which every criterion is green and
the human owner commits `gates/Gn-approved-<date>.md` quoting the report's hash. The trader refuses to
start in a mode whose gate file is missing (C-3).

**G0 — foundations (enables `shadow`)**
- All acceptance tests of `03`–`07` pass in CI.
- `ops verify-exchange` has closed every **verify** row of `03` §1, or the open rows are listed with the
  feature they block.
- Recorder has ≥ 14 consecutive days with < 1% gap time on BTC and ETH.

**G1 — research (enables enabling a sleeve in `shadow` reports as a candidate)**
- ≥ 100 scored expiries per underlying: PIT uniformity not rejected at 1%; 80% interval coverage within
  [72%, 88%] for the central belief.
- Replay over all recorded data: zero floor breaches; zero simulated margin ratio ≥ 0.80.
- Hypothesis files pre-registered (REQ-VAL-010).

**G2 — shadow → `demo` and `live-min`** (per sleeve; ≥ 60 days of shadow)

| Sleeve | Criterion |
|---|---|
| MAKE (H1) | ≥ 300 shadow fills; mean net 1-hour markout > 0 with one-sided 95% bootstrap confidence; ≥ 1 fill/day |
| VIEW (H2/H3) | ≥ 150 scored expiries in the pre-registered selection; mean `LLR` net of cost > 0 at 90%; shadow P&L not significantly negative (p > 0.10) |
| ARB (H4) | ≥ 50 shadow arbitrage attempts; realised ÷ predicted profit ≥ 0.5 |
| All | zero floor breaches; shadow margin ratio never above 0.35 |
| Plumbing (in `demo`) | 500 orders placed, amended and cancelled with 100% reconciliation; kill-switch drill and watchdog drill passed; margin model within 2% of the account's report |

**G3 — `live-min` → `live-scaled`** (≥ 60 days and ≥ 200 live fills)
- Live ÷ shadow ratio of net markout (MAKE) or of realised ÷ expected growth (VIEW) ≥ 0.5.
- Realised costs ≤ 1.25 × modelled.
- Zero limit breaches caught by the watchdog; zero unreconciled incidents open.
- Net P&L not significantly negative (p > 0.10); deflated Sharpe reported, not required to be significant.

**G4 — scaling rule (inside `live-scaled`)**
- Size multiplier starts at 1 (the `live-min` sizes) and may double at most every 30 days while:
  rolling-90-day net markout / net `LLR` interval is above 0; drawdown from high-water < 5%; the bot's
  share of each bucket's volume < 10%; realised ÷ modelled cost ≤ 1.25.
- The multiplier halves automatically when rolling-60-day net result per unit of risk is negative at 90%
  confidence, and a sleeve is disabled when its kill criterion in `01` Part C is met.
- Limits never exceed the `live-scaled` ceilings of `07` §3.

## 6. Acceptance tests

- AT-VAL-001 (REQ-VAL-001/002): on a hand-built tape, a resting bid at 100 does not fill when the best
  ask drops to 100 without a trade, fills when a trade prints at 99.5, and fills only the excess volume
  when trades print at 100.
- AT-VAL-002 (REQ-VAL-005): two replays of the same day produce byte-identical ledgers.
- AT-VAL-003 (REQ-VAL-012): a strategy using a deliberately leaked future feature is rejected by the harness.
- AT-VAL-004 (REQ-VAL-013): on simulated i.i.d. returns with zero mean and 100 registered trials, the
  deflated Sharpe of the best trial is not significant.
- AT-VAL-005 (§5): `gate-report` fails when one criterion is red; the trader refuses to start in
  `live-min` without `gates/G2-approved-*.md`.
- AT-VAL-006 (REQ-VAL-004): a replay engineered to breach a book floor fails loudly instead of reporting P&L.
- AT-VAL-007 (regression on evidence): re-running `research/a1_vrp_by_year.py` reproduces the table of
  `01` A1 to the printed precision for the dates covered.
