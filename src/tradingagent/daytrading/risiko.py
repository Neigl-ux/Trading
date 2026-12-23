"""Positionsgröße, Hebel und die zentrale Risikokontrolle.

Reihenfolge, die nie umgedreht wird:  Risikobudget → Stop-Abstand → Stückzahl → Positionswert → Hebel.
Der Hebel ist ein Ergebnis dieser Rechnung. Reicht der erlaubte Hebel nicht aus, wird die Position kleiner, nicht das Risiko größer.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import pandas as pd


@dataclass
class Groesse:
    menge: float
    wert_eur: float
    kapital_eur: float
    hebel: float
    risiko_eur: float          # Verlust am Stop einschließlich Kosten
    risiko_prozent: float
    kosten_eur: float          # Kauf und Verkauf zusammen
    gewinne_eur: list[float]   # Gewinn je Kursziel, wenn die ganze Position dort verkauft würde (nach Kosten)
    gewinn_plan_eur: float     # Gewinn, wenn alle Teilziele erreicht werden
    grund: str | None = None


def _ab(x: float, schritt: float) -> float:
    n = math.floor(x / schritt + 1e-9)
    return round(n * schritt, 8)


def groesse(entry: float, stop: float, ziele: list[float], anteile: list[float], klasse: dict, *, kapital: float, risiko_prozent: float,
            max_kapital_prozent: float, eur_je_einheit: float = 1.0) -> Groesse:
    """eur_je_einheit: Wert von 1 Einheit Kurswährung in Euro (USD: 1 / EURUSD)."""
    k = klasse["kosten"] / 100
    e, s = entry * eur_je_einheit, stop * eur_je_einheit
    leer = Groesse(0, 0, 0, 0, 0, 0, 0, [0.0] * len(ziele), 0)
    if not (kapital > 0 and e > 0 and abs(e - s) > 0):
        leer.grund = "ungültige Eingaben"
        return leer
    verlust = abs(e - s) + k * (e + s)                     # je Stück, mit Kosten für Kauf und Verkauf
    budget = kapital * risiko_prozent / 100
    kap_max = kapital * max_kapital_prozent / 100
    menge = _ab(min(budget / verlust, kap_max * klasse["hebel_max"] / e), klasse["stueckelung"])
    if menge <= 0:
        leer.grund = "eine Einheit wäre für das Risikobudget schon zu groß"
        return leer
    wert = menge * e
    hebel = max(1.0, math.ceil(wert / kap_max * 10 - 1e-9) / 10)
    seite = 1 if entry > stop else -1
    g = [menge * (seite * (z * eur_je_einheit - e) - k * (e + z * eur_je_einheit)) for z in ziele]
    return Groesse(menge, wert, wert / hebel, hebel, menge * verlust, menge * verlust / kapital * 100, menge * k * 2 * e, g,
                   sum(a * x for a, x in zip(anteile, g)))


@dataclass
class Offen:
    id: str
    seite: int
    klasse: str
    risiko_eur: float
    wert_eur: float


@dataclass
class Waechter:
    """Zentrale Risikokontrolle. Jeder Trade muss hier durch; kein Setup kann sie umgehen oder ihre Grenzen ändern."""
    konto: dict
    kapital: float
    tag: str = ""
    tages_ergebnis: float = 0.0
    serie: int = 0
    offen: list[Offen] = field(default_factory=list)

    def neuer_tag(self, tag: str) -> None:
        if tag != self.tag:
            self.tag, self.tages_ergebnis, self.serie = tag, 0.0, 0

    def gebucht(self, ergebnis_eur: float) -> None:
        self.tages_ergebnis += ergebnis_eur
        self.kapital += ergebnis_eur
        self.serie = self.serie + 1 if ergebnis_eur < 0 else 0

    def pruefen(self, neu: Offen, korrelation: dict[str, float] | None = None) -> list[str]:
        """Gründe gegen den Trade; leer = erlaubt."""
        k = self.konto
        nein = []
        if self.tages_ergebnis <= -self.kapital * k["tagesverlust_prozent"] / 100:
            nein.append(f"Tagesverlustlimit von {k['tagesverlust_prozent']:g} % erreicht")
        if self.serie >= k["verlustserie"]:
            nein.append(f"{self.serie} Verlust-Trades in Folge, Pause bis morgen")
        if len(self.offen) >= k["max_positionen"]:
            nein.append(f"schon {len(self.offen)} offene Positionen")
        if any(p.id == neu.id for p in self.offen):
            nein.append("in diesem Wert läuft schon ein Trade")
        if neu.risiko_eur > self.kapital * k["risiko_max_prozent"] / 100 * 1.0001:
            nein.append("Risiko je Trade zu hoch")
        if sum(p.risiko_eur for p in self.offen) + neu.risiko_eur > self.kapital * k["gesamtrisiko_prozent"] / 100 * 1.0001:
            nein.append(f"Gesamtrisiko läge über {k['gesamtrisiko_prozent']:g} %")
        for p in self.offen:
            r = (korrelation or {}).get(p.id)
            if r is not None and r * p.seite * neu.seite > k["max_korrelation"]:
                nein.append(f"fast dieselbe Wette wie {p.id}")
        return nein


def korrelationen(stunden: pd.DataFrame, bis: pd.Timestamp, vid: str, andere: list[str], tage: int = 20) -> dict[str, float]:
    """Gleichlauf der Stundenrenditen in den letzten `tage` Tagen vor `bis`."""
    if vid not in stunden or not andere:
        return {}
    x = stunden.loc[bis - pd.Timedelta(days=tage):bis - pd.Timedelta(hours=1)]
    out = {}
    for a in andere:
        if a != vid and a in x:
            r = x[[vid, a]].dropna()
            if len(r) >= 30:
                out[a] = float(r[vid].corr(r[a]))
    return out
