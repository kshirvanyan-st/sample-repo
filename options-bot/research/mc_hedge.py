"""Monte-Carlo check of the hedging-frequency law.
Short ATM straddle sold at implied vol sq, true vol sp*exp(nu*Z - nu^2/2)^(1/2) (random level => forecast uncertainty),
delta-hedged N times with proportional cost lam on hedge notional. Reports mean/var of P&L (in units of premium)
and the Kelly growth proxy g = mean^2 / (2 var)."""
import numpy as np
from scipy.stats import norm
from scipy.optimize import brentq
rng=np.random.default_rng(7)
S0=100.0; T=7/365; steps=7*24*4; dt=T/steps; npaths=40000
sq=0.50; sp=0.45; nu2=0.20; lam=0.0005; fee=0.00024; hs_vol=0.0063   # implied, true mean vol, var of (RV^2/E RV^2), hedge cost, option fee, option half-spread (vol)
lvl=np.exp(rng.normal(-0.5*np.log(1+nu2),np.sqrt(np.log(1+nu2)),npaths))   # variance multiplier, mean 1, var nu2
sig=sp*np.sqrt(lvl)
z=rng.standard_normal((npaths,steps))
logS=np.cumsum((-0.5*sig[:,None]**2*dt)+sig[:,None]*np.sqrt(dt)*z,axis=1)
S=S0*np.exp(np.c_[np.zeros(npaths),logS])
K=S0
def straddle_delta(S,tau,s):
    d1=(np.log(S/K)+0.5*s*s*tau)/(s*np.sqrt(tau)); return 2*norm.cdf(d1)-1
d1=0.5*sq*np.sqrt(T); prem=2*S0*(2*norm.cdf(d1)-1)                      # ATM straddle price r=0
vega=2*S0*norm.pdf(d1)*np.sqrt(T)
opt_cost=2*fee*S0+hs_vol*vega+0.00015*S0                                 # 2 option fees + half-spread on both legs + ~1 exercise fee
payoff=np.abs(S[:,-1]-K)
print(f"premium {prem:.4f} ({prem/S0*100:.2f}% of spot)  option entry cost {opt_cost:.4f} = {opt_cost/vega*100:.2f} vol pts; eps=sq/sp-1={sq/sp-1:.3f}")
print(f"{'N':>5} {'mean/prem':>10} {'sd/prem':>9} {'hedge cost volpts':>18} {'SR':>6} {'g=m^2/2v':>10}")
res={}
for N in [0,1,2,4,7,10,14,21,28,42,56,84,168,336]:
    pnl=prem-payoff-opt_cost
    cost=np.zeros(npaths)
    if N>0:
        idx=np.linspace(0,steps,N+1).astype(int)[:-1]
        pos=np.zeros(npaths)                       # hedge position in underlying (we are short straddle => hold +delta)
        for a,b in zip(idx,list(idx[1:])+[steps]):
            tau=T-a*dt; tgt=straddle_delta(S[:,a],tau,sq)
            cost+=lam*np.abs(tgt-pos)*S[:,a]; pos=tgt
            pnl+=pos*(S[:,b]-S[:,a])
        cost+=lam*np.abs(pos)*S[:,-1]
    pnl-=cost
    m=pnl.mean()/prem; s=pnl.std()/prem
    res[N]=(m,s,cost.mean()/vega*100)
    print(f"{N:5d} {m:10.4f} {s:9.4f} {cost.mean()/vega*100:18.3f} {m/s:6.3f} {m*m/(2*s*s):10.5f}")
# closed-form prediction: maximize (e - a sqrt(N))^2/(2/N+nu2), a=lam*sqrt(2/(pi T))/sigma ; e = eps - kappa0
e=(sq/sp-1)-(opt_cost/vega)/sq; a=lam*np.sqrt(2/(np.pi*T))/sq
u=brentq(lambda u:a*nu2*u**3+4*a*u-2*e,1e-6,1e3)
print(f"closed form: e={e:.4f} a={a:.5f} -> N* = {u*u:.1f} (cubic a nu^2 u^3 + 4 a u - 2 e = 0);  nu=0 limit N*={(e/(2*a))**2:.1f}")
print(f"predicted hedge cost at N: lam*sqrt(2N/(pi T)) volpts:", {N:round(100*lam*np.sqrt(2*N/(np.pi*T)),3) for N in [7,28,168]})
