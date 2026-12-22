"""Einmalige Prüfung der eingefrorenen Regeln (Auswahl aus 2005–2014) auf 2015–heute, mit Gegenproben."""
import sys; sys.path.insert(0, "forschung"); sys.path.insert(0, "src")
from kompass import *
P = dict(slots=3, entry=0.8, exit=0.2, bremse=0, erholung=0, notstopp=0.25)
A, B = "2015-01-02", "2026-12-17"
px = load(sys.argv[1] if len(sys.argv) > 1 else "ohlc.parquet"); m = Market(px, TEST, False)
r = simulate(m, A, B, P); s = st(r["eq"], r["trades"], r["fees"])
w = hold(px, "EUNL.DE", A, B); sw = st(w)
print("A KOMPASS", fmt(s)); print("A MSCI WORLD", fmt(sw)); print("A NASDAQ", fmt(st(hold(px, "EXXT.DE", A, B)))); print("A SP500", fmt(st(hold(px, "SXR8.DE", A, B))))
yr = lambda e: (pd.concat([pd.Series([CAP], index=[pd.Timestamp("2014-12-31")]), e]).resample("YE").last().pct_change().dropna())
print("A Jahre", {k.year: (round(a, 3), round(b, 3)) for (k, a), b in zip(yr(r["eq"]).items(), yr(w))})
for l in r["log"]: print("A Order", *l)
al = [st(simulate(m, A, B, p)["eq"])["pa"] for p in GRID]
print("B alle 24 Varianten p.a.: min %.3f median %.3f max %.3f" % (min(al), np.median(al), max(al)))
print("C doppelte Gebühr", fmt(st(simulate(m, A, B, P, fee=16)["eq"]))); print("C 5 Tage später", fmt(st(simulate(m, A, B, P, delay=5)["eq"])))
for x in m.syms: print("D ohne", x, fmt(st(simulate(m, A, B, P, drop=(x,))["eq"])))
print("D nur Aktien-ETFs ohne Nasdaq und Gold", fmt(st(simulate(m, A, B, P, drop=("EXXT.DE", "4GLD.DE"))["eq"])))
# E Zufall mit gleicher Haltedauer
hd = []; op = {}
for d, a, sy, *_ in r["log"]:
    if a == "Kauf": op[sy] = pd.Timestamp(d)
    else: hd.append((pd.Timestamp(d) - op.pop(sy)).days / 7)
hd += [(pd.Timestamp(B) - v).days / 7 for v in op.values()]
q = {**P, "p_exit": 1 / np.mean(hd), "p_entry": 0.5}
z = [st(simulate(m, A, B, q, rng=np.random.default_rng(i))["eq"]) for i in range(500)]
zp, zs = np.array([x["pa"] for x in z]), np.array([x["sharpe"] for x in z])
print("E Haltedauer Wochen %.0f; Zufall p.a. median %.3f p90 %.3f; besser als Zufall: Rendite %.0f %%, Sharpe %.0f %%, Rückgang median %.3f" % (np.mean(hd), np.median(zp), np.percentile(zp, 90), 100 * (zp < s["pa"]).mean(), 100 * (zs < s["sharpe"]).mean(), np.median([x["dd"] for x in z])))
# F Startzeitpunkte: jeder Quartalsanfang, 1/3/5 Jahre
for yrs in (1, 3, 5):
    k, g = [], []
    for a in pd.date_range("2015-01-01", pd.Timestamp(B) - pd.DateOffset(years=yrs), freq="QS"):
        b = a + pd.DateOffset(years=yrs); k.append(simulate(m, a, b, P)["eq"].iloc[-1] / CAP - 1); g.append(hold(px, "EUNL.DE", a, b).iloc[-1] / CAP - 1)
    k, g = np.array(k), np.array(g)
    print(f"F {yrs} Jahre: {len(k)} Starts, Gewinn in {100*(k>0).mean():.0f} %, schlechtester {k.min():.3f}, median {np.median(k):.3f}; MSCI Gewinn {100*(g>0).mean():.0f} %, schlechtester {g.min():.3f}, median {np.median(g):.3f}; Kompass besser {100*(k>g).mean():.0f} %")
