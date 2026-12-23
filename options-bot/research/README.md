# Research scripts

These produced every number in `specs/01-thesis-and-math.md` Part A and the golden values used by the
acceptance tests. They are evidence and reference, not production code.

## Reproduce

```bash
cd options-bot/research
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt

python drk_prototype.py            # optimizer prototype on the committed fixture; no download needed
python mc_hedge.py                 # hedging-frequency law (01 A9, B5)
python mc_band.py                  # band hedger check (06 AT-HDG-003)

python fetch_deribit.py            # ~2 min: DVOL + perpetual hourly bars, BTC and ETH, 2021-03-24 → now
python fetch_binance_eoh.py        # ~120 MB: Binance public option archive, 2023-05-18 → 2023-10-23
python a1_vrp_by_year.py           # 01 A1, A7 (writes data/BTC.pkl, data/ETH.pkl used below)
python a2_walkforward.py           # 01 A3 walk-forward regression and strategies
python a3_binance_costs.py         # 01 A2, A4, A6, A7 (Binance spreads, fees, short-dated premium)
python a4_selective_and_relative_value.py   # 01 A3 z-score rule, A6 box sizes, A8 ETH–BTC spread
```

`data/` is git-ignored. Deribit's API and `data.binance.vision` are public; no account is used.
Binance's trading API is not called by anything here.

## What each script shows

| Script | Finding |
|---|---|
| `a1_vrp_by_year.py` | Implied vs realised by year; day-of-week and hour-of-day variance profile |
| `a2_walkforward.py` | Out-of-sample predictability of realised ÷ implied variance; quintile payoffs; always-short vs conditional |
| `a3_binance_costs.py` | Half-spread and fee in vol points by tenor and moneyness; 1-day ATM premium by weekday; box arbitrage frequency |
| `a4_selective_and_relative_value.py` | Size of box arbitrages; parameter-free z-score rule; ETH-minus-BTC variance spread |
| `mc_hedge.py` | Mean, s.d., cost and growth of a short straddle versus number of hedges; closed-form optimum |
| `mc_band.py` | The band hedger of `specs/06` on the same paths |
| `drk_prototype.py` | Min-entropy market density, arbitrage LP, robust Kelly portfolio and unanimity quotes on a real chain |

## Caveats — read before quoting any number

- **DVOL is a 30-day index.** A1 and A3 are statements about 30-day options. Shorter tenors are covered
  only by the five months of Binance archive data in `a3`. The recorder (`specs/03`) exists to fix this.
- **The Binance archive ends in October 2023**, before the November 2025 options system rebuild and
  before today's fee schedule. Spreads, room and arbitrage frequency must be re-measured live.
- **Index and settlement prices are proxied** by Deribit perpetual hourly closes; realised variance from
  hourly bars is noisy for 1-day windows.
- **Archive volumes look like rolling 24-hour figures**, so no spread-revenue pool is estimated from them.
- **The strategy variants were explored after seeing the data.** Ten variants were tried
  (always-short, ridge quarter-Kelly, long-and-short, four z-thresholds, long-variance, two spread
  rules). Treat every Sharpe here as exploratory; `specs/08` requires pre-registration and deflation
  before anything is trusted.
- **Box arbitrages at the touch may be stale quotes.** Median size is the minimum lot.
