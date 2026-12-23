"""Reference prototype for specs/05-portfolio-optimizer.md. NOT production code.

Runs on the real Binance chain fixture in tests/fixtures and demonstrates, end to end:
  1. Q calibration by minimum relative entropy inside the bid/ask   (specs/04 REQ-BEL-010..013)
  2. the static-arbitrage LP                                         (specs/05 REQ-OPT-030..033)
  3. the distributionally-robust Kelly portfolio                     (specs/05 REQ-OPT-001..020)
  4. unanimity (Bewley) reservation quotes                           (specs/05 REQ-OPT-040..044)

Usage:  python drk_prototype.py [--write-golden]
Needs:  numpy scipy pandas cvxpy clarabel   (see requirements.txt)
"""
import json, sys, time, warnings
from pathlib import Path
import numpy as np, pandas as pd, cvxpy as cp
from scipy.stats import t as student

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests/fixtures/chain_BTCUSDT_20231020T09_exp20231027.json"
GOLDEN = ROOT / "tests/fixtures/golden_optimizer_BTCUSDT_20231020.json"
FEE, EXF = 0.00024, 0.00015          # trade fee and exercise fee, fraction of index; both capped at 10% (see specs/03)


def load_fixture():
    fx = json.loads(FIXTURE.read_text())
    ch = pd.DataFrame(fx["rows"])
    S = fx["meta"]["index_price"]
    T = (pd.Timestamp(fx["meta"]["expiry_utc"]) - pd.Timestamp(fx["meta"]["snapshot_utc"])).total_seconds() / (365 * 86400)
    return ch, S, T, fx["meta"]


def make_grid(S, strikes):
    """Scenario grid for S_T: coarse log grid over [0.5 S, 2 S], fine grid near the money, plus every strike (payoff kinks)."""
    return np.unique(np.r_[np.exp(np.linspace(np.log(0.5 * S), np.log(2 * S), 161)), strikes, S * np.exp(np.linspace(-0.25, 0.25, 121))])


def payoff_matrix(grid, ch):
    K, is_call = ch.strike.values, (ch.cp == "C").values
    return np.where(is_call[None, :], np.maximum(grid[:, None] - K[None, :], 0), np.maximum(K[None, :] - grid[:, None], 0))


def cell_probs(grid, cdf):
    e = np.r_[grid[0] * 0.999, (grid[1:] + grid[:-1]) / 2, grid[-1] * 1.001]
    c = cdf(e); p = np.diff(c); p[0] += c[0]; p[-1] += 1 - c[-1]
    p = np.maximum(p, 1e-14); return p / p.sum()


def student_belief(grid, F, T, vol, nu=4):
    """Zero-drift fat-tailed belief: log(S_T/F) ~ scaled Student-t(nu) with annualised volatility `vol`."""
    scale = vol * np.sqrt(T) / np.sqrt(nu / (nu - 2))
    return cell_probs(grid, lambda x: student.cdf(np.log(x / F) / scale, nu))


def calibrate_q(grid, pay, ch, prior, penalty=1e5):
    """min KL(q || prior) + penalty * slack   s.t.  bid - slack <= E_q[payoff_i] <= ask + slack.
    Returns (q, status, max_violation). max_violation > tolerance <=> the quotes are not jointly arbitrage-free."""
    sc = float(np.median(grid)); P = pay / sc; bid = ch.bid.values / sc; ask = ch.ask.values / sc
    q = cp.Variable(len(grid), nonneg=True); sl = cp.Variable(len(bid), nonneg=True)
    cons = [cp.sum(q) == 1, P.T @ q >= bid - sl, P.T @ q <= ask + sl]
    pr = cp.Problem(cp.Minimize(cp.sum(cp.rel_entr(q, prior)) + penalty * cp.sum(sl)), cons)
    pr.solve(solver=cp.CLARABEL)
    qv = np.maximum(q.value, 0); qv /= qv.sum(); px = pay.T @ qv
    viol = float(np.max(np.maximum(np.maximum(ch.bid.values - px, px - ch.ask.values), 0)))
    return qv, pr.status, viol


def costs(ch, S, grid, pay):
    fee_buy = np.minimum(FEE * S, 0.1 * ch.ask.values); fee_sell = np.minimum(FEE * S, 0.1 * ch.bid.values)
    ex_fee = np.minimum(EXF * grid[:, None], 0.1 * pay)
    return fee_buy, fee_sell, ex_fee


