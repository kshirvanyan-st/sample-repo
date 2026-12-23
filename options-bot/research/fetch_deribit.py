import os; os.makedirs("data", exist_ok=True)
import json, time, urllib.request, sys, os
BASE="https://www.deribit.com/api/v2/public/"
def get(method, **params):
    q="&".join(f"{k}={v}" for k,v in params.items())
    url=f"{BASE}{method}?{q}"
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent":"research-client"}), timeout=30) as r:
                return json.load(r)["result"]
        except Exception as e:
            time.sleep(1.5*(attempt+1)); err=e
    raise err
def dvol(cur, start_ms, end_ms):
    out=[]; end=end_ms
    while True:
        r=get("get_volatility_index_data", currency=cur, start_timestamp=start_ms, end_timestamp=end, resolution=3600)
        d=r["data"]
        if not d: break
        out=d+out
        cont=r.get("continuation")
        if not cont or cont<=start_ms: break
        end=cont
        time.sleep(0.12)
    # dedupe
    seen={}; 
    for row in out: seen[row[0]]=row
    return [seen[k] for k in sorted(seen)]
def chart(inst, start_ms, end_ms, res="60"):
    out={}
    step=5000*3600*1000  # 5000 hourly bars per call
    s=start_ms
    while s<end_ms:
        e=min(s+step,end_ms)
        r=get("get_tradingview_chart_data", instrument_name=inst, start_timestamp=s, end_timestamp=e, resolution=res)
        for t,o,h,l,c in zip(r.get("ticks",[]),r.get("open",[]),r.get("high",[]),r.get("low",[]),r.get("close",[])):
            out[t]=[t,o,h,l,c]
        s=e; time.sleep(0.12)
    return [out[k] for k in sorted(out)]
if __name__=="__main__":
    now=int(time.time()*1000)
    start=int(time.mktime((2021,3,24,0,0,0,0,0,0))*1000)
    for cur in ["BTC","ETH"]:
        d=dvol(cur,start,now); json.dump(d,open(f"data/dvol_{cur}.json","w")); print(cur,"dvol",len(d),d[0][0],d[-1][0],flush=True)
        c=chart(f"{cur}-PERPETUAL",start,now); json.dump(c,open(f"data/px_{cur}.json","w")); print(cur,"px",len(c),c[0][0],c[-1][0],flush=True)
