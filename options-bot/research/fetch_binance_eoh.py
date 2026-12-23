"""Download Binance's public option archive (EOHSummary: hourly per-symbol bid/ask/mark/greeks, 2023-05-18..2023-10-23)
from data.binance.vision and build one table per underlying in data/eoh_<UNDERLYING>.pkl.
The archive is a public S3 bucket; no Binance account or API access is used. Run from this directory."""
import glob, io, os, re, sys, urllib.request, zipfile
import pandas as pd

LIST = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision?delimiter=/&prefix=data/option/daily/EOHSummary/{u}/&max-keys=1000"
os.makedirs("data/eoh", exist_ok=True)
for u in ["BTCUSDT", "ETHUSDT"]:
    xml = urllib.request.urlopen(LIST.format(u=u), timeout=30).read().decode()
    keys = [k for k in re.findall(r"<Key>([^<]+)</Key>", xml) if k.endswith(".zip")]
    for k in keys:
        dst = f"data/eoh/{os.path.basename(k)}"
        if not os.path.exists(dst) or os.path.getsize(dst) == 0:
            urllib.request.urlretrieve(f"https://data.binance.vision/{k}", dst)
    frames = []
    for f in sorted(glob.glob(f"data/eoh/{u}-EOHSummary-*.zip")):
        z = zipfile.ZipFile(f); frames.append(pd.read_csv(z.open(z.namelist()[0])))
    d = pd.concat(frames, ignore_index=True)
    d["ts"] = pd.to_datetime(d.date.astype(str) + " " + d.hour.astype(str).str.zfill(2) + ":00", utc=True)
    parts = d.symbol.str.split("-", expand=True)
    d["exp"] = pd.to_datetime("20" + parts[1] + " 08:00", format="%Y%m%d %H:%M", utc=True)
    d["K"] = parts[2].astype(float); d["cp"] = parts[3]
    d["tte_h"] = (d.exp - d.ts).dt.total_seconds() / 3600
    for c in ["best_bid_price", "best_ask_price", "mark_price", "mark_iv", "delta", "gamma", "vega", "best_buy_iv", "best_sell_iv", "best_bid_qty", "best_ask_qty", "volume_contracts"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d.to_pickle(f"data/eoh_{u}.pkl")
    print(u, len(keys), "files", len(d), "rows", d.ts.min(), d.ts.max(), file=sys.stderr)
