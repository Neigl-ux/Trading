"""Entwicklung 2005–2014: einfache Regel „Gegenwind“ (Kauf nach Tiefstart, Verkauf am selben Abend) gegen das Lernmodell."""
import sys, warnings; warnings.filterwarnings("ignore"); sys.path.insert(0, "forschung")
from tag import *
px = load(); S = stocks(); x = build(px, S); x = x[(x.date >= "2005") & (x.date < "2015-01-01")].reset_index(drop=True)
z = x[(x.gap <= -1) & (x.gap > -4)]
for nm, m in (("USA", z.us), ("Europa", ~z.us)): print(nm, len(z[m]), "Mittel/Median h0 %.2f/%.2f" % (100 * z[m].f0.mean(), 100 * z[m].f0.median()))
g = z.groupby(z.date.dt.year); print("je Jahr n, Mittel h0 %, Median %:", {k: (len(v), round(100 * v.f0.mean(), 2), round(100 * v.f0.median(), 2)) for k, v in g})
print("je Handelstag gemittelt (Tage mit Signal %d): %.2f %%" % (z.date.nunique(), 100 * z.groupby("date").f0.mean().mean()))
for nm, m in (("Markt ruhig (Marktlücke > -0,5 %)", z.mgap > -.005), ("Markt fällt (<= -0,5 %)", z.mgap <= -.005), ("Markt <= -1,5 %", z.mgap <= -.015)): print(nm, len(z[m]), "h0 %.2f/%.2f" % (100 * z[m].f0.mean(), 100 * z[m].f0.median()))
E = build(px, "SPY QQQ IWM EFA EEM XLK XLV XLP XLU XLE XLF XLI XLY XLB EWG EWJ".split()); E = E[(E.date >= "2005") & (E.date < "2015-01-01")]
for lo, hi in ((-9, -1), (-1, -.5), (-.5, .5), (.5, 9)): q = E[(E.gap > lo) & (E.gap <= hi)]; print("ETFs ohne Überlebensfehler: Lücke", lo, hi, len(q), "h0 %.2f/%.2f" % (100 * q.f0.mean(), 100 * q.f0.median()))
def rule(q, lim, calm=None):   # „Prognose“ = Tiefe der Lücke in % – nur zum Sortieren; Kostenbremse bleibt aktiv
    p = np.where((q.gap <= -lim) & (q.gap > -4), -q.gap * q.atrp, np.nan)
    return p if calm is None else np.where(q.mgap <= calm, p, np.nan)
for lim in (1, 1.5, 2):
    for calm in (None, -.005, -.015):
        for K in (1, 2, 3):
            e, T = sim(x, rule(x, lim, calm), 0, K, 0, "2005-01-01", "2014-12-20"); s = st(e, T)
            print("Regel", dict(lim=lim, markt=calm, K=K), fmt(s), "ohne 2008/09: %+.0f €" % sum(t[2] for t in T if pd.Timestamp(t[0]).year not in (2008, 2009)))
b = predict(x, range(2011, 2015), "baum", 0); e, T = sim(x, b, 0, 2, .0025, "2011-01-01", "2014-12-20"); print("Baum nur 2011–2014", fmt(st(e, T)))
