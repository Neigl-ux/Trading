"""Drei Grund-Setups, Handelsplan und Punktzahl.

  ruecksetzer   Rücksetzer im Trend: höhere Ebenen zeigen klar in eine Richtung, der Kurs kommt zu VWAP oder EMA zurück und dreht.
                Einstieg per Stop-Order über der Umkehrkerze.
  ausbruch      Ausbruch mit Volumen: Schluss über Tages-, Vortages- oder 2-Stunden-Hoch mit erhöhtem Volumen.
                Einstieg per Limit-Order beim Rücklauf an die Ausbruchsmarke. Ohne Volumendaten gibt es dieses Setup nicht.
  fehlausbruch  Fehlausbruch (Liquidity Sweep): eine wichtige Marke wird kurz unterschritten und sofort zurückerobert.
                Einstieg zum Marktpreis mit der nächsten Kerze.

Short-Setups sind das exakte Spiegelbild: Alle Kurse werden mit −1 multipliziert und dieselben Regeln angewendet.
Damit kann es keine unterschiedlichen Regeln für Long und Short geben.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

SETUPS = {"ruecksetzer": "Rücksetzer im Trend", "ausbruch": "Ausbruch mit Volumen", "fehlausbruch": "Fehlausbruch"}
ORDERART = {"ruecksetzer": "Stop", "ausbruch": "Limit", "fehlausbruch": "Market"}
GEWICHTE = {"trend": 15, "ebenen": 15, "momentum": 10, "volumen": 15, "struktur": 10, "einstieg": 10, "crv": 10, "volatilitaet": 10, "ereignis": 5}
NAMEN = {"trend": "Trendrichtung", "ebenen": "Zeitebenen", "momentum": "Momentum", "volumen": "Volumenbestätigung", "struktur": "Marktstruktur",
         "einstieg": "Qualität des Einstiegs", "crv": "Chance-Risiko-Verhältnis", "volatilitaet": "Volatilität", "ereignis": "Termine"}
MARKEN = {"vt_hoch": "Vortageshoch", "vt_tief": "Vortagestief", "vt_schluss": "Vortagesschluss", "or_hoch": "Hoch der ersten 30 Minuten",
          "or_tief": "Tief der ersten 30 Minuten", "poc": "meistgehandelter Kurs gestern", "vah": "oberer Volumenbereich gestern",
          "val": "unterer Volumenbereich gestern", "ph": "letztes Zwischenhoch", "pl": "letztes Zwischentief", "hoch24": "2-Stunden-Hoch", "tief24": "2-Stunden-Tief"}
_TAUSCH = {"vt_hoch": "vt_tief", "or_hoch": "or_tief", "vah": "val", "ph": "pl", "ph2": "pl2", "hoch24": "tief24", "bb_o": "bb_u", "tag_hoch": "tag_tief",
           "fvg_auf_u": "fvg_ab_o", "fvg_auf_o": "fvg_ab_u", "ob_auf_u": "ob_ab_o", "ob_auf_o": "ob_ab_u"}
_NEG = ("open", "close", "ema9", "ema20", "ema50", "ema200", "vwap", "vt_schluss", "poc")
_NEG_RICHTUNG = ("macd_h", "struktur", "richtung", "r_basis", "r_haupt", "r_5m", "r_15m", "r_30m", "r_1h", "r_4h", "delta")


@dataclass
class Plan:
    id: str
    symbol: str
    setup: str
    seite: int                 # +1 Long, −1 Short
    zeit: pd.Timestamp         # Ende der Signalkerze
    kurs: float
    entry: float
    zone: tuple[float, float]
    stop: float
    ziele: list[float]
    anteile: list[float]
    crv: float                 # nach Kosten bis Kursziel 2
    crv_brutto: float
    score: int
    teile: dict[str, int]
    gruende: list[str]
    risiken: list[str]
    gueltig: int               # Kerzen, bis die Order verfällt
    max_kerzen: int
    minuten: int = 5           # Länge der Überwachungskerzen; gueltig und max_kerzen zählen in dieser Einheit
    reaktion: int = 0          # Minuten zwischen Signal und frühestem Einstieg
    marke: str | None = None
    werte: dict[str, Any] = field(default_factory=dict)

    @property
    def orderart(self) -> str:
        return ORDERART[self.setup]

    @property
    def start(self) -> pd.Timestamp:
        return self.zeit + pd.Timedelta(minutes=self.reaktion)

    @property
    def risiko(self) -> float:
        return abs(self.entry - self.stop)


def spiegeln(f: pd.DataFrame) -> pd.DataFrame:
    """Kurse mit −1 multiplizieren: Aus jedem Short wird ein Long."""
    g = f.copy()
    g["high"], g["low"] = -f["low"], -f["high"]
    for k in _NEG:
        g[k] = -f[k]
    for a, b in _TAUSCH.items():
        g[a], g[b] = -f[b], -f[a]
    for k in _NEG_RICHTUNG:
        if k in f:
            g[k] = -f[k]
    g["rsi"] = 100 - f["rsi"]
    return g


def _long_kandidaten(f: pd.DataFrame, cfg) -> dict[str, pd.DataFrame]:
    """Bedingungen für Long. Liefert je Setup: ok, Marke, Name der Marke, Tief für den Stop."""
    o, h, l, c, a = f["open"], f["high"], f["low"], f["close"], f["atr"]
    spanne = (h - l).replace(0, np.nan)
    volumen = f["hat_volumen"]
    aus: dict[str, pd.DataFrame] = {}

    # 1. Rücksetzer im Trend
    ref = pd.concat([f["vwap"], f["ema20"], f["ema50"]], axis=1)
    beruehrt = pd.concat({k: (l.rolling(4).min() <= ref[k] + 0.1 * a) & (c > ref[k]) & (c.shift(12) > ref[k].shift(12)) for k in ref}, axis=1)
    dreht = (c > o) & ((c - l) / spanne >= 0.6) & (c > h.shift())
    ok = (f["richtung"] >= 4) & (f["r_haupt"] > 0) & (f["struktur"] >= 0) & beruehrt.any(axis=1) & dreht & f["rsi"].between(40, 68)
    name = np.select([beruehrt["vwap"], beruehrt["ema20"]], ["VWAP", "EMA 20"], "EMA 50")
    marke = np.select([beruehrt["vwap"], beruehrt["ema20"]], [f["vwap"], f["ema20"]], f["ema50"])
    aus["ruecksetzer"] = pd.DataFrame({"ok": ok, "marke": marke, "name": name, "tief": l.rolling(6).min()}, index=f.index)

    # 2. Ausbruch mit Volumen: erster Schluss über einer Marke
    m = pd.concat([f["hoch24"], f["vt_hoch"], f["or_hoch"]], axis=1)
    drueber = pd.concat({k: (c > m[k]) & (c.shift() <= m[k]) for k in m}, axis=1)
    kraft = (c > o) & ((c - o) / spanne >= 0.5) & (f["rvol"] >= 1.5)
    name = np.select([drueber["vt_hoch"], drueber["or_hoch"]], ["vt_hoch", "or_hoch"], "hoch24")
    marke = np.select([drueber["vt_hoch"], drueber["or_hoch"]], [m["vt_hoch"], m["or_hoch"]], m["hoch24"])
    aus["ausbruch"] = pd.DataFrame({"ok": volumen & drueber.any(axis=1) & kraft & (f["richtung"] >= 0), "marke": marke, "name": name,
                                    "tief": marke - 1.0 * a}, index=f.index)

    # 3. Fehlausbruch nach unten, sofort zurückerobert
    m = pd.concat([f["vt_tief"], f["or_tief"], f["pl"].shift()], axis=1)
    m.columns = ["vt_tief", "or_tief", "pl"]
    unter = pd.concat({k: (l < m[k] - 0.1 * a) & (c > m[k]) & (l.shift().rolling(6).min() >= m[k]) for k in m}, axis=1)
    docht = (np.minimum(o, c) - l) / spanne >= 0.5
    ok = unter.any(axis=1) & docht & (f["richtung"] >= -3) & (~volumen | (f["rvol"] >= 1.2))
    name = np.select([unter["vt_tief"], unter["or_tief"]], ["vt_tief", "or_tief"], "pl")
    marke = np.select([unter["vt_tief"], unter["or_tief"]], [m["vt_tief"], m["or_tief"]], m["pl"])
    aus["fehlausbruch"] = pd.DataFrame({"ok": ok, "marke": marke, "name": name, "tief": l}, index=f.index)
    return aus


def _widerstaende(z: pd.Series, ab: float) -> list[tuple[float, str]]:
    x = [(float(z[k]), MARKEN[k]) for k in ("vt_hoch", "vt_tief", "vt_schluss", "or_hoch", "or_tief", "poc", "vah", "val", "ph", "ph2", "hoch24")
         if k in MARKEN and np.isfinite(z[k]) and z[k] > ab]
    return sorted(x)


def _punkte(z: pd.Series, setup: str, crv: float, dehnung: float, cfg, termin: float | None) -> tuple[dict[str, int], list[str]]:
    """Punktzahl je Kriterium (gespiegelt, also immer aus Long-Sicht). Fehlende Daten geben 0 Punkte, nie einen Bonus."""
    def skala(x: float, von: float, bis: float) -> float:
        return float(np.clip((x - von) / (bis - von), 0, 1)) if np.isfinite(x) else 0.0

    a = float(z["atr"])
    t: dict[str, float] = {}
    t["trend"] = 0.6 * skala(z["r_haupt"], -1, 1) + 0.4 * skala(z["close"] - z["ema200"], -a, 2 * a)
    t["ebenen"] = skala(z["richtung"], -4, 8)
    t["momentum"] = 0.5 * skala(z["macd_h"], -0.05 * a, 0.15 * a) + 0.5 * (1 - abs(np.clip((z["rsi"] - 58) / 25, -1, 1)) if np.isfinite(z["rsi"]) else 0)
    t["volumen"] = skala(z["rvol"], 0.7, 2.0) if z["hat_volumen"] else 0.0
    t["struktur"] = skala(z["struktur"], -1, 1)
    t["einstieg"] = 1 - skala(dehnung, 0.3, 2.0)      # je weiter weg von der Marke, desto schlechter
    t["crv"] = skala(crv, 1.2, 2.2)
    t["volatilitaet"] = 1 - skala(abs(np.log(z["atr_rel"])) if np.isfinite(z["atr_rel"]) and z["atr_rel"] > 0 else np.inf, 0.3, 1.1) if np.isfinite(z["atr_rel"]) else 0.0
    t["ereignis"] = 1.0 if termin is None else skala(termin, 30, 120)
    fehlt = [] if z["hat_volumen"] else ["Für diesen Wert gibt es keine Volumendaten"]
    return {k: int(round(GEWICHTE[k] * v)) for k, v in t.items()}, fehlt


def _de(x: float, n: int = 1) -> str:
    return f"{x:.{n}f}".replace(".", ",")


def plan_bauen(f: pd.DataFrame, i: int, setup: str, kand: pd.Series, seite: int, wert, cfg, termin: float | None = None,
               alle: bool = False) -> tuple[Plan | None, str | None]:
    """Handelsplan für die Signalkerze i. `f` und `kand` sind bei Short bereits gespiegelt.
    Rückgabe: (Plan, None) oder (None, Ablehnungsgrund)."""
    p = cfg.plan
    z = f.iloc[i]
    a, c = float(z["atr"]), float(z["close"])
    marke = float(kand["marke"])
    if not (np.isfinite(a) and a > 0 and np.isfinite(marke)):
        return None, "zu wenig Kursverlauf"
    if setup == "ruecksetzer":
        entry = float(z["high"]) + 0.05 * a
        zone = (entry, entry + 0.3 * a)
        stop = float(kand["tief"]) - 0.2 * a
    elif setup == "ausbruch":
        entry = marke + 0.1 * a
        zone = (marke - 0.1 * a, entry)
        stop = marke - 1.0 * a
        if c - entry > 2.0 * a:
            return None, "Kurs ist der Ausbruchsmarke schon davongelaufen"
    else:
        entry = c
        zone = (c - 0.2 * a, c + 0.2 * a)
        stop = float(kand["tief"]) - 0.15 * a
    risiko = entry - stop
    if risiko < p["stop_atr_min"] * a:
        stop, risiko = entry - p["stop_atr_min"] * a, p["stop_atr_min"] * a
    if risiko > p["stop_atr_max"] * a:
        return None, "sinnvoller Stop läge zu weit weg"
    if np.isfinite(z["atr_rel"]) and z["atr_rel"] > p["volatilitaet_sperre"]:
        return None, "Schwankung außergewöhnlich hoch"
    if termin is not None and termin < p["ereignis_minuten"]:
        return None, "wichtiger Termin steht bevor"

    # Kursziele: 1R, 2R und die nächste Marke dahinter
    hindernis = _widerstaende(z, entry + 0.15 * risiko)
    if hindernis and hindernis[0][0] < entry + 0.8 * risiko and setup != "ausbruch":
        return None, f"{hindernis[0][1]} liegt vor dem ersten Kursziel" if seite > 0 else "wichtige Marke liegt vor dem ersten Kursziel"
    ziele = [entry + risiko, entry + 2 * risiko]
    rest = float(z["spanne"]) if np.isfinite(z["spanne"]) else np.inf
    if 2 * risiko > 0.8 * rest:
        return None, "Kursziel 2 läge außerhalb der üblichen Tagesspanne"
    dritte = next((x for x, _ in hindernis if entry + 2.4 * risiko <= x <= entry + 5 * risiko), None)
    if dritte is None and z["richtung"] >= 6 and 3 * risiko <= 0.8 * rest:
        dritte = entry + 3 * risiko
    if dritte is not None and dritte - entry <= rest:
        ziele.append(dritte)
    anteile = [1 / 3, 1 / 3, 1 / 3] if len(ziele) == 3 else [0.5, 0.5]

    k = cfg.kosten(wert.klasse) * abs(c)
    crv = (ziele[1] - entry - 2 * k) / (risiko + 2 * k)
    dehnung = abs(c - marke) / a
    teile, fehlt = _punkte(z, setup, crv, dehnung, cfg, termin)
    score = sum(teile.values())
    if not alle:
        if crv < p["min_crv"]:
            return None, f"Chance-Risiko-Verhältnis nach Kosten nur {_de(crv, 2)}"
        if score < p["min_score"]:
            return None, f"Signalqualität nur {score} von 100"

    # Begründung (aus der echten, nicht gespiegelten Sicht)
    wort = "aufwärts" if seite > 0 else "abwärts"
    da = [n for n in ("4h", "1h", "30m", "15m", "5m") if f"r_{n}" in z]
    gleich = [n for n in da if z[f"r_{n}"] == 1]
    gegen = [n for n in da if z[f"r_{n}"] == -1]
    markenname = str(kand["name"])
    if seite < 0:
        markenname = {"vt_hoch": "vt_tief", "vt_tief": "vt_hoch", "or_hoch": "or_tief", "or_tief": "or_hoch", "hoch24": "tief24", "pl": "ph"}.get(markenname, markenname)
    markenname = MARKEN.get(markenname, markenname)
    gruende = []
    if gleich:
        gruende.append(f"Zeitebenen {', '.join(gleich)} zeigen {wort}")
    if setup == "ruecksetzer":
        gruende.append(f"Rücksetzer an {markenname}, letzte Kerze dreht {wort}")
    elif setup == "ausbruch":
        gruende.append(f"Schlusskurs {'über' if seite > 0 else 'unter'} der Marke {markenname}")
    else:
        gruende.append(f"{markenname} kurz {'unterschritten' if seite > 0 else 'überschritten'} und sofort zurückerobert")
    if z["hat_volumen"] and np.isfinite(z["rvol"]):
        gruende.append(f"Volumen beim {_de(z['rvol'])}-Fachen des Üblichen zu dieser Uhrzeit")
    if z["struktur"] == 1:
        gruende.append("höhere Hochs und höhere Tiefs" if seite > 0 else "tiefere Hochs und tiefere Tiefs")
    if np.isfinite(z["delta"]) and abs(z["delta"]) >= 0.1:
        gruende.append(f"aktive {'Käufer' if (z['delta'] > 0) == (seite > 0) else 'Verkäufer'} überwiegen (gemessen)")
    bein = z["ph"] - z["pl"]
    if setup == "ruecksetzer" and np.isfinite(bein) and bein > a:
        tiefe = (z["ph"] - kand["tief"]) / bein
        if 0.3 <= tiefe <= 0.7:
            gruende.append(f"Rücksetzer im Fibonacci-Bereich ({round(tiefe * 100)} % der letzten Bewegung)")
    for art, text in (("fvg_auf", "offene Kurslücke (Fair Value Gap)"), ("ob_auf", "Order Block")):
        if np.isfinite(z[art + "_o"]) and z["low"] <= z[art + "_o"] and z["close"] >= z[art + "_u"]:
            gruende.append(f"Kurs reagiert an: {text}")
    risiken = list(fehlt)
    if gegen:
        risiken.append(f"Zeitebenen {', '.join(gegen)} zeigen dagegen")
    if np.isfinite(z["atr_rel"]) and z["atr_rel"] > p["volatilitaet_warnung"]:
        risiken.append(f"Schwankung {_de(z['atr_rel'])}-mal so hoch wie üblich")
    if hindernis:
        risiken.append(f"{'Widerstand' if seite > 0 else 'Unterstützung'} auf dem Weg zum Ziel")
    risiken.append(f"Schließt der Kurs {'unter' if seite > 0 else 'über'} dem Stop, war die Idee falsch: aussteigen, nicht nachkaufen")

    s = seite
    ls = lambda x: float(s * x)
    zz = sorted((ls(zone[0]), ls(zone[1])))
    minuten = int(z["minuten"])
    ende = f.index[i] + pd.Timedelta(minutes=minuten)
    schritt = int(p["verlauf_minuten"])      # Überwachung in kürzeren Kerzen als das Signal
    max_kerzen = int(min(p["max_minuten"] // schritt, max(1, (float(z["bis"]) - minuten - 5) // schritt)))
    return Plan(wert.id, wert.symbol, setup, s, ende, ls(c), ls(entry), (zz[0], zz[1]), ls(stop), [ls(x) for x in ziele], anteile,
                round(crv, 2), round(2.0, 2), score, teile, gruende, risiken, max(1, int(p["gueltig_minuten"][setup]) // schritt), max_kerzen, schritt, int(p["reaktion_minuten"]), markenname,
                {"atr": a, "rvol": float(z["rvol"]) if np.isfinite(z["rvol"]) else None, "richtung": float(s * z["richtung"]),
                 "atr_rel": float(z["atr_rel"]) if np.isfinite(z["atr_rel"]) else None, "rsi": float(z["rsi"] if s > 0 else 100 - z["rsi"]),
                 "delta": float(s * z["delta"]) if np.isfinite(z["delta"]) else None, "seit": int(z["seit"])}), None


def handelbar(f: pd.DataFrame, sitzung: str) -> pd.Series:
    """Zeiten für neue Trades: nicht in den ersten 15 und nicht in der letzten Stunde des Handelstags."""
    if sitzung == "crypto":
        return pd.Series(True, index=f.index)
    if sitzung == "futures":   # nur 8:00 bis 16:00 New Yorker Zeit und europäischer Vormittag (Handel ist sonst dünn)
        ny = f.index.tz_convert("America/New_York")
        return pd.Series((ny.hour >= 3) & (ny.hour < 15), index=f.index)
    return (f["seit"] >= 15) & (f["bis"] > 60)


def suchen(f: pd.DataFrame, wert, cfg, nur_letzte: bool = False, termin_von=None, alle: bool = False) -> tuple[list[tuple[int, Plan]], list[dict]]:
    """Alle Pläne (Rückblick) oder nur die der letzten abgeschlossenen Kerze (Live). Dazu die Ablehnungen."""
    if nur_letzte:
        f = f.tail(60)          # die Bedingungen schauen höchstens 13 Kerzen zurück
    plaene: list[tuple[int, Plan]] = []
    nein: list[dict] = []
    zeit = handelbar(f, wert.sitzung).to_numpy()
    for seite in (1, -1):
        g = f if seite == 1 else spiegeln(f)
        for setup, k in _long_kandidaten(g, cfg).items():
            ok = k["ok"].fillna(False).to_numpy(bool) & zeit
            ks = [len(f) - 1] if nur_letzte and ok[-1] else [] if nur_letzte else np.flatnonzero(ok)
            for i in ks:
                termin = termin_von(f.index[i] + pd.Timedelta(minutes=int(f["minuten"].iloc[i]))) if termin_von else None
                plan, grund = plan_bauen(g, int(i), setup, k.iloc[i], seite, wert, cfg, termin, alle)
                if plan:
                    plaene.append((int(i), plan))
                else:
                    nein.append({"id": wert.id, "setup": setup, "seite": seite, "grund": grund, "zeit": f.index[i]})
    return sorted(plaene, key=lambda x: (x[0], -x[1].score)), nein
