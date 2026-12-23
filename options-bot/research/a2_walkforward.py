import numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore")
pd.set_option("display.width",220)
def nw_t(x, lag):
    x=np.asarray(x,float); x=x[~np.isnan(x)]; n=len(x); m=x.mean(); e=x-m
    g0=(e@e)/n; v=g0
    for l in range(1,lag+1):
        w=1-l/(lag+1); v+=2*w*(e[l:]@e[:-l])/n
    return m/np.sqrt(v/n)
for cur in ["BTC","ETH"]:
    df=pd.read_pickle(f"data/{cur}.pkl")
    df["ldv"]=np.log(df.dvol)
    s=df[df.index.hour==8].copy()
    HZ=30
    s["y"]=np.log(s[f"rv_f{HZ}"]**2/s.dvol**2)            # log realized/implied variance ratio (target)
    s["f1"]=np.log(s.rv_b1**2/s.dvol**2); s["f7"]=np.log(s.rv_b7**2/s.dvol**2); s["f30"]=np.log(s.rv_b30**2/s.dvol**2)
    s["dv7"]=s.ldv-s.ldv.shift(7); s["dvz"]=s.ldv-s.ldv.rolling(90).mean(); s["lvl"]=s.ldv
    feats=["f1","f7","f30","dv7","dvz"]
    s=s.dropna(subset=feats)
    idx=s.index; pred=pd.Series(np.nan,index=idx); base=pd.Series(np.nan,index=idx); resid_sd=pd.Series(np.nan,index=idx)
    months=pd.date_range(idx[0]+pd.Timedelta(days=400), idx[-1], freq="MS", tz="UTC")
    for m0 in months:
        m1=m0+pd.offsets.MonthBegin(1)
        tr=s[(s.index<=m0-pd.Timedelta(days=HZ+1))].dropna(subset=["y"])
        te=s[(s.index>=m0)&(s.index<m1)]
        if len(tr)<300 or len(te)==0: continue
        X=np.c_[np.ones(len(tr)),tr[feats].values]; lam=5.0
        A=X.T@X+lam*np.diag([0]+[1]*len(feats)); b=np.linalg.solve(A,X.T@tr.y.values)
        pred.loc[te.index]=np.c_[np.ones(len(te)),te[feats].values]@b
        base.loc[te.index]=tr.y.mean()
        resid_sd.loc[te.index]=(tr.y.values-X@b).std()
    s["pred"]=pred; s["base"]=base; s["rsd"]=resid_sd
    o=s.dropna(subset=["pred","y"]).copy()
    r2=1-((o.y-o.pred)**2).sum()/((o.y-o.base)**2).sum()
    print(f"===== {cur} horizon {HZ}d  OOS {o.index[0].date()}..{o.index[-1].date()} n={len(o)}")
    print("  OOS R2 of log(RV^2/IV^2) vs expanding-mean baseline: %.3f   corr(pred,y)=%.3f   resid sd(log var ratio)=%.3f"%(r2,np.corrcoef(o.pred,o.y)[0,1],(o.y-o.pred).std()))
    o["h"]=1-np.exp(o.y)                 # short-variance payoff per unit variance notional
    o["hhat"]=1-np.exp(o.pred+0.5*o.rsd**2)   # predicted payoff (lognormal mean correction)
    o["q"]=pd.qcut(o.hhat,5,labels=False)
    g=o.groupby("q").agg(hhat=("hhat","mean"),h_mean=("h","mean"),h_med=("h","median"),h_sd=("h","std"),h_min=("h","min"),eps_real=("y",lambda v:(np.exp(-v/2)-1).mean()),n=("h","size"))
    print("  quintiles of predicted short-var payoff (0=model says IV cheap, 4=IV rich):"); print(g.round(3).to_string())
    # by era
    o["era"]=np.where(o.index.year<=2023,"2022-23","2024-26")
    print(o.groupby(["era","q"]).h.mean().unstack().round(3).to_string())
    # strategies: per-tranche pnl in units of capital. cost c in payoff units = 2*kappa/sigma with kappa=1.5 vol pts (fee+half spread), each tranche 1/HZ of book
    kappa=0.015
    o["c"]=2*kappa/o.dvol
    V=o.rsd**2*np.exp(2*o.pred)+1e-9     # approx var of h
    V=np.maximum(V,0.25)
    kfrac=0.25
    theta_c=(kfrac*(o.hhat-o.c)/V).clip(lower=0)             # short only when edge>cost
    theta_l=(kfrac*(-o.hhat-o.c)/V).clip(lower=0)            # long var when IV cheap
    theta_c=theta_c.clip(upper=0.5); theta_l=theta_l.clip(upper=0.5)
    pn_always=0.10*(o.h-o.c)                                 # constant 10% variance-notional short
    pn_cond=theta_c*(o.h-o.c)
    pn_ls=pn_cond+theta_l*(-o.h-o.c)
    def rep(name,pn,theta=None):
        # aggregate tranche pnl into calendar months by entry date, each tranche weight 1/HZ*30 => monthly return = mean of tranche pnl in month * (days/HZ)
        mret=pn.groupby([pn.index.year,pn.index.month]).mean()
        ann=mret.mean()*12; vol=mret.std()*np.sqrt(12); 
        eq=(1+mret).cumprod(); dd=(eq/eq.cummax()-1).min()
        yr=pn.groupby(pn.index.year).mean()*12
        act=(theta>0).mean() if theta is not None else 1.0
        print(f"  {name:28s} ann.ret {ann:6.3f} vol {vol:5.3f} SR {ann/vol if vol>0 else 0:5.2f} maxDD {dd:6.3f} t(NW) {nw_t(pn.values,HZ):5.2f} active {act:4.2f} worst month {mret.min():6.3f} | by year "+" ".join(f"{y}:{v:+.3f}" for y,v in yr.items()))
    print("  strategies (30d short-variance proxy, cost 1.5 volpts each way-in, quarter-Kelly):")
    rep("always short 10% var-notional",pn_always)
    rep("conditional short (qKelly)",pn_cond,theta_c)
    rep("conditional long+short",pn_ls,theta_c+theta_l)
    o.to_pickle(f"data/oos_{cur}.pkl")
