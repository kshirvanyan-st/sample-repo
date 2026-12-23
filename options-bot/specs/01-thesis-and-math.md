# 01 — Thesis and math

Why the bot is designed the way it is. Part A is evidence measured for this spec, Part B is the math
that turns the evidence into design rules, Part C lists the hypotheses the bot will test, each with a
kill criterion. Every number in Part A is reproducible from `research/` (see `research/README.md`).

Notation: `S` index price, `T` time to expiry in years, `σ_q` implied vol, `σ_p` true/forecast vol,
`ε = σ_q/σ_p − 1` relative richness of implied vol, "vol point" (vp) = 0.01 of annualised vol,
`f` fee rate on notional, `λ` proportional cost of a hedge trade.

---

## Part A — Evidence

Data: Deribit DVOL (30-day implied-vol index) and BTC/ETH perpetual hourly bars, 2021-03-24 → 2026-12-23
(50,412 hours each); Binance's public option archive `EOHSummary` (hourly bid/ask/mark per symbol),
2023-05-18 → 2023-10-23. Binance's live API could not be queried from the research environment
(HTTP 451, restricted location), so all Binance microstructure numbers are from 2023 and must be
re-measured by the recorder (`03`) before they are trusted.

### A1. The unconditional volatility risk premium has decayed to zero

30-day horizon, sampled daily 08:00 UTC. `RV²/IV²` is realised over implied variance; below 1 means
option sellers were paid.

| Year | BTC IV | BTC RV | BTC mean RV²/IV² | ETH IV | ETH RV | ETH mean RV²/IV² |
|---|---|---|---|---|---|---|
| 2021 | 92.3 | 76.6 | 0.78 | 110.5 | 97.6 | 0.90 |
| 2022 | 72.8 | 61.6 | 0.81 | 90.8 | 82.1 | 0.97 |
| 2023 | 49.1 | 43.1 | 0.83 | 51.4 | 46.3 | 0.88 |
| 2024 | 57.5 | 51.9 | 0.86 | 65.5 | 63.5 | 1.00 |
| 2025 | 45.9 | 42.7 | 0.89 | 69.1 | 71.0 | 1.10 |
| 2026 | 42.2 | 44.9 | **1.27** | 58.2 | 57.9 | 1.09 |

The worst single 30-day window had `RV²/IV² = 4.9` on both assets. A constant short-variance position
(10% variance notional, 1.5 vp cost per trade), Aug 2022 → Nov 2026, as a return on capital: BTC Sharpe
**0.02**, max drawdown −40%, 2026 alone −41% annualised; ETH Sharpe **−0.29**. *Selling premium blindly is not an edge any more.*

### A2. Median and mean disagree — the tail decides

Binance 1-day ATM options, 2023: median `RV²/IV²` 0.63 (looks like a huge premium), mean 1.26 for BTC
and 1.47 for ETH (a loss). One day (2023-08-17) accounts for the difference. Any design that sizes on
typical outcomes instead of the full distribution will be destroyed by the tail.

### A3. Conditional selection helps, weakly and unstably

Walk-forward ridge regression of `log(RV²/IV²)` on realised-vs-implied ratios (1d, 7d, 30d), IV change
and IV level; monthly refit, 30-day purge; 1,576 out-of-sample days per asset.

- Out-of-sample correlation of forecast with outcome: 0.19 (BTC), 0.12 (ETH). R² vs a running mean is
  slightly negative; residual s.d. of the log variance ratio is 0.50.
- Mean short-variance payoff by forecast quintile, BTC: 0.04, −0.01, 0.03, 0.08, **0.26**; only the top
  quintile is clearly positive, and its worst loss (−1.07) is far milder than the others (−3.2 to −3.9).
- In 2024–2026 the BTC top quintile still paid 0.16; every other quintile was ≤ 0.01. ETH top quintile: 0.006.
- A quarter-Kelly rule on this forecast: BTC Sharpe 0.71 (t = 1.9) overall, but −3% in 2025 and −33% in
  2026 because the model, trained on the rich 2021–22 regime, was short 93% of the time.
