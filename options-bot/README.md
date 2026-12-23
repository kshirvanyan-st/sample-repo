# optbot — a spec set for a Binance options bot

Specifications, evidence and a working optimizer prototype for a bot that trades Binance's
USDT-margined BTC and ETH options. There is no production code yet: this directory is what a Claude
Code session needs in order to build it, one task at a time.

**No profit is promised.** The research behind these specs shows that the obvious strategy — selling
option premium — stopped working, and the design that follows is built to find out cheaply whether a
real edge exists before any capital is at risk. See `specs/00-constitution.md`.

## What the research found

Measured on 5.7 years of Deribit data and Binance's public 2023 option archive (`specs/01`, Part A):

1. Implied volatility no longer overpays on average. Realised ÷ implied variance for BTC went from 0.78
   (2021) to 1.27 (2026). A constant short-volatility position (sized at 10% variance notional) has a Sharpe of about zero
   since 2022 and lost about 41% of capital, annualised, in 2026.
2. Trading costs on Binance are as large as the premium ever was: about 1.1 vol points per trade at one
   week, 2.5 at 1–3 days, 3.5 inside a day. The fee alone is 1.15 vol points on a 1-day option.
3. Forecasting helps only at the extreme: the richest 20% of setups still paid, the rest did not.
4. In the liquid short-dated series the quoted half-spread equals the fee, so a regular account cannot
   profit by quoting there. In in-the-money and long-dated series the half-spread is roughly 6–70× the fee.
5. Hedging hourly costs 3.9 vol points a week and destroys the edge; two or three hedges a day is optimal.

## The design in one paragraph

Every order comes from one engine. It builds the market's implied distribution so that it reprices
every quote inside its bid–ask (which makes "the market is right" provably a no-trade state), builds a
small set of the bot's own distributions, and solves a robust Kelly problem with a hard loss floor and
Binance's margin rules. Three configurations of that engine form the bot: **ARB** takes guaranteed
mispricings; **MAKE** rests quotes only where every belief, including the market's, says the price is
good — which in practice means inside the wide in-the-money and long-dated screens; **VIEW** takes
defined-risk positions only when all of the bot's own forecasts disagree with the market by more than
costs. A band hedger keeps delta in check at a cost tied to the edge. Promotion from replay to shadow to
live is gated on measured forecast skill and per-fill markouts, not on backtest P&L.

## Contents

| Path | What |
|---|---|
| `specs/00-constitution.md` | Twelve principles that override everything else |
| `specs/01-thesis-and-math.md` | Evidence, derivations, hypotheses with kill criteria |
| `specs/02-architecture.md` | Sleeves, processes, modes, decision loop, module boundaries |
| `specs/03-market-data-and-exchange.md` | Verified Binance facts, adapters, recorder |
| `specs/04-pricing-and-beliefs.md` | Pricing, market density, forecast beliefs, edge meter |
| `specs/05-portfolio-optimizer.md` | Robust Kelly program, arbitrage LP, unanimity quotes, golden tests |
| `specs/06-execution-and-hedging.md` | Order manager, quoter, taker, hedger, kill switch |
| `specs/07-risk-and-margin.md` | Margin model, stress, limits, circuit breakers, watchdog |
| `specs/08-validation-and-gates.md` | Simulator, research protocol, promotion gates G0–G4 |
| `specs/09-operations.md` | Operator checklist, config, deployment, runbook |
| `specs/tasks.md` | Ordered task list with acceptance tests per task |
| `research/` | Scripts that produced the evidence; optimizer prototype |
| `tests/fixtures/` | A real 36-instrument Binance chain and golden optimizer results |
| `CLAUDE.md` | Working rules for Claude Code sessions in this directory |

## Building it with Claude Code

Open a session in this directory and ask for one task: *"Implement T-010 from `specs/tasks.md`."*
Phase 1 (pricing, beliefs, optimizer) needs no exchange access and can start today. Phase 0's recorder
should be started as early as possible on a machine in a location Binance serves, because every
hypothesis waits on data that only the recorder can collect. Tasks marked 🧑 need you.

## Before real money

Read `specs/09-operations.md` §1. In short: confirm you may trade and write Binance options where you
live, use a dedicated sub-account with trade-only IP-restricted keys, and do not skip a gate.
