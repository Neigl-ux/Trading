"""Ablauf eines Trades, Kerze für Kerze. Rückblick und Live-Überwachung benutzen genau diesen Code.

Vorsichtige Annahmen: Trifft eine Kerze Stop und Ziel zugleich, zählt der Stop. In der Einstiegskerze zählt nur der Stop, nie ein Ziel.
Eröffnet eine Kerze schlechter als der Stop, gilt der schlechtere Kurs. Nach Kursziel 1 wandert der Stop auf den Einstieg,
nach Kursziel 2 auf Kursziel 1. Der Stop wird nie weiter weg geschoben.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .setups import Plan

WARTET, OFFEN, ZU, VERFALLEN = "wartet", "offen", "geschlossen", "verfallen"


@dataclass
class Trade:
    plan: Plan
    kosten: float                       # je Ausführung, Anteil vom Kurs
    status: str = WARTET
    kerzen: int = 0
    einstieg: float | None = None
    einstieg_zeit: pd.Timestamp | None = None
    stop: float = 0.0
    ziel: int = 0                       # erreichte Kursziele
    rest: float = 1.0
    r: float = 0.0                      # Ergebnis nach Kosten in R (geplantes Risiko)
    r_brutto: float = 0.0
    ende_zeit: pd.Timestamp | None = None
    ausstieg: float | None = None
    grund: str | None = None
    beste: float = 0.0                  # größter Buchgewinn in R
    schlechteste: float = 0.0
    ereignisse: list[dict] = field(default_factory=list)

    def __post_init__(self):
        self.stop = self.plan.stop

    def _melde(self, zeit: pd.Timestamp, text: str, art: str = "info") -> None:
        self.ereignisse.append({"zeit": zeit, "text": text, "art": art})

    def _verkauf(self, kurs: float, anteil: float) -> None:
        s, risiko = self.plan.seite, self.plan.risiko
        g = s * (kurs - self.einstieg) / risiko
        self.r_brutto += anteil * g
        self.r += anteil * (g - self.kosten * (self.einstieg + kurs) / risiko)
        self.rest -= anteil

    def _schluss(self, zeit: pd.Timestamp, kurs: float, grund: str) -> None:
        self._verkauf(kurs, self.rest)
        self.rest, self.status, self.ende_zeit, self.ausstieg, self.grund = 0.0, ZU, zeit, kurs, grund
        self._melde(zeit, grund, "gewinn" if self.r > 0 else "verlust")

    def _verfall(self, zeit: pd.Timestamp, grund: str) -> None:
        self.status, self.ende_zeit, self.grund = VERFALLEN, zeit, grund
        self._melde(zeit, grund, "warnung")

    def kerze(self, zeit: pd.Timestamp, o: float, h: float, l: float, c: float, richtung: float | None = None, letzte: bool = False) -> None:
        """Eine abgeschlossene Kerze verarbeiten (zeit = Beginn der Kerze). richtung = Summe der Zeitebenen an ihrem Ende."""
        if self.status in (ZU, VERFALLEN):
            return
        p, s = self.plan, self.plan.seite
        ende = zeit + pd.Timedelta(minutes=p.minuten)
        besser, schlechter = (h, l) if s > 0 else (l, h)
        self.kerzen += 1
        if self.status == WARTET:
            if p.setup == "fehlausbruch":
                kurs = o if s * (o - p.stop) > 0.3 * p.risiko and s * (o - p.entry) < 0.5 * p.risiko else None
            elif p.setup == "ruecksetzer":      # Stop-Order: Kurs muss durch den Einstieg laufen
                kurs = (max(o, p.entry) if s > 0 else min(o, p.entry)) if s * (besser - p.entry) >= 0 else None
                if kurs is not None and s * (kurs - p.entry) > 0.3 * p.risiko:
                    return self._verfall(ende, "Kurs ist über den Einstiegsbereich hinweggesprungen")
                if kurs is None and s * (schlechter - p.stop) <= 0:
                    return self._verfall(ende, "Stop vor dem Einstieg erreicht: Setup ungültig")
            else:                               # Limit-Order: Kurs muss zum Einstieg zurückkommen
                kurs = (min(o, p.entry) if s > 0 else max(o, p.entry)) if s * (schlechter - p.entry) <= 0 else None
                if kurs is not None and s * (kurs - p.stop) <= 0:
                    return self._verfall(ende, "Kurs ist unter den Stop gesprungen: Setup ungültig")
                if kurs is None and s * (besser - p.ziele[0]) >= 0:
                    return self._verfall(ende, "Kursziel 1 ohne Einstieg erreicht: Gelegenheit vorbei")
            if kurs is None:
                if self.kerzen >= p.gueltig or letzte:
                    self._verfall(ende, "Einstieg nicht erreicht: Signal abgelaufen")
                return
            # die Einstiegskerze zählt zur Haltedauer
            self.status, self.einstieg, self.einstieg_zeit, self.kerzen = OFFEN, float(kurs), zeit, 1
            self._melde(zeit, "Einstieg erreicht")
            if s * (schlechter - self.stop) <= 0:
                self.schlechteste = -1.0
                return self._schluss(ende, self.stop, "Stop-Loss erreicht")
            if letzte or self.kerzen >= p.max_kerzen:
                return self._schluss(ende, c, "Handelsschluss" if letzte else "Haltedauer abgelaufen")
            return
        self.beste = max(self.beste, s * (besser - self.einstieg) / p.risiko)
        self.schlechteste = min(self.schlechteste, s * (schlechter - self.einstieg) / p.risiko)
        if s * (schlechter - self.stop) <= 0:
            kurs = o if s * (o - self.stop) < 0 else self.stop
            return self._schluss(ende, kurs, "Stop-Loss erreicht" if self.ziel == 0 else "Abgesicherter Rest am nachgezogenen Stop verkauft")
        while self.ziel < len(p.ziele) and s * (besser - p.ziele[self.ziel]) >= 0:
            z = p.ziele[self.ziel]
            self.ziel += 1
            if self.ziel == len(p.ziele):
                return self._schluss(ende, z, f"Kursziel {self.ziel} erreicht")
            self._verkauf(z, p.anteile[self.ziel - 1])
            neu = self.einstieg if self.ziel == 1 else p.ziele[self.ziel - 2]
            self.stop = max(self.stop, neu) if s > 0 else min(self.stop, neu)
            self._melde(ende, f"Kursziel {self.ziel} erreicht: Teilgewinn mitgenommen, Stop auf {'den Einstieg' if self.ziel == 1 else f'Kursziel {self.ziel - 1}'} nachgezogen", "gewinn")
        if letzte or self.kerzen >= p.max_kerzen:
            return self._schluss(ende, c, "Handelsschluss" if letzte else "Haltedauer abgelaufen")
        if richtung is not None and s * richtung <= -4:
            return self._schluss(ende, c, "Marktrichtung hat gedreht: vorzeitiger Ausstieg")