- A simpler regime-adaptive z-score rule (no fitted parameters): Sharpe ≈ 0 on both assets. Buying
  variance when it looked cheap lost money (Sharpe −0.6 and −0.5).

Conclusion: richness forecasts carry some information at the extreme, not enough to be the whole business.

### A4. Costs on Binance are the same size as the premium

Median quoted half-spread and fee (0.024% of index, capped at 10% of premium), in vol points, BTC 2023:

| Tenor | ATM half-spread | ATM fee | OTM (Δ .15–.4) half-spread | OTM fee | Wing (Δ .05–.15) half-spread | Wing fee |
|---|---|---|---|---|---|---|
| < 1 d | 2.06 | 1.47 | 1.66 | 1.54 | 2.45 | 1.19 |
| 1–3 d | 1.65 | 0.80 | 1.15 | 1.01 | 1.53 | 1.15 |
| 3–10 d | 0.63 | 0.45 | 0.48 | 0.58 | 0.66 | 0.99 |
| 10–45 d | 0.60 | 0.26 | 0.43 | 0.32 | 0.60 | 0.62 |
| > 45 d | 1.84 | 0.08 | 0.78 | 0.12 | 0.90 | 0.25 |

A taker pays half-spread + fee: about **1.1 vp at one week, 2.5 vp at 1–3 days, 3.5 vp under a day** —
against an average premium that A1 shows is now ≈ 0. ETH is within 0.2 vp of these numbers.

### A5. Quoting at the touch has no room where the volume is

"Room" = half-spread − fee, in bp of spot. Liquid short-dated OTM/ATM series: **−0.6 to +3.4 bp**.
In-the-money series: **37 to 260 bp**. ATM beyond 45 days: 56 bp. Market makers in Binance's Options
Enhanced Program are paid rebates (maker −0.012% to −0.015%); a regular account pays +0.024%. So a
regular-fee bot starts 3.6–3.9 bp per fill behind the incumbents and cannot profitably join the touch in
liquid series. The only quoting opportunity is where screens are wide: ITM and long-dated series.

### A6. Static arbitrage exists on the screen, in pocket-change size

Put–call-parity boxes at the touch, net of all fees: present in 2.4% (BTC) and 11% (ETH) of hourly
expiry snapshots. Median profit at touch size: **1.13 USDT** (BTC) and **0.19 USDT** (ETH); median size
0.01 contracts. Worth scavenging automatically, not worth building a business on.

### A7. Variance runs on a clock the market only partly prices

Hourly variance, weekend ÷ weekday, BTC by year 2021→2026: 0.70, 0.46, 0.38, 0.36, 0.42, 0.61.
Hour of day (UTC): 14:00 carries 2.0× the average hour, 04:00–05:00 0.55×. Binance 1-day ATM IV in 2023:
0.35–0.39 on weekdays, 0.24–0.27 for options spanning Saturday or Sunday — so the market does discount
weekends, to an implied variance ratio of about 0.46 against a realised 0.38. Weekend 1-day options
realised `RV²/IV²` ≈ 0.5, but on 19 observations. A hypothesis, not a result.

### A8. ETH variance has been cheap relative to BTC variance

Short-ETH/long-BTC variance earned a *negative* mean (−0.02 to −0.17 per unit per 30 days) in every
signal bucket in both 2022–23 and 2024–26; i.e. the reverse spread earned that much gross. Payoff
correlation 0.82, spread s.d. 0.32 vs 0.55 for outright BTC. Two sets of taker costs erase it.

### A9. Delta-hedging frequency (Monte Carlo, `research/mc_hedge.py`)

Short 7-day ATM straddle, sold at 50 vol, true vol 45 with forecast uncertainty `ν² = 0.20`, hedge cost 5 bp:

| Hedges over 7 days | Mean P&L / premium | S.d. / premium | Hedge cost (vp) | Per-trade Sharpe | Kelly growth |
|---|---|---|---|---|---|
| 0 | 0.103 | 0.700 | 0.00 | 0.146 | 0.0107 |
| 7 | 0.079 | 0.351 | 0.97 | 0.225 | 0.0254 |
| 21 | 0.067 | 0.266 | 1.58 | **0.251** | **0.0316** |
| 56 | 0.050 | 0.233 | 2.41 | 0.215 | 0.0231 |
| 168 (hourly) | 0.021 | 0.218 | 3.90 | 0.094 | 0.0044 |
| 336 | −0.009 | 0.217 | 5.34 | −0.040 | 0.0008 |

