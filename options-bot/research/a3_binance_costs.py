import numpy as np, pandas as pd, json, warnings; warnings.filterwarnings("ignore")
pd.set_option("display.width",230); pd.set_option("display.max_columns",30)
FEE=0.00024; FEE_STD=0.0003; EXF=0.00015
for u,cur in [("BTCUSDT","BTC"),("ETHUSDT","ETH")]:
    d=pd.read_pickle(f"data/eoh_{u}.pkl")
    p=pd.DataFrame(json.load(open(f"data/px_{cur}.json")),columns=["t","o","h","l","c"]); p["ts"]=pd.to_datetime(p.t,unit="ms",utc=True); p=p.set_index("ts")
    # Garman-Klass hourly variance
    gk=0.5*np.log(p.h/p.l)**2-(2*np.log(2)-1)*np.log(p.c/p.o)**2
    cc=np.log(p.c).diff()**2
    d=d.merge(p[["c"]].rename(columns={"c":"S"}),left_on="ts",right_index=True,how="left")
    q=d[(d.best_bid_price>0)&(d.best_ask_price>d.best_bid_price)&(d.vega>0)&(d.tte_h>1)].copy()
    q["mid"]=(q.best_bid_price+q.best_ask_price)/2
    q["hs_pct"]=(q.best_ask_price-q.best_bid_price)/2/q.mid*100
    q["hs_vol"]=(q.best_ask_price-q.best_bid_price)/2/q.vega
    q["fee_vol"]=np.minimum(FEE*q.S,0.1*q.mid)/q.vega
    q["fee_pct"]=np.minimum(FEE*q.S,0.1*q.mid)/q.mid*100
    q["ten"]=pd.cut(q.tte_h/24,[0,1,3,10,45,400],labels=["<1d","1-3d","3-10d","10-45d",">45d"])
    q["mny"]=pd.cut(q.delta.abs(),[0.05,0.15,0.4,0.6,0.85],labels=["wing .05-.15","otm .15-.4","atm .4-.6","itm .6-.85"])
    print(f"===== {u}: Binance quoted half-spread & fee, {d.ts.min().date()}..{d.ts.max().date()} (median per bucket)")
    g=q.groupby(["ten","mny"]).agg(hs_vol=("hs_vol","median"),hs_pct=("hs_pct","median"),fee_vol=("fee_vol","median"),fee_pct=("fee_pct","median"),iv=("mark_iv","median"),n=("mid","size"))
    print(g.round(2).to_string())
    # --- ATM IV vs realized to expiry, sampled daily at 09:00 UTC
    rows=[]
    s9=d[(d.hour==9)&(d.mark_iv>0)]
    for (ts,exp),grp in s9.groupby(["ts","exp"]):
        tte=(exp-ts).total_seconds()/3600
        if tte<12 or tte>24*35: continue
        S=grp.S.iloc[0]
        if not np.isfinite(S): continue
        k=grp.assign(dist=(grp.K-S).abs()).sort_values("dist")
        near=k[k.K==k.K.iloc[0]]
        iv=near.mark_iv.mean()
        w=gk[(gk.index>ts)&(gk.index<=exp)]; w2=cc[(cc.index>ts)&(cc.index<=exp)]
        if len(w)<tte-1: continue
        rv=np.sqrt(w.sum()*8760/len(w)); rvcc=np.sqrt(w2.sum()*8760/len(w2))
        rows.append((ts,exp,tte/24,iv,rv,rvcc,ts.day_of_week))
    a=pd.DataFrame(rows,columns=["ts","exp","tte_d","iv","rv","rvcc","dow"])
    a["ratio"]=a.rv**2/a.iv**2; a["ratio_cc"]=a.rvcc**2/a.iv**2
    a["ten"]=pd.cut(a.tte_d,[0,1.05,2.05,3.05,8,15,35],labels=["1d","2d","3d","4-8d","8-15d","15-35d"])
    print("  ATM mark IV vs realized vol to expiry (sampled 09:00 UTC daily):")
    print(a.groupby("ten").agg(iv=("iv","mean"),rv_gk=("rv","mean"),rv_cc=("rvcc","mean"),var_ratio_gk=("ratio","mean"),var_ratio_cc=("ratio_cc","mean"),med_ratio=("ratio_cc","median"),n=("iv","size")).round(3).to_string())
    one=a[a.ten=="1d"]
    print("  1-day expiry by weekday of entry (Mon=0; entry Sat=5 covers Sat09->Sun08, Sun=6 covers Sun->Mon):")
    print(one.groupby("dow").agg(iv=("iv","mean"),rv_cc=("rvcc","mean"),rv_gk=("rv","mean"),var_ratio_cc=("ratio_cc","mean"),var_ratio_gk=("ratio","mean"),n=("iv","size")).round(3).to_string())
    a.to_pickle(f"data/atm_{cur}.pkl")
    # --- static arbitrage at bid/ask: boxes (put-call parity across strikes), per (ts,exp)
    q2=d[(d.best_bid_price>0)&(d.best_ask_price>d.best_bid_price)&(d.tte_h>1)]
    c=q2[q2.cp=="C"].set_index(["ts","exp","K"])[["best_bid_price","best_ask_price","S"]]; pp=q2[q2.cp=="P"].set_index(["ts","exp","K"])[["best_bid_price","best_ask_price"]]
    j=c.join(pp,lsuffix="_c",rsuffix="_p",how="inner").reset_index()
    j["L"]=j.best_ask_price_c-j.best_bid_price_p+j.K      # cost of synthetic long forward (+K)
    j["H"]=j.best_bid_price_c-j.best_ask_price_p+j.K      # proceeds of synthetic short
    j["feeL"]=np.minimum(FEE*j.S,0.1*j.best_ask_price_c)+np.minimum(FEE*j.S,0.1*j.best_bid_price_p)
    j["feeH"]=np.minimum(FEE*j.S,0.1*j.best_bid_price_c)+np.minimum(FEE*j.S,0.1*j.best_ask_price_p)
    res=[]
    for (ts,exp),grp in j.groupby(["ts","exp"]):
        if len(grp)<2: continue
        iL=grp.L.idxmin(); iH=grp.H.idxmax()
        gross=grp.H.max()-grp.L.min()
        net=(grp.H-grp.feeH).max()-(grp.L+grp.feeL).min()-2*EXF*grp.S.iloc[0]
        res.append((ts,exp,gross/grp.S.iloc[0]*1e4,net/grp.S.iloc[0]*1e4,(grp.L.min()-grp.H.max())/grp.S.iloc[0]*1e4))
    r=pd.DataFrame(res,columns=["ts","exp","gross_bp","net_bp","fwd_width_bp"])
    print(f"  BOX arbitrage at touch: snapshots={len(r)}  gross>0: {(r.gross_bp>0).mean():.4f}  net-of-fees>0: {(r.net_bp>0).mean():.4f}  median synthetic-forward bid/ask width {r.fwd_width_bp.median():.1f} bp of spot; p10 {r.fwd_width_bp.quantile(.1):.1f} bp")
    if (r.net_bp>0).any(): print("   net>0 examples (bp of spot): ", r[r.net_bp>0].net_bp.describe().round(1).to_dict())
