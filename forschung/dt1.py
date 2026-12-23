import dataclasses, warnings, pickle, os, time; warnings.filterwarnings("ignore")
import pandas as pd, numpy as np
from tradingagent.daytrading import config, quellen, rueckblick as R
cfg=config.load()
if os.path.exists("dt.pkl"): K,eur=pickle.load(open("dt.pkl","rb"))
else:
    W=cfg.werte; y=quellen.yahoo([w.symbol for w in W.values() if w.quelle=="yahoo"]+["EURUSD=X"]); eur={"EUR":1.0,"USD":1/float(y["EURUSD=X"].close.iloc[-1])}
    K={v:y[w.symbol] for v,w in W.items() if w.quelle=="yahoo" and w.symbol in y}
    mon=[str(p) for p in pd.period_range("2025-01","2026-11",freq="M")]
    for v,w in W.items():
        if w.quelle=="binance":
            a=quellen.binance_archiv(w.symbol,mon); n=quellen.binance(w.symbol,"5m",a.index[-1]); K[v]=pd.concat([a,n]).loc[lambda d:~d.index.duplicated()]
    pickle.dump((K,eur),open("dt.pkl","wb"))
print({v:(len(d),str(d.index[0])[:10],str(d.index[-1])[:16]) for v,d in K.items()}, eur, "fehlt",set(cfg.werte)-set(K))
pd.set_option("display.width",220,"display.max_columns",30,"display.max_rows",200)
def tab(x,by):
    return pd.DataFrame({k:{a:b for a,b in R.kennwerte(g).items() if a in("trades","tage","erwartung_r","brutto_r","trefferquote","profit_factor","t_wert","zufall_r")} for k,g in x.groupby(by)}).T.round(3)
for m in (5,15):
    t=time.time(); x=R.einzeln(K,cfg,m,zufall=3); z=x[x.status=="geschlossen"].copy(); z["test"]=R.teilen(z,.4); print("=== Grundkerze",m,"min, Sek",round(time.time()-t),x.status.value_counts().to_dict())
    print("ALLE Kandidaten (ohne Filter)"); print(tab(z,["klasse","setup"])); print(tab(z,["klasse","setup","test"]))
    z["sb"]=pd.cut(z.score,[0,54,59,64,69,74,79,84,100]); print("Punktzahl"); print(tab(z,"sb"))
    z["cb"]=pd.cut(z.crv,[-9,.5,1,1.3,1.5,1.7,2]); print(tab(z,["klasse","cb"]))
    q=z[(z.score>=70)&(z.crv>=1.5)]; print("MIT Filter"); 
    if len(q): print(tab(q,["klasse","setup"])); print(R.konto(x,K,cfg,eur))