Hedging does not add expected return; it buys variance reduction. Two or three hedges a day triple the
growth rate; hourly hedging gives almost all of the edge to fees.

### A10. The optimizer prototype behaves as the theory says (`research/drk_prototype.py`)

On a real Binance chain (BTC, 2023-10-20 09:00, 7-day expiry, 36 two-sided instruments, 10,000 USDT):

- Belief = market-implied density only → **no trade** (proved in B6).
- Belief = "true vol is 0.80 × ATM IV", fat-tailed → an iron butterfly, 0.482 contracts: worst case exactly
  −500 (the 5% floor), robust growth 58.8 bp. Solve time ≈ 100 ms.
- Beliefs = {0.80×, 0.95×} → smaller, skewed structure, robust growth 21.3 bp. The underlying then rose
  14.4% in the week; the realised loss was −222, inside the −500 floor.
- Beliefs = {0.80×, 0.95×, market} → no taker trade, but reservation quotes that **improve the touch on
  14 bids and 22 asks of 36**, all in ITM series (e.g. screen 3635/4115, bot 3851/3899).
- Injected mispricing → the arbitrage LP finds a guaranteed 3,471 USDT at touch size; on the real chain: none.

---

## Part B — Math

### B1. Fees in vol points, and why tenor matters

An ATM option is worth ≈ `0.4·S·σ·√T`, with vega ≈ `0.4·S·√T` per unit of vol. A fee of `f·S` is therefore

```
κ_fee(T) = f / (0.4·√T)      (in vol units)
```

At f = 0.024%: 1.15 vp (1 d), 0.66 (3 d), 0.43 (7 d), 0.31 (14 d), 0.21 (30 d), 0.12 (90 d).
Fee drag scales as `1/√T`: short-dated options are structurally expensive to trade on Binance.

### B2. Hedging changes variance, not expectation

For a short option sold at `σ_q` when the truth is `σ_p`, with zero drift:
`E[P&L] ≈ vega·(σ_q − σ_p)` whether or not it is delta-hedged. Hedging replaces terminal-payoff risk by
realised-variance sampling risk and costs `λ` per unit traded. The decision "how often to hedge" is a
variance-for-cost trade, solved in B5.

### B3. Growth available from a volatility view

Scale a short-vol position so its payoff is `h = 1 − RV/IV²` per unit. Then `E[h] ≈ 2ε`, a total cost of
`κ` vol units costs `c = 2κ/σ`, and unhedged `Var[h] = 2`. Maximising `f·(E[h] − c) − ½f²·Var[h]` gives
the Kelly growth rate per cycle

```
g* = (ε − κ/σ)²        for ε > κ/σ, else 0
```

Edge enters **squared**. With IV 50, forecast 45 (ε = 0.11) and 1.5 vp of costs (κ/σ = 0.03):
`g* = 0.66%` per week at full Kelly, 0.29% at quarter Kelly. With the average historical gap of 2.5 vp
(ε = 0.053): `g* = 0.05%` — nothing. Being selective costs little growth and removes most risk.

### B4. The edge is a KL divergence — which gives an edge meter

For zero-mean Gaussians, `KL(P‖Q) = ln(1+ε) + 1/(2(1+ε)²) − ½ ≈ ε²` — the same number as B3. This is
Kelly's theorem: the maximum growth rate from betting belief `P` against market prices `Q` in a complete
market is `KL(P‖Q)`. So the bot's forecasting edge can be measured directly, out of sample, without
trading:

```
LLR_t = log p̂_t(bin of realised S_T) − log q_t(bin of realised S_T)
mean(LLR) = estimated growth available per expiry before costs
```

`p̂` is the bot's density, `q` the market-implied density (B6). A forecast model that cannot beat the
market in mean `LLR` by more than the cost (B1, A4 in the same units) has no business trading.

