import numpy as np, pandas as pd, json, warnings; warnings.filterwarnings("ignore")
pd.set_option("display.width",230); pd.set_option("display.max_columns",30)
FEE=0.00024; EXF=0.00015
# ---------- (1) box arb realism on ETH + BTC
for u in ["BTCUSDT","ETHUSDT"]:
    d=pd.read_pickle(f"data/eoh_{u}.pkl"); cur=u[:3]
    p=pd.DataFrame(json.load(open(f"data/px_{cur}.json")),columns=["t","o","h","l","c"]); p["ts"]=pd.to_datetime(p.t,unit="ms",utc=True); p=p.set_index("ts")
    d=d.merge(p[["c"]].rename(columns={"c":"S"}),left_on="ts",right_index=True,how="left")
    q2=d[(d.best_bid_price>0)&(d.best_ask_price>d.best_bid_price)&(d.tte_h>1)]
    cols=["best_bid_price","best_ask_price","best_bid_qty","best_ask_qty"]
    c=q2[q2.cp=="C"].set_index(["ts","exp","K"])[cols+["S","tte_h"]]; pp=q2[q2.cp=="P"].set_index(["ts","exp","K"])[cols]
    j=c.join(pp,lsuffix="_c",rsuffix="_p",how="inner").reset_index()
    j["L"]=j.best_ask_price_c-j.best_bid_price_p+j.K+np.minimum(FEE*j.S,0.1*j.best_ask_price_c)+np.minimum(FEE*j.S,0.1*j.best_bid_price_p)
    j["H"]=j.best_bid_price_c-j.best_ask_price_p+j.K-np.minimum(FEE*j.S,0.1*j.best_bid_price_c)-np.minimum(FEE*j.S,0.1*j.best_ask_price_p)
    j["qL"]=np.minimum(j.best_ask_qty_c,j.best_bid_qty_p); j["qH"]=np.minimum(j.best_bid_qty_c,j.best_ask_qty_p)
    res=[]
    for (ts,exp),g in j.groupby(["ts","exp"]):
        if len(g)<2: continue
        a=g.loc[g.L.idxmin()]; b=g.loc[g.H.idxmax()]
        net=b.H-a.L-2*EXF*a.S
        if net>0: res.append((ts,exp,a.tte_h/24,a.K/a.S,b.K/b.S,net,min(a.qL,b.qH),net*min(a.qL,b.qH)))
    r=pd.DataFrame(res,columns=["ts","exp","tte_d","mL","mH","net","qty","usd"])
    print(f"== {u} box arbs net>0: n={len(r)}; usd profit at touch size: median {r.usd.median():.2f} mean {r.usd.mean():.2f} p90 {r.usd.quantile(.9):.2f} total {r.usd.sum():.0f} over {d.ts.dt.date.nunique()} days; median qty {r.qty.median():.2f}")
    print("   tte days quantiles",r.tte_d.quantile([.1,.5,.9]).round(1).tolist()," long-leg K/S q",r.mL.quantile([.1,.5,.9]).round(2).tolist()," short-leg K/S q",r.mH.quantile([.1,.5,.9]).round(2).tolist())
    r["key"]=r.exp.astype(str); r=r.sort_values(["key","ts"]); r["new"]=(r.groupby("key").ts.diff()!=pd.Timedelta(hours=1))
    print("   distinct episodes (non-consecutive hours):",int(r.new.sum())," => avg duration h:",round(len(r)/max(1,r.new.sum()),2), " usd counting first hour of each episode only:",round(r[r.new].usd.sum()))
# ---------- (2) regime-adaptive selective VRP + ETH-BTC relative value, 30d horizon, walk-forward, no fitted params except rolling stats
def nw_t(x, lag):
    x=np.asarray(x,float); x=x[~np.isnan(x)]; n=len(x); m=x.mean(); e=x-m; v=(e@e)/n
    for l in range(1,lag+1): v+=2*(1-l/(lag+1))*(e[l:]@e[:-l])/n
    return m/np.sqrt(v/n)
