import requests, time, datetime as dt, json, yfinance as yf, pandas as pd
now=lambda: pd.Timestamp.now(tz="UTC")
H={"User-Agent":"Mozilla/5.0"}
for u in ["https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=5m&limit=2","https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=5m&limit=2","https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/5m/BTCUSDT-5m-2026-11.zip","https://nfs.faireconomy.media/ff_calendar_thisweek.json","https://nfs.faireconomy.media/ff_calendar_nextweek.json"]:
    try:
        r=requests.get(u,headers=H,timeout=20); print(u[:70],r.status_code,len(r.content),r.content[:400] if "zip" not in u else "")
        if "thisweek" in u and r.ok: print("Termine High:",[ (x["date"],x["country"],x["title"]) for x in r.json() if x["impact"]=="High"], {x["impact"] for x in r.json()})
    except Exception as e: print(u,e)
S="ES=F NQ=F YM=F RTY=F GC=F SI=F CL=F NG=F FDAX=F ^GDAXI ^GSPC ^NDX ^VIX EURUSD=X BTC-USD AAPL SAP.DE RHM.DE ZN=F DX-Y.NYB".split()
for iv,p in (("1m","5d"),("5m","60d")):
    raw=yf.download(S,period=p,interval=iv,group_by="ticker",threads=True,progress=False,prepost=False); t=now()
    for s in S:
        try: d=raw[s].dropna(subset=["Close"])
        except KeyError: print(s,"fehlt"); continue
        if len(d)==0: print(iv,s,"leer"); continue
        print(iv,s,len(d),"von",d.index[0],"bis",d.index[-1],"Alter Min",round((t-d.index[-1].tz_convert('UTC')).total_seconds()/60,1),"Volumen",float(d.Volume.sum()),"0-Vol",round(float((d.Volume==0).mean()),2))
