# 05 — Portfolio optimizer

The single engine behind every order: a static-arbitrage LP, a distributionally-robust Kelly program,
and unanimity reservation quotes. Pure functions. Math: `01` B6–B8. Reference implementation:
`research/drk_prototype.py` (≈ 100 ms per book with Clarabel).

## 1. Inputs and outputs

```python
@dataclass(frozen=True)
class BookInputs:
    instruments: list[Instrument]        # options of one expiry (+ the perpetual when enabled)
    bid, ask, bid_qty, ask_qty: np.ndarray        # executable touch (or depth-weighted ladder, §6)
    mark: np.ndarray                     # exchange mark price (margin only)
    index: float; forward: float
    grid: np.ndarray                     # scenarios for S_T (04 §2)
    payoff: np.ndarray                   # [scenario, instrument], per unit long
    position: np.ndarray                 # current signed position per instrument
    cash: float                          # wallet balance attributable to the book
    equity: float                        # account equity W0 used for sizing
    fees: FeeSchedule
    beliefs: dict[str, np.ndarray]       # name -> probabilities on grid
    limits: BookLimits                   # 07 §3

@dataclass(frozen=True)
class Decision:
    arbitrage: list[Leg]                 # IOC legs, empty if none
    target_trades: list[Leg]             # VIEW taker / patient legs
    quotes: list[Quote]                  # MAKE post-only quotes
    diagnostics: dict                    # objective, worst case, margin, per-belief expectations, solver status
```

## 2. Wealth model

Decision variables: buys `b ≥ 0` and sells `a ≥ 0` per instrument. Terminal wealth in scenario `s`:

```
W_s = equity
    + Σ_i payoff[s,i] · (position_i + b_i − a_i)                  option payoffs at expiry
    − Σ_i exfee[s,i] · (|position_i| + b_i + a_i)                 exercise fee, charged on both sides (conservative)
    − Σ_i b_i · (ask_i + fee_i^buy)  +  Σ_i a_i · (bid_i − fee_i^sell)
    + perp terms (REQ-OPT-008)
fee_i^buy  = min(rate · index · unit, 10% · ask_i)        fee_i^sell = min(rate · index · unit, 10% · bid_i)
exfee[s,i] = min(0.015% · S_s · unit, 10% · payoff[s,i])
```

`|position_i| + b_i + a_i` over-counts the exercise fee when a trade reduces a position; that is
deliberate (convex, conservative) and immaterial in size.

## 3. Requirements — robust Kelly program

- REQ-OPT-001: The program is

  ```
  maximise  t
  s.t.      Σ_s π_s^k · log(W_s / equity) ≥ t              for every belief k
            + constraints REQ-OPT-003 … 009
  ```
  solved as a convex exponential-cone program. `t` is the robust (worst-belief) expected log growth.
- REQ-OPT-002 (fractional Kelly): The solution `x*` of the program is scaled toward the current
  position: `trade = kelly_fraction · (x* − position)`, default `kelly_fraction = 0.25`. Because the
  feasible set is convex and contains the current position, the scaled trade satisfies every hard
  constraint; this is re-verified and reported. WHEN the current position itself violates a hard
  constraint (after a market move) THEN the program runs in repair mode: the objective is unchanged, the
  violated constraints stay hard, and the resulting trade is applied in full (`kelly_fraction = 1`).
  If that program is infeasible, the fallback maximises the worst-scenario wealth using reduce-only trades.
- REQ-OPT-003 (loss floor): `W_s ≥ equity − max_loss_book` for every scenario, with
  `max_loss_book = limits.max_loss_frac · equity` (default 2% in production; the golden fixture uses 5%).
- REQ-OPT-004 (depth): `b_i ≤ ask_qty_i`, `a_i ≤ bid_qty_i`, both further capped by position limits.
- REQ-OPT-005 (short eligibility): `a_i ≤ max(position_i, 0)` for any instrument whose `nakedSell` flag
  is false or whose underlying is not enabled for writing.