D={c:pd.read_pickle(f"data/{c}.pkl") for c in ["BTC","ETH"]}
S={}
for c,df in D.items():
    s=df[df.index.hour==8].copy()
    # RV forecast: simple HAR in logs with fixed "textbook" weights (no fitting): geometric blend of 1d/7d/30d realized
    s["rvhat"]=np.exp(0.2*np.log(s.rv_b1)+0.4*np.log(s.rv_b7)+0.4*np.log(s.rv_b30))
    s["sig"]=np.log(s.dvol/s.rvhat)                       # log richness of IV vs naive forecast
    s["z"]=(s.sig-s.sig.rolling(180).mean())/s.sig.rolling(180).std()   # regime-adaptive: relative to own last 180d
    s["h"]=1-(s.rv_f30/s.dvol)**2
    s["c"]=2*0.015/s.dvol
    S[c]=s
def rep(name,pn,act):
    pn=pn.dropna(); m=pn.groupby([pn.index.year,pn.index.month]).mean(); ann=m.mean()*12; vol=m.std()*np.sqrt(12)
    eq=(1+m).cumprod(); dd=(eq/eq.cummax()-1).min(); yr=pn.groupby(pn.index.year).mean()*12
    print(f"  {name:44s} ann {ann:+.3f} vol {vol:.3f} SR {ann/vol if vol>0 else 0:5.2f} maxDD {dd:+.3f} tNW {nw_t(pn.values,30):5.2f} active {act:.2f} | "+" ".join(f"{y}:{v:+.2f}" for y,v in yr.items()))
for c,s in S.items():
    o=s.dropna(subset=["z","h"]); o=o[o.index>="2022-01-01"]
    print(f"== {c} 30d short-variance, unit = 10% variance notional when active; cost 1.5 volpts")
    print("   mean payoff h by z-bucket (z = richness of IV vs naive RV forecast, relative to trailing 180d):")
    o["zb"]=pd.cut(o.z,[-9,-1,0,1,1.5,9]); o["era"]=np.where(o.index.year<=2023,"2022-23","2024-26")
    print(o.groupby(["era","zb"]).agg(h=("h","mean"),sd=("h","std"),hmin=("h","min"),n=("h","size")).round(3).unstack(0).to_string())
    for thr in [0.0,0.5,1.0,1.5]:
        on=(o.z>thr); rep(f"short when z>{thr}",0.10*on*(o.h-o.c),on.mean())
    on=(o.z<-1.0); rep("long var when z<-1",0.10*on*(-o.h-o.c),on.mean())
# relative value ETH vs BTC
b,e=S["BTC"],S["ETH"]
x=pd.DataFrame({"hb":b.h,"he":e.h,"cb":b.c,"ce":e.c,"ivr":np.log(e.dvol/b.dvol),"rvr":np.log(e.rvhat/b.rvhat)}).dropna()
x["sig"]=x.ivr-x.rvr; x["z"]=(x.sig-x.sig.rolling(180).mean())/x.sig.rolling(180).std(); x=x.dropna(); x=x[x.index>="2022-01-01"]
x["spread"]=x.he-x.hb   # short ETH var, long BTC var (per unit var notional each)
print("== ETH-minus-BTC variance spread (short ETH var / long BTC var), by z of relative richness:")
x["zb"]=pd.cut(x.z,[-9,-1,0,1,9]); x["era"]=np.where(x.index.year<=2023,"2022-23","2024-26")
print(x.groupby(["era","zb"]).agg(sp=("spread","mean"),sd=("spread","std"),mn=("spread","min"),n=("spread","size")).round(3).unstack(0).to_string())
print("   corr(h_BTC,h_ETH)=%.2f ; sd(h_BTC)=%.2f sd(h_ETH)=%.2f sd(spread)=%.2f ; min spread %.2f"%(np.corrcoef(x.hb,x.he)[0,1],x.hb.std(),x.he.std(),x.spread.std(),x.spread.min()))
for thr in [0.5,1.0]:
    pos=np.where(x.z>thr,1,np.where(x.z<-thr,-1,0)); pn=pd.Series(0.10*(pos*x.spread-np.abs(pos)*(x.cb+x.ce)),index=x.index)
    rep(f"RV spread |z|>{thr}",pn,(pos!=0).mean())
