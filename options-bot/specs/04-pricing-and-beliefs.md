# 04 — Pricing and beliefs

Turns a `ChainSnapshot` into (a) the market-implied density `q` and (b) the bot's own belief set `Π`.
Everything here is pure (no I/O, time passed in). Math background: `01` B4, B6, B7, B9.

## 1. Pricing primitives

- REQ-PRC-001: Option values shall use Black-76 on the forward `F` with discount factor 1 (USDT, short
  tenors; `pricing.discount_rate` default 0). Time to expiry is `seconds / 31_536_000`.
- REQ-PRC-002: The forward per expiry shall come from put–call parity bounds over strikes quoted two-sided
  in both call and put: `F ∈ [K + C_bid − P_ask, K + C_ask − P_bid]`. `F_lo = max` of the lower bounds,
  `F_hi = min` of the upper bounds, `F = (F_lo + F_hi)/2`. WHEN `F_lo > F_hi` THEN the book is flagged
  `parity_crossed` (input to the arbitrage LP, `05`) and `F` is the median of per-strike mids.
- REQ-PRC-003: The implied-vol solver shall be bracketed (Brent) on [0.01, 10.0], return NaN for prices
  outside no-arbitrage bounds, and never raise.
- REQ-PRC-004: Greeks (delta, gamma, vega per vol point, theta per day) shall be analytic and expressed
  per one unit of the option.
- REQ-PRC-005 (variance time): All pricing and forecasting shall measure time in *variance time*
  `τ_var(t, T) = Σ_hours w(hour-of-week) · overlap / 8760 + Σ_events v_e`, with `w` from REQ-BEL-020
  (mean 1 over the week) and event variances `v_e` from an optional calendar (default empty).
  Calendar time is used only for display.
- REQ-PRC-006 (Asian tail): With settlement window `w = pricing.settlement_window` (default 30 min,
  subject to `03` REQ-MD-021): for `τ ≥ w` variance time is reduced by the variance time of `2w/3`
  taken at the end of the life; for remaining `r < w` and running average `Ā` of the elapsed part,
  value `= (r/w) · Black76(F, K′, σ, T_eff)` with `K′ = (w·K − (w − r)·Ā)/r` and `T_eff = r/3`;
  WHEN `K′ ≤ 0` (call certainly in the money) THEN value is the forward value `(r/w)(F − K′)`.

## 2. Scenario grid

- REQ-GRD-001: For a book with forward `F`, ATM IV `σ` and expiry `T`, the grid for `S_T` is the sorted
  union of: 161 log-spaced points on `[F·e^{−L}, F·e^{L}]` with `L = max(ln 2, 8σ√τ_var)`; 121 log-spaced
  points on `[F·e^{−0.25}, F·e^{0.25}]`; every listed strike of that expiry.
- REQ-GRD-002: A continuous CDF is discretised to cell probabilities using cell edges at midpoints
  between grid points; mass below the first edge and above the last is added to the end cells;
  probabilities are floored at 1e-14 and renormalised.
- REQ-GRD-003: Payoffs are evaluated at grid points. Because every payoff is piecewise linear with kinks
  only at strikes (which are grid points), a wealth profile's minimum over the grid range is attained on
  the grid; behaviour beyond the range is controlled by slope constraints (`05` REQ-OPT-006).

## 3. Market-implied density `q`

- REQ-BEL-010: `q` solves `min KL(q ‖ prior) + ρ·Σ slack_i` subject to
  `bid_i − slack_i ≤ Σ_s q_s·payoff_i(s) ≤ ask_i + slack_i`, `Σ q = 1`, `q ≥ 0`, over all instruments of
  the expiry quoted two-sided (prices scaled by the grid median for conditioning; `ρ` large, default 1e5
  in scaled units).
- REQ-BEL-011 (prior): WHEN a fresh reference surface exists for the same expiry THEN the prior is the
  reference venue's density, obtained by the same procedure on reference quotes and mapped by moneyness
  `S_T/F`; otherwise the prior is a Student-t (ν = 4) in `log(S_T/F)` scaled to the Binance ATM IV.
  Effect: where Binance's screen is wide, `q` is pinned by the deeper market while still lying inside
  Binance's own bid–ask.
