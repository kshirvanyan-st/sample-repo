import json, numpy as np, pandas as pd
pd.set_option("display.width",200)
def load(cur):
    d=pd.DataFrame(json.load(open(f"data/dvol_{cur}.json")),columns=["t","o","h","l","c"]).set_index("t")
    p=pd.DataFrame(json.load(open(f"data/px_{cur}.json")),columns=["t","o","h","l","c"]).set_index("t")
    df=pd.DataFrame({"px":p["c"],"dvol":d["c"]/100}).dropna()
    df.index=pd.to_datetime(df.index,unit="ms",utc=True)
    df["r"]=np.log(df.px).diff()
    return df.dropna()
H=24*365
for cur in ["BTC","ETH"]:
    df=load(cur)
    r2=df.r**2
    for days in [7,30]:
        n=days*24
        fwd=r2[::-1].rolling(n).sum()[::-1].shift(-1)  # sum of next n hourly r^2
        rv=np.sqrt(fwd*H/n)
        df[f"rv_f{days}"]=rv
        back=np.sqrt(r2.rolling(n).sum()*H/n); df[f"rv_b{days}"]=back
    df["rv_b1"]=np.sqrt(r2.rolling(24).sum()*H/24)
    df.to_pickle(f"data/{cur}.pkl")
    print("=====",cur, df.index[0], df.index[-1], len(df))
    d=df.dropna()
    # sample once a day at 08:00 UTC
    s=d[d.index.hour==8]
    for days in [30,7]:
        eps=s.dvol/s[f"rv_f{days}"]-1
        vr=(s.dvol**2-s[f"rv_f{days}"]**2)
        print(f"-- horizon {days}d (DVOL is a 30d index; 7d uses it as proxy)")
        print("  mean IV %.1f  mean RV %.1f  mean(IV-RV) %.2f volpts  median %.2f"%(100*s.dvol.mean(),100*s[f"rv_f{days}"].mean(),100*(s.dvol-s[f"rv_f{days}"]).mean(),100*(s.dvol-s[f"rv_f{days}"]).median()))
        print("  eps=IV/RV-1: mean %.3f median %.3f  p10 %.3f p25 %.3f p75 %.3f p90 %.3f  frac>0 %.2f"%(eps.mean(),eps.median(),*eps.quantile([.1,.25,.75,.9]),(eps>0).mean()))
        print("  var ratio RV^2/IV^2: mean %.3f median %.3f max %.2f  p95 %.2f p99 %.2f"%((s[f"rv_f{days}"]**2/s.dvol**2).mean(),(s[f"rv_f{days}"]**2/s.dvol**2).median(),(s[f"rv_f{days}"]**2/s.dvol**2).max(),*(s[f"rv_f{days}"]**2/s.dvol**2).quantile([.95,.99])))
        by=pd.DataFrame({"iv":100*s.dvol,"rv":100*s[f"rv_f{days}"],"eps":eps,"vratio":s[f"rv_f{days}"]**2/s.dvol**2}).groupby(s.index.year).agg(iv=("iv","mean"),rv=("rv","mean"),eps_med=("eps","median"),eps_mean=("eps","mean"),vratio_mean=("vratio","mean"),vratio_max=("vratio","max"),n=("iv","size"))
        print(by.round(3).to_string())
    # hour-of-week seasonality
    hw=df.groupby([df.index.day_of_week,df.index.hour]).r.apply(lambda x:(x**2).mean())
    tot=hw.mean()
    dow=df.groupby(df.index.day_of_week).r.apply(lambda x:(x**2).mean())/tot
    print("  variance by day-of-week (Mon=0) relative to avg:",dow.round(2).tolist())
    hod=df.groupby(df.index.hour).r.apply(lambda x:(x**2).mean())/tot
    print("  variance by hour UTC rel avg:",hod.round(2).tolist())
    # stability of weekend ratio by year
    wk=df.assign(we=df.index.day_of_week>=5).groupby([df.index.year,"we"]).r.apply(lambda x:(x**2).mean()).unstack()
    print("  weekend/weekday hourly variance ratio by year:", (wk[True]/wk[False]).round(2).to_dict())
