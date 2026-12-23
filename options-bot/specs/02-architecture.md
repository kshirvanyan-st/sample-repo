# 02 — Architecture

## 1. Shape of the system

One idea runs through the whole bot: **every order is the output of one pricing-and-sizing engine**
(`05`), fed by a market-implied density and a set of the bot's own densities (`04`), and filtered by risk
(`07`). Three sleeves are three configurations of that engine, not three strategies with separate logic.

| Sleeve | Belief set | Takes or makes | What it does | Hypothesis (`01`) |
|---|---|---|---|---|
| **ARB** | none (worst case over all scenarios) | takes, IOC | Captures static arbitrage found by the LP. | H4 |
| **MAKE** | own beliefs ∪ market density | makes, post-only | Rests quotes at unanimity prices where they improve a wide screen (ITM, long-dated, final hours). | H1, H6 |
| **VIEW** | own beliefs only | takes or rests patiently | Defined-risk structures when every own belief says the market is wrong by more than costs. | H2, H3, H5 |
| **HEDGE** | — | makes first, takes on timeout | Keeps book delta inside a cost-aware band using the perpetual. | B5 |

```
 Binance options WS/REST ─┐                                  ┌─► Quoter (post-only)  ─┐
 Binance futures WS/REST ─┼─► MarketData ─► Snapshot ─┐      ├─► Taker (IOC legs)    ─┼─► OrderManager ─► Binance
 Deribit public WS/REST ──┘        │                  ▼      ├─► Hedger (perp)       ─┘        │
                                   │           Pricing (04) ─┤                                 ▼
                                Recorder        Beliefs (04) ├─► Optimizer (05) ─► RiskGate (07) ◄── Portfolio ◄─ fills
                              (Parquet, always on)           │                                         │
                                                             └────────────── Decision log (C-10) ◄─────┘
 Watchdog (separate process, own connection): heartbeat, limits, kill switch
```

## 2. Processes

| Process | Runs | Responsibility | May send orders |
|---|---|---|---|
| `recorder` | always, independent of trading | Subscribe to market data, write Parquet, detect gaps. | no |
| `trader` | per mode | Decision loop, execution, hedging. | yes (mode-dependent) |
| `watchdog` | whenever `trader` may hold positions | Independent limit checks from exchange state; exchange-side countdown-cancel heartbeat; cancel-all and reduce-only flatten on breach. | cancel and reduce only |
| `research` | on demand | Replay backtests, forecast scoring, gate reports. | no |

`trader` and `watchdog` share nothing but the exchange and a heartbeat file. A crashed or hung `trader`
must be survivable: the watchdog and the exchange-side kill switch protect the account without it.

## 3. Modes (C-3)

| Mode | Market data | Orders | Purpose |
|---|---|---|---|
| `replay` | recorded | simulated exchange | Backtests and deterministic tests. |
| `shadow` | live | simulated exchange, fills from live prints | Measure H1–H6 with zero risk. |
| `demo` | exchange demo/testnet | real API on demo | Prove order plumbing, reconciliation, kill switch. |
| `live-min` | live | real, minimum lot, hard caps from `07` §3 | First real fills and markouts. |
| `live-scaled` | live | real, limits scale with gate results | Only after gate G4. |

The same `trader` code runs in all modes; only the exchange adapter and limit profile differ.

## 4. Decision loop

```
every tick (event-driven, at most once per `loop.min_interval_ms`, default 500):
  snapshot  = marketdata.snapshot()                      # consistent, timestamped, staleness-checked
  portfolio = portfolio.state()                          # positions, cash, margin; reconciled
  for book in books(snapshot):                           # one book per (underlying, expiry); joint books later
      pricing  = price(book, snapshot)                   # forward, grid, market density q, arbitrage flag
      beliefs  = beliefs_for(book, snapshot)             # own belief set; refreshed on its own cadence
      decision = optimize(book, pricing, beliefs, portfolio, config)   # pure function (C-10)
      decision = risk_gate(decision, portfolio, snapshot)              # may shrink or veto, never enlarge
      execute(decision)                                  # quoter / taker
  hedger.step(portfolio, snapshot)
  decision_log.append(inputs_hash, decision)
```