### B5. The hedging-frequency law

With `N` equally spaced hedges, `Var[h] ≈ 2/N + ν²`, where `ν² = Var(RV/E[RV])` is forecast uncertainty
that no amount of hedging removes (measured residual s.d. 0.50 in logs ⇒ `ν² ≈ 0.28` at 30 days).
Hedging costs `κ_hedge(N) = λ·√(2N/(πT))` vol units (Leland). Let `e = ε − κ₀/σ` be the edge after
entry costs and `a = λ·√(2/(πT))/σ`. Then

```
g(N) = 2·(e − a·√N)² / (2/N + ν²)
optimum:  a·ν²·u³ + 4·a·u − 2·e = 0,   u = √N
ν → 0:    a·√N* = e/2      "spend half the net edge on hedging"
```

Check against A9: `e = 0.087, a = 0.00576, ν² = 0.20 ⇒ N* = 16.8`; the simulation peaks at 14–28.
The cost formula predicts 3.73 vp for hourly hedging; simulated 3.90.
Corollary: hedges for a long-gamma book are mean-reverting and can rest as passive limit orders; hedges
for a short-gamma book chase the market and pay taker fees. Long-gamma books are cheaper to run.

### B6. Market-implied density by minimum relative entropy, and the no-trade theorem

On a scenario grid for `S_T`, find probabilities `q` closest to a smooth prior that reprice every quoted
instrument inside its bid–ask:

```
minimise   KL(q ‖ prior)
subject to bid_i ≤ Σ_s q_s·payoff_i(s) ≤ ask_i  for all i,   Σ_s q_s = 1,  q ≥ 0
```

- **Duality.** The constraints are feasible iff the quotes admit no static arbitrage (discrete
  fundamental theorem of asset pricing). Infeasibility is a certificate that the arbitrage LP (`05`) has
  a positive solution.
- **No-trade theorem.** If `q` prices every instrument inside its bid–ask and fees are positive, every
  portfolio bought at asks and sold at bids has `E_q[W] < W₀`, so by Jensen `E_q[log(W/W₀)] < 0`.
  A log-utility agent who believes `q` does nothing. This is acceptance test AT-OPT-001, and it is why a
  sloppy smile fit is dangerous: with a `q` that misprices quotes the optimizer happily "arbitrages" the
  fitting error (the first prototype did exactly that).

### B7. Robust Kelly and unanimity pricing

