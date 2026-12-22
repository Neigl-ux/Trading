"""Einmalige Prüfung 2015–heute der eingefrorenen Kurzfrist-Regel „Gegenwind“: Marktlücke <= -1,5 %, Lücke 1,5 bis 4 Tagesspannen, 2 Plätze, Verkauf am selben Schluss."""
import sys, warnings; warnings.filterwarnings("ignore"); sys.path.insert(0, "forschung")
from tag import *
A, B = "2015-01-01", "2026-12-21"
px = load(); x = build(px, stocks()); D = x[(x.date >= "2005") & (x.date < "2015")].reset_index(drop=True); x = x[x.date >= A].reset_index(drop=True)
def rule(q, lim=1.5, calm=-.015): return np.where((q.gap <= -lim) & (q.gap > -4) & (q.mgap <= calm), -q.gap * q.atrp, np.nan)
p = rule(x); e, T = sim(x, p, 0, 2, 0, A, B); print("A GEGENWIND", fmt(st(e, T)))
Y = pd.Series([t[2] for t in T], index=pd.DatetimeIndex([t[0] for t in T])); print("A je Jahr (€, Trades)", {y: (round(v.sum()), len(v)) for y, v in Y.groupby(Y.index.year)})
print("A Handelstage", Y.index.nunique(), "Median brutto %.4f" % np.median([t[3] for t in T]), "ohne die 3 besten Trades %+.0f €" % (Y.sum() - Y.nlargest(3).sum()), "ohne 2020 %+.0f €" % Y[Y.index.year != 2020].sum())
for lim in (1, 1.5, 2):
    for K in (1, 2, 3): print("B Familie", lim, K, fmt(st(*sim(x, rule(x, lim), 0, K, 0, A, B))))
print("B Markt <= -0,5 %", fmt(st(*sim(x, rule(x, 1.5, -.005), 0, 2, 0, A, B))))
print("C doppelte Gebühr", fmt(st(*sim(x, p, 0, 2, 0, A, B, fee=16)))); print("C doppelter Spread/Schlupf", fmt(st(*sim(x, p, 0, 2, 0, A, B, side=.002)))); print("C Gebühr 1 €", fmt(st(*sim(x, p, 0, 2, 0, A, B, fee=1))))
print("C Phase 4: 20 % je Position", fmt(st(*sim(x, p, 0, 5, 0, A, B, share=.2))))
for nm, m in (("USA", x.us), ("Europa", ~x.us)): print("D", nm, fmt(st(*sim(x, p, 0, 2, 0, A, B, mask=m))))
z = [st(*sim(x, p, 0, 2, 0, A, B, rng=np.random.default_rng(i)))["pa"] for i in range(200)]; print("E zufällige Aktie am selben Morgen p.a. median %.4f p90 %.4f; Gegenwind besser als %.0f %%" % (np.median(z), np.percentile(z, 90), 100 * np.mean(np.array(z) < st(e, T)["pa"])))
for nm, q in (("2005–2014", D), ("2015–2026", x)):
    s = q[np.isfinite(rule(q))]; dd = s.groupby("date").f0.mean(); print("F alle Signale", nm, "n", len(s), "Tage", len(dd), "Mittel je Tag %.2f %% Median %.2f %% t=%.2f Trefferquote Tage %.2f" % (100 * dd.mean(), 100 * dd.median(), dd.mean() / dd.std() * len(dd) ** .5, (dd > 0).mean()))
E = build(px, "SPY QQQ IWM EFA EEM XLK XLV XLP XLU XLE XLF XLI XLY XLB EWG EWJ".split())
for nm, a, b in (("2005–2014", "2005", "2015"), ("2015–2026", "2015", "2027")):
    s = E[(E.date >= a) & (E.date < b) & (E.mgap <= -.015)]; dd = s.groupby("date").f0.mean(); print("G US-ETFs (kein Überlebensfehler) an Paniktagen", nm, "Tage", len(dd), "Mittel %.2f %% Median %.2f %%" % (100 * dd.mean(), 100 * dd.median()))
g = np.random.default_rng(1); r = Y.groupby(Y.index).sum().to_numpy(); bs = [g.choice(r, len(r)).sum() for _ in range(5000)]; print("H Bootstrap Gewinnsumme 5/50/95 %%: %s, P(Gewinn) %.2f" % (np.percentile(bs, [5, 50, 95]).round(), np.mean(np.array(bs) > 0)))
print("letzte Trades", [(str(pd.Timestamp(t[0]).date()), t[1], round(t[2]), round(100 * t[3], 1)) for t in T[-14:]])