def tail_constraints(ch, b, a):
    is_call = (ch.cp == "C").values
    return [cp.sum(cp.multiply(is_call, b - a)) >= 0, cp.sum(cp.multiply(~is_call, b - a)) >= 0]   # no naked tails beyond the grid


def arbitrage_lp(grid, pay, ch, S):
    """Maximise the worst-scenario P&L net of all fees. > 0 <=> executable static arbitrage at the touch."""
    n = len(ch); b = cp.Variable(n, nonneg=True); a = cp.Variable(n, nonneg=True); m = cp.Variable()
    fee_buy, fee_sell, ex_fee = costs(ch, S, grid, pay)
    pnl = pay @ (b - a) - ex_fee @ (b + a) - b @ (ch.ask.values + fee_buy) + a @ (ch.bid.values - fee_sell)
    pr = cp.Problem(cp.Maximize(m), [pnl >= m, b <= ch.ask_qty.values, a <= ch.bid_qty.values] + tail_constraints(ch, b, a))
    pr.solve(solver=cp.CLARABEL)
    return float(m.value), b.value - a.value


def solve_drk(ch, S, grid, pay, W0, beliefs, max_loss_frac=0.05, im_frac=0.5):
    """maximise  min_k  E_k[ log(W / W0) ]  over buys b >= 0 (at ask) and sells a >= 0 (at bid)."""
    n = len(ch); K = ch.strike.values; is_call = (ch.cp == "C").values
    fee_buy, fee_sell, ex_fee = costs(ch, S, grid, pay)
    b = cp.Variable(n, nonneg=True); a = cp.Variable(n, nonneg=True); t = cp.Variable()
    W = W0 + pay @ (b - a) - ex_fee @ (b + a) - b @ (ch.ask.values + fee_buy) + a @ (ch.bid.values - fee_sell)
    otm = np.where(is_call, np.maximum(K - S, 0), np.maximum(S - K, 0))
    im = np.maximum(0.10 * S, 0.15 * S - otm) + ch.mark_price.values                # Binance short-option initial margin per unit
    cons = [W >= (1 - max_loss_frac) * W0, b <= ch.ask_qty.values, a <= ch.bid_qty.values, a @ im <= im_frac * W0]
    cons += tail_constraints(ch, b, a) + [p @ cp.log(W / W0) >= t for p in beliefs.values()]
    pr = cp.Problem(cp.Maximize(t), cons); t0 = time.time(); pr.solve(solver=cp.CLARABEL); secs = time.time() - t0
    bv = np.where(b.value < 5e-4, 0, b.value); av = np.where(a.value < 5e-4, 0, a.value)
    Wv = W0 + pay @ (bv - av) - ex_fee @ (bv + av) - bv @ (ch.ask.values + fee_buy) + av @ (ch.bid.values - fee_sell)
    return dict(status=pr.status, growth_bp=float(t.value) * 1e4, secs=secs, net=bv - av, W=Wv,
                exp_pnl={k: float(v @ (Wv - W0)) for k, v in beliefs.items()}, worst=float(Wv.min() - W0), im=float(av @ im))


def legs(ch, net, tol=1e-9):
    return [dict(symbol=ch.symbol[i], side="BUY" if net[i] > 0 else "SELL", qty=round(abs(float(net[i])), 3)) for i in np.where(np.abs(net) > tol)[0]]


def show(tag, ch, r):
    print(f"--- {tag}\n    status={r['status']} robust growth={r['growth_bp']:.2f} bp  solve {r['secs']*1e3:.0f} ms  worst-case {r['worst']:.2f}  IM {r['im']:.0f}"
          f"  E[P&L] {({k: round(v, 2) for k, v in r['exp_pnl'].items()})}")
    ls = legs(ch, r["net"])
    for l in ls: print(f"    {l['side']:4s} {l['qty']:6.3f} {l['symbol']}")
    if not ls: print("    NO TRADE")