- REQ-BEL-012: The result carries `max_violation` (largest amount by which a `q`-price lies outside its
  bid–ask). WHEN `max_violation > max(1 tick, pricing.qcal_tol)` THEN the book is flagged
  `not_arbitrage_free` and the arbitrage LP is run before anything else.
- REQ-BEL-013: `q_fair_i = Σ_s q_s·payoff_i(s)` is the fair value used for marks, markouts and reports.
  The exchange's own mark price is used only for margin calculations, where it is what the exchange uses.

## 4. Own beliefs `Π`

A belief is a probability vector on the grid, built from three independent pieces — clock, level, shape.
The bot holds **no directional view**:

- REQ-BEL-024 (martingale): every belief in `Π` shall satisfy `|E_π[S_T]/F − 1| ≤ 1e-4`; a belief that
  does not is re-centred in log space before use, and a belief that cannot be re-centred is dropped.

- REQ-BEL-020 (clock): Hour-of-week weights `w[168]` are the trailing-365-day mean of 5-minute squared
  log returns per hour-of-week, each observation winsorised at the 99.5th percentile, shrunk toward 1 by
  `n/(n + 26)` (n = weeks observed), then normalised to mean 1. Re-estimated weekly.
- REQ-BEL-021 (level): For horizon buckets {1, 2, 3, 7, 14, 30, 60, 90 days} fit, on a rolling 730-day
  window with a purge equal to the horizon, a ridge regression of
  `y = log(realised variance per unit variance time over the horizon)` on: log realised variance over the
  past 1, 7 and 30 days (5-minute returns, in variance time), log market-implied variance (from `q`),
  7-day change of log implied variance, and its 90-day z-score. Refit daily. Output per bucket: mean
  `μ_y` and out-of-sample residual s.d. `s_y`; other horizons interpolate in variance time.
- REQ-BEL-022 (shape): The distribution of standardised horizon returns
  `z = log-return / √(forecast variance)` is taken from the model's own out-of-sample history
  (filtered historical simulation, pooled over neighbouring buckets, minimum 250 observations, else
  Student-t ν = 4). The belief CDF at `x = log(S_T/F)` is the empirical CDF of `z·√V + m`, kernel-smoothed,
  with `m` chosen so that the martingale condition holds.
- REQ-BEL-023 (the set): `Π_own` = { central (`V = e^{μ_y}`), low (`e^{μ_y − k·s_y}`), high (`e^{μ_y + k·s_y}`),
  stress (Student-t ν = 3 at the central variance) }, `k = beliefs.spread_k` (default 1.0; 1.5 when the
  reference feed is absent or stale). `Π_MAKE = Π_own ∪ {q}`; `Π_VIEW = Π_own`.
- REQ-BEL-025 (regime guard): WHEN the last 24 h realised variance exceeds the 99th percentile implied by
  the belief issued 24 h earlier, OR the index moves more than 4 forecast standard deviations within one
  hour, THEN the belief set is invalid for `beliefs.cooldown` (default 6 h): no risk-opening decisions
  are produced for that underlying; reductions and hedging continue.
- REQ-BEL-026: Beliefs are refreshed every `beliefs.refresh_s` (default 300) or on a 0.5σ move, and each
  issued belief is persisted with its inputs for scoring.

## 5. Scoring — the edge meter (`01` B4)

- REQ-SCR-001: For every book, the belief set and `q` issued at 08:05 UTC each day and at every decision
  that produced an order are stored. At expiry each is scored against the settlement price on a common
  partition of 20 bins with equal `q`-probability:
  `LLR = log π(bin) − log q(bin)`, probabilities floored at 1e-6.
- REQ-SCR-002: Also stored: PIT value under each belief, CRPS, hit flags for central 50/80/95% intervals,
  and realised over forecast variance.
- REQ-SCR-003: Aggregates by underlying × tenor bucket × clock bucket (weekday / weekend-spanning) over
  rolling 90 and 180 days, with stationary-block-bootstrap confidence intervals (block = horizon).
