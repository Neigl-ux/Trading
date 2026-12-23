"""Test der Setups mit echten Kursen, nach Kosten. Daraus folgt, ob ein Setup „freigegeben“ ist oder nur zur Probe läuft.

Aufbau: Jeder Zeitraum wird geteilt. Der frühere Teil zeigt, ob ein Setup funktioniert; der spätere Teil muss es bestätigen.
Als Gegenprobe werden Einstiege an zufälligen Tagen zur selben Uhrzeit mit demselben Stop und denselben Zielen gerechnet.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from .analyse import _sitzung, kennzahlen, marktlage, saeubern
from .config import Config, Wert
from .risiko import Offen, Waechter, groesse, korrelationen
from .setups import SETUPS, Plan, suchen
from .verlauf import ZU, Trade

SPALTEN = "id klasse setup seite zeit ende status score crv r r_brutto grund ziel beste lage atr_rel rvol richtung delta zufall plan trade".split()
ROOT = Path(__file__).resolve().parents[3]


def ablauf(a: dict, plan: Plan, kosten: float) -> Trade:
    """Trade ab dem Ende der Signalkerze mit den Überwachungskerzen `a` (siehe felder) durchspielen."""
    t = Trade(plan, kosten)
    j0 = int(a["t"].searchsorted(plan.start))
    for j in range(j0, min(len(a["t"]), j0 + plan.gueltig + plan.max_kerzen + 1)):
        t.kerze(a["t"][j], a["o"][j], a["h"][j], a["l"][j], a["c"][j], a["r"][j], bool(a["letzte"][j]))
        if t.status not in ("wartet", "offen"):
            break
    return t


def felder(fein: pd.DataFrame, f: pd.DataFrame, sitzung: str, minuten: int, schritt: int = 5) -> dict:
    """Überwachungskerzen als Arrays, dazu die zuletzt bekannte Marktrichtung aus den Signalkerzen."""
    d = saeubern(fein)
    tag = _sitzung(d.index, sitzung)[0]
    ende = d.index + pd.Timedelta(minutes=schritt)
    k = np.asarray((f.index + pd.Timedelta(minutes=minuten)).searchsorted(ende, side="right")) - 1
    r = np.where(k >= 0, f["richtung"].to_numpy()[np.maximum(k, 0)], 0.0)
    return {"t": d.index, "o": d["open"].to_numpy(), "h": d["high"].to_numpy(), "l": d["low"].to_numpy(), "c": d["close"].to_numpy(),
            "r": r, "letzte": np.r_[tag[1:] != tag[:-1], False]}


def einzeln(kurse: dict[str, pd.DataFrame], cfg: Config, minuten: int, *, alle: bool = True, zufall: int = 5, seed: int = 7) -> pd.DataFrame:
    """Jeder Plan einzeln durchgespielt (ein Trade je Wert zur gleichen Zeit)."""
    rows = []
    rng = np.random.default_rng(seed)
    for vid, df in kurse.items():
        w = cfg.werte[vid]
        f = kennzahlen(df, w.sitzung, minuten)
        if len(f) < 300:
            continue
        a, k = felder(df, f, w.sitzung, minuten, cfg.plan["verlauf_minuten"]), cfg.kosten(w.klasse)
        plaene, _ = suchen(f, w, cfg, alle=alle)
        frei_ab = f.index[0]
        seit = f["seit"].to_numpy()
        slots = {s: np.flatnonzero(seit == s) for s in np.unique(seit)}
        atr = f["atr"].to_numpy()
        for i, p in plaene:
            if p.zeit < frei_ab:
                continue
            t = ablauf(a, p, k)
            if t.status != ZU:
                rows.append({"id": vid, "setup": p.setup, "seite": p.seite, "zeit": p.zeit, "status": t.status, "score": p.score, "crv": p.crv})
                continue
            frei_ab = t.ende_zeit
            z = []
            for j in rng.choice(slots[seit[i]], size=zufall) if zufall else []:
                if not np.isfinite(atr[j]) or j + 2 >= len(f):
                    continue
                d = p.risiko / p.werte["atr"] * atr[j]
                e = f["close"].iloc[j]
                q = Plan(vid, w.symbol, "fehlausbruch", p.seite, f.index[j] + pd.Timedelta(minutes=minuten), e, e, (e, e), e - p.seite * d,
                         [e + p.seite * d * abs(x - p.entry) / p.risiko for x in p.ziele], p.anteile, 0, 0, 0, {}, [], [], 1, p.max_kerzen, p.minuten, p.reaktion)
                x = ablauf(a, q, k)
                if x.status == ZU:
                    z.append(x.r)
            rows.append({"id": vid, "klasse": w.klasse, "setup": p.setup, "seite": p.seite, "zeit": p.zeit, "ende": t.ende_zeit, "status": t.status,
                         "score": p.score, "crv": p.crv, "r": t.r, "r_brutto": t.r_brutto, "grund": t.grund, "ziel": t.ziel, "beste": t.beste,
                         "lage": marktlage(f.iloc[i]), "atr_rel": p.werte["atr_rel"], "rvol": p.werte["rvol"], "richtung": p.werte["richtung"],
                         "delta": p.werte["delta"], "zufall": float(np.mean(z)) if z else np.nan, "plan": p, "trade": t})
    return pd.DataFrame(rows, columns=None if any(r["status"] == ZU for r in rows) else SPALTEN)


def kennwerte(x: pd.DataFrame) -> dict:
    """Kennwerte in R nach Kosten. Der t-Wert rechnet mit Tagessummen, weil Trades desselben Tages zusammenhängen."""
    n = len(x)
    if n == 0:
        return {"trades": 0}
    r = x["r"]
    g, v = r[r > 0].sum(), -r[r < 0].sum()
    tage = x.groupby(x["zeit"].dt.date)["r"].sum()
    # Streuung der Tagessummen gegenüber dem mittleren Trade
    rest = x.groupby(x["zeit"].dt.date)["r"].agg(["sum", "count"])
    abw = rest["sum"] - rest["count"] * r.mean()
    se = float(np.sqrt((abw ** 2).sum())) / n
    kurve = tage.sort_index().cumsum()
    return {"trades": n, "tage": len(tage), "erwartung_r": float(r.mean()), "brutto_r": float(x["r_brutto"].mean()), "summe_r": float(r.sum()),
            "trefferquote": float((r > 0).mean()), "profit_factor": float(g / v) if v > 0 else None, "gewinn_r": float(r[r > 0].mean()) if (r > 0).any() else 0.0,
            "verlust_r": float(r[r < 0].mean()) if (r < 0).any() else 0.0, "t_wert": float(r.mean() / se) if se > 0 else None,
            "rueckgang_r": float((kurve - np.maximum(kurve.cummax(), 0)).min()), "zufall_r": float(x["zufall"].mean()) if "zufall" in x and x["zufall"].notna().any() else None}


def teilen(x: pd.DataFrame, anteil: float, grenzen: dict[str, pd.Timestamp] | None = None) -> pd.Series:
    """True = späterer Prüfzeitraum. Geteilt wird je Anlageklasse nach Zeit."""
    out = pd.Series(False, index=x.index)
    for k, g in x.groupby("klasse"):
        a, b = g["zeit"].min(), g["zeit"].max()
        out[g.index] = g["zeit"] > a + (b - a) * (1 - anteil)
    return out


def freigabe(x: pd.DataFrame, cfg: Config) -> list[dict]:
    fr = cfg.freigabe
    x = x[(x["status"] == ZU) & (x["score"] >= cfg.plan["min_score"]) & (x["crv"] >= cfg.plan["min_crv"])]
    spaeter = teilen(x, fr["test_anteil"]) if len(x) else pd.Series(dtype=bool)
    aus = []
    for klasse in dict.fromkeys(w.klasse for w in cfg.werte.values()):
        for setup in SETUPS:
            m = (x["klasse"] == klasse) & (x["setup"] == setup) if len(x) else []
            g = x[m] if len(x) else x
            k, t = kennwerte(g), kennwerte(g[spaeter[g.index]]) if len(g) else {"trades": 0}
            pr = [("Genug Trades", k["trades"] >= fr["min_trades"], f"{k['trades']} von mindestens {fr['min_trades']}")]
            if k["trades"]:
                pf, tpf = k["profit_factor"], t.get("profit_factor")
                pr += [("Profit Factor", (pf or 9) >= fr["min_profit_factor"], f"{pf or 0:.2f}, nötig {fr['min_profit_factor']}"),
                       ("Erwartung je Trade", k["erwartung_r"] >= fr["min_erwartung_r"], f"{k['erwartung_r']:+.2f} R, nötig +{fr['min_erwartung_r']}"),
                       ("Klar über dem Zufall", (k["t_wert"] or 0) >= fr["min_t_wert"], f"t = {k['t_wert'] or 0:.1f}, nötig {fr['min_t_wert']}"),
                       ("Bestätigt im späteren Zeitraum", t["trades"] >= 20 and (tpf or 9) >= fr["min_test_profit_factor"], f"Profit Factor {tpf or 0:.2f} bei {t['trades']} Trades"),
                       ("Besser als zufällige Einstiege", k["zufall_r"] is not None and k["erwartung_r"] > k["zufall_r"], f"Zufall {k['zufall_r'] or 0:+.2f} R")]
            aus.append({"klasse": klasse, "setup": setup, "freigegeben": len(pr) > 1 and all(p[1] for p in pr), "gesamt": k, "spaeter": t,
                        "pruefungen": [{"name": a, "ok": bool(b), "wert": c.replace(".", ",")} for a, b, c in pr]})
    return aus


def konto(x: pd.DataFrame, kurse: dict[str, pd.DataFrame], cfg: Config, eur: dict[str, float], nur: set[tuple[str, str]] | None = None) -> dict:
    """Alle Signale zusammen auf einem Konto, mit Risikokontrolle, Positionsgröße und Hebel wie live."""
    y = x[(x["status"] == ZU) & (x["score"] >= cfg.plan["min_score"]) & (x["crv"] >= cfg.plan["min_crv"])]
    if nur is not None:
        y = y[[(a, b) in nur for a, b in zip(y["klasse"], y["setup"])]]
    y = y.sort_values(["zeit", "score"], ascending=[True, False])
    stunden = pd.DataFrame({v: d["close"].resample("1h").last() for v, d in kurse.items()}).pct_change(fill_method=None)
    k = cfg.konto
    w = Waechter(k, float(k["kapital_eur"]))
    offen: list[tuple[pd.Timestamp, Offen, float]] = []
    kurve, trades, abgelehnt = [(y["zeit"].min(), w.kapital)] if len(y) else [], [], {}
    for _, z in y.iterrows():
        for e in sorted([o for o in offen if o[0] <= z["zeit"]], key=lambda q: q[0]):
            w.neuer_tag(str(e[0].tz_convert("Europe/Berlin").date())); w.gebucht(e[2]); w.offen.remove(e[1]); offen.remove(e); kurve.append((e[0], w.kapital))
        w.neuer_tag(str(z["zeit"].tz_convert("Europe/Berlin").date()))
        p: Plan = z["plan"]
        wert = cfg.werte[z["id"]]
        g = groesse(p.entry, p.stop, p.ziele, p.anteile, cfg.klassen[wert.klasse], kapital=w.kapital, risiko_prozent=k["risiko_prozent"],
                    max_kapital_prozent=k["max_kapital_je_trade_prozent"], eur_je_einheit=eur[wert.waehrung])
        neu = Offen(z["id"], p.seite, wert.klasse, g.risiko_eur, g.wert_eur)
        nein = [g.grund] if g.grund else w.pruefen(neu, korrelationen(stunden, p.zeit, z["id"], [o.id for o in w.offen]))
        if nein:
            abgelehnt[nein[0]] = abgelehnt.get(nein[0], 0) + 1
            continue
        eurr = z["r"] * g.menge * p.risiko * eur[wert.waehrung]
        w.offen.append(neu)
        offen.append((z["ende"], neu, eurr))
        trades.append({"id": z["id"], "setup": p.setup, "seite": p.seite, "zeit": p.zeit, "r": z["r"], "eur": eurr, "hebel": g.hebel, "score": p.score})
    for e in sorted(offen, key=lambda q: q[0]):
        w.gebucht(e[2]); kurve.append((e[0], w.kapital))
    if not trades:
        return {"trades": 0, "abgelehnt": abgelehnt}
    s = pd.Series([b for _, b in kurve], index=[a for a, _ in kurve])
    t = pd.DataFrame(trades)
    tage = t.groupby(t["zeit"].dt.date)["eur"].sum().to_numpy()
    rng = np.random.default_rng(3)
    mc = rng.choice(tage, size=(2000, len(tage))).sum(axis=1)     # Handelstage zufällig neu gezogen
    return {"start": float(k["kapital_eur"]), "ende": float(s.iloc[-1]), "rendite": float(s.iloc[-1] / k["kapital_eur"] - 1), "trades": len(t),
            "max_rueckgang": float((s / s.cummax() - 1).min()), "von": str(t["zeit"].min().date()), "bis": str(t["zeit"].max().date()), "abgelehnt": abgelehnt,
            "monte_carlo": {"p5": float(np.quantile(mc, .05)), "mitte": float(np.median(mc)), "p95": float(np.quantile(mc, .95)), "anteil_gewinn": float((mc > 0).mean())},
            "hebel_mittel": float(t["hebel"].mean())}


def gruppen(x: pd.DataFrame, cfg: Config) -> dict[str, list[dict]]:
    """Wo entstehen Gewinne, wo Fehlsignale? Beschreibend: Aus einzelnen Gruppen werden keine Regeln abgeleitet."""
    y = x[(x["status"] == ZU) & (x["score"] >= cfg.plan["min_score"]) & (x["crv"] >= cfg.plan["min_crv"])].copy()
    if y.empty:
        return {}
    b = y["zeit"].dt.tz_convert("Europe/Berlin").dt.hour
    y["Uhrzeit"] = (b // 3 * 3).map(lambda s: f"{s:02d}–{s + 3:02d} Uhr")
    y["Marktlage"] = y["lage"]
    y["Richtung"] = y["seite"].map({1: "Long", -1: "Short"})
    y["Schwankung"] = pd.cut(y["atr_rel"].astype(float), [0, .8, 1.25, 99], labels=["niedrig", "normal", "hoch"]).astype(str)
    y["Punktzahl"] = pd.cut(y["score"], [0, 74, 79, 84, 100], labels=["bis 74", "75–79", "80–84", "ab 85"]).astype(str)
    y["Volumen"] = pd.cut(y["rvol"].astype(float), [0, 1, 1.5, 2.5, 1e9], labels=["unter normal", "normal", "erhöht", "sehr hoch"]).astype(str)
    y["Wert"] = y["id"]
    aus = {}
    for sp in ("Marktlage", "Uhrzeit", "Richtung", "Schwankung", "Punktzahl", "Volumen", "Wert"):
        aus[sp] = [{"name": str(n), **{q: k[q] for q in ("trades", "erwartung_r", "trefferquote", "profit_factor")}}
                   for n, g in y.groupby(sp) if n != "nan" and (k := kennwerte(g))["trades"] >= 5]
    return aus


# ---------- Sinnvolle Haltedauer ----------
def bewegung(c: pd.Series, dauern: list[int]) -> dict[int, float]:
    """Mittlere absolute Bewegung je Haltedauer in Sekunden, nur über lückenlose Abschnitte."""
    x = np.log(c.to_numpy(float))
    t = ((c.index - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta(seconds=1)).to_numpy()
    schritt = int(np.median(np.diff(t)))
    aus = {}
    for s in dauern:
        k = s // schritt
        if k < 1 or k >= len(x):
            continue
        ok = (t[k:] - t[:-k]) == s
        if ok.sum() > 100 and np.abs(x[k:] - x[:-k])[ok].mean() > 1e-12:
            aus[s] = float(np.abs(x[k:] - x[:-k])[ok].mean())
    return aus


def zeitfenster(minuten: dict[str, pd.DataFrame], sekunden: dict[str, pd.Series], cfg: Config) -> list[dict]:
    """Je Anlageklasse: Wie weit läuft der Kurs, was kostet der Trade, und wie oft müsste man richtig liegen?

    Bei gleich großem Gewinn und Verlust in Höhe der mittleren Bewegung b und Gesamtkosten k ist die nötige Trefferquote 0,5 + k / (2·b).
    Über 100 % heißt: Selbst wer immer richtig liegt, verliert im Schnitt Geld.
    """
    aus = []
    for klasse, kl in cfg.klassen.items():
        alle: dict[int, list[float]] = {}
        for v, d in minuten.items():
            if cfg.werte[v].klasse == klasse:
                for s, b in bewegung(d["close"], [60, 120, 180, 300, 600, 900, 1800, 3600]).items():
                    alle.setdefault(s, []).append(b)
        for v, c in sekunden.items():
            if cfg.werte[v].klasse == klasse:
                for s, b in bewegung(c, [1, 5, 15, 30]).items():
                    alle.setdefault(s, []).append(b)
        if not alle:
            continue
        kosten = 2 * cfg.kosten(klasse)
        f = [{"sekunden": s, "bewegung": float(np.mean(b)), "noetig": 0.5 + kosten / (2 * float(np.mean(b)))} for s, b in sorted(alle.items())]
        kurz = [x for x in f if x["sekunden"] <= 300]
        aus.append({"klasse": klasse, "name": kl["name"], "kosten": kosten, "fenster": f, "beste_bis_5": min(kurz, key=lambda x: x["noetig"])["sekunden"] if kurz else None,
                    "machbar_ab": next((x["sekunden"] for x in f if x["noetig"] <= 0.6), None)})
    return aus


# ---------- Bericht ----------
def _rund(x):
    if isinstance(x, dict):
        return {k: _rund(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_rund(v) for v in x]
    if isinstance(x, (float, np.floating)):
        return None if not np.isfinite(x) else float(f"{x:.4g}") if abs(x) < 1000 else round(float(x), 2)
    return x.item() if hasattr(x, "item") else x


def auswerten(kurse: dict[str, pd.DataFrame], cfg: Config, eur: dict[str, float]) -> dict:
    m = cfg.plan["kerze_minuten"]
    x = einzeln(kurse, cfg, m, alle=False, zufall=3)
    z = x[x["status"] == ZU]
    fr = freigabe(x, cfg)
    frei = {(f["klasse"], f["setup"]) for f in fr if f["freigegeben"]}
    je = {k: kennwerte(g) for k, g in z.groupby("klasse")} if len(z) else {}
    return {"name": cfg.modi[cfg.modus]["name"], "von": str(z["zeit"].min().date()) if len(z) else None, "bis": str(z["zeit"].max().date()) if len(z) else None, "signalkerze": m,
            "gesamt": kennwerte(z), "klassen": je, "freigabe": fr, "gruppen": gruppen(x, cfg), "konto": konto(x, kurse, cfg, eur),
            "konto_freigegeben": konto(x, kurse, cfg, eur, frei) if frei else None, "verfallen": int((x["status"] == "verfallen").sum()) if len(x) else 0}


def laden(cfg: Config) -> dict:
    """Alle kostenlosen Kurse holen: Yahoo 5m (60 Tage) und 1m (28 Tage), Binance 5m (ab 2025), 1m (6 Monate), 1s (1 Monat)."""
    import time

    from . import quellen

    jetzt = pd.Timestamp.now(tz="UTC")
    y = {w.symbol: v for v, w in cfg.werte.items() if w.quelle == "yahoo"}
    b = {v: w.symbol for v, w in cfg.werte.items() if w.quelle == "binance"}
    roh = quellen.yahoo([*y, "EURUSD=X"])
    eur = {"EUR": 1.0, "USD": 1 / float(roh.pop("EURUSD=X")["close"].iloc[-1])}
    fuenf = {y[s]: d for s, d in roh.items()}
    teile: dict[str, list] = {}
    for k in range(4):
        ende = jetzt.normalize() + pd.Timedelta(days=1 - 7 * k)
        for s, d in quellen.yahoo_zeitraum(list(y), "1m", max(ende - pd.Timedelta(days=7), jetzt.normalize() - pd.Timedelta(days=28)), ende).items():
            teile.setdefault(y[s], []).append(d)
        time.sleep(2)
    eins = {v: pd.concat(t).sort_index().loc[lambda d: ~d.index.duplicated()] for v, t in teile.items()}
    voll = pd.period_range("2025-01", (jetzt - pd.offsets.MonthBegin(1)).strftime("%Y-%m"), freq="M")
    voll = [str(m) for m in voll if m < jetzt.tz_localize(None).to_period("M")]
    sek = {}
    for v, s in b.items():
        fuenf[v] = quellen.binance_archiv(s, voll)
        eins[v] = quellen.binance_archiv(s, voll[-6:], "1m")
        if v in ("BTC", "ETH"):
            sek[v] = quellen.binance_archiv(s, voll[-1:], "1s")["close"]
    return {"5m": {v: d for v, d in fuenf.items() if len(d)}, "1m": {v: d for v, d in eins.items() if len(d)}, "1s": sek, "eur": eur}


def bericht(r: dict) -> str:
    def p(x, n=1): return "–" if x is None else f"{x * 100:.{n}f} %".replace(".", ",")
    def z(x, n=2): return "–" if x is None else f"{x:+.{n}f}".replace(".", ",")
    def d(s): return f"{s} s" if s < 60 else f"{s // 60} Min"
    t = ["# AI Daytrading: Test mit echten Kursen", "", f"Stand {r['stand'][:10]}. Automatisch erzeugt mit `python -m tradingagent daytrading`. R = geplantes Risiko eines Trades (Abstand Einstieg bis Stop).", "",
         "## Welche Haltedauer ist sinnvoll?", "", "Nötige Trefferquote, um nach Kosten bei null zu landen (Gewinn und Verlust gleich groß). Über 100 % ist ein Gewinn im Schnitt unmöglich.", "",
         "| Haltedauer | " + " | ".join(f"{k['name']} (Kosten {p(k['kosten'], 2)})" for k in r["zeitfenster"]) + " |", "|---|" + "---:|" * len(r["zeitfenster"])]
    for s in sorted({f["sekunden"] for k in r["zeitfenster"] for f in k["fenster"]}):
        t.append(f"| {d(s)} | " + " | ".join(next((("über 100 %" if f["noetig"] > 1 else p(f["noetig"], 0)) for f in k["fenster"] if f["sekunden"] == s), "–") for k in r["zeitfenster"]) + " |")
    for m in ("kurz", "lang"):
        a = r[m]; g = a["gesamt"]; k = a["konto"]
        t += ["", f"## Trades {a['name']}", "", f"{a['von']} bis {a['bis']}, Signale auf {a['signalkerze']}-Minuten-Kerzen, {g['trades']} Trades, {a['verfallen']} nicht ausgeführt.", ""]
        if g["trades"]:
            t += [f"Je Trade {z(g['brutto_r'])} R vor Kosten, {z(g['erwartung_r'])} R nach Kosten. Trefferquote {p(g['trefferquote'])}.", ""]
        if k["trades"]:
            t += [f"Konto mit allen Signalen (nicht nur freigegebenen): {k['start']:.0f} € → {k['ende']:.0f} €, größter Rückgang {p(k['max_rueckgang'])}, {k['trades']} Trades.", ""]
        t += ["| Anlageklasse | Setup | Trades | vor Kosten | nach Kosten | Zufall | Profit Factor | Status |", "|---|---|---:|---:|---:|---:|---:|---|"]
        for f in a["freigabe"]:
            q = f["gesamt"]
            if q["trades"]:
                t.append(f"| {f['klasse']} | {SETUPS[f['setup']]} | {q['trades']} | {z(q['brutto_r'])} R | {z(q['erwartung_r'])} R | {z(q['zufall_r'])} R | {f"{q['profit_factor'] or 0:.2f}".replace('.', ',')} | {'freigegeben' if f['freigegeben'] else 'nur Probe'} |")
    t += ["", "## Grenzen", "", "- Yahoo liefert 5-Minuten-Kerzen nur 60 Tage und 1-Minuten-Kerzen nur 28 Tage zurück. Der Server sammelt ab jetzt weiter; die Datenbasis wächst.",
          "- Kosten sind Annahmen (config/daytrading.yaml). Spread und Ausführung können in schnellen Phasen deutlich schlechter sein.",
          "- Termine wurden im Rückblick nicht berücksichtigt, weil es keine kostenlose Historie dazu gibt.",
          "- Bei Kurz-Trades beginnt der Einstieg frühestens eine Minute nach dem Signal (Reaktionszeit).", ""]
    return "\n".join(t)


def main() -> int:
    from .config import load

    cfg = load()
    k = laden(cfg)
    r = {"stand": pd.Timestamp.now(tz="UTC").isoformat(timespec="minutes"), "zeitfenster": zeitfenster(k["1m"], k["1s"], cfg)}
    for m, reihe in (("kurz", "1m"), ("lang", "5m")):
        c = cfg.als(m)
        r[m] = auswerten({v: d for v, d in k[reihe].items() if v in c.werte}, c, k["eur"])
    r = _rund(r)
    (ROOT / "app" / "daytrading_test.json").write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    text = bericht(r)
    (ROOT / "docs" / "DAYTRADING.md").write_text(text, encoding="utf-8")
    print(text)
    return 0