# G Block-Bootstrap
j = pd.concat([r["eq"], w], axis=1).ffill().dropna().pct_change().dropna().to_numpy(); rg = np.random.default_rng(1); n = len(j); L = 60; res = []
for _ in range(3000):
    i = np.concatenate([np.arange(a, a + L) % n for a in rg.integers(0, n, n // L + 1)])[:n]
    res.append((1 + j[i]).prod(0) ** (252 / n) - 1)
res = np.array(res); print("G Bootstrap p.a. 5%%/50%%/95%%: %s; P(Gewinn) %.3f; P(besser als MSCI) %.2f" % (np.percentile(res[:, 0], [5, 50, 95]).round(3), (res[:, 0] > 0).mean(), (res[:, 0] > res[:, 1]).mean()))
# H Phase-4-Regeln unverändert
from tradingagent import strategy_test as T
from tradingagent.risk import RiskConfig, RiskManager
from dataclasses import replace
fr = {x: pd.DataFrame({k: px[k][x] for k in ("open", "high", "low", "close")}).dropna().loc["2013":].assign(volume=1.0) for x in m.syms}
pn = T.build_panel(fr, {x: {"kind": "etf", "name": x} for x in m.syms})
V = m.vote.reindex(pn.dates).ffill()[pn.ids].to_numpy(); PW = m.power.reindex(pn.dates).ffill()[pn.ids].to_numpy()
s0, e0 = pn.dates.searchsorted(pd.Timestamp(A)), len(pn.dates)
for nm, cfg in (("H Phase 4 unverändert", {}), ("H Stop 6xATR, 3 Plätze à 33 %, 3 % Risiko", dict(stop_atr=6.0, max_positions=3, max_pos_pct=33.0, risk_pct=3.0)), ("H Stop 10xATR, 3 Plätze à 33 %, 5 % Risiko", dict(stop_atr=10.0, max_positions=3, max_pos_pct=33.0, risk_pct=5.0))):
    rm = RiskManager(replace(RiskConfig.load(), **cfg)); q = T.simulate(pn, V >= .8, V <= .2, s0, e0, rm=rm, rank=PW)
    print(nm, fmt(T.stats(q["equity"], CAP, q["trades"]) | {"sortino": 0, "calmar": 0, "profit_factor": 0, "mittel_gewinn": 0, "mittel_verlust": 0, "trefferquote": 0}), "fees", round(q["fees"]), q["kills"])
# I Jahrtausendkrise (andere ETFs, in USD, nur Stresstest)
try:
    U = {"risk": ["QQQ", "SPY", "EWG", "EWJ"], "other": ["IEF"], "core": "SPY"}; u = Market(px, U, False)
    for a, b in (("2000-03-20", "2002-12-31"), ("2000-03-20", "2004-12-31")): print("I", a, b, fmt(st(simulate(u, a, b, P)["eq"])), "| SPY", fmt(st(hold(px, "SPY", a, b))))
except Exception as x: print("I Fehler", x)
# J Woher kommt die Trennschärfe der Phase-6-Modelle? Nur die Schwankungsbreite (ATR %) als „Modell“
from sklearn.metrics import roc_auc_score
Y, S1, U1, DT = [], [], [], []
for x in T.universe():
    if x not in px["close"]: continue
    f = pd.DataFrame({k: px[k][x] for k in ("open", "high", "low", "close")}).dropna()
    if len(f) < 300: continue
    pc = f.close.shift(); tr = pd.concat([f.high - f.low, (f.high - pc).abs(), (f.low - pc).abs()], axis=1).max(axis=1)
    a = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean() / f.close; fw = f.close.shift(-5) / f.open.shift(-1) - 1
    g = pd.DataFrame({"a": a, "f": fw}).loc["2016":].dropna(); Y.append(g.f >= .02); S1.append(g.a); U1.append(g.f <= -.02)
Y, S1, U1 = pd.concat(Y), pd.concat(S1), pd.concat(U1)
print("J AUC nur ATR%%: Anstieg >= 2 %%: %.3f | Rückgang >= 2 %%: %.3f (n=%d)" % (roc_auc_score(Y, S1), roc_auc_score(U1, S1), len(Y)))