- REQ-SCR-004: The *vol-equivalent edge* of an aggregate is `ε̂ = √max(mean LLR, 0)` and its net growth
  estimate is `(ε̂ − κ/σ)²₊`, with `κ` the measured taker cost for that bucket (`08` cost model).
  These are the numbers gates G1 and G3 test.

## 6. Acceptance tests

Golden values (Black-76, discount 1):

| F | K | T | σ | Call | Put | Call delta | Vega / vol pt |
|---|---|---|---|---|---|---|---|
| 30000 | 30000 | 7/365 | 0.40 | 662.8853 | 662.8853 | 0.511048 | 16.5679 |
| 30000 | 32000 | 7/365 | 0.50 | 203.0180 | 2203.0180 | 0.184741 | 11.0801 |
| 1500 | 1400 | 30/365 | 0.75 | 180.4505 | 80.4505 | 0.665812 | 1.5652 |
| 46835 | 50000 | 14/365 | 0.70 | 1358.3245 | 4523.3245 | 0.341474 | 33.6645 |
| 46835 | 46835 | 1/365 | 0.65 | 635.6625 | 635.6625 | 0.506786 | 9.7785 |

- AT-PRC-001 (REQ-PRC-001/004): the table above to 1e-4 absolute; property tests: put–call parity,
  monotone in σ, convex in K, call delta ∈ [0, 1].
- AT-PRC-002 (REQ-PRC-002): on the chain fixture `F` lies inside every per-strike parity interval;
  crossing one interval sets `parity_crossed`.
- AT-PRC-003 (REQ-PRC-003): implied vol round-trips the table to 1e-6 and returns NaN below intrinsic.
- AT-PRC-004 (REQ-PRC-006): flat clock, F = K = 30000, σ = 0.40 — ATM call at 120/60/45/30 minutes to
  expiry = 66.033 / 41.763 / 33.017 / 20.882 (plain Black-76 would give 72.336 / 51.149 / 44.297 / 36.168).
  Inside the window with `r = 10`, `Ā = 30100`, spot 30100, K = 30000: `K′ = 29800`, value 100.0000.
- AT-GRD-001 (REQ-GRD-001): the chain fixture produces a 301-point grid containing all 19 strikes.
- AT-BEL-001 (REQ-BEL-010/012): on the chain fixture with the Student-t prior, `q` reprices ≥ 94% of
  instruments inside bid–ask, `max_violation ≤ 2.5 USDT`, annualised s.d. of `log(S_T/F)` under `q`
  = 0.482 ± 0.005, `E_q[S_T]/S = 1.0009 ± 0.0005`.
- AT-BEL-002 (REQ-BEL-012): raising the bid of `BTC-231027-28000-C` to the ask of `BTC-231027-27500-C`
  + 60 gives `max_violation = 667.2 ± 1.0` and flag `not_arbitrage_free`.
- AT-BEL-003 (REQ-BEL-020): on simulated returns with a known hour-of-week profile, estimated weights
  correlate > 0.95 with the truth after one year and average exactly 1.
- AT-BEL-004 (REQ-BEL-024): every belief produced for the fixture satisfies the martingale condition.
- AT-BEL-005 (REQ-BEL-025): a simulated 5σ one-hour move invalidates the belief set for the cooldown.
- AT-SCR-001 (REQ-SCR-001/004): simulate 20,000 expiries from a Gaussian with σ_p, score a correct belief
  against a market density with σ_q = 1.1·σ_p: mean `LLR = 0.0085 ± 0.001`; scoring `q` against itself gives exactly 0.

Fixtures: `tests/fixtures/chain_BTCUSDT_20231020T09_exp20231027.json` (36 two-sided instruments from
Binance's public archive). The optimizer golden tests in `05` use the *fixture beliefs*
`student_belief(grid, F, T, vol, ν=4)` of `research/drk_prototype.py` — zero-median in log space and
deliberately not re-centred — so that the numbers match the committed golden file exactly.
