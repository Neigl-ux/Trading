"""Forschung: eigene Kurzfrist-Strategie „Gegenwind“ (Phase 6, Daytrading). Auswahl NUR 2008–2014, Prüfung 2015–heute einmalig.

Ein Lernmodell schätzt jeden Morgen je Aktie, wie viel sie von der Eröffnung bis zum Ausstieg zulegt. Eigene Eingangsgröße
ist der „Eigenschock“: Eröffnungslücke und Vortagesbewegung abzüglich des Marktes, gemessen in Tagesspannen des Werts.
Gehandelt wird nur, wenn die Schätzung die tatsächlichen Kosten der Order übersteigt.
"""
import sys, json, math, itertools
import numpy as np, pandas as pd
from joblib import Parallel, delayed
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
CAP, FEE, SIDE = 5000.0, 8.0, 0.001            # 8 € je Order; Spread und Schlupf zusammen 0,1 % je Seite
HOR = (0, 1, 3, 5)                             # Ausstieg am Schluss desselben Tages, nach 1, 3 oder 5 Handelstagen
FEAT = ["gap", "own", "r1", "r5", "r20", "rsi2", "ema", "atrp", "volr", "mgap", "mr1", "mr5", "mvol", "wd"]

def build(px, syms):
    parts = []
    for grp in (lambda s: "." not in s, lambda s: "." in s):   # USA und Europa getrennt: verschiedene Eröffnungszeiten
        S = [s for s in syms if grp(s) and s in px["close"]]
        if not S: continue
        o, h, l, c, v = (px[k][S] for k in ("open", "high", "low", "close", "volume"))
        ok = (o > 0) & (h >= l) & (h >= c * .999) & (l <= c * 1.001) & (h >= o * .999) & (l <= o * 1.001) & (v > 0)
        o, h, l, c, v = (x.where(ok) for x in (o, h, l, c, v))
        rows = ok.mean(axis=1) > .3; o, h, l, c, v = (x[rows] for x in (o, h, l, c, v))
        p = c.shift(1); r = c / p - 1
        tr = np.maximum(h - l, np.maximum((h - p).abs(), (l - p).abs()))
        atr = tr.ewm(alpha=1 / 14, min_periods=14).mean().shift(1) / p
        gap = o / p - 1; bad = (gap.abs() > .35) | (atr <= .003) | (atr > .15); mg = gap.median(axis=1); mr = r.median(axis=1).shift(1)
        d = r; up = d.clip(lower=0).ewm(alpha=.5).mean(); dn = (-d.clip(upper=0)).ewm(alpha=.5).mean()
        f = {"gap": gap / atr, "own": gap.sub(mg, axis=0) / atr + r.shift(1).sub(mr, axis=0) / atr, "r1": r.shift(1) / atr,
             "r5": (p / c.shift(6) - 1) / atr, "r20": (p / c.shift(21) - 1) / atr, "rsi2": (up / (up + dn)).shift(1),
             "ema": (p / c.ewm(span=200, min_periods=120).mean().shift(1) - 1) / atr, "atrp": atr, "volr": (v / v.rolling(20).mean()).shift(1)}
        one = pd.DataFrame(1.0, index=c.index, columns=S)
        for k, x in {"mgap": mg, "mr1": mr, "mr5": r.median(axis=1).rolling(5).sum().shift(1), "mvol": r.median(axis=1).rolling(20).std().shift(1), "wd": pd.Series(c.index.dayofweek, index=c.index)}.items(): f[k] = one.mul(x, axis=0)
        f["turn"] = (c * v).rolling(20).median().shift(1)
        f["o"], f["low"] = o, l / o - 1
        for k in HOR: f[f"f{k}"] = c.shift(-k) / o - 1; f[f"m{k}"] = l[::-1].rolling(k + 1).min()[::-1] / o - 1
        x = pd.concat({k: a.where(~bad).stack() for k, a in f.items()}, axis=1).dropna(subset=FEAT + ["f0"])
        x["us"] = S[0].count(".") == 0; parts.append(x)
    x = pd.concat(parts).rename_axis(["date", "sym"]).reset_index()
    return x[x.turn > 2e6].sort_values(["date", "sym"]).reset_index(drop=True)

def fit_year(x, y, kind, h, seed=0):
    d = x.date; tr = x[(d >= f"{y-6}-01-01") & (d < pd.Timestamp(f"{y}-01-01") - pd.Timedelta(days=14))].dropna(subset=[f"f{h}"])
    te = x[(d >= f"{y}-01-01") & (d < f"{y+1}-01-01")]
    # Ziel: Überrendite gegenüber dem Tagesmedian wird NICHT genutzt – es zählt die echte Rendite, gekappt gegen Ausreißer
    t = tr[f"f{h}"].clip(-.1, .1)
    if kind == "baum": m = HistGradientBoostingRegressor(max_iter=150, learning_rate=.04, max_leaf_nodes=8, min_samples_leaf=800, l2_regularization=50, random_state=seed, early_stopping=False)
    else: m = Ridge(alpha=1000)
    A = lambda z: z[FEAT].clip(-12, 12).to_numpy(float)
    mu, sd = A(tr).mean(0), A(tr).std(0) + 1e-9
    B = (lambda z: np.c_[(A(z) - mu) / sd, np.minimum(A(z)[:, :2] + 1, 0), np.maximum(A(z)[:, :2] - 1, 0)]) if kind == "linear" else A
    m.fit(B(tr), t); return te.index.to_numpy(), m.predict(B(te))