def main():
    ch, S, T, meta = load_fixture(); W0 = 10_000.0
    atm_iv = float(ch.iloc[(ch.strike - S).abs().argsort()[:2]].mark_iv.mean())
    grid = make_grid(S, ch.strike.values); pay = payoff_matrix(grid, ch)
    print(f"{meta['underlying']} {meta['snapshot_utc']} -> {meta['expiry_utc']}  S={S} T={T*365:.2f}d  ATM IV={atm_iv:.4f}  instruments={len(ch)} grid={len(grid)}")
    Q, st, viol = calibrate_q(grid, pay, ch, student_belief(grid, S, T, atm_iv))
    q_px = pay.T @ Q
    print(f"Q calibration: {st}; max bid/ask violation {viol:.3f} USDT; annualised sd {np.sqrt(Q @ np.log(grid/S)**2)/np.sqrt(T):.3f}; E_Q[S_T]/S={Q @ grid / S:.4f}")
    bel = {"P_vol0.80": student_belief(grid, S, T, 0.80 * atm_iv), "P_vol0.95": student_belief(grid, S, T, 0.95 * atm_iv), "Q_market": Q}
    cases = {
        "A_Q_only": {"Q_market": Q},
        "B_P080": {"P_vol0.80": bel["P_vol0.80"]},
        "C_P080_P095": {k: v for k, v in bel.items() if k.startswith("P")},
        "D_unanimity_with_Q": bel,
    }
    out = {}
    for name, bs in cases.items():
        r = solve_drk(ch, S, grid, pay, W0, bs); show(name, ch, r)
        out[name] = dict(growth_bp=round(r["growth_bp"], 2), worst=round(r["worst"], 2), im=round(r["im"], 0), exp_pnl={k: round(v, 2) for k, v in r["exp_pnl"].items()}, legs=legs(ch, r["net"]))
    # unanimity reservation quotes at zero inventory
    M = np.vstack([pay.T @ v for v in bel.values()]); fee = np.minimum(FEE * S, 0.1 * ch.mark_price.values)
    quotes = ch[["symbol", "bid", "ask", "delta"]].copy(); quotes["q_fair"] = q_px.round(1)
    quotes["bot_bid"] = (M.min(0) - fee).round(1); quotes["bot_ask"] = (M.max(0) + fee).round(1)
    quotes["improves_bid"] = quotes.bot_bid > quotes.bid; quotes["improves_ask"] = quotes.bot_ask < quotes.ask
    print("unanimity reservation quotes (zero inventory, eta=0), |delta| > 0.6 rows:"); print(quotes[quotes.delta.abs() > 0.6].to_string(index=False))
    print(f"    quotes improving the touch: bid {int(quotes.improves_bid.sum())} / ask {int(quotes.improves_ask.sum())} of {len(quotes)}")
    # arbitrage: none on the real chain; found after injecting one
    m0, _ = arbitrage_lp(grid, pay, ch, S)
    ch2 = ch.copy(); calls = ch2[ch2.cp == "C"].index; lo, hi = calls[len(calls) // 2], calls[len(calls) // 2 + 1]
    ch2.loc[hi, "bid"] = ch2.loc[lo, "ask"] + 60.0; ch2.loc[hi, "ask"] = ch2.loc[hi, "bid"] + 50.0
    pay2 = payoff_matrix(grid, ch2); _, _, viol2 = calibrate_q(grid, pay2, ch2, student_belief(grid, S, T, atm_iv)); m1, pos = arbitrage_lp(grid, pay2, ch2, S)
    print(f"arbitrage LP: real chain {m0:.4f} USDT (none); after setting bid({ch2.symbol[hi]}) = ask({ch2.symbol[lo]}) + 60: guaranteed {m1:.2f} USDT, Q-calibration violation {viol2:.2f}")
    out["E_arbitrage"] = dict(real_chain_profit=round(m0, 4), injected=dict(raise_bid_of=ch2.symbol[hi], to=float(ch2.loc[hi, "bid"]), ask_to=float(ch2.loc[hi, "ask"])), guaranteed_profit=round(m1, 2), q_violation=round(viol2, 2))
    out["meta"] = dict(W0=W0, fee=FEE, exercise_fee=EXF, max_loss_frac=0.05, im_frac=0.5, atm_iv=round(atm_iv, 6), grid_points=len(grid), q_max_violation=round(viol, 3),
                       q_annualised_sd=round(float(np.sqrt(Q @ np.log(grid/S)**2)/np.sqrt(T)), 4), quotes_improving_touch=dict(bid=int(quotes.improves_bid.sum()), ask=int(quotes.improves_ask.sum())),
                       realised_pnl_case_C=round(float(np.interp(meta["settlement_index_price"], grid, solve_drk(ch, S, grid, pay, W0, cases["C_P080_P095"])["W"]) - W0), 2))
    print(f"realised S_T={meta['settlement_index_price']} ({meta['settlement_index_price']/S-1:+.2%}); case C realised P&L {out['meta']['realised_pnl_case_C']}")
    if "--write-golden" in sys.argv:
        GOLDEN.write_text(json.dumps(out, indent=1)); print("wrote", GOLDEN)


if __name__ == "__main__":
    main()
