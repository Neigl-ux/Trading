"""Forschung: eigene Strategie „Kompass“ (Phase 6). Regeln werden NUR im Entwicklungszeitraum gewählt.

Entwicklung: 2005–2014 mit US-ETFs (in Euro umgerechnet, enthält die Finanzkrise).
Prüfung:     2015–heute mit den Xetra-ETFs, die in der App stehen – wird erst nach der Auswahl geöffnet.
Kosten wie Phase 4: 8 € je Order, Spread 0,1 %, Schlupf 0,05 %, ganze Stücke, Ausführung zur nächsten Eröffnung.
"""
import itertools, json, math, sys
import numpy as np, pandas as pd

CAP, FEE, HALF, SLIP = 5000.0, 8.0, 0.0005, 0.0005
HORIZONS = (63, 84, 105, 126, 147, 168, 189, 210, 231, 252)   # 3 bis 12 Monate – alle stimmen ab, keiner wird ausgesucht
DEV = {"risk": ["QQQ", "SPY", "EFA", "EEM"], "other": ["GLD", "IEF"], "core": "SPY"}
TEST = {"risk": ["EXXT.DE", "SXR8.DE", "EXSA.DE", "IS3N.DE"], "other": ["4GLD.DE", "EUNH.DE"], "core": "SXR8.DE"}


class Market:
    def __init__(self, px, uni, usd):
        syms = uni["risk"] + uni["other"]
        o, c = px["open"][syms].copy(), px["close"][syms].copy()
        if usd:
            fx = px["close"]["EURUSD=X"].ffill().bfill()
            o, c = o.div(fx, axis=0), c.div(fx, axis=0)
        core = c[uni["core"]].notna()
        o, c = o[core], c[core]
        self.o, cf = o, c.ffill(limit=10)
        self.c, self.uni, self.syms, self.dates = cf, uni, syms, c.index
        # 1) Trend-Abstimmung: Anteil der Horizonte, in denen der Wert gestiegen ist
        votes = sum((cf > cf.shift(h)).astype(float) for h in HORIZONS) / len(HORIZONS)
        self.vote = votes.where(cf.shift(252).notna())
        # Stärke für die Reihenfolge: mittlere Rendite je Schwankung
        r = cf.pct_change(fill_method=None)
        vol = r.rolling(63, min_periods=40).std() * math.sqrt(252)
        self.power = sum(cf / cf.shift(h) - 1 for h in HORIZONS) / len(HORIZONS) / vol
        # 2) Marktstress aus drei Blickwinkeln, jeweils als Rang gegenüber der eigenen Vergangenheit
        rr = r[uni["risk"]]
        v = rr[uni["core"]].rolling(20).std()
        breadth = (cf[uni["risk"]] < cf[uni["risk"]].rolling(50).mean()).mean(axis=1)
        co = pd.concat([rr[a].rolling(40).corr(rr[b]) for a, b in itertools.combinations(uni["risk"], 2)], axis=1).mean(axis=1)
        rank = lambda s: s.expanding(200).rank(pct=True)
        self.stress = ((rank(v) * 2 + breadth + rank(co)) / 4).fillna(0.5)
        core_c = cf[uni["core"]]
        self.dd = core_c / core_c.rolling(252, min_periods=60).max() - 1


def buy_px(p): return p * (1 + HALF) * (1 + SLIP)
def sell_px(p): return p * (1 - HALF) * (1 - SLIP)