- REQ-OPT-006 (no naked tails): net calls plus perp `≥ 0` and net puts minus perp `≥ 0` after the trade,
  so wealth cannot fall without bound beyond either end of the grid.
- REQ-OPT-007 (margin): with `im_i = max(10%·index, 15%·index − OTM_i)·unit + mark_i` and final short
  quantity `short_i`, `Σ_i short_i · im_i ≤ limits.im_frac · equity` (default 0.5). Stress maintenance
  margin (`07` REQ-RSK-012) is enforced as additional linear rows computed outside the solver.
  Final long and short quantities are separate non-negative variables linked by
  `long_i − short_i = position_i + b_i − a_i`; holding both is never optimal because margin exceeds mark.
- REQ-OPT-008 (perpetual, when enabled for the book): an instrument with payoff `S_s − perp_entry`,
  proportional cost `hedge.cost_rate` per unit notional each way, and expected funding over the life
  charged at `max(|funding forecast|, funding floor)` against the position's sign (conservative).
- REQ-OPT-009 (drawdown-risk constraint, optional): `Σ_s π_s^k (W_s/equity)^(−θ) ≤ 1` for every belief,
  `θ = optimizer.rck_theta` (default 0 = off), per risk-constrained Kelly.
- REQ-OPT-010 (no-trade threshold): WHEN the robust growth gain of the scaled trade is below
  `optimizer.min_growth_bp` (default 1.0 bp of equity per book) THEN the decision contains no VIEW trades (C-2).
- REQ-OPT-011 (solver discipline): Clarabel, tolerance 1e-8; statuses other than `optimal` or
  `optimal_inaccurate` yield an empty decision and an alert; a solve exceeding `optimizer.timeout_ms`
  (default 2000) yields an empty decision. The optimizer never returns a partially solved result.
- REQ-OPT-012 (post-check): After rounding (§7) the wealth profile is recomputed exactly and constraints
  REQ-OPT-003/005/006/007 are re-verified with zero tolerance; on failure the trade is shrunk by lots
  until it passes or is empty.

## 4. Requirements — static arbitrage LP

- REQ-OPT-030: `maximise m  s.t.  (W_s − equity) ≥ m for all s`, with REQ-OPT-004/005/006, no beliefs.
- REQ-OPT-031: An arbitrage is acted on only if the guaranteed profit after rounding is at least
  `arb.min_profit` (default 2 USDT) **and** at least `arb.min_edge_per_leg` (default 3 ticks) per leg
  remains if every leg fills one tick worse.
- REQ-OPT-032: The LP is run whenever the book is flagged `parity_crossed` or `not_arbitrage_free`
  (`04`), and at least every `arb.scan_s` (default 30 s).
- REQ-OPT-033: The decision lists legs in execution order: least liquid first; a leg whose failure would
  leave an unbounded position is never sent before the leg that bounds it (`06` REQ-EXE-020).

## 5. Requirements — unanimity quotes (MAKE)

- REQ-OPT-040: With the current wealth profile `W` (positions marked through each scenario),
  `m_i^k = E_k[payoff_i / W] / E_k[1 / W]` for each belief in `Π_MAKE`;
  `res_bid_i = min_k m_i^k`, `res_ask_i = max_k m_i^k`.
- REQ-OPT-041: `bid_i = floor_tick(res_bid_i − fee_i − η_i)`, `ask_i = ceil_tick(res_ask_i + fee_i + η_i)`,
  with `η_i = α_b + 1/k_b` from the bucket's measured adverse selection and fill intensity (`01` B8;
  defaults in `06`).
- REQ-OPT-042: A quote is emitted only if it improves the current touch by at least one tick **and**
  stays at least `make.min_edge_ticks` (default 2) inside `q_fair` on the bot's side. Never emit a quote
  that would cross.