Beliefs are a finite set `Π = {π¹ … πᴷ}` (several volatility forecasts, a fat-tail stress, optionally the
market's `q`). The portfolio maximises the worst-case growth

```
maximise over trades x:   min_k  E_πᵏ[ log W(x) ]      subject to the constraints in 05
```

a convex program (exponential cone). For quoting, use the unanimity rule (Bewley): accept a marginal
trade only if every belief agrees it improves growth. With current terminal wealth profile `W`,

```
m_i^k   = E_πᵏ[ payoff_i / W ] / E_πᵏ[ 1 / W ]         marginal log-utility price under belief k
bid_i   = min_k m_i^k − fee_i − η_i
ask_i   = max_k m_i^k + fee_i + η_i
```

The bid–ask spread is produced by disagreement among beliefs; the `1/W` weighting shifts prices against
inventory, so quotes skew automatically as risk accumulates. `η_i` is the adverse-selection and
fill-intensity margin from B8.

Two consequences used in the design:
1. With the market's `q` in `Π`, the bot never crosses the spread (B6) — it only provides liquidity at
   its own prices, or acts on arbitrage. This is the **MAKE** configuration.
2. With `q` left out, the bot will take liquidity when all of its own forecasts disagree with the market
   by more than costs. This is the **VIEW** configuration, bounded by the loss floor and Kelly fraction.

### B8. Quote width

If fills arrive with intensity `A·e^{−k·δ}` at distance `δ` from fair and each fill costs fee `f` plus
adverse selection `α`, expected profit rate `A·e^{−kδ}·(δ − f − α)` is maximised at

```
δ* = f + α + 1/k
```

`α` and `k` are estimated per series bucket from the bot's own shadow and live fills (`08`).

### B9. Settlement is an average: the Asian tail

Binance settles on the arithmetic mean of the index over a window `w` (documented as 30 minutes) before
expiry. For time to expiry `τ ≥ w` the effective variance time is `τ − 2w/3` (20 minutes less than
calendar). Inside the window, with remaining time `r < w` and running average `Ā` of the elapsed part,

```
payoff = (r/w)·(A_rem − K′)⁺,   K′ = (w·K − (w − r)·Ā)/r,   Var[log A_rem] ≈ σ²·r/3
```

An option with one hour left is worth about 18% less in vol terms than plain Black–Scholes says. The
pricer must implement this; counterparties who do not are a (small) source of edge.

### B10. Margin makes capital the binding constraint

Binance standard options account (no spread offsets): a short option needs initial margin
`max(10%·S, 15%·S − OTM) + mark` and maintenance `max(5%·S, 7.5%·S − OTM) + mark`, per unit; long options
need none and count toward equity at mark value. A short strangle therefore ties up ≈ 30% of notional
even when wings cap the true risk at 2%. Margin, not risk, limits size; the optimizer carries both
constraints (`05`, `07`).

### B11. Statistical power: validate the parts, not the P&L

To show a per-bet Sharpe `s` is positive at 95% needs `n ≈ (1.645/s)²` independent bets: 43 bets at
`s = 0.25`, 120 at `s = 0.15` — one to three years of weekly cycles. P&L cannot gate a launch.
The gates in `08` therefore test components with far more observations: forecasts in `LLR` units
(every expiry × underlying × day), execution in per-fill markouts, risk in coverage of predicted loss
quantiles.

---

## Part C — Hypotheses, ranked by evidence, each with a kill criterion

| ID | Hypothesis | Sleeve | Evidence | Measured by | Kill if |
|---|---|---|---|---|---|
| H1 | Quotes at unanimity prices inside wide ITM and long-dated screens get filled with positive net markout after fee and hedge. | MAKE | A5, A10 (room 37–260 bp; bot improves 36 of 72 touches). Flow unmeasured. | Shadow fills against recorded trades, then live-min markouts at 1 min / 1 h / expiry. | Mean net markout ≤ 0 at one-sided 95% after ≥ 300 fills, or < 1 fill/day after 60 days. |
| H2 | On the richest setups the bot's density beats the market's in out-of-sample log score by more than costs. | VIEW | A3 (top quintile only; unstable). | `LLR` per expiry (B4), top-quantile subset, per underlying × tenor. | Mean `LLR` net of cost ≤ 0 at 90% after ≥ 150 scored expiries. |
| H3 | Options spanning low-variance clock time (weekends, Asian hours) are overpriced beyond costs. | VIEW | A7 (n = 19). | `LLR` and realised `RV²/IV²` by clock bucket on recorded Binance dailies. | Net-of-cost variance ratio not below 1 at 90% after ≥ 80 weekend expiries. |
| H4 | Executable static arbitrage appears and can be captured with legging risk controlled. | ARB | A6 (frequent, tiny). | Shadow arbitrage LP on live L2; realised vs predicted profit. | Realised/predicted profit < 0.5 after ≥ 50 attempts, or total < infrastructure cost for 90 days. |
| H5 | ETH variance is cheap relative to BTC variance beyond maker-level costs. | VIEW (two-asset) | A8 (gross only). | Joint-scenario optimizer in shadow; spread payoff net of realised costs. | Net spread payoff ≤ 0 at 90% after ≥ 12 monthly cycles. |
| H6 | Final-hour options are priced without the Asian tail (B9). | MAKE/VIEW | Theory only. | Recorded quotes vs Asian-tail fair value inside the last 2 hours. | Median mispricing < fee + half-spread over ≥ 60 expiries. |

Nothing here is proven. H1 is ranked first because its edge is structural (screen width versus a fee
that is negligible relative to ITM/long-dated premium) rather than a forecast; H2–H3 are ranked next
because the forecast evidence is weak and regime-dependent. The implementation order in `tasks.md`
follows this ranking, and the recorder comes first because every hypothesis needs data that does not
exist yet.