def simulate(m, start, end, p, *, fee=FEE, delay=1, drop=(), rng=None):
    d = m.dates
    s, e = d.searchsorted(pd.Timestamp(start)), d.searchsorted(pd.Timestamp(end), side="right")
    O, C, V, P = m.o.to_numpy(), m.c.to_numpy(), m.vote.to_numpy(), m.power.to_numpy()
    S, DD = m.stress.to_numpy(), m.dd.to_numpy()
    n, risk = len(m.syms), set(m.uni["risk"])
    core = m.syms.index(m.uni["core"])
    cash, pos, eq, trades, fees, log = CAP, {}, [], [], 0.0, []
    pending = None
    wk = d.isocalendar().week.to_numpy()
    for t in range(s, e):
        if pending and t >= pending[0]:
            sells, buys = pending[1], pending[2]
            for j in list(sells):
                if j in pos and not np.isnan(O[t, j]):
                    q = pos.pop(j); a = q["q"] * sell_px(O[t, j]) - fee
                    cash += a; fees += fee; trades.append(a - q["cost"]); log.append((str(d[t].date()), "Verkauf", m.syms[j], round(a - q["cost"]), q["why"]))
            for j, why in buys:
                if j in pos or len(pos) >= p["slots"] or np.isnan(O[t, j]): continue
                equity = cash + sum(q["q"] * C[t - 1, k] for k, q in pos.items())
                amt = min(equity / p["slots"], cash - fee)
                q = math.floor(amt / buy_px(O[t, j]))
                if q <= 0 or fee > 0.01 * q * O[t, j]: continue
                cost = q * buy_px(O[t, j]) + fee
                cash -= cost; fees += fee
                pos[j] = {"q": q, "cost": cost, "entry": O[t, j], "hi": O[t, j], "t": t, "why": why}
                log.append((str(d[t].date()), "Kauf", m.syms[j], round(cost), why))
            pending = None
        for j, q in pos.items():
            if not np.isnan(C[t, j]): q["hi"] = max(q["hi"], C[t, j])
        eq.append(cash + sum(q["q"] * C[t, j] for j, q in pos.items()))
        if t + 1 < len(d) and wk[t + 1] != wk[t]:            # Entscheidung einmal je Woche am letzten Schlusskurs
            sells, buys = set(), []
            if rng is not None:                              # Gegenprobe: zufällige Auswahl, gleiche Haltedauer
                for j in pos:
                    if rng.random() < p["p_exit"]: sells.add(j)
                free = p["slots"] - len(pos) + len(sells)
                cand = [j for j in range(n) if j not in pos and not np.isnan(V[t, j])]
                rng.shuffle(cand)
                buys = [(j, "Zufall") for j in cand[:free] if rng.random() < p["p_entry"]]
            else:
                for j, q in pos.items():
                    rec = q["why"] == "Erholung" and t - q["t"] < 126
                    if C[t, j] < q["hi"] * (1 - p["notstopp"]): sells.add(j)
                    elif not rec and V[t, j] <= p["exit"]: sells.add(j)
                calm = S[t] < 0.85 or not p["bremse"]
                free = p["slots"] - len(pos) + len(sells)
                cand = sorted((j for j in range(n) if j not in pos and m.syms[j] not in drop and V[t, j] >= p["entry"]
                               and (calm or m.syms[j] not in risk)), key=lambda j: -P[t, j])
                if p["erholung"] and core not in pos and free > 0 and m.syms[core] not in drop:
                    a = max(0, t - 60)
                    if DD[a:t + 1].min() <= -0.15 and S[a:t + 1].max() > 0.85 and S[t] < 0.6:
                        buys.append((core, "Erholung"))
                buys += [(j, "Trend") for j in cand if j != (buys[0][0] if buys else -1)]
                buys = buys[:free]
            if sells or buys: pending = (t + delay, sells, buys)
    return {"eq": pd.Series(eq, index=d[s:e]), "trades": trades, "fees": fees, "log": log}


def hold(m_px, sym, start, end, fx=None):
    c, o = m_px["close"][sym], m_px["open"][sym]
    if fx is not None: c, o = c / fx, o / fx
    c, o = c.loc[start:end].dropna(), o.loc[start:end].dropna()
    q = math.floor((CAP - FEE) / buy_px(o.iloc[0]))
    return CAP - FEE - q * buy_px(o.iloc[0]) + q * c


def st(eq, trades=None, fees=None):
    y = (eq.index[-1] - eq.index[0]).days / 365.25
    r = eq.pct_change().dropna()
    out = dict(pa=(eq.iloc[-1] / CAP) ** (1 / y) - 1, end=eq.iloc[-1], dd=(eq / eq.cummax() - 1).min(), sharpe=r.mean() / r.std() * 252 ** .5)
    if trades is not None: out.update(n=len(trades), hit=np.mean([x > 0 for x in trades]) if trades else 0, fees=fees)
    return out


def fmt(s): return " ".join(f"{k}={v:.3f}" if abs(v) < 20 else f"{k}={v:.0f}" for k, v in s.items())


def load(path="ohlc.parquet"):
    x = pd.read_parquet(path); x["date"] = pd.to_datetime(x["date"])
    x = x.drop_duplicates(["date", "sym"])
    return {k: x.pivot(index="date", columns="sym", values=k).sort_index() for k in ("open", "high", "low", "close")}


GRID = [dict(slots=n, entry=a, exit=b, bremse=br, erholung=er, notstopp=0.25)
        for n in (2, 3) for a, b in ((0.6, 0.4), (0.7, 0.3), (0.8, 0.2)) for br in (0, 1) for er in (0, 1)]


def develop(px):
    m = Market(px, DEV, True)
    rows = []
    for p in GRID:
        r = simulate(m, "2005-01-03", "2014-12-31", p)
        rows.append((p, st(r["eq"], r["trades"], r["fees"])))
    key = lambda p: (p["slots"], p["entry"], p["bremse"], p["erholung"])
    sh = {key(p): s["sharpe"] for p, s in rows}
    def nb(p):  # Mittel mit allen Nachbarn (eine Einstellung anders): sucht eine Ebene, keine einzelne Spitze
        k = key(p); return np.mean([v for q, v in sh.items() if sum(a != b for a, b in zip(k, q)) <= 1])
    for p, s in rows: print({k: p[k] for k in ("slots", "entry", "exit", "bremse", "erholung")}, fmt(s), f"nachbarn={nb(p):.3f}")
    best = max((p for p, _ in rows), key=nb)
    fx = px["close"]["EURUSD=X"].ffill()
    print("SPY halten (EUR)", fmt(st(hold(px, "SPY", "2005-01-03", "2014-12-31", fx))))
    b = simulate(m, "2005-01-03", "2014-12-31", best)
    print("AUSWAHL", json.dumps(best)); print("je Jahr", (b["eq"].resample("YE").last().pct_change().round(3)).to_dict())
    return best


if __name__ == "__main__":
    px = load(sys.argv[2] if len(sys.argv) > 2 else "ohlc.parquet")
    if sys.argv[1] == "entwickeln": develop(px)