- REQ-OPT-043: Quote size is the largest lot multiple, up to `make.max_quote_qty`, for which the
  post-fill portfolio satisfies REQ-OPT-003/005/006/007; an ask that would open a short is emitted only
  if those constraints hold with the cover (long further-out option or perp) already in the book.
- REQ-OPT-044: Quotes are ranked by expected edge × estimated fill intensity and truncated to the open
  order budget (10 per contract, 200 per underlying, minus a 20% reserve for hedges and cancels).

## 6. Depth ladders (after v1)

v1 uses the touch only. The extension represents each price level as its own bounded variable with its
own price, which keeps the program convex. Required before sizes above touch quantity are allowed.

## 7. Rounding

- REQ-OPT-050: Continuous solutions are rounded **toward zero** to the lot size; legs smaller than the
  minimum quantity are dropped; then REQ-OPT-012 applies. Structures are rounded jointly: a short leg is
  never rounded up, a covering long leg is rounded up to the next lot if needed to keep REQ-OPT-003/006.
- REQ-OPT-051: Prices sent to the exchange are rounded against the bot (buys down, sells up) to the tick.

## 8. Acceptance tests

All on `tests/fixtures/chain_BTCUSDT_20231020T09_exp20231027.json`, expected values in
`tests/fixtures/golden_optimizer_BTCUSDT_20231020.json`; equity 10,000, fee 0.024%, exercise fee 0.015%,
loss floor 5%, `im_frac` 0.5, full Kelly, touch sizes, no perp, fixture beliefs (`04` §6).
Tolerances: growth ±0.05 bp, money ±0.5 USDT, quantities ±0.002.

- AT-OPT-001 (REQ-OPT-001, theorem B6): beliefs `{q}` → no legs, growth 0.00 bp.
- AT-OPT-002: beliefs `{P_vol0.80}` → BUY 0.482 `28000-P`, SELL 0.482 `30000-C`, SELL 0.482 `30000-P`,
  BUY 0.482 `32000-C`; growth 58.84 bp; worst case −500.00; initial margin 4,853; expected P&L 63.44.
- AT-OPT-003: beliefs `{P_vol0.80, P_vol0.95}` → six legs as in the golden file; growth 21.26 bp; worst
  case −500.0; expected P&L 50.11 and 24.95; settlement at 34,106 gives realised P&L −221.7.
- AT-OPT-004 (unanimity with the market): beliefs `{P_vol0.80, P_vol0.95, q}` → no legs.
- AT-OPT-005 (REQ-OPT-030): arbitrage LP on the fixture → 0.00; after the injection of AT-BEL-002 →
  guaranteed profit 3,471.6 ± 1 with `28000-C` sold.
- AT-OPT-006 (REQ-OPT-040/041/042): at zero inventory and `η = 0`, the bot's quotes improve the touch on
  14 bids and 22 asks; `BTC-231027-26000-C` (screen 3635 / 4115) quotes 3851.3 / 3898.9 before tick rounding.
- AT-OPT-007 (REQ-OPT-003/006, property): for random feasible chains and beliefs, every returned
  portfolio has `min_s W_s ≥ equity − max_loss_book` and non-negative tail slopes — checked on the grid
  *and* at `S_T ∈ {0.01·F, 100·F}`.
- AT-OPT-008 (REQ-OPT-012/050): rounding the AT-OPT-002 solution to lot 0.01 keeps every constraint and
  never increases a short leg.
- AT-OPT-009 (inventory skew, REQ-OPT-040): holding +1 of an instrument lowers both `res_bid` and
  `res_ask` for it relative to zero inventory; holding −1 raises them.
- AT-OPT-010 (REQ-OPT-005): with `nakedSell = false` on all puts, no decision opens a short put.
- AT-OPT-011 (REQ-OPT-011): a forced solver failure returns an empty decision and an alert.
- AT-OPT-012 (REQ-OPT-010): scaling all own beliefs' volatility to within 1% of `q`'s yields no VIEW trade.
- AT-OPT-013 (determinism, C-10): identical inputs give byte-identical decisions.
