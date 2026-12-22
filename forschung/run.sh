python - <<'P'
import sys; sys.path.insert(0,"forschung")
from kompass import *
px=load(); m=Market(px,DEV,True); P=dict(slots=3,entry=.8,exit=.2,bremse=0,erholung=0,notstopp=.25)
a,b="2005-01-03","2014-12-31"; r=simulate(m,a,b,P); s=st(r["eq"]); 
z=[st(simulate(m,a,b,{**P,"p_exit":1/67,"p_entry":.5},rng=np.random.default_rng(i))["eq"]) for i in range(500)]
print("DEV Kompass",fmt(s),"Zufall median",round(np.median([x["pa"] for x in z]),3),"besser als Zufall Rendite",np.mean([x["pa"]<s["pa"] for x in z]),"Sharpe",np.mean([x["sharpe"]<s["sharpe"] for x in z]),"DD median",round(np.median([x["dd"] for x in z]),3))
import yfinance as yf
print(yf.download(["SAP.DE","EUNL.DE","SAP.F","MC.PA"],period="10d",interval="1d",progress=False)["Close"].to_string())
P
