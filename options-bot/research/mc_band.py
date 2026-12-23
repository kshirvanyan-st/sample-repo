"""Band hedger check (specs/06 REQ-HDG-002/003): same setup as mc_hedge.py, hedge to the edge of the Whalley-Wilmott band
h = (1.5*lam*S*Gamma^2/gamma_abs)^(1/3), gamma_abs = 1/(kelly_fraction*equity). Monitored every 15 minutes."""
import numpy as np
from scipy.stats import norm
rng=np.random.default_rng(7)
S0=100.0; T=7/365; steps=7*24*4; dt=T/steps; npaths=20000
sq=0.50; sp=0.45; nu2=0.20; lam=0.0005; fee=0.00024; hs_vol=0.0063
lvl=np.exp(rng.normal(-0.5*np.log(1+nu2),np.sqrt(np.log(1+nu2)),npaths)); sig=sp*np.sqrt(lvl)
z=rng.standard_normal((npaths,steps))
S=S0*np.exp(np.c_[np.zeros(npaths),np.cumsum((-0.5*sig[:,None]**2*dt)+sig[:,None]*np.sqrt(dt)*z,axis=1)]); K=S0
d1=0.5*sq*np.sqrt(T); prem=2*S0*(2*norm.cdf(d1)-1); vega=2*S0*norm.pdf(d1)*np.sqrt(T)
opt_cost=2*fee*S0+hs_vol*vega+0.00015*S0; net_edge_vp=(sq-sp)*100-opt_cost/vega*100
print(f"net edge after entry costs: {net_edge_vp:.2f} vol pts")
print(f"{'equity/notional':>16} {'mean/prem':>10} {'sd/prem':>8} {'hedge cost vp':>14} {'cost/net edge':>14} {'hedges':>7} {'SR':>6}")
for eq_mult in [1.5,2.8,6.0,15.0,1e9]:
    W=eq_mult*S0; gam=1/(0.25*W)
    pos=np.zeros(npaths); cost=np.zeros(npaths); pnl=np.full(npaths,prem-opt_cost); ntr=np.zeros(npaths)
    for i in range(steps):
        tau=T-i*dt; s=S[:,i]
        dd=(np.log(s/K)+0.5*sq*sq*tau)/(sq*np.sqrt(tau)); delta=2*norm.cdf(dd)-1; G=2*norm.pdf(dd)/(s*sq*np.sqrt(tau))
        h=np.clip((1.5*lam*s*G**2/gam)**(1/3),0.0,2.0) if eq_mult<1e8 else np.full(npaths,9.0)
        err=delta-pos                                   # short straddle: want to hold +delta
        tr=np.where(err>h,err-h,np.where(err<-h,err+h,0.0))
        cost+=lam*np.abs(tr)*s; ntr+=(tr!=0); pos+=tr
        pnl+=pos*(S[:,i+1]-s)
    cost+=lam*np.abs(pos)*S[:,-1]; pnl-=np.abs(S[:,-1]-K)+cost
    m=pnl.mean()/prem; sd=pnl.std()/prem
    print(f"{eq_mult:16.1f} {m:10.4f} {sd:8.4f} {cost.mean()/vega*100:14.3f} {cost.mean()/vega*100/net_edge_vp:14.2f} {ntr.mean():7.1f} {m/sd:6.3f}")
