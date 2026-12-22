"""Belastungsprobe zu „Gegenwind“ (keine Regeländerung): schlechtere Kaufkurse, späterer Einstieg mit Stundenkerzen."""
import sys, warnings; warnings.filterwarnings("ignore"); sys.path.insert(0, "forschung")
from tag import *
import yfinance as yf
px = load(); S = stocks(); x = build(px, S); x = x[x.date >= "2015-01-01"].reset_index(drop=True)
p = np.where((x.gap <= -1.5) & (x.gap > -4) & (x.mgap <= -.015), -x.gap * x.atrp, np.nan)
for s in (.001, .003, .005, .0075, .01):   # Kostenbremse unverändert lassen: nur das Ergebnis verschlechtern
    e, T = sim(x, p, 0, 2, 0, "2015-01-01", "2026-12-21"); eq = CAP
    for t in T: eq += eq / 2 * (t[3] - s - s) - 16
    print("Abschlag je Seite %.2f %%: Endstand %.0f €, %.1f %% pro Jahr" % (100 * s, eq, 100 * ((eq / CAP) ** (1 / 11.97) - 1)))
sig = x[np.isfinite(p)].assign(p=p[np.isfinite(p)]); sig = sig[sig.date >= "2025-01-15"]; print("Signale seit 15.1.2025:", len(sig), "an", sig.date.nunique(), "Tagen")
h = yf.download(sorted(sig.sym.unique()), period="725d", interval="60m", group_by="ticker", auto_adjust=True, progress=False); R = []
for z in sig.itertuples():
    try: b = h[z.sym].dropna(subset=["Open"])
    except KeyError: continue
    b = b.tz_convert("America/New_York" if z.us else "Europe/Berlin"); b = b[b.index.date == z.date.date()]
    if len(b) < 4: continue
    c = b.Close.iloc[-1]; R.append(dict(d=str(z.date.date()), sym=z.sym, tag=z.f0, start=c / b.Open.iloc[0] - 1, eine=c / b.Open.iloc[1] - 1, zwei=c / b.Open.iloc[2] - 1, rk=z.p))
R = pd.DataFrame(R); print("Stundenkerzen gefunden:", len(R)); print(R[["tag", "start", "eine", "zwei"]].agg(["mean", "median"]).mul(100).round(2).to_string())
t2 = R.sort_values("rk", ascending=False).groupby("d").head(2); print("nur die 2 gewählten je Tag:", len(t2)); print(t2[["tag", "start", "eine", "zwei"]].agg(["mean", "median"]).mul(100).round(2).to_string()); print(t2.round(3).to_string())