def predict(x, years, kind, h):
    p = np.full(len(x), np.nan)
    for i, v in Parallel(-1, prefer="threads")(delayed(fit_year)(x, y, kind, h) for y in years): p[i] = v
    return p

def sim(x, p, h, K, thr, a, b, fee=FEE, side=SIDE, share=None, rng=None, stop=3.0, mask=None):
    """Tag für Tag; K Plätze; Kauf zur Eröffnung, Verkauf am Schluss h Handelstage später oder am Stop (3 Tagesspannen)."""
    s = (x.date >= a) & (x.date <= b) & np.isfinite(p) & x[f"f{h}"].notna()
    if mask is not None: s &= mask
    q = x.loc[s, ["date", "sym", "atrp", f"f{h}", f"m{h}"]].assign(p=p[s]); cal = np.sort(x.date[(x.date >= a) & (x.date <= b)].unique())
    eq, open_, E, T = CAP, [], [], []; g = {k: v for k, v in q[q.p > thr].groupby("date")}; allg = {k: v for k, v in q.groupby("date")} if rng is not None else None
    sz = share or 1 / K
    for i, d in enumerate(cal):
        if d in g and len(open_) < K and eq > 500:
            c = g[d].sort_values("p", ascending=False)
            for z in c.itertuples(index=False):
                if len(open_) >= K: break
                amt = eq * sz
                if z.p <= 2 * fee / amt + 2 * side + thr or any(o[1] == z.sym for o in open_): continue   # Kostenbremse
                if rng is not None: z = allg[d].iloc[rng.integers(len(allg[d]))]
                f, mn, at = getattr(z, f"f{h}"), getattr(z, f"m{h}"), z.atrp
                ret = -stop * at - .002 if mn <= -stop * at else f
                open_.append((i + h, z.sym, amt, ret, d))
        for o in [o for o in open_ if o[0] <= i]:
            pnl = o[2] * (o[3] - 2 * side) - 2 * fee; eq += pnl; T.append((o[4], o[1], pnl, o[3])); open_.remove(o)
        E.append(eq)
    return pd.Series(E, index=pd.DatetimeIndex(cal)), T

def st(e, T):
    y = (e.index[-1] - e.index[0]).days / 365.25; r = e.pct_change().dropna(); n = [t[2] for t in T]; w = sum(v for v in n if v > 0); l = -sum(v for v in n if v <= 0)
    return dict(pa=(max(e.iloc[-1], 1) / CAP) ** (1 / y) - 1, end=e.iloc[-1], dd=(e / e.cummax() - 1).min(), sharpe=r.mean() / (r.std() + 1e-12) * 252 ** .5, n=len(n), hit=np.mean([v > 0 for v in n]) if n else 0, brutto=np.mean([t[3] for t in T]) if T else 0, pf=w / l if l else 0)
fmt = lambda s: " ".join(f"{k}={v:.4f}" if abs(v) < 20 else f"{k}={v:.0f}" for k, v in s.items())

def load(path="ohlc.parquet"):
    x = pd.read_parquet(path); x["date"] = pd.to_datetime(x["date"]); x = x.drop_duplicates(["date", "sym"])
    return {k: x.pivot(index="date", columns="sym", values=k).sort_index() for k in ("open", "high", "low", "close", "volume")}
def stocks():
    sys.path.insert(0, "src"); from tradingagent.strategy_test import universe
    return [s for s, m in universe().items() if m["kind"] == "aktie"]

if __name__ == "__main__":
    px = load(); x = build(px, stocks()); x = x[x.date < "2015-01-01"].reset_index(drop=True)   # Prüfjahre bleiben zu
    print("Zeilen", len(x), "Werte", x.sym.nunique(), "| Kosten bei 5.000 €: %.2f %%, bei 1.667 €: %.2f %%, bei 1.000 €: %.2f %%" % tuple(100 * (16 / a + 2 * SIDE) for a in (5000, 1667, 1000)))
    y = x[x.date >= "2008"]
    for c in ("own", "gap"):
        for lo, hi in ((-99, -4), (-4, -2), (-2, -1), (-1, 1), (1, 2), (2, 4), (4, 99)):
            z = y[(y[c] > lo) & (y[c] <= hi)]; print(f"{c} {lo}..{hi} n={len(z)}", " ".join(f"h{h}: {100*z[f'f{h}'].mean():+.2f}/{100*z[f'f{h}'].median():+.2f}" for h in HOR))
    R = []
    for kind, h in itertools.product(("linear", "baum"), HOR):
        p = predict(x, range(2008, 2015), kind, h)
        ok = np.isfinite(p) & x[f"f{h}"].notna(); print(kind, h, "Korrelation Prognose/Ergebnis %.4f" % np.corrcoef(p[ok], x.loc[ok, f"f{h}"].clip(-.1, .1))[0, 1])
        for K, thr in itertools.product((1, 2, 3), (0, .0025, .005)):
            e, T = sim(x, p, h, K, thr, "2008-01-01", "2014-12-20"); s = st(e, T); R.append((dict(kind=kind, h=h, K=K, thr=thr), s)); print(R[-1][0], fmt(s))