Cadences (defaults, all configurable): market density `q` every tick that the book changed; own beliefs
every 5 minutes or on a 0.5σ spot move; optimizer every 60 s per book and on any fill; quotes re-priced
when fair value moves by more than a quarter of the quoted edge; hedger on every index update.

## 5. Module boundaries

```
src/optbot/
  domain/       immutable types: Instrument, Quote, BookSnapshot, ChainSnapshot, Position, Order, Fill, Decision
  exchange/     ports + adapters: binance_options, binance_futures, deribit_public, simulated
  data/         recorder, parquet store, replay source
  pricing/      black76, asian_tail, forward, grid, qcal (min-entropy density)
  beliefs/      variance_clock, level (HAR), shape (filtered historical), belief_set, scoring
  optimizer/    program (robust Kelly), arbitrage (LP), quotes (unanimity), rounding
  execution/    order_manager, quoter, taker, hedger
  risk/         margin, limits, risk_gate, watchdog, killswitch
  strategy/     orchestrator, sleeves (arb, make, view) as configurations
  validation/   simulator, backtest, shadow, stats, gates, trial_registry
  ops/          config, logging, metrics, cli
```

Rules:
- `domain`, `pricing`, `beliefs`, `optimizer` are pure: no I/O, no clock, no globals. Time and randomness
  are arguments. They are the units covered by golden and property tests.
- Only `exchange/*` talks to the network. Only `execution/order_manager` calls order endpoints.
- `risk` depends on `domain` and `pricing` only, so the watchdog can import it without the strategy.
- Dependencies point inward: `ops → strategy → {execution, optimizer, beliefs, pricing, risk} → domain`.

## 6. State and storage

| What | Where | Why |
|---|---|---|
| Recorded market data | Parquet, partitioned `venue/stream/underlying/date` | Research, replay, gates. |
| Orders, fills, positions, cash ledger, decisions | SQLite (WAL), append-only tables | Crash recovery, reconciliation, audit. Binance only returns the last 3 months of trades, so the bot's own ledger is the long-term record. |
| Forecasts (every density issued) | Parquet | Scored automatically at expiry (B4). |
| Trial registry | SQLite | Multiple-testing correction (C-4). |
| Config | TOML + environment | See `09`. |

Money and quantities are `Decimal` at the exchange boundary and in the ledger; `float64` inside the math.
Conversions happen in exactly one place per direction, with rounding rules from `05` §7.

## 7. Technology

Python ≥ 3.12, asyncio. `httpx`, `websockets`, `numpy`, `scipy`, `pandas`, `pyarrow`, `duckdb`,
`cvxpy` + `clarabel`, `pydantic` / `pydantic-settings`, `structlog`, `prometheus-client`.
Tests: `pytest`, `hypothesis`. Tooling: `uv`, `ruff`, `mypy --strict` on `domain`, `pricing`, `optimizer`, `risk`.

Latency is not part of the edge. The design deliberately avoids anything that needs to be faster than
about a second, because a Python bot on a retail connection loses every race it enters. Where speed
matters for safety (pulling quotes on a spot jump), the protection is structural: quotes are few, small,
bounded by the loss floor, and backed by the exchange-side kill switch.

## 8. Non-goals (v1)

- No latency arbitrage, no cross-exchange execution (Deribit is a read-only price reference).
- No underlyings other than BTC and ETH for writing; alt underlyings are long-only on Binance and are out of scope until H1–H2 are settled.
- No machine-learned black-box forecasts before the transparent models in `04` have been scored.
- No Portfolio Margin (requires volume and assets far beyond this project).
- No UI beyond CLI, logs, metrics and alerts.
