# 06 — Execution and hedging

Turns a `Decision` (`05`) into orders, fills and hedges. Binance options accept **limit orders only**
and have no atomic multi-leg orders, so structure execution is sequential and must be safe at every step.

## 1. Order manager

- REQ-EXE-001: The order manager is the only component that calls order endpoints. Every order carries a
  deterministic `clientOrderId` derived from `(sleeve, book, decision sequence, leg index, attempt)` and
  is persisted as `PENDING_NEW` *before* it is sent.
- REQ-EXE-002: Order states: `PENDING_NEW → OPEN → PARTIALLY_FILLED → FILLED | CANCELED | REJECTED | EXPIRED`,
  plus `UNKNOWN` after a timeout or disconnect. An `UNKNOWN` order is resolved by querying its client id;
  no new order is sent for that instrument until it is resolved. WHEN any order stays `UNKNOWN` for more
  than 5 s THEN the underlying fails closed (C-6).
- REQ-EXE-003: Fills arrive on the user-data stream and are reconciled against REST positions, open
  orders and trades every `exec.reconcile_s` (default 30) and at start-up. WHEN positions differ THEN the
  bot halts opening risk and alerts (C-5); it never "corrects" the exchange.
- REQ-EXE-004: Every order passes the risk gate (`07` §3) immediately before sending: tick/lot validity,
  inside the exchange price band (`highPriceLimit`/`lowPriceLimit`), order and notional caps, open-order
  budget, mode permission, snapshot age ≤ `exec.max_decision_age_ms` (default 500).
- REQ-EXE-005: Self-trade prevention mode is `EXPIRE_MAKER`, and the quoter never posts a price that
  would match the bot's own resting order.
- REQ-EXE-006: Order flow is throttled to 50% of the published order-count limits; cancels have priority
  over new orders in the queue.
- REQ-EXE-007: Every fill is written to the ledger with price, quantity, fee (as charged), the decision
  id that caused it and `q_fair` at fill time; markouts at 1 min, 1 h and expiry are appended later.

## 2. Quoter (MAKE)

- REQ-EXE-010: Quotes are post-only (`GTX`). A rejected post-only order (would cross) is not retried at
  the same price; the book is re-decided.
- REQ-EXE-011: Between optimizer runs a resting quote's fair price is updated locally,
  `price ≈ price₀ + Δ·(F − F₀) + ½·Γ·(F − F₀)²`, and the quote is replaced when its price moves by at
  least one tick and a quarter of its edge, when its size changes by a lot, or when it stops satisfying
  `05` REQ-OPT-042. Minimum quote life 250 ms; replacements obey REQ-EXE-006.
- REQ-EXE-012 (pull before reprice): WHEN the index has moved by more than `edge / (2·|Δ|)` since a
  quote was priced THEN the quote is cancelled immediately, before any repricing.
- REQ-EXE-013: All quotes of an underlying are cancelled when: any input is stale, the belief set is
  invalid (`04` REQ-BEL-025), the watchdog heartbeat is missing, or a limit in `07` trips.
- REQ-EXE-014: On a fill: update the portfolio, re-run the optimizer for that book, step the hedger,
  start markout tracking — in that order, before any new quote for that book is sent.
- REQ-EXE-015: Until a bucket has 300 fills, `η = max(2 ticks, 0.15 vol points × vega, 2 bp × index)`;
  afterwards `η = α + 1/k` from measured markouts and fill intensity (`08` §4).

## 3. Taker (ARB and VIEW)

- REQ-EXE-020 (safe sequencing): Legs are sent one at a time as IOC limit orders at the decision's prices
  or better. Order of legs: covering longs before the shorts they cover; among those, least liquid first.
  After each leg the remaining legs are rescaled to the quantity actually filled. At no point may the
  filled portion violate the loss floor or the no-naked-tails constraint.
- REQ-EXE-021: WHEN a leg under-fills and the structure cannot be completed at decision prices THEN the
  remainder is abandoned and the book is re-optimised from the actual position; the optimizer decides
  whether to keep, complete or unwind.
- REQ-EXE-022: ARB decisions are sent only if `05` REQ-OPT-031 still holds on a snapshot no older than
  `exec.max_decision_age_ms`.
- REQ-EXE-023 (patience): VIEW long legs may rest post-only for up to `view.patience_s` (default 120)
  before crossing; short legs are never sent before their covers are filled.
- REQ-EXE-024 (expiry): No risk-opening order within `expiry.no_open_min` (default 90) minutes of a
  book's expiry, except MAKE quotes priced with the Asian tail once hypothesis H6 has passed its gate.
  Positions are held to cash settlement by default; an option is closed early only if the optimizer
  shows that closing raises robust growth net of spread and fee.

## 4. Hedger

