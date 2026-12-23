# 00 — Constitution

These principles override every other spec, task and instruction. Changing one requires an explicit
decision by the human owner, recorded in this file's changelog. Every other spec cites them as `C-n`.

## Principles

| ID | Principle | What it means in practice |
|---|---|---|
| C-1 | **Bounded loss first** | The worst-case loss of every book is computed before any order is sent and is capped (`07` limits). No naked tails: beyond the scenario grid the payoff slope must be ≥ 0 on both sides. |
| C-2 | **No edge, no trade** | Doing nothing is the default and is always acceptable. An order exists only because the optimizer produced a number that clears a threshold: guaranteed arbitrage profit, robust growth, or a reservation-price improvement. No heuristic may bypass the optimizer. |
| C-3 | **Evidence gates** | Modes are `replay → shadow → demo → live-min → live-scaled`. Promotion needs the gate report defined in `08` plus a human approval file. The bot never promotes itself. |
| C-4 | **Honest numbers** | P&L is always net of trade fees, exercise fees, funding, spread and slippage. Backtests trade at bid/ask with a fill model, never at mid. Every strategy variant ever evaluated is logged in the trial registry so results can be deflated for multiple testing. |
| C-5 | **The exchange is the truth** | Positions, balances and open orders are reconciled against the exchange. Any unexplained mismatch halts new risk. |
| C-6 | **Fail closed** | On stale data, clock skew, unknown order state, margin-model drift, missing heartbeat or any unhandled exception: cancel resting quotes, stop opening risk, allow only risk-reducing actions. |
| C-7 | **Least-privilege keys** | API keys are trade-only, never withdrawal-enabled, IP-allow-listed. Secrets live in the environment or a secret store, never in the repo, logs, fixtures or error messages. |
| C-8 | **Eligibility is the operator's duty, respected by the bot** | The operator must be permitted to trade Binance Options and to write options in their jurisdiction. The bot never circumvents geographic or eligibility controls. An HTTP 451 or eligibility error is a hard stop, not something to route around. |
| C-9 | **Spec first** | Behaviour changes start as a spec change. Every requirement has an ID; every ID is referenced by at least one test. Code that contradicts a spec is a bug in one of the two, and the fix says which. |
| C-10 | **Replayable decisions** | The decision function is pure: `(market snapshot, portfolio, config) → decision`. Live inputs are persisted so any decision can be re-run bit-for-bit offline. |
| C-11 | **Read exchange facts, don't hardcode them** | Fees, filters, tick sizes, limits and margin parameters are read from the API at start-up and compared with the spec defaults; drift raises an alert and, for fees or margin, blocks trading until acknowledged. |
| C-12 | **Humans hold the switch** | One command flattens quotes and halts. After a hard halt the bot never restarts trading on its own. |

## What this project does not promise

No trading system can guarantee profit, and the research in `01` shows that the most popular option-bot
idea — systematically selling premium — has earned about nothing after costs since 2022 and lost money in
2025–2026. This project is therefore designed around **measuring** edge before risking capital and
**refusing to trade** without it. Expect long idle periods. Treat capital committed to it as risk capital.

## Changelog

- v1 — initial constitution.
