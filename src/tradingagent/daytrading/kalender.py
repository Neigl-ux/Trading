"""Wirtschaftstermine der laufenden Woche (faireconomy.media, die Daten hinter dem Forex-Factory-Kalender; kostenlos, ohne Konto, inoffiziell).

Fehlt die Quelle, gilt der Kalender als „unbekannt“ und das steht so in der App. Es werden nie Termine erfunden.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd
import requests

URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
DEUTSCH = {"Federal Funds Rate": "Zinsentscheid der US-Notenbank", "FOMC Statement": "Erklärung der US-Notenbank", "FOMC Press Conference": "Pressekonferenz der US-Notenbank",
           "FOMC Meeting Minutes": "Protokoll der US-Notenbank", "Main Refinancing Rate": "Zinsentscheid der EZB", "Monetary Policy Statement": "Erklärung der EZB",
           "ECB Press Conference": "Pressekonferenz der EZB", "Non-Farm Employment Change": "US-Arbeitsmarktbericht", "Unemployment Rate": "Arbeitslosenquote",
           "Unemployment Claims": "Erstanträge auf Arbeitslosenhilfe", "CPI m/m": "Verbraucherpreise (Monat)", "CPI y/y": "Verbraucherpreise (Jahr)",
           "Core CPI m/m": "Kern-Verbraucherpreise", "Core PCE Price Index m/m": "PCE-Kernpreise", "PPI m/m": "Erzeugerpreise", "Final GDP q/q": "Wirtschaftswachstum (endgültig)",
           "Prelim GDP q/q": "Wirtschaftswachstum (vorläufig)", "Advance GDP q/q": "Wirtschaftswachstum (erste Schätzung)", "Retail Sales m/m": "Einzelhandelsumsätze",
           "ISM Manufacturing PMI": "Einkaufsmanagerindex Industrie", "ISM Services PMI": "Einkaufsmanagerindex Dienstleistungen"}


def lesen(rows: list[dict]) -> list[dict]:
    aus = []
    for r in rows:
        if r.get("impact") != "High" or r.get("country") not in ("USD", "EUR"):
            continue
        try:
            t = pd.Timestamp(r["date"]).tz_convert("UTC")
        except (KeyError, ValueError, TypeError):
            continue
        aus.append({"zeit": t.isoformat(), "land": {"USD": "USA", "EUR": "Eurozone"}[r["country"]], "name": DEUTSCH.get(r["title"], r["title"]),
                    "erwartet": r.get("forecast") or None, "vorher": r.get("previous") or None})
    return sorted(aus, key=lambda x: x["zeit"])


class Kalender:
    def __init__(self, datei: Path | None = None, http=None):
        self.datei, self.http = datei, http or requests
        self.termine: list[dict] | None = None
        self.geholt = 0.0
        if datei and datei.exists():
            try:
                d = json.loads(datei.read_text(encoding="utf-8"))
                self.termine, self.geholt = d["termine"], d["geholt"]
            except (ValueError, KeyError):
                pass

    def bekannt(self) -> bool:
        return self.termine is not None and time.time() - self.geholt < 36 * 3600

    def aktualisieren(self, alle_stunden: float = 4) -> None:
        if time.time() - self.geholt < alle_stunden * 3600:
            return
        try:
            r = self.http.get(URL, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            self.termine, self.geholt = lesen(r.json()), time.time()
        except (requests.RequestException, ValueError) as err:
            self.geholt = max(self.geholt, time.time() - (alle_stunden - 0.5) * 3600)   # in 30 Minuten erneut versuchen
            print(f"Kalender: {err}", flush=True)
            return
        if self.datei:
            self.datei.write_text(json.dumps({"termine": self.termine, "geholt": self.geholt}, ensure_ascii=False), encoding="utf-8")

    def minuten_bis(self, t: pd.Timestamp, waehrung: str, nachlauf: int = 30) -> float | None:
        """Minuten bis zum nächsten wichtigen Termin; 0 = gerade (bis `nachlauf` Minuten danach). US-Termine bewegen alle Märkte."""
        best = None
        for x in self.termine or []:
            if x["land"] == "Eurozone" and waehrung != "EUR":
                continue
            m = (pd.Timestamp(x["zeit"]) - t).total_seconds() / 60
            if -nachlauf <= m <= 0:
                return 0.0
            if m > 0 and (best is None or m < best):
                best = m
        return best
