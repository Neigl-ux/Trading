"""Welche Haltedauer bis 5 Minuten ist sinnvoll? Krypto: Sekundenkurse (Binance-Archiv). Aktien/Futures: Minutenkurse (Yahoo, 30 Tage)."""
import io, zipfile, requests, numpy as np, pandas as pd, warnings, time, sys; warnings.filterwarnings("ignore")
from numba import njit
pd.set_option("display.width",230,"display.max_columns",40,"display.max_rows",400)
COL=["t","o","h","l","c","v","te","q","n","b","bq","x"]
def lade(s,m):
    r=requests.get(f"https://data.binance.vision/data/spot/monthly/klines/{s}/1s/{s}-1s-{m}.zip",timeout=300)
    if r.status_code!=200: print(s,m,r.status_code); return None
    with zipfile.ZipFile(io.BytesIO(r.content)) as z: d=pd.read_csv(z.open(z.namelist()[0]),header=None,names=COL,usecols=["t","c","v","b"])
    t=d.t.to_numpy(); t=np.where(t>1e14,t//1_000_000,t//1000); full=np.arange(t[0],t[-1]+1); i=np.searchsorted(t,full,side="right")-1; ex=t[i]==full
    return full,d.c.to_numpy()[i],np.where(ex,d.v.to_numpy()[i],0),np.where(ex,d.b.to_numpy()[i],0)
@njit
def lauf(lc,z,ok,H,D,Z,tag,nt):
    s=np.zeros(nt); n=np.zeros(nt); s2=0.; w=0; i=0; N=len(lc)
    while i<N-H-D:
        if ok[i] and abs(z[i])>=Z:
            g=(lc[i+D+H]-lc[i+D])*(1 if z[i]>0 else -1); s[tag[i]]+=g; n[tag[i]]+=1; w+=g>0; i+=D+H
        else: i+=1
    return s,n,w
def stat(s,n,w):
    N=n.sum()
    if N<30: return None
    m=s.sum()/N; se=np.sqrt(((s-n*m)**2).sum())/N; return dict(n=int(N),bps=m*1e4,t=m/se if se>0 else 0,treffer=w/N)
def familie(lc,v,b,sig,tag,W,HS,ZS,DS,name,einheit):
    rows=[]; cv=np.r_[0,np.cumsum(v)]; cb=np.r_[0,np.cumsum(b)] if b is not None else None; nt=tag.max()+1
    for w in W:
        r=np.zeros(len(lc)); r[w:]=lc[w:]-lc[:-w]; z=np.where(sig>0,r/(sig*np.sqrt(w)),0); V=np.zeros(len(lc)); V[w-1:]=cv[w:]-cv[:-w]
        fl={"ohne":np.isfinite(z)}
        if cb is not None:
            B=np.zeros(len(lc)); B[w-1:]=cb[w:]-cb[:-w]; im=np.where(V>0,(2*B-V)/np.where(V>0,V,1),0); fl["fluss"]=(im*np.sign(z)>0.5); fl["gegen"]=(im*np.sign(z)<0)
        for f,ok in fl.items():
            for Z in ZS:
                for H in HS:
                    for D in DS:
                        x=stat(*lauf(lc,z,ok,H,D,Z,tag,nt))
                        if x: rows.append(dict(wert=name,rueck=w,halten=H,warte=D,Z=Z,filter=f,**x))
    return pd.DataFrame(rows)
def bewegung(lc,HS):
    out={}
    for H in HS:
        d=np.abs(lc[H:]-lc[:-H])[::max(1,H//2)]*1e4; out[H]=dict(mittel=d.mean(),p90=np.quantile(d,.9),ueber10=(d>10).mean(),ueber20=(d>20).mean(),ueber44=(d>44).mean())
    return pd.DataFrame(out).T.round(3)
S=["BTCUSDT","ETHUSDT","SOLUSDT","XRPUSDT"]; HS=[1,5,15,30,60,120,300]; dev=[]; tst=[]
if "krypto" in sys.argv:
    for s in S:
        for m,ziel in (("2026-08",dev),("2026-09",dev),("2026-10",dev),("2026-11",tst)):
            t0=time.time(); x=lade(s,m)
            if x is None: continue
            t,c,v,b=x; lc=np.log(c); r=np.diff(lc,prepend=lc[0]); c2=np.cumsum(r*r); sig=np.zeros(len(lc)); sig[3600:]=np.sqrt((c2[3600:]-c2[:-3600])/3600); sig=np.maximum(sig,1e-6)
            tag=((t-t[0])//86400).astype(np.int64)
            if m=="2026-11": print(s,"Bewegung in bps (1 bp = 0,01 %)"); print(bewegung(lc,HS+[600,900,1800,3600]).to_string())
            f=familie(lc,v,b,sig,tag,[5,15,30,60,300],HS,[2,4,6,8],[1,30],s,"s"); f["m"]=m; ziel.append(f); print(s,m,len(lc),round(time.time()-t0),flush=True)
    d=pd.concat(dev); q=pd.concat(tst); K=["rueck","halten","warte","Z","filter"]
    a=lambda x: x.groupby(K).apply(lambda g: pd.Series(dict(n=g.n.sum(),bps=(g.bps*g.n).sum()/g.n.sum(),tmin=g.t.abs().min()*np.sign(g.bps.iloc[0]),pos=(g.bps>0).mean(),treffer=(g.treffer*g.n).sum()/g.n.sum())))
    A,B=a(d),a(q); A=A[A.n>=200]; j=A.join(B,rsuffix="_test")
    print("Beste Fortsetzung je Haltedauer (Entwicklung Aug–Okt, daneben Test Nov), brutto in bps")
    for D in (1,30):
        print("Einstieg",D,"s nach dem Signal")
        x=j.reset_index(); x=x[x.warte==D]
        print(x.loc[x.groupby("halten").bps.idxmax()].round(2).to_string()); print("Beste Umkehr"); print(x.loc[x.groupby("halten").bps.idxmin()].round(2).to_string())
    print("Zeilen mit |bps|>20:",(A.bps.abs()>20).sum(),"von",len(A)); print(j[(j.bps.abs()>15)].round(2).to_string()[:6000])
else:
    import yfinance as yf
    from tradingagent.daytrading import config
    cfg=config.load(); W={w.symbol:w for w in cfg.werte.values() if w.quelle=="yahoo"}; T=pd.Timestamp.now(tz="UTC").normalize(); teile={s:[] for s in W}
    for k in range(4):
        e=T+pd.Timedelta(days=1)-pd.Timedelta(days=7*k); st=max(e-pd.Timedelta(days=7),T-pd.Timedelta(days=28))
        raw=yf.download(list(W),start=st.strftime("%Y-%m-%d"),end=e.strftime("%Y-%m-%d"),interval="1m",group_by="ticker",threads=2,progress=False)
        for s in W:
            try: teile[s].append(raw[s].dropna(subset=["Close"]))
            except KeyError: pass
        time.sleep(3)
    alle=[]; bew={}
    for s,w in W.items():
        if not teile[s]: continue
        d=pd.concat(teile[s]).sort_index(); d=d[~d.index.duplicated()]; tz=d.index.tz_convert("America/New_York" if w.sitzung!="xetra" else "Europe/Berlin")
        if w.sitzung=="futures": d=d[(tz.hour>=3)&(tz.hour<16)]; tz=d.index.tz_convert("America/New_York")
        if len(d)<1500: print(s,len(d)); continue
        # je Tag getrennt: Lücken über Nacht nicht handeln
        lc=np.log(d.Close.to_numpy(float)); tg=pd.factorize(tz.strftime("%Y%m%d"))[0]; r=np.diff(lc,prepend=lc[0]); r[np.r_[True,tg[1:]!=tg[:-1]]]=0; lc=np.cumsum(r)
        sig=pd.Series(r).rolling(120,min_periods=60).std().shift().fillna(0).to_numpy(); v=d.Volume.to_numpy(float)
        bew.setdefault(w.klasse,[]).append(bewegung(lc,[1,2,3,5,10,15,30,60]))
        f=familie(lc,v,None,sig,tg.astype(np.int64),[1,2,3,5,10,15],[1,2,3,5],[1,2,3,4,5],[0,1],s,"m"); f["klasse"]=w.klasse; alle.append(f)
    for k,x in bew.items(): print(k,"Bewegung in bps je Haltedauer in Minuten"); print((sum(x)/len(x)).round(3).to_string())
    A=pd.concat(alle); K=["klasse","rueck","halten","warte","Z"]; g=A.groupby(K).apply(lambda g: pd.Series(dict(n=g.n.sum(),bps=(g.bps*g.n).sum()/g.n.sum(),werte=len(g),pos=(g.bps>0).mean()))).reset_index(); g=g[g.n>=150]
    for w in (0,1):
        x=g[g.warte==w]; print("Einstieg",w,"Min nach Signal: beste Fortsetzung / Umkehr, brutto bps"); print(x.loc[x.groupby(["klasse","halten"]).bps.idxmax()].round(2).to_string()); print(x.loc[x.groupby(["klasse","halten"]).bps.idxmin()].round(2).to_string())