- REQ-HDG-001: Net delta per underlying = Σ option positions × model delta (Black-76 at the `q`-implied
  vol of each strike, Asian-tail-adjusted inside the settlement window) + perpetual position.
- REQ-HDG-002 (band): half-width in underlying units
  `h = clip( (1.5 · λ · S · Γ² / γ)^(1/3), h_min, h_max )`, where `Γ` is the absolute net gamma per USD,
  `γ = 1 / (kelly_fraction · equity)` is the absolute risk aversion implied by the Kelly fraction, and
  `λ` is the expected one-way hedge cost (taker fee + half-spread for a short-gamma book, maker fee for
  a long-gamma book). `h_min` = one perpetual lot; `h_max` = `limits.max_delta`.
- REQ-HDG-003: WHEN `|delta| > h` THEN trade back to the **edge** of the band, not to zero.
- REQ-HDG-004: Short-gamma book: IOC at the touch with a one-tick cap, repeated while outside the band.
  Long-gamma book: rest post-only orders at the index levels where delta reaches `±h`, refreshed on
  every optimizer run (`01` B5 corollary).
- REQ-HDG-005 (budget): Per book, cumulative hedge cost is tracked against the expected edge at entry.
  WHEN cost exceeds `hedge.budget_frac` (default 0.5, the half-edge rule of `01` B5) THEN the band is
  widened by 1.5× and an alert is raised.
- REQ-HDG-006: A book whose worst-case loss is below `hedge.min_book_risk` (default 0.25% of equity), or
  whose optimal hedge count from `01` B5 is below 1, is not hedged at all.
- REQ-HDG-007: Funding paid or received on the perpetual is booked to the hedged book.
- REQ-HDG-008: The futures wallet is separate. The hedger alerts when free futures margin is below twice
  the requirement of a hedge of size `h_max`; it never moves funds between wallets unless
  `ops.allow_internal_transfer` is explicitly enabled (default false, C-7).

## 5. Kill switch and halting

- REQ-KS-001: While the trader has resting orders, the exchange-side countdown cancel is armed per
  underlying (10 s) and refreshed every 3 s. WHEN the endpoint is not available to the account THEN the
  watchdog provides the same guarantee: missed trader heartbeat for 5 s ⇒ cancel all orders by underlying.
- REQ-KS-002: `ops halt` cancels all option and futures orders and writes a persistent `HALTED` flag.
  A halted bot starts in observe-only mode until `ops resume --ack "<reason>"` (C-12).
- REQ-KS-003: Automatic reactions are limited to: cancel quotes, stop opening, hedge delta, and — only
  when the margin ratio exceeds `limits.auto_reduce_ratio` (`07`) — reduce shorts in order of margin
  released per unit cost. Closing a whole book at wide spreads is a human decision (`ops flatten`).

## 6. Acceptance tests

- AT-EXE-001 (REQ-EXE-001/002): a timeout after send leaves the order `UNKNOWN`; the retry queries by
  client id and never produces a duplicate order (simulated exchange accepted the first).
- AT-EXE-002 (REQ-EXE-003): a position injected on the simulated exchange that the ledger does not know
  halts opening within one reconcile interval.
- AT-EXE-003 (REQ-EXE-020): an iron butterfly whose second wing does not fill leaves a position that
  satisfies the loss floor and tail constraints at every intermediate step.
- AT-EXE-004 (REQ-EXE-012): a 1% index jump cancels every quote whose `edge/(2|Δ|)` is smaller, before
  any new quote is placed.
- AT-EXE-005 (REQ-EXE-010/011): quotes are never sent non-post-only; replacement rate stays within the throttle.
- AT-EXE-006 (REQ-EXE-024): no risk-opening order is produced 89 minutes before expiry with default config.
- AT-HDG-001 (REQ-HDG-002): S = 46,835, net gamma 8.7766e-5, λ = 5 bp, `kelly_fraction` 0.25:
  equity 10,000 → `h = 0.0878`; equity 50,000 → `h = 0.1501` (±0.0005).
- AT-HDG-002 (REQ-HDG-003): delta 0.30 with `h = 0.10` produces a hedge of 0.20, not 0.30.
- AT-HDG-003 (REQ-HDG-004/005, replay): on the Monte-Carlo setup of `01` A9 with equity = 2.8 × option
  notional (`research/mc_band.py`), the band hedger spends 0.15–0.40 of the net edge on hedging and its
  per-trade Sharpe is ≥ 0.21, at least 1.4 × the unhedged 0.149 (reference run: cost share 0.25, Sharpe 0.227).
- AT-KS-001 (REQ-KS-001/002): killing the trader process leaves no resting orders after 10 s; a halted
  bot places nothing until resumed with an acknowledgement.
