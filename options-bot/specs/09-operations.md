# 09 — Operations

## 1. Before anything runs: operator checklist (C-7, C-8)

1. Confirm you are permitted to trade Binance Options, and to **write** options, where you live. Writing
   needs the account switched to long/short mode and a quiz passed; it is region-dependent and limited
   to BTC and ETH. Without writing permission only the long-only parts of MAKE and ARB can run.
2. Run the bot from a machine in a location Binance serves. The research environment for these specs
   received HTTP 451 from every Binance API host; the bot treats that as a hard stop (`03` REQ-MD-003).
3. Create a dedicated sub-account for the bot. Fund the options wallet and the USDⓈ-M futures wallet
   separately (hedge profits do not support option margin).
4. Create two API keys, both IP-allow-listed and **without withdrawal permission**: `trader`
   (options + futures trading) and `watchdog` (same scope; used only to cancel and reduce). Leave
   internal transfer disabled.
5. Only commit capital you can afford to lose; `00` explains why.

## 2. Configuration

- REQ-OPS-001: Configuration is one TOML file plus environment overrides, validated at start by a typed
  schema; unknown keys are errors. The effective config (secrets redacted) is logged and hashed into
  every decision record.
- REQ-OPS-002: Secrets come only from environment variables or a secret file outside the repository
  with mode 0600; they never appear in logs, exceptions, fixtures or the decision log (C-7).
- REQ-OPS-003: `mode` is explicit and must match an approved gate file (`08` §5). `live-*` additionally
  requires `OPTBOT_LIVE_ACK=<account id>` in the environment.

Default parameters (names referenced throughout the specs):

| Key | Default | Spec |
|---|---|---|
| `loop.min_interval_ms` | 500 | `02` |
| `md.max_quote_age_ms` / `md.depth_levels` | 3000 / 5 | `03` |
| `pricing.settlement_window` | 30 min (until verified) | `04` |
| `pricing.qcal_tol` | 0.1% of price | `04` |
| `beliefs.refresh_s` / `beliefs.spread_k` / `beliefs.cooldown` | 300 / 1.0 / 6 h | `04` |
| `optimizer.kelly_fraction` | 0.10 (`live-min`), ≤ 0.25 | `05`, `07` |
| `optimizer.min_growth_bp` / `optimizer.timeout_ms` / `optimizer.rck_theta` | 1.0 / 2000 / 0 | `05` |
| `arb.min_profit` / `arb.min_edge_per_leg` / `arb.scan_s` | 2 USDT / 3 ticks / 30 | `05` |
| `make.min_edge_ticks` / `make.max_quote_qty` | 2 / 3 lots (`live-min`) | `05` |
| `view.patience_s` | 120 | `06` |
| `exec.reconcile_s` / `exec.max_decision_age_ms` | 30 / 500 | `06` |
| `hedge.budget_frac` / `hedge.min_book_risk` / `hedge.cost_rate` | 0.5 / 0.25% / from fee schedule | `06` |
| `expiry.no_open_min` | 90 | `06` |
| `limits.*` | table in `07` §3 | `07` |
| `sim.latency_ms` / `sim.touch_haircut` | 300 / 0.5 | `08` |
| `ops.allow_internal_transfer` | false | `06` |

## 3. Deployment

- REQ-OPS-010: One small Linux VM (2 vCPU, 4 GB) in a permitted region runs `recorder`, `trader` and
  `watchdog` as three supervised services with independent restart policies; `watchdog` and `recorder`
  never depend on `trader` being up.
- REQ-OPS-011: The clock is disciplined (chrony); offset is exported as a metric and enforced by `03` REQ-MD-005.
- REQ-OPS-012: Start-up order for `trader`: load config → verify gate → load ledger → connect → load
  exchange facts → reconcile positions and orders → cancel any orders the ledger does not know → arm
  kill switch → observe-only for `ops.warmup_s` (default 120) → trade.
- REQ-OPS-013: Recorded data and the ledger are backed up daily to object storage; the ledger backup is
  verified by restoring it in CI weekly.
- REQ-OPS-014: Releases are tagged; the running version, config hash and gate hash appear in every log
  line and decision record. Upgrades are done while flat of resting quotes (`ops halt`, deploy, resume).

## 4. Observability

- REQ-OPS-020: Structured JSON logs with decision id, book, sleeve; no secrets.
- REQ-OPS-021: Metrics (Prometheus): equity, daily P&L, drawdown, margin ratio (model and exchange),
  IM usage, per-book worst-case loss, net delta/gamma/vega, quotes resting, fills, markouts, hedge cost
  versus budget, solver time and status, data staleness, weight and order-count usage, clock offset,
  loop lag, recorder gap time, forecast `LLR` rolling means.
- REQ-OPS-022: Alerts (webhook; Telegram or Slack) with three severities. *Page*: hard halt, watchdog
  action, reconciliation mismatch, margin ratio > 0.5, 451/418, kill switch fired. *Warn*: circuit
  breaker tripped, exchange fact drift, hedge budget exceeded, recorder gap > 5 min. *Info*: daily
  summary, fills, gate metrics.
- REQ-OPS-023: A daily report (UTC 08:30, after expiry) lists P&L by sleeve and book net of each cost
  type, settlement reconciliation, forecast scores of the expiries just settled, and limit usage.

## 5. Runbook

| Situation | Action |
|---|---|
| Hard halt (drawdown, mismatch) | Do not resume. Read the incident record, reconcile by hand against the exchange UI, decide per position. Resume only with `ops resume --ack "<what was found>"`. |
| Trader crash loop | Watchdog has cancelled quotes. Leave it halted; positions are defined-risk and may be held to expiry. Fix, replay the last decisions from the decision log, then resume. |
| Exchange maintenance or API change | `ops halt` before the window. Afterwards run `ops verify-exchange`; update `03` if facts changed. |
| Margin call warning from the exchange | Should be unreachable (`07`). Treat as an incident: `ops halt`, reduce shorts manually starting with the highest margin per unit, then root-cause the model. |
| Expiry day | Nothing manual. Check the 08:30 report's settlement reconciliation; any difference is an incident (`07` REQ-RSK-031). |
| Fee or margin rule change announced | Update config and `03`; the bot blocks itself on drift until acknowledged. |
| Wanting to change a limit, model or threshold | Change the spec first (C-9), then the code and tests; re-run the affected gate if the change touches a gated sleeve. |

## 6. Acceptance tests

- AT-OPS-001 (REQ-OPS-001/002): an unknown config key fails start-up; a secret placed in config is
  redacted in the logged effective config; grep of logs after an integration run finds no key material.
- AT-OPS-002 (REQ-OPS-003): `mode = "live-min"` without the gate file or without `OPTBOT_LIVE_ACK` refuses to start.
- AT-OPS-003 (REQ-OPS-012): starting with an order on the simulated exchange that the ledger does not
  know cancels it before any decision is made.
- AT-OPS-004 (REQ-OPS-021): every metric listed is exported after one simulated loop.
